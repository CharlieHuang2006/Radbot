// mod_pdsgo.h — 读数积木：PDS-GO 协议（对应 pdsgo.py 的 PDSGO 类），定时读数，发布事件
//
// 发布: EV_READING（每条有效读数）、EV_ERROR（读不到）、EV_INFO（设备信息：接上时、对时后、每 10 分钟）
// 指令: info、interval <秒>、alarm <uSv/h>|off
// 依赖: drv_cp210x_host.h（底座的串口）
// 只读：只发 READ_ONLY_TAGS 白名单里的 g 开头读取指令，不会改动探测仪的任何设置
#pragma once
#include <math.h>
#include "core_bus.h"
#include "util_json.h"
#include "pdsgo_types.h"
#include "drv_cp210x_host.h"
// 直接引用 CAN 积木（它内部 #pragma once，.ino 里再 include 一次是空操作）。
// 代价是 mod_pdsgo 编译期依赖 canlink，换来的是不用再造一层回调 —— 和 g_hazard 同样的风格。
#include "src/canlink/mod_can.h"

namespace pdsgo {

static const uint32_t BAUD = 115200;
// 上一次收发之后至少隔这么久才发下一条。设备回复后约 40 ms 发出的指令有约 3.5% 会被丢掉，100 ms 可以稳稳避开
static const uint32_t MIN_CMD_GAP_MS = 100;
static const uint32_t CMD_TIMEOUT_MS = 1000;
static const int RETRIES = 2;                  // 没回复或回 E00 时最多重发几次（读取指令重发没有副作用）
static const char* const NOT_FOUND = "没找到 PDS-GO（USB 10C4:EA60）。检查底座 USB 线接的是板子的原生 USB 口，以及探测仪是否放进了底座";

// 只读指令白名单（都在厂商 PC 软件的读取流程里用到过）。s 开头的写入指令一律不发
static const char* const READ_ONLY_TAGS[] = {
  "gw", "gn", "gfw", "gsf", "gsb", "gst", "gc", "gcd", "gcb", "gtd", "gtr", "gh",
};

enum QStatus { Q_OK, Q_TIMEOUT, Q_DEVICE_ERROR, Q_BAD_DATA, Q_NO_DEVICE };
static const int MAX_FIELDS = 16;
struct Reply {
  String f[MAX_FIELDS];
  int n = 0;
};

static float alarm_usv = 0;          // 自定义报警阈值 μSv/h，0 = 不用
static float interval_s = 1.0;       // 读取间隔，厂商 PC 软件用 1 秒

static char buf[1024];
static size_t buf_len = 0;
static uint32_t last_io = 0;         // 上一次发出指令或收到完整回复的时间
static uint32_t link_gen = 0;        // CP210x 已按这一代设备配置好
static bool link_ok = false;
static bool just_connected = false;
static uint32_t next_cycle = 0;
static int fails = 0;
static bool was_connected = false;

static void buf_drop(size_t n) {
  memmove(buf, buf + n, buf_len - n);
  buf_len -= n;
}

static void rx_clear() {
  usbh_rx_clear();
  buf_len = 0;
}

// 从缓冲区里取出一帧 "#...\n\r"（或 "\r\n"），body 不含 # 和结尾；和 pdsgo.py 的 FRAME_RE 等价
static bool next_frame(String& body) {
  for (;;) {
    char* p = (char*)memchr(buf, '#', buf_len);
    if (!p) { buf_len = 0; return false; }
    buf_drop(p - buf);
    size_t i = 1;
    while (i < buf_len && buf[i] != '#' && buf[i] != '\r' && buf[i] != '\n') i++;
    if (i >= buf_len) return false;                   // 还没收完
    if (buf[i] == '#') { buf_drop(i); continue; }
    if (i + 1 >= buf_len) return false;               // 等结尾的第二个字节
    char a = buf[i], b = buf[i + 1];
    if ((a == '\n' && b == '\r') || (a == '\r' && b == '\n')) {
      body = String(buf + 1, i - 1);
      buf_drop(i + 2);
      return true;
    }
    buf_drop(i + 1);                                  // 结尾不成对，不是完整的帧，跳过
  }
}

// 按非空字段切分，所以 "#Rn,,4419-001" 的序列号是第二个非空字段
static void split_fields(const String& body, Reply& r) {
  r.n = 0;
  int start = 0;
  while (start <= (int)body.length() && r.n < MAX_FIELDS) {
    int comma = body.indexOf(',', start);
    if (comma < 0) comma = body.length();
    String f = body.substring(start, comma);
    f.trim();
    if (f.length()) r.f[r.n++] = f;
    start = comma + 1;
  }
}

static bool is_read_only(const char* tag) {
  for (const char* t : READ_ONLY_TAGS)
    if (strcmp(t, tag) == 0) return true;
  return false;
}

// 第一次用或者设备重新接上时配置 CP210x
static bool link_ready(String& err) {
  if (!usbh_open()) { err = NOT_FOUND; return false; }
  if (link_ok && link_gen == usbh_gen()) return true;
  uint32_t gen = usbh_gen();
  if (!cp210x_configure(BAUD)) { err = usbh_open() ? "配置 CP210x 串口失败" : NOT_FOUND; return false; }
  buf_len = 0;
  last_io = millis();
  link_ok = true;
  link_gen = gen;
  just_connected = true;
  return true;
}

static QStatus query_once(const char* tag, Reply& r, String& err) {
  if (!link_ready(err)) return Q_NO_DEVICE;
  int32_t wait = (int32_t)(last_io + MIN_CMD_GAP_MS - millis());
  if (wait > 0) delay(wait);
  char cmd[16];
  int n = snprintf(cmd, sizeof cmd, "#%s\n\r", tag);
  if (!usbh_write(cmd, n)) {
    if (!usbh_open()) { err = NOT_FOUND; return Q_NO_DEVICE; }
    err = String(tag) + ": 指令没发出去";
    return Q_TIMEOUT;
  }
  last_io = millis();
  String want = String("R") + (tag + 1);
  uint32_t t0 = millis();
  while (millis() - t0 < CMD_TIMEOUT_MS) {
    if (!usbh_open()) { err = NOT_FOUND; return Q_NO_DEVICE; }
    if (sizeof buf - buf_len < 64) buf_drop(buf_len - 256);   // 防止垃圾数据无限堆积
    buf_len += usbh_read(buf + buf_len, sizeof buf - buf_len, 20);
    String body;
    while (next_frame(body)) {
      last_io = millis();
      split_fields(body, r);
      if (r.n == 0) continue;
      if (r.f[0] == "E00" || r.f[0] == "E01") {
        err = String("设备对 ") + tag + " 返回错误 " + r.f[0];
        return Q_DEVICE_ERROR;
      }
      if (r.f[0] == want) {                           // 去掉类型字段
        for (int i = 1; i < r.n; i++) r.f[i - 1] = r.f[i];
        r.n--;
        return Q_OK;
      }
      // 其它类型的回复（比如上一条超时的迟到回复）直接丢掉
    }
  }
  err = String(tag) + ": 1.0s 内没有收到回复";
  return Q_TIMEOUT;
}

// 设备偶尔会丢字节：指令没回复，或者被拆坏后回 E00。清空缓冲区后重发，最多 RETRIES 次
static QStatus query(const char* tag, Reply& r, String& err) {
  if (!is_read_only(tag)) {
    err = String("拒绝发送 ") + tag + "：不在只读指令白名单里";
    return Q_BAD_DATA;
  }
  for (int attempt = 0;; attempt++) {
    QStatus s = query_once(tag, r, err);
    if (s == Q_OK || s == Q_NO_DEVICE || attempt == RETRIES) return s;
    delay(MIN_CMD_GAP_MS);                            // 等可能迟到的回复到齐，再整体丢掉
    rx_clear();
  }
}

static bool parse_num(const String& s, double& v) {
  char* end;
  v = strtod(s.c_str(), &end);
  return end != s.c_str() && *end == 0 && isfinite(v);
}

static bool parse_int(const String& s, long& v) {
  char* end;
  v = strtol(s.c_str(), &end, 10);
  return end != s.c_str() && *end == 0;
}

static bool parse_hex_byte(const String& s, uint8_t& v) {
  const char* p = s.c_str();
  if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) p += 2;
  char* end;
  long x = strtol(p, &end, 16);
  if (end == p || *end || x < 0 || x > 255) return false;
  v = x;
  return true;
}

