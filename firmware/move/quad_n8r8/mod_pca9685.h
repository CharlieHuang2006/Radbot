// mod_pca9685.h — PCA9685 舵机板驱动（I2C 0x40，50Hz，脉宽 500–2500µs）
// 提供 pca::angle(ch, 度)，其余积木调用它；ch 0-7 对应 S1-S8
// 指令: servo <ch> <度>（测试单个舵机）、trim <ch> <度>（零位微调）、inv <ch>（反向）、servos（打印校准）
#pragma once
#include <Wire.h>
#include "board.h"
#include "core_bus.h"
#include "util_json.h"

namespace pca {

static const uint8_t ADDR = 0x40;
static int16_t trim_[8];                          // 零位微调（度）。16 位，范围 ±250；NVS 键 ts0..ts7，旧版的 trim0..trim7（8 位）自动兼容
static uint8_t inv_mask = 0b11001100;     // 右侧腿（ch2,3,6,7）舵机镜像安装，默认反向
static bool ok = false;
static int jog_[8];
static float lim_lo[8] = {-250, -250, -250, -250, -250, -250, 0, -250};     // 每个通道允许的偏移范围（用户坐标，度）：R2 髋(ch6) 只能 0 ~ +180，没有负方向
static float lim_hi[8] = { 250,  250,  250,  250,  250,  250, 180,  250};                              // 微调中的偏移（度），sethome 之前不保存
static uint16_t us_min = 1000, us_max = 2000;   // 0°→us_min，180°→us_max；SG90 类小舵机安全范围约 1000–2000
static const float MAX_TEST = 300.0f;            // servo 指令最大偏移

static bool wr(uint8_t reg, uint8_t v) {
  Wire.beginTransmission(ADDR); Wire.write(reg); Wire.write(v);
  return Wire.endTransmission() == 0;
}

// delta：相对中位 90° 的偏移（度，已含方向意义），自动叠加 trim 和 inv
static void angle(int ch, float delta) {
  if (!ok || ch < 0 || ch > 7) return;
  delta = constrain(delta, lim_lo[ch], lim_hi[ch]);                // 软限位：超出范围的指令被截到边界
  float a = 90.0f + trim_[ch] + ((inv_mask >> ch) & 1 ? -delta : delta);
  float us = us_min + a / 180.0f * (us_max - us_min);
  us = constrain(us, 600.0f, 2500.0f);                     // 保护改成按脉宽：600–2500 µs（上限 2026-10-27 按用户要求从 2400 放宽到 2500），不再按角度卡 0–180°（要做到 120° 以上的偏移）
  uint16_t ticks = (uint16_t)(us * 4096.0f / 20000.0f);
  uint8_t b = 0x06 + 4 * ch;                               // 逐个寄存器写（这块板的芯片开 AI 时会忽略 LED 寄存器写入）
  bool good = wr(b, 0) && wr(b + 1, 0) && wr(b + 2, ticks & 0xFF) && wr(b + 3, ticks >> 8);
  if (!good) logf("ch%d I2C 写失败", ch);
}

static void release(int ch) {                              // 通道全关：舵机不再保持，可手转
  if (!ok || ch < 0 || ch > 7) return;
  uint8_t b = 0x06 + 4 * ch;
  wr(b, 0); wr(b + 1, 0); wr(b + 2, 0); wr(b + 3, 0x10);
}

static int sweep_ch = -1; static uint32_t sweep_t0 = 0; static float sweep_amp = 90;
static void loop() {                                       // sweep：从中位慢扫到 +amp，再到 -amp，再回中位（约 30°/s），期间发 off 可中止
  if (sweep_ch < 0) return;
  float t = (millis() - sweep_t0) / 1000.0f, rate = 30.0f, a;
  float T1 = sweep_amp / rate, T2 = T1 + 2 * sweep_amp / rate, T3 = T2 + sweep_amp / rate;
  if (t < T1) a = rate * t; else if (t < T2) a = sweep_amp - rate * (t - T1);
  else if (t < T3) a = -sweep_amp + rate * (t - T2); else a = 0;
  angle(sweep_ch, a);
  if (t >= T3) { sweep_ch = -1; logf("扫描结束，已回中位"); }
}

static int rd(uint8_t reg) {
  Wire.beginTransmission(ADDR); Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom((int)ADDR, 1) != 1) return -1;
  return Wire.read();
}

