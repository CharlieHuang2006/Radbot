// mod_oled.h — SSD1306 128x64 小屏幕（独立 Wire1：SDA GPIO47、SCL GPIO48，100 kHz，地址 0x3C / 0x3D；2026-11-17 从 8/9 挪出）
//
// （老动作已抹除：问好时不再动舵机）
// 开机序列：大白眼闭着（一条线，12s）→ 睁眼（大白眼，2s）→ 苏醒（2s）→ 问好（按时间，英文或中文）→ Hello, <名字> → 自检（"=-=" 剧烈抖动，通过后 1.5s 缓停）
//           → "Hardware & system OK" → 自检数据 5s（有异常则指明异常 6s）→ "Radiation monitoring"
// 主循环：脸 30s → 辐射眼 3.6s（扇叶向外长出、外圈往外放环，最后 0.6s 收回）→ 辐射数据 15s → 回到脸
// 脸（2026-11-19 起）由 face_engine.h 画：弹簧变形 + 顺滑眨眼 + 扫视；情绪调度 face::Mood 决定摆什么脸：
//   扰动 <2 mm 不理；2~5 mm 瞄一眼（notice）；≥5 mm 生气（越大越气，连着推更气）→ 气没消（grumpy）→ 平常；
//   被抱起/翻倒 → 空心圈（surprised）；没人理 90 s → 发呆（实心圆角方块大眼，偶尔回神）；8 min → 犯困点头；
//   被惹过的烦躁值几分钟才消：期间大白眼眼皮压低、眨得勤；平静时偶尔笑一下（happy）。
// 脸只把变了的像素发出去（按页比对影子缓冲），100 kHz 下也能到 ~30 帧；开机序列和数据面板照旧整屏刷。
// 覆盖：舵机运动时 → ">^<" 剧烈抖动；读数偏高 / S3 断 / 前进被禁止 → 数值面板（主循环阶段才覆盖）；数据面板期间被惹 → 先摆脸
// 除问好的中文外，所有提示都是英文。没接屏幕就安静跳过；每 5 秒找一次，后插上也行。
// 指令: screen auto|boot|baymax|rad|daze|angry|grumpy|notice|surprised|happy|sleepy|face|move|data   mood   owner <名字>（默认 Huang）
#pragma once
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "board.h"
#include "core_bus.h"
#include "drive_types.h"
#include "mod_pca9685.h"
#include "mod_s3link.h"
#include "glyphs_cn.h"
#include "face_engine.h"

