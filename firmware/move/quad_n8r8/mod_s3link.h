// mod_s3link.h — 读 S3 串口来的 PDS-GO JSON 行（UART1），维护 g_hazard
// 规则：status 里 LowCounts(0x02) 或 OverLoad(0x20) → fault（硬禁区）；读数 ≥ stop 阈值 → 也禁前进
//       解除：无 fault 且读数 < safe 阈值，持续 3 秒；S3 断线（>5 秒无数据）也按禁止前进处理
// 指令: hz <stop µSv/h> <safe µSv/h>（默认 200 / 60，和 radmap/config.py 的 STOP/SAFE 对应）
#pragma once
#include "board.h"
#include "core_bus.h"
#include "drive_types.h"

namespace s3link {
static float stop_th = 200, safe_th = 60;
static uint32_t t_safe = 0, n_lines = 0;
static String line;

static bool find_num(const String& s, const char* key, double& out) {
  int i = s.indexOf(key); if (i < 0) return false;
  i += strlen(key); out = s.substring(i).toFloat(); return true;
}

static void parse(const String& s) {
  double rate, st;
  if (!s.startsWith("{") || s.indexOf("\"ok\":true") < 0) return;
  if (!find_num(s, "\"dose_rate_uSv_h\":", rate) || !find_num(s, "\"status\":", st)) return;
  n_lines++;
  g_hazard.rate = rate; g_hazard.t_ms = millis();
  // 0x02 LowCounts | 0x04 BiasFail = 读数无效（无数据≠无辐射）；0x20 OverLoad = fold-back 证人。
  // 曾经是 0x22，漏了 BiasFail：偏压失效时读数偏低，却被当成有效读数放行。
  g_hazard.fault = ((int)st & 0x26) != 0;
  if (g_hazard.fault || rate >= stop_th) { g_hazard.inhibit = true; t_safe = 0; }
  else if (rate < safe_th) { if (!t_safe) t_safe = millis(); }
  else t_safe = 0;
}

static void setup() {
  stop_th = prefs.getFloat("hz_stop", stop_th); safe_th = prefs.getFloat("hz_safe", safe_th);
  Serial1.begin(LINK_BAUD, SERIAL_8N1, LINK_RX, LINK_TX);
  g_hazard.inhibit = true;                                 // 没收到第一条读数前不放行
}

static void loop() {
  while (Serial1.available()) {
    char c = Serial1.read();
    if (c == '\n') { parse(line); line = ""; }
    else if (c != '\r' && line.length() < 600) line += c;
  }
  uint32_t now = millis();
  if (g_hazard.t_ms == 0 || now - g_hazard.t_ms > 5000) g_hazard.inhibit = true;   // S3 失联
  else if (g_hazard.inhibit && t_safe && now - t_safe > 3000 && !g_hazard.fault) g_hazard.inhibit = false;
}

static bool on_command(const String& cmd, String& args) {
  if (cmd != "hz") return false;
  stop_th = next_arg(args).toFloat(); safe_th = next_arg(args).toFloat();
  prefs.putFloat("hz_stop", stop_th); prefs.putFloat("hz_safe", safe_th);
  logf("保险阈值 stop %.0f safe %.0f µSv/h", stop_th, safe_th); return true;
}
static void status() {
  logf("S3 链路: %lu 行，读数 %.2f µSv/h，fault=%d，%s", (unsigned long)n_lines, g_hazard.rate, g_hazard.fault,
       g_hazard.t_ms ? (millis() - g_hazard.t_ms < 5000 ? "在线" : "失联") : "无数据");
}
static void help() { logf("  hz <stop> <safe>      本地辐射保险阈值 µSv/h（默认 200 / 60）"); }
}  // namespace s3link

static Module mod_s3link = {"s3link", s3link::setup, s3link::loop, nullptr, s3link::on_command, s3link::status, s3link::help};