static QStatus read_detector(Reading& rd, String& err) {
  Reply r;
  QStatus s = query("gw", r, err);
  if (s != Q_OK) return s;
  if (r.n < 8) {
    err = "实时读数字段不足:";
    for (int i = 0; i < r.n; i++) err += " " + r.f[i];
    return Q_BAD_DATA;
  }
  for (int i = 0; i < 5; i++)
    if (!parse_num(r.f[i], rd.windows[i])) { err = "读数格式不对: " + r.f[i]; return Q_BAD_DATA; }
  if (!parse_num(r.f[5], rd.rate_ur)) { err = "读数格式不对: " + r.f[5]; return Q_BAD_DATA; }
  if (!parse_num(r.f[6], rd.bkg_ur)) { err = "读数格式不对: " + r.f[6]; return Q_BAD_DATA; }
  if (!parse_hex_byte(r.f[7], rd.status)) { err = "状态字节格式不对: " + r.f[7]; return Q_BAD_DATA; }
  rd.has_dose = r.n >= 9 && parse_num(r.f[8], rd.dose_ur);   // 新固件在状态字节后面多带一个累积剂量（μR）
  return Q_OK;
}

// ---------------------------------------------------------------- JSON
static String reading_json(const Reading& rd, bool& alarm, bool& over) {
  uint8_t alarms = rd.status & ~FAULT_MASK;
  double cps = 0;
  String w = "[";
  for (int i = 0; i < 5; i++) {
    cps += rd.windows[i];
    if (i) w += ',';
    w += fmt_num(rd.windows[i], 3);
  }
  w += "]";
  double usv = round(rd.rate_ur * UR_TO_USV * 1e4) / 1e4;
  Json j;
  add_time(j);
  j.boolean("ok", true)
   .num("dose_rate_uSv_h", usv, 4)
   .num("dose_rate_uR_h", rd.rate_ur, 3)
   .num("background_uSv_h", rd.bkg_ur * UR_TO_USV, 4)
   .num("cps", cps, 1)
   .raw("window_cps", w)
   .integer("status", rd.status)
   .raw("alarms", names_json(rd.status, STATUS_BITS, 8, ~FAULT_MASK))
   .raw("faults", names_json(rd.status, STATUS_BITS, 8, FAULT_MASK));
  if (rd.has_dose) j.num("dose_uSv", rd.dose_ur * UR_TO_USV, 4);
  over = alarm_usv > 0 && usv >= alarm_usv;
  alarm = alarms || over;
  j.boolean("alarm", alarm);
  if (alarm_usv > 0) j.boolean("over_threshold", over);
  return j.end();
}