namespace oledui {
enum Phase { PH_SLEEP, PH_OPEN, PH_WAKE, PH_GREET, PH_HELLO, PH_CHKPROMPT, PH_CHECKING, PH_CALM, PH_OK, PH_FAIL, PH_CHKDATA, PH_MONPROMPT, PH_BAYMAX, PH_RADEYES, PH_DATA };
enum Force { F_NONE, F_EXPR, F_FACE, F_MOVE, F_DATA };          // F_EXPR：固定一个引擎表情（force_expr）
static Adafruit_SSD1306 oled(128, 64, &Wire1, -1, OLED_HZ, OLED_HZ);
static bool has = false; static uint8_t addr = 0;
static uint32_t t_find = 0, t_phase = 0, t_frame = 0;
static Phase ph = PH_WAKE; static bool started = false; static Force force = F_NONE;
static String owner = "Huang", last_sig, greet_en; static const uint8_t* greet_cn[4]; static int greet_cn_n = 0; static bool greet_is_cn = false;
static bool chk_pca, chk_s3, chk_wifi, chk_time;
static bool skip_boot = false, replay_full = false;      // bootskip 1：测试时跳过开机序列，直接进入大白眼循环；screen boot 强制重播完整序列
static face::Engine eng; static face::Mood mood; static int force_expr = 0;
static uint8_t shadow[1024]; static bool shadow_ok = false, face_owned = false;   // 影子缓冲 = 屏幕上现在真实显示的内容
static uint32_t t_face = 0, seen_fl = 0, seen_dn = 0, seen_lf = 0;

static bool bus_up = false;
static void find() {
  if (!bus_up) { bus_up = Wire1.begin(OLED_SDA, OLED_SCL, OLED_HZ); if (!bus_up) return; Wire1.setTimeOut(20); }
  for (uint8_t a : {0x3C, 0x3D}) {
    Wire1.beginTransmission(a); if (Wire1.endTransmission() != 0) continue;
    if (oled.begin(SSD1306_SWITCHCAPVCC, a, false, false)) { has = true; addr = a; logf("OLED found at 0x%02X", a); return; }   // 不复位、不重新 Wire.begin
  }
}

// ---------------------------------------------------------------- 绘图小工具
static int tw(const char* s, int sz) { return strlen(s) * 6 * sz; }
static void ctext(const char* s, int y, int sz) { oled.setTextSize(sz); oled.setCursor((128 - tw(s, sz)) / 2, y); oled.print(s); }
static void tline(int x0, int y0, int x1, int y1, int th) { for (int d = -(th / 2); d <= th / 2; d++) { oled.drawLine(x0 + d, y0, x1 + d, y1, SSD1306_WHITE); oled.drawLine(x0, y0 + d, x1, y1 + d, SSD1306_WHITE); } }
static void bigtext(const char* s, int y) {                              // 自动选最大字号，放不下就从空格处拆两行
  for (int sz = 3; sz >= 1; sz--) if (tw(s, sz) <= 124) { ctext(s, y + (3 - sz) * 4, sz); return; }
  String t(s); int sp = t.indexOf(' '); if (sp < 0) { ctext(s, y, 1); return; }
  ctext(t.substring(0, sp).c_str(), y - 8, 2); ctext(t.substring(sp + 1).c_str(), y + 12, 2);
}
static void textscreen(const char* l1, const char* l2, int s1, int s2) { oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); ctext(l1, l2 ? 12 : 24, s1); if (l2) ctext(l2, 36, s2); oled.display(); }