static void setup() {
  us_min = prefs.getUShort("us_min", us_min); us_max = prefs.getUShort("us_max", us_max);
  Wire.begin(I2C_SDA, I2C_SCL, I2C_HZ);
  Wire.setTimeOut(50);
  for (int i = 0; i < 8; i++) trim_[i] = prefs.getShort(("ts" + String(i)).c_str(), prefs.getChar(("trim" + String(i)).c_str(), 0));
  inv_mask = prefs.getUChar("inv", inv_mask);
  for (int i = 0; i < 8; i++) { lim_lo[i] = prefs.getFloat(("llo" + String(i)).c_str(), lim_lo[i]); lim_hi[i] = prefs.getFloat(("lhi" + String(i)).c_str(), lim_hi[i]); }
  Wire.beginTransmission(0x00); Wire.write(0x06); Wire.endTransmission();   // 通用呼叫软复位：清掉 EXTCLK 等异常状态
  delay(10);
  ok = wr(0x00, 0x10);                                     // MODE1: sleep
  if (ok) {
    wr(0xFE, 121);                                         // 50Hz（睡眠中才能改）
    wr(0x00, 0x00);                                        // 唤醒（SLEEP=0），不开自动递增
    delay(5);                                              // 振荡器起振 ≥500µs
    wr(0x00, 0x80);                                        // RESTART=1：PWM 开始输出
    wr(0x01, 0x04);                                        // totem-pole 输出
    logf("PCA9685 MODE1=0x%02X（SLEEP 位应为 0）", rd(0x00));
  }
  logf(ok ? "PCA9685 就绪 (SDA %d SCL %d)" : "PCA9685 没找到！检查 I2C 接线 (SDA %d SCL %d)", I2C_SDA, I2C_SCL);
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "servo") {
    int ch = next_arg(args).toInt(); float d = next_arg(args).toFloat();
    d = constrain(d, -MAX_TEST, MAX_TEST); angle(ch, d); logf("ch%d 偏移 %.0f°（脉宽 %u–%u µs）", ch, d, us_min, us_max);
  } else if (cmd == "trim") {
    int ch = next_arg(args).toInt(); int d = next_arg(args).toInt();
    if (ch < 0 || ch > 7) { logf("格式: trim <0-7> <度>"); return true; }
    trim_[ch] = d; prefs.putShort(("ts" + String(ch)).c_str(), d); logf("ch%d trim %d°", ch, d);
  } else if (cmd == "inv") {
    int ch = next_arg(args).toInt();
    if (ch < 0 || ch > 7) { logf("格式: inv <0-7>"); return true; }
    inv_mask ^= 1 << ch; prefs.putUChar("inv", inv_mask); logf("ch%d 反向=%d", ch, (inv_mask >> ch) & 1);
  } else if (cmd == "sweep") {
    sweep_ch = next_arg(args).toInt(); String a = next_arg(args); sweep_amp = a.length() ? constrain(a.toFloat(), 10.0f, 90.0f) : 90.0f;
    if (sweep_ch < 0 || sweep_ch > 7) { sweep_ch = -1; logf("格式: sweep <ch> [幅度°，默认90 = 全角度]"); return true; }
    sweep_t0 = millis(); logf("ch%d 开始扫描 ±%.0f°，约 %.0f 秒；off 可中止", sweep_ch, sweep_amp, 4 * sweep_amp / 30.0f);
  } else if (cmd == "pw") {                                 // 原始写：pw <reg> <val>（十进制或 0x 十六进制）
    long r = strtol(next_arg(args).c_str(), nullptr, 0), v = strtol(next_arg(args).c_str(), nullptr, 0);
    Wire.beginTransmission(ADDR); Wire.write((uint8_t)r); Wire.write((uint8_t)v);
    int e = Wire.endTransmission(); logf("写 reg 0x%02lX = 0x%02lX，返回码 %d（0=ACK）", r, v, e);
  } else if (cmd == "swrst") {
    Wire.beginTransmission(0x00); Wire.write(0x06); int e = Wire.endTransmission(); delay(10);
    logf("软复位，返回码 %d；MODE1=0x%02X", e, rd(0x00));
  } else if (cmd == "pr") {                                 // 原始读：pr <reg>
    long r = strtol(next_arg(args).c_str(), nullptr, 0);
    logf("读 reg 0x%02lX = 0x%02X", r, rd((uint8_t)r));
  } else if (cmd == "dump") {
    logf("MODE1=0x%02X MODE2=0x%02X PRESCALE=%d（121=50Hz）", rd(0x00), rd(0x01), rd(0xFE));
    for (int i = 0; i < 8; i++) {
      int off = rd(0x08 + 4 * i) | (rd(0x09 + 4 * i) << 8);
      logf("ch%d OFF=0x%04X（%d）≈ %.0f µs", i, off, off & 0xFFF, (off & 0xFFF) * 20000.0f / 4096.0f);
    }
  } else if (cmd == "limit") {                               // limit <ch> <最小> <最大>：该通道允许的偏移范围；limit 不带参数 = 看全部
    String a = next_arg(args);
    if (a.length()) { int ch = a.toInt(); float lo = next_arg(args).toFloat(), hi = next_arg(args).toFloat();
      if (ch < 0 || ch > 7 || lo > hi) { logf("格式: limit <0-7> <最小°> <最大°>，如 limit 6 0 180"); return true; }
      lim_lo[ch] = lo; lim_hi[ch] = hi; prefs.putFloat(("llo" + String(ch)).c_str(), lo); prefs.putFloat(("lhi" + String(ch)).c_str(), hi); }
    for (int i = 0; i < 8; i++) logf("ch%d 限位 %.0f ~ %.0f°", i, lim_lo[i], lim_hi[i]);
  } else if (cmd == "purgetrim") {                           // 清除旧版（8 位）trim0..trim7 键；现用的零点在 ts0..ts7。先确认 ts 已写入再清
    for (int i = 0; i < 8; i++) prefs.remove(("trim" + String(i)).c_str());
    logf("已清除旧版 trim0..7 存储键；现用零点（ts0..7）不受影响");
  } else if (cmd == "jog") {                                 // jog <ch> <±度>：在当前位置上累加微调；jog <ch> reset：撤销
    int ch = next_arg(args).toInt(); String a = next_arg(args);
    if (ch < 0 || ch > 7 || !a.length()) { logf("格式: jog <0-7> <±度>  或  jog <0-7> reset"); return true; }
    if (a == "reset") jog_[ch] = 0; else jog_[ch] = constrain(jog_[ch] + (int)a.toInt(), -60, 60);
    angle(ch, jog_[ch]); logf("ch%d 微调 %d°（还没保存；满意后 sethome %d）", ch, jog_[ch], ch);
  } else if (cmd == "sethome") {                             // sethome <ch|all>：把微调后的位置记成新的零点（改 trim，存 NVS）
    String a = next_arg(args); int lo = 0, hi = 7;
    if (a != "all") { lo = hi = a.toInt(); if (!a.length() || lo < 0 || lo > 7) { logf("格式: sethome <0-7|all>"); return true; } }
    for (int ch = lo; ch <= hi; ch++) {
      if (!jog_[ch]) continue;
      int nt = trim_[ch] + (((inv_mask >> ch) & 1) ? -jog_[ch] : jog_[ch]); nt = constrain(nt, -250, 250);
      trim_[ch] = nt; prefs.putShort(("ts" + String(ch)).c_str(), nt);
      logf("ch%d 新零点已保存：trim %d°（微调了 %d°）", ch, nt, jog_[ch]); jog_[ch] = 0; angle(ch, 0);
    }
  } else if (cmd == "off") {
    sweep_ch = -1;
    String a = next_arg(args);
    if (a.length()) release(a.toInt()); else for (int i = 0; i < 8; i++) release(i);
    logf("舵机已松开（不保持）");
  } else if (cmd == "range") {
    int lo = next_arg(args).toInt(), hi = next_arg(args).toInt();
    if (lo < 500 || hi > 2500 || hi - lo < 400) { logf("格式: range <最小µs> <最大µs>，如 range 1000 2000"); return true; }
    us_min = lo; us_max = hi; prefs.putUShort("us_min", lo); prefs.putUShort("us_max", hi);
    logf("脉宽范围 %d–%d µs", lo, hi);
  } else if (cmd == "servos") {
    for (int i = 0; i < 8; i++) logf("ch%d trim %d inv %d", i, trim_[i], (inv_mask >> i) & 1);
  } else return false;
  return true;
}
static void status() { logf("舵机板: %s", ok ? "正常" : "无响应"); }
static void help() {
  logf("  servo <ch> <度>       单个舵机偏移（0-7，±300° 内，相对中位）；off [ch] 松开舵机");
  logf("  sweep <ch> [度]       慢速扫描 ±度（默认 90=全角度，约 30°/s），off 中止");
  logf("  range <min> <max>     舵机脉宽范围 µs（默认 1000 2000）");
  logf("  trim <ch> <度>        零位微调（存 NVS）；inv <ch> 反向；servos 看校准");
}
}  // namespace pca

static Module mod_pca9685 = {"pca9685", pca::setup, pca::loop, nullptr, pca::on_command, pca::status, pca::help};