static String error_json(const String& msg) {
  Json j;
  add_time(j);
  j.boolean("ok", false).str("error", msg);
  return j.end();
}

static long days_from_civil(int y, int m, int d) {
  y -= m <= 2;
  long era = (y >= 0 ? y : y - 399) / 400;
  long yoe = y - era * 400;
  long doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + doe - 719468;
}

static String info_json(bool& cal_expired, String& cal_date) {
  Json j;
  String errors = "[";
  Reply r;
  auto get = [&](const char* tag) -> bool {
    String err;
    if (query(tag, r, err) == Q_OK && r.n > 0) return true;
    if (err.length()) {
      if (errors.length() > 1) errors += ',';
      errors += json_quote(err);
    }
    return false;
  };
  auto join = [&](int from) {
    String s;
    for (int i = from; i < r.n; i++) { if (i > from) s += ' '; s += r.f[i]; }
    return s;
  };
  uint8_t sf = 0;
  cal_expired = false;
  cal_date = "";
  if (get("gn")) j.str("serial_number", r.f[0]);
  if (get("gfw")) j.str("firmware", r.f[0]).str("firmware_build", join(1));
  if (get("gsf") && parse_hex_byte(r.f[0], sf)) {
    j.integer("system_flags", sf)
     .raw("system_flags_decoded", names_json(sf, SYSTEM_FLAG_BITS, sizeof SYSTEM_FLAG_BITS / sizeof SYSTEM_FLAG_BITS[0]))
     .str("display_units", (sf & 1) ? "uR/h" : "uSv/h");
  }
  double v;
  if (get("gsb") && parse_num(r.f[0], v)) j.num("battery_mV", v, 3);
  if (get("gst") && parse_num(r.f[0], v)) j.num("temperature_C", v, 3);
  if (get("gc")) j.str("device_clock", join(0));
  if (get("gcd")) {
    j.str("calibration_date_raw", r.f[0]);
    int d, m, y;
    if (sscanf(r.f[0].c_str(), "%d.%d.%d", &d, &m, &y) == 3) {
      d = abs(d); m = abs(m); y = 2000 + abs(y);
      static const int MDAYS[] = {31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
      bool leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
      if (m >= 1 && m <= 12 && d >= 1 && d <= MDAYS[m - 1] && (m != 2 || d <= 28 || leap)) {
        char b[16];
        snprintf(b, sizeof b, "%04d-%02d-%02d", y, m, d);
        cal_date = b;
        j.str("calibration_date", b);
        if (time_known()) {                           // 没对时就不知道今天几号，不算校准过期没有
          time_t now = time(nullptr);
          struct tm t;
          localtime_r(&now, &t);
          long age = days_from_civil(t.tm_year + 1900, t.tm_mon + 1, t.tm_mday) - days_from_civil(y, m, d);
          cal_expired = age > 365;
          j.integer("calibration_age_days", age).boolean("calibration_expired", cal_expired);
        }
      }
    }
  }
  if (get("gcb")) j.str("params_updated_by", r.f[0]);
  struct { const char* tag; const char* key; const char* unit; } th[] = {
    {"gtd", "danger_threshold", "uSv_h"}, {"gtr", "user_alarm", "uSv_h"}, {"gh", "dose_alarm", "uSv"}};
  for (auto& t : th) {
    if (strcmp(t.tag, "gh") == 0 && !(sf & 0x80)) continue;   // 和厂商 PC 软件一样，开了累积剂量显示才查；老固件不认 gh
    if (!get(t.tag)) continue;
    long raw;
    String k = t.key;
    if (parse_int(r.f[0], raw)) j.num((k + "_" + t.unit).c_str(), raw * UR_TO_USV, 3).integer((k + "_raw").c_str(), raw);
    else j.str((k + "_raw").c_str(), r.f[0]);
  }
  if (errors.length() > 1) j.raw("errors", errors + "]");
  return j.end();
}

static void publish_info() {
  bool expired;
  String cal;
  String line = "{\"info\":" + info_json(expired, cal) + "}";
  publish(Event{EV_INFO, line});
  if (expired) logf("注意: 校准日期 %s，已超过一年未校准，读数可能有偏差。", cal.c_str());
}

static void publish_error(const String& msg, const char* why) {
  String line = error_json(msg);
  publish(Event{EV_ERROR, line, nullptr, false, false, why});
}

// 读一次，返回下一次要额外推迟的毫秒数
static uint32_t read_cycle() {
  Reading rd;
  String err;
  QStatus s = read_detector(rd, err);
  if (just_connected) {
    just_connected = false;
    logf("已连接 PDS-GO 底座%s%s", usbh_serial()[0] ? "，USB 序列号 " : "", usbh_serial());
  }
  switch (s) {
    case Q_OK: {
      fails = 0;
      was_connected = true;
      bool alarm, over;
      String line = reading_json(rd, alarm, over);
      publish(Event{EV_READING, line, &rd, alarm, over});
      // CAN 上报剂量率：每条读数进窗口，1 Hz 发窗口最大值（采样可能 2~10 Hz，
      // 发"最新那条"会丢峰值）。剂量率用仪器的 µSv/h，不让接收方拿 cps 换算。
      // 这里只是"广播观测值"，MOVE 的辐射保险仍由它本机决定 —— 见 can_frame.h 的注释。
      {
        uint32_t cps_sum = 0;
        for (int i = 0; i < 5; i++) cps_sum += (uint32_t)(rd.windows[i] + 0.5);
        canbus::rad_push(cps_sum, rd.rate_ur * UR_TO_USV, rd.status, over);
        static uint32_t t_can = 0;
        const uint32_t now_ms = millis();
        if (now_ms - t_can >= 1000) { t_can = now_ms; canbus::rad_flush(); }
      }
      static uint32_t info_gen = 0, info_at = 0;
      static bool info_synced = false;
      // 每次接上发一次设备信息；之后每 10 分钟再发一次（电池、温度会变）；
      // 刚开机时还没对时，那次 UDP 会被电脑丢掉，所以对上时以后再补发一次
      if (info_gen != link_gen || millis() - info_at > 600000 || (!info_synced && time_known())) {
        info_gen = link_gen;
        info_at = millis();
        info_synced = time_known();
        publish_info();
      }
      return 0;
    }
    case Q_TIMEOUT:
      fails++;
      publish_error("no_response: " + err, "no response");
      if (fails >= 3) {                               // 连续 3 次没回复就重新配置 CP210x（相当于重新打开串口）
        link_ok = false;
        fails = 0;
      }
      return 0;
    case Q_NO_DEVICE:
      link_ok = false;
      fails = 0;
      publish_error(was_connected ? "disconnected: " + err : err, usbh_open() ? "USB setup failed" : "plug dock into USB");
      was_connected = false;
      return 2000;                                    // 找不到设备，别刷屏
    default:
      publish_error(err, "bad reply");
      return 0;
  }
}

// ---------------------------------------------------------------- 积木接口
static void setup() {
  alarm_usv = prefs.getFloat("alarm", 0);
  interval_s = prefs.getFloat("interval", 1.0);
  if (usbh_begin()) logf("USB 主机已启动，等待 PDS-GO 底座接到原生 USB 口");
  next_cycle = millis() + 500;
}

static void loop() {
  if ((int32_t)(millis() - next_cycle) < 0) return;
  uint32_t t0 = millis();
  uint32_t extra = read_cycle();
  next_cycle = t0 + (uint32_t)(interval_s * 1000) + extra;
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "info") {
    String err;
    if (link_ready(err)) publish_info();
    else logf("错误: %s", err.c_str());
  } else if (cmd == "interval") {
    interval_s = max(0.2f, next_arg(args).toFloat());
    prefs.putFloat("interval", interval_s);
    logf("读取间隔 %.2f s", interval_s);
  } else if (cmd == "alarm") {
    String a = next_arg(args);
    alarm_usv = (a == "off") ? 0 : max(0.0f, a.toFloat());
    prefs.putFloat("alarm", alarm_usv);
    if (alarm_usv > 0) logf("自定义报警阈值 %s uSv/h", fmt_num(alarm_usv, 3).c_str());
    else logf("自定义报警阈值已关闭，只用设备自己的报警");
  } else {
    return false;
  }
  return true;
}

static void status() {
  logf("USB 主机: %s，探测仪: %s%s%s", usbh_ok ? "正常" : "启动失败", usbh_open() ? "已接上" : "没接上",
       usbh_open() && usbh_serial()[0] ? "，底座序列号 " : "", usbh_open() ? usbh_serial() : "");
  logf("读取间隔 %.2f s，自定义报警阈值 %s", interval_s,
       alarm_usv > 0 ? (fmt_num(alarm_usv, 3) + " uSv/h").c_str() : "未设置");
}

static void help() {
  logf("  info                  读取探测仪信息（序列号、固件、电池、温度、校准日期、报警阈值）");
  logf("  interval <秒>         读取间隔，最小 0.2，默认 1");
  logf("  alarm <uSv/h> | off   自定义报警阈值，超过时 over_threshold=true");
}

}  // namespace pdsgo

static Module mod_pdsgo = {"pdsgo", pdsgo::setup, pdsgo::loop, nullptr, pdsgo::on_command, pdsgo::status, pdsgo::help};