// ---------------------------------------------------------------- 各个画面
static void draw_wake(float p) {                                       // 苏醒：左细右粗的闭眼线（粗的从细变粗）、一条横贯屏幕的嘴、嘴角流口水
  oled.clearDisplay();
  oled.fillRect(22, 14, 32, 1, SSD1306_WHITE);                           // 细线
  int h = 1 + (int)(p * 5); oled.fillRect(74, 14 - h / 2, 32, h, SSD1306_WHITE);   // 粗线：1 → 6 像素
  oled.fillRect(6, 38, 116, 8, SSD1306_WHITE);                           // 嘴：几乎横贯屏幕
  int L = (int)(p * 12); if (L > 1) { oled.fillRect(9, 46, 3, L, SSD1306_WHITE); oled.fillCircle(10, 46 + L, 2, SSD1306_WHITE); }   // 口水往下流
  oled.display();
}
static void draw_greet() {
  oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE);
  if (greet_is_cn) { int x = (128 - 24 * greet_cn_n) / 2; for (int i = 0; i < greet_cn_n; i++) oled.drawBitmap(x + 24 * i, 20, greet_cn[i], 24, 24, SSD1306_WHITE); }
  else bigtext(greet_en.c_str(), 22);
  oled.display();
}
static void draw_eqface(float ampS, float ampM) {                       // "=-=" ：两边的 "=" 8 Hz 上下抖，中间的 "-" 5.3 Hz 上下抖（频率不同）
  oled.clearDisplay(); float t = millis() / 1000.0f;
  int dl = ampS > 0 ? (int)lroundf(ampS * sinf(2 * PI * 8.0f * t) + random(-1, 2)) : 0;
  int dr = ampS > 0 ? (int)lroundf(ampS * sinf(2 * PI * 8.0f * t + 0.7f) + random(-1, 2)) : 0;
  int dm = ampM > 0 ? (int)lroundf(ampM * sinf(2 * PI * 5.3f * t + 1.0f) + random(-1, 2)) : 0;
  oled.fillRect(10, 20 + dl, 30, 6, SSD1306_WHITE); oled.fillRect(10, 38 + dl, 30, 6, SSD1306_WHITE);
  oled.fillRect(88, 20 + dr, 30, 6, SSD1306_WHITE); oled.fillRect(88, 38 + dr, 30, 6, SSD1306_WHITE);
  oled.fillRect(46, 29 + dm, 36, 6, SSD1306_WHITE);
  oled.display();
}
static void draw_move() {                                              // ">^<" 剧烈抖动
  oled.clearDisplay();
  int a = random(-4, 5), b = random(-3, 4), c = random(-4, 5), d = random(-3, 4), e = random(-4, 5), f = random(-3, 4);
  tline(16 + a, 16 + b, 42 + a, 32 + b, 3); tline(42 + a, 32 + b, 16 + a, 48 + b, 3);          // >
  tline(52 + c, 42 + d, 64 + c, 28 + d, 3); tline(64 + c, 28 + d, 76 + c, 42 + d, 3);          // ^
  tline(112 + e, 16 + f, 86 + e, 32 + f, 3); tline(86 + e, 32 + f, 112 + e, 48 + f, 3);        // <
  oled.display();
}
static void draw_asleep() {                                            // 大白眼闭着：只剩一条线
  oled.clearDisplay(); oled.fillRect(26, 31, 76, 3, SSD1306_WHITE); oled.display();
}
static void draw_opening(float p) {                                    // 睁眼：两个圆点从线里长出来（p 0→1）
  oled.clearDisplay(); oled.fillRect(43, 31, 42, 2, SSD1306_WHITE);
  int r = 1 + (int)(6 * p); for (int x : {36, 92}) { if (r <= 1) oled.fillRect(x - 8, 31, 17, 3, SSD1306_WHITE); else oled.fillCircle(x, 32, r, SSD1306_WHITE); }
  oled.display();
}
static void draw_baymax(bool blink) {                                  // 大白眼：两个圆点，一条线连着
  oled.clearDisplay();
  oled.fillRect(43, 31, 42, 2, SSD1306_WHITE);
  for (int x : {36, 92}) { if (blink) oled.fillRect(x - 8, 31, 17, 3, SSD1306_WHITE); else oled.fillCircle(x, 32, 7, SSD1306_WHITE); }
  oled.display();
}
// （老的辐射眼 / 空心眼 / 生气眼画法已由 face_engine.h 取代）
static bool s3_ok() { return g_hazard.t_ms && millis() - g_hazard.t_ms < 5000; }
static void draw_data() {
  bool wifi = WiFi.status() == WL_CONNECTED, s3 = s3_ok();
  char b1[24], b2[24], b3[32]; String big = s3 ? (g_hazard.rate < 10 ? String(g_hazard.rate, 3) : String(g_hazard.rate, 1)) : String("--");
  snprintf(b1, sizeof b1, wifi ? "WiFi .%d %ddB" : "WiFi connecting", wifi ? (int)WiFi.localIP()[3] : 0, WiFi.RSSI());
  snprintf(b2, sizeof b2, "PCA %s S3 %s", pca::ok ? "ok" : "NO", s3 ? "ok" : "NO");
  snprintf(b3, sizeof b3, "FWD %s", g_hazard.inhibit ? "STOP" : "ok");
  String sig = String("d") + b1 + big + b2 + b3; if (sig == last_sig) return; last_sig = sig;
  oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); oled.setTextSize(1);
  oled.setCursor(0, 4); oled.print(b1);
  oled.setTextSize(s3 ? 3 : 2); oled.setCursor(0, 22); oled.print(big);
  oled.setTextSize(1); oled.setCursor(0, 48); oled.print(s3 ? "uSv/h" : "no data");
  oled.setCursor(0, 56); oled.print(b2); oled.setCursor(78, 48); oled.print(b3);
  oled.display();
}
static void check_now() {
  Wire.beginTransmission(0x40); chk_pca = Wire.endTransmission() == 0;
  chk_s3 = s3_ok(); chk_wifi = WiFi.status() == WL_CONNECTED; chk_time = time_known();
}
static void draw_chkdata() {
  char l[28]; oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); oled.setTextSize(1);
  oled.setCursor(0, 0); oled.print("SELF-CHECK  all ok");
  snprintf(l, sizeof l, "PCA9685  %s", chk_pca ? "ok" : "MISSING"); oled.setCursor(0, 12); oled.print(l);
  snprintf(l, sizeof l, "S3 link  %s %.2f", chk_s3 ? "ok" : "NO DATA", g_hazard.rate); oled.setCursor(0, 22); oled.print(l);
  snprintf(l, sizeof l, "WiFi     %d dB .%d", WiFi.RSSI(), (int)WiFi.localIP()[3]); oled.setCursor(0, 32); oled.print(l);
  snprintf(l, sizeof l, "Time     %s", chk_time ? "synced" : "NOT SYNCED"); oled.setCursor(0, 42); oled.print(l);
  snprintf(l, sizeof l, "Motion   none"); oled.setCursor(0, 52); oled.print(l);
  oled.display();
}
static void draw_fail() {                                              // 指明哪一项异常
  oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); oled.setTextSize(1);
  oled.setCursor(0, 0); oled.print("CHECK FAILED"); int y = 14;
  if (!chk_pca) { oled.setCursor(0, y); oled.print("PCA9685 not found"); y += 10; }
  if (!chk_s3) { oled.setCursor(0, y); oled.print("S3 link: no data"); y += 10; }
  if (!chk_wifi) { oled.setCursor(0, y); oled.print("WiFi not connected"); y += 10; }
  if (!chk_time) { oled.setCursor(0, y); oled.print("Time not synced"); y += 10; }
  oled.display();
}

// ---------------------------------------------------------------- 状态机
static void pick_greeting();                                            // 前置声明：set_phase 在进入问好阶段时调用
static void set_phase(Phase p) { ph = p; t_phase = millis();
  if (p == PH_GREET) { pick_greeting(); logf("greeting: %s (%s)", greet_en.c_str(), greet_is_cn ? "中文" : "English"); } logf("oled phase %d at %lu ms", (int)p, (unsigned long)t_phase); last_sig = ""; t_frame = 0; }
static void pick_greeting() {
  struct tm t; bool known = time_known() && getLocalTime(&t, 0); int h = known ? t.tm_hour : -1;
  greet_cn_n = 0; greet_is_cn = false;
  if (!known) { greet_en = "Greeting!"; return; }
  bool cn = random(2);
  if (h >= 5 && h < 11) { greet_en = "Morning!"; if (cn) { static const uint8_t* g[] = {CN_BITS[CN_ZAO], CN_BITS[CN_AN], CN_BITS[CN_EXCL]}; memcpy(greet_cn, g, sizeof g); greet_cn_n = 3; } }
  else if (h >= 11 && h < 17) { greet_en = "Good day!"; if (cn) { static const uint8_t* g[] = {CN_BITS[CN_NI], CN_BITS[CN_HAO], CN_BITS[CN_EXCL]}; memcpy(greet_cn, g, sizeof g); greet_cn_n = 3; } }
  else if (h >= 17 && h < 22) { greet_en = "Evening!"; if (cn) { static const uint8_t* g[] = {CN_BITS[CN_WAN], CN_BITS[CN_SHANG], CN_BITS[CN_HAO], CN_BITS[CN_EXCL]}; memcpy(greet_cn, g, sizeof g); greet_cn_n = 4; } }
  else greet_en = "Good night!";
  greet_is_cn = greet_cn_n > 0;
}
// ---------------------------------------------------------------- 活的脸
// 只发变了的部分：每页（8 行）找出变了的最左/最右列，设列/页地址后只写这一段。整屏 1024 字节在 100 kHz 下要 ~95 ms，
// 眨眼只动两只眼的几十个字节（几 ms）。别的画面（开机、数据面板）用 oled.display() 整屏刷，之后影子作废，下一帧脸整屏补一次。
static void flush_diff() {
  uint8_t* b = oled.getBuffer();
  if (!shadow_ok) { oled.display(); memcpy(shadow, b, 1024); shadow_ok = true; return; }
  for (int p = 0; p < 8; p++) {
    int lo = -1, hi = -1; const uint8_t* r = b + p * 128; const uint8_t* q = shadow + p * 128;
    for (int x = 0; x < 128; x++) if (r[x] != q[x]) { if (lo < 0) lo = x; hi = x; }
    if (lo < 0) continue;
    Wire1.beginTransmission(addr); Wire1.write((uint8_t)0x00); Wire1.write((uint8_t)0x21); Wire1.write((uint8_t)lo); Wire1.write((uint8_t)hi);
    Wire1.write((uint8_t)0x22); Wire1.write((uint8_t)p); Wire1.write((uint8_t)p); Wire1.endTransmission();
    for (int x = lo; x <= hi;) { Wire1.beginTransmission(addr); Wire1.write((uint8_t)0x40); for (int n = 0; n < 31 && x <= hi; n++, x++) Wire1.write(r[x]); Wire1.endTransmission(); }
    memcpy(shadow + p * 128 + lo, r + lo, hi - lo + 1);
  }
}
static void mood_events(uint32_t now) {                                // IMU 的扰动 → 情绪（开机序列里不算：问好挥手本身会晃）
  // 屏幕看向推它的那一侧：机身 y 轴映射到屏幕横向。方向反了就把 FACE_LOOK_SIGN 改成 -1（未在实物上确认）
  const float FACE_LOOK_SIGN = 1.0f;
  if (g_disturb.t_flinch != seen_fl) { seen_fl = g_disturb.t_flinch; if (g_boot_done) mood.flinch(now, -FACE_LOOK_SIGN * g_disturb.fy, 0); }
  if (g_disturb.t_done != seen_dn) { seen_dn = g_disturb.t_done; if (g_boot_done) mood.disturb(now, g_disturb.mm, -FACE_LOOK_SIGN * g_disturb.dy, 0); }
  if (g_disturb.t_lift != seen_lf) { seen_lf = g_disturb.t_lift; if (g_boot_done) mood.lifted(now); }
}
static void face_tick(uint32_t now, bool rad_seg) {                     // ~30 帧；只在屏幕真的变了时才有 I2C 流量
  if (!face_owned) { face_owned = true; shadow_ok = false; t_face = 0; }
  if (t_face && now - t_face < 33) return; t_face = now;
  float lvl = 0, lx = 0, ly = 0; face::Expr e = mood.pick(now, rad_seg, lvl, lx, ly);
  if (force == F_EXPR) { e = (face::Expr)force_expr; lvl = e == face::ANGRY ? 0.7f : 0; if (e == face::NOTICE || e == face::ANGRY) lx = 1; }
  eng.set(e, lvl, lx, ly, now); eng.update(now);
  face::Canvas c{oled.getBuffer()}; eng.draw(c, now); flush_diff();
}
static void enter_face(uint32_t now) { eng.cur = face::BAYMAX; eng.level = 0; eng.snap(now); mood.poke(now); }

static void loop() {
  uint32_t now = millis();
  if (!has) { if (!t_find || now - t_find > 5000) { t_find = now ? now : 1; find(); } if (!has) return; }
  if (!started) {
    started = true;
    if (skip_boot && !replay_full) { g_boot_done = true; enter_face(now); logf("boot sequence skipped (bootskip 1)"); set_phase(PH_BAYMAX); }   // 测试：直接进主循环
    else { replay_full = false; set_phase(PH_SLEEP); }
  }
  mood_events(now);
  if (force == F_EXPR) { face_tick(now, false); return; }             // 手动固定某个表情（调试用）：照样眨眼、扫视、抖
  if (force != F_NONE) {                                              // 手动固定某个老画面
    face_owned = false; if (now - t_frame < 80) return; t_frame = now;
    switch (force) { case F_FACE: draw_eqface(5, 4); break; case F_MOVE: draw_move(); break; case F_DATA: draw_data(); break; default: break; }
    return;
  }
  uint32_t el = now >= t_phase ? now - t_phase : 0;               // 第一帧里 t_phase 刚被设成比 now 更晚：不加保护会变成无符号溢出的超大数，直接跳过第一个阶段
  bool critical = !s3_ok() || g_hazard.inhibit || g_hazard.fault || g_hazard.rate >= 60.0f;
  bool moving = fabsf(g_drive.v) > 0.05f || fabsf(g_drive.w) > 0.05f;
  bool main_loop = ph == PH_BAYMAX || ph == PH_RADEYES || ph == PH_DATA;
  if (moving) mood.poke(now);                                                                      // 自己在动也算"有事做"，不发呆
  if (main_loop && critical) { face_owned = false; if (now - t_frame >= 500) { t_frame = now; draw_data(); } }     // 异常：数值面板
  else if (main_loop && moving) { face_owned = false; if (now - t_frame >= 90) { t_frame = now; draw_move(); last_sig = ""; } }   // 舵机运动：>^< 抖
  else if (ph == PH_DATA && mood.reacting(now)) face_tick(now, false);                               // 看数据时被推/被抱：先摆脸
  else { if (ph != PH_BAYMAX && ph != PH_RADEYES) face_owned = false; switch (ph) {
    case PH_SLEEP: if (last_sig != "z") { last_sig = "z"; draw_asleep(); } if (el >= 12000) set_phase(PH_OPEN); break;           // 开机后 12 秒：大白眼闭着
    case PH_OPEN: if (now - t_frame >= 40 && el < 600) { t_frame = now; draw_opening(el / 600.0f); } else if (el >= 600 && last_sig != "O") { last_sig = "O"; draw_baymax(false); } if (el >= 2000) set_phase(PH_WAKE); break;   // 睁眼，2 秒后进入开机进程
    case PH_WAKE: if (now - t_frame >= 60) { t_frame = now; draw_wake(min(1.0f, el / 2000.0f)); } if (el >= 2000) set_phase(PH_GREET); break;
    case PH_GREET: if (last_sig != "g") { last_sig = "g"; draw_greet(); } if (el >= 2500) set_phase(PH_HELLO); break;   // 问好画面 2.5 秒（老的挥手动作已抹除）
    case PH_HELLO: if (last_sig != "h") { last_sig = "h"; oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); ctext("Hello,", 10, 2); String o = owner; ctext(o.c_str(), 32, tw(o.c_str(), 3) <= 124 ? 3 : 2); oled.display(); } if (el >= 2200) set_phase(PH_CHKPROMPT); break;   // Hello 画面 2.2 秒
    case PH_CHKPROMPT: if (last_sig != "c") { last_sig = "c"; textscreen("System", "self-check", 2, 2); } if (el >= 1500) set_phase(PH_CHECKING); break;
    case PH_CHECKING: {
      if (now - t_frame >= 40) { t_frame = now; draw_eqface(5, 4); check_now(); }                    // "=-=" 的 "=" 剧烈上下抖
      bool ok = chk_pca && chk_s3 && chk_wifi && chk_time;
      if ((ok && el >= 2500) || el >= 30000) {
        g_chk_fail = (chk_pca ? 0 : 1) | (chk_s3 ? 0 : 2) | (chk_wifi ? 0 : 4) | (chk_time ? 0 : 8); g_chk_ms = now;
        logf("selfcheck %s at %lu ms (fail mask 0x%02X: PCA=%d S3=%d WiFi=%d time=%d)", g_chk_fail ? "FAILED" : "ok", (unsigned long)now, g_chk_fail, !chk_pca, !chk_s3, !chk_wifi, !chk_time);
        set_phase(g_chk_fail ? PH_FAIL : PH_CALM);
      }
      break; }
    case PH_CALM: if (now - t_frame >= 40) { t_frame = now; float k = 1.0f - min(1.0f, el / 1500.0f); draw_eqface(5 * k, 4 * k); } if (el >= 1500) set_phase(PH_OK); break;   // 抖动 1.5 秒缓慢停下
    case PH_OK: if (last_sig != "o") { last_sig = "o"; textscreen("Hardware &", "system OK", 2, 2); } if (el >= 2000) set_phase(PH_CHKDATA); break;
    case PH_FAIL: if (last_sig != "f") { last_sig = "f"; draw_fail(); } if (el >= 6000) set_phase(PH_MONPROMPT); break;
    case PH_CHKDATA: if (last_sig != "k") { last_sig = "k"; draw_chkdata(); } if (el >= 5000) set_phase(PH_MONPROMPT); break;
    case PH_MONPROMPT: if (last_sig != "m") { last_sig = "m"; textscreen("Radiation", "monitoring", 2, 2); } if (el >= 2000) { g_boot_done = true; enter_face(now); set_phase(PH_BAYMAX); } break;
    case PH_BAYMAX: face_tick(now, false); if (el >= 30000) set_phase(PH_RADEYES); break;
    case PH_RADEYES: face_tick(now, el < 3000); if (el >= 3600) set_phase(PH_DATA); break;          // 最后 0.6 s 扇叶收回
    case PH_DATA: face_owned = false; if (now - t_frame >= 500) { t_frame = now; draw_data(); } if (el >= 15000) set_phase(PH_BAYMAX); break;
  } }
  // 从"异常 / 运动覆盖"回来后，下一帧强制重画
  static bool was_override = false; bool ov = main_loop && (critical || moving || (ph == PH_DATA && mood.reacting(now))); if (was_override && !ov) last_sig = ""; was_override = ov;
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "bootskip") {                                               // bootskip 0|1：测试时跳过开机序列（存 NVS）
    String v = next_arg(args); if (v.length()) { skip_boot = v.toInt() != 0; prefs.putBool("bootskip", skip_boot); }
    logf("bootskip %d（%s）", skip_boot, skip_boot ? "开机直接进入大白眼循环，不播开机序列" : "播完整开机序列"); return true;
  }
  if (cmd == "owner") { String n = next_arg(args); if (n.length()) { owner = n; prefs.putString("owner", owner); } logf("owner %s", owner.c_str()); return true; }
  if (cmd == "mood") {
    uint32_t now = millis(); logf("face %s  anger %.2f  irritation %.2f  idle %lu s  angry x%lu  last disturb %.1f mm", face::NAMES[eng.cur], mood.anger, mood.irr,
         (unsigned long)((now - mood.poke_t) / 1000), (unsigned long)mood.n_angry, g_disturb.mm); return true;
  }
  if (cmd != "screen") return false;
  String a = next_arg(args); a.toLowerCase();
  if (a == "hollow") a = "surprised";
  force = a == "face" ? F_FACE : a == "move" ? F_MOVE : a == "data" ? F_DATA : F_NONE;
  for (int i = 0; i < face::N_EXPR; i++) if (a == face::NAMES[i]) { force = F_EXPR; force_expr = i; }
  if (a == "boot") { started = false; force = F_NONE; replay_full = true; g_boot_done = false; }
  last_sig = ""; logf("screen %s", a.length() ? a.c_str() : "auto"); return true;
}
static void setup() {
  owner = prefs.getString("owner", "Huang"); skip_boot = prefs.getBool("bootskip", false);
  eng.rng.s = esp_random() | 1; mood.rng.s = esp_random() | 1;
}
static void status() { logf(has ? "OLED at 0x%02X, phase %d" : "OLED not found", addr, (int)ph); }
static void help() { logf("  screen auto|boot|baymax|rad|daze|angry|grumpy|notice|surprised|happy|sleepy|face|move|data   OLED 画面；boot 重播开机序列");
  logf("  mood                  现在的表情、怒气、烦躁值、多久没人理");
  logf("  owner <名字>          问好时显示的名字（默认 Huang）"); }
}  // namespace oledui

static Module mod_oled = {"oled", oledui::setup, oledui::loop, nullptr, oledui::on_command, oledui::status, oledui::help};
