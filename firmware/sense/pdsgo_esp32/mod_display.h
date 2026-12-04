// mod_display.h — 显示积木：板载灯 + SSD1306 小屏幕（有就用，没有就跳过）
//
// 收: EV_READING → 显示剂量率；EV_ERROR → "没有数据"
// 灯（S3 的 RGB）：开机先 4.5 s 彩虹流光（报警/故障会立刻打断），之后 绿 = 正常，黄 = 探测仪故障，红 = 辐射报警 / 超过自定义阈值，蓝色闪 = 没有数据
// 灯（S2 mini 单色）：亮 = 正常，闪 = 没有数据
// 屏幕：和舵机测试程序一样，自动在 21/47、0/1、8/9 里找 0x3C / 0x3D
#pragma once
#include <WiFi.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "board.h"
#include "core_bus.h"
#include "util_json.h"
#include "pdsgo_types.h"

namespace display {

static const int OLED_PINS[][2] = {{21, 47}, {0, 1}, {8, 9}};
static const uint32_t I2C_HZ = 100000;
static Adafruit_SSD1306 oled(128, 64, &Wire, -1, I2C_HZ, I2C_HZ);
static bool has_oled = false;
static int sda = -1, scl = -1;
static uint8_t addr = 0;

#if BRIDGE_MODE
static void led(uint8_t r, uint8_t g, uint8_t b) { digitalWrite(LED_PIN, (r | g | b) ? HIGH : LOW); }
#else
// 开机赛博故障闪（2026-11-19 用户要：像素卡顿、不规则乱闪）：开机前 FLOW_MS 乱闪，状态色先记下来，结束再上。
// 安全规则：报警（红）和故障（黄）一来立刻打断，不等；乱闪调色板里没有红/黄/橙，不会被看成报警或故障。
static const uint32_t FLOW_MS = 4500;
static bool flowing = true;
static uint8_t want[3] = {0, 0, 12};
// 读数阶段（2026-11-19 用户要）：继续乱闪但稀疏——平时亮状态色，每 2~6 s 随机来一小串 2~5 帧故障闪，再回状态色。
// 报警/故障期间完全不闪（hush），只亮红/黄；直到来一条干净读数才恢复。对板子无害：只是 RGB 灯换色，亮度 ≤45/255。
static bool glitching = false, hush = false;
static void led(uint8_t r, uint8_t g, uint8_t b) {
  want[0] = r; want[1] = g; want[2] = b;
  if (!flowing && !glitching) rgbLedWrite(RGB_PIN, r, g, b);
}
static void set_hush(bool h) {                             // 报警/故障：马上停一切乱闪
  hush = h;
  if (h) { flowing = false; glitching = false; }
}
// 青 / 品红 / 电蓝 / 紫 / 白 / 灭 —— 板载灯刺眼，亮度压在 40 左右
static const uint8_t GLITCH[][3] = {{0, 40, 36}, {40, 0, 30}, {0, 8, 45}, {18, 0, 45}, {32, 36, 40}, {0, 0, 0}};
static const int NG = sizeof(GLITCH) / 3;
static void flow_loop() {
  uint32_t now = millis();
  static uint32_t t_next = 0; static int cur = 0, burst = 0;
  if (flowing && now > FLOW_MS) { flowing = false; rgbLedWrite(RGB_PIN, want[0], want[1], want[2]); t_next = now + 2000; }
  if (!flowing) {                                          // 读数阶段：稀疏乱闪
    if (hush) return;
    if (now < t_next) return;
    uint32_t r = esp_random();
    if (!glitching) { glitching = true; burst = 2 + r % 4; }
    if (burst-- > 0) {
      cur = (cur + 1 + (r >> 4) % (NG - 1)) % NG;
      rgbLedWrite(RGB_PIN, GLITCH[cur][0], GLITCH[cur][1], GLITCH[cur][2]);
      t_next = now + 25 + (r >> 8) % 65;
    } else {
      glitching = false; rgbLedWrite(RGB_PIN, want[0], want[1], want[2]);
      t_next = now + 2000 + (r >> 8) % 4000;
    }
    return;
  }
  if (now < t_next) return;
  uint32_t r = esp_random();
  if (burst > 0) {                                         // 卡顿：同两色快速来回抖几下
    burst--; cur = (burst & 1) ? cur : (cur + 1 + r % (NG - 1)) % NG;
    t_next = now + 15 + r % 30;
  } else if (r % 7 == 0) {                                 // 偶发：一串 4~9 下的抖动
    burst = 4 + (r >> 8) % 6; t_next = now + 20;
  } else if (r % 5 == 0) {                                 // 偶发：黑屏停顿，像掉帧
    cur = NG - 1; t_next = now + 80 + (r >> 8) % 220;
  } else {                                                 // 常态：随机色，随机停留
    cur = (cur + 1 + (r >> 4) % (NG - 2)) % (NG - 1);
    t_next = now + 30 + (r >> 12) % 170;
  }
  rgbLedWrite(RGB_PIN, GLITCH[cur][0], GLITCH[cur][1], GLITCH[cur][2]);
}
#endif

static void oled_begin() {
  if (!HAS_OLED) return;
  for (auto& p : OLED_PINS) {
    Wire.end();
    Wire.begin(p[0], p[1], I2C_HZ);
    Wire.setTimeOut(50);
    for (uint8_t a : {0x3C, 0x3D}) {
      Wire.beginTransmission(a);
      if (Wire.endTransmission() != 0) continue;
      if (oled.begin(SSD1306_SWITCHCAPVCC, a, true, false)) {
        has_oled = true;
        sda = p[0];
        scl = p[1];
        addr = a;
        oled.ssd1306_command(SSD1306_SETCONTRAST);
        oled.ssd1306_command(0x40);
        return;
      }
    }
  }
  Wire.end();
}

// 128x64，上面 16 行是黄色区：状态；中间大字：剂量率；最下面：计数率和本底
static void show(const String& top, const String& big, const String& unit, const String& bottom) {
  if (!has_oled) return;
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(1);
  oled.setCursor(0, 0);
  oled.print(top);
  if (WiFi.status() == WL_CONNECTED) { oled.setCursor(116, 0); oled.print("W"); }
  oled.setTextSize(big.length() <= 7 ? 3 : 2);
  oled.setCursor(0, 20);
  oled.print(big);
  oled.setTextSize(1);
  oled.setCursor(92, 46);
  oled.print(unit);
  oled.setCursor(0, 56);
  oled.print(bottom);
  oled.display();
}

static void show_reading(const Reading& rd, bool alarm, bool over) {
  uint8_t alarms = rd.status & ~FAULT_MASK, faults = rd.status & FAULT_MASK;
  String top = "PDS-GO OK";
  if (alarms) {
    top = "ALARM";
    for (auto& b : STATUS_BITS) if (alarms & b.bit) { top += ' '; top += b.name; break; }
  } else if (over) {
    top = "OVER THRESHOLD";
  } else if (faults) {
    top = "FAULT";
    for (auto& b : STATUS_BITS) if (faults & b.bit) { top += ' '; top += b.name; break; }
  }
  double cps = 0;
  for (double w : rd.windows) cps += w;
  double usv = rd.rate_ur * UR_TO_USV;
  show(top, fmt_num(usv, usv < 10 ? 4 : 2), "uSv/h",
       "cps " + fmt_num(cps, 1) + "  bkg " + fmt_num(rd.bkg_ur * UR_TO_USV, 3));
#if !BRIDGE_MODE
  set_hush(alarm || faults);
#endif
  if (alarm) led(40, 0, 0);
  else if (faults) led(14, 8, 0);
  else led(0, 10, 0);
}

static void show_no_data(const char* why) {
  static bool blink = false;
  blink = !blink;
  led(0, 0, blink ? 12 : 0);
  show("NO DATA", "--", "uSv/h", why ? why : "");
}

static void setup() {
#if BRIDGE_MODE
  pinMode(LED_PIN, OUTPUT);
#endif
  led(0, 0, 12);
  oled_begin();
  show("PDS-GO", "--", "uSv/h", "starting");
}

static void on_event(const Event& e) {
  if (e.kind == EV_READING && e.rd) show_reading(*e.rd, e.alarm, e.over);
  else if (e.kind == EV_ERROR) show_no_data(e.why);
}

static void status() {
  if (!HAS_OLED) return;
  if (has_oled) logf("屏幕: SDA %d / SCL %d，地址 0x%02X", sda, scl, addr);
  else logf("屏幕: 没找到");
}

}  // namespace display

#if BRIDGE_MODE
static Module mod_display = {"display", display::setup, nullptr, display::on_event, nullptr, display::status, nullptr};
#else
static Module mod_display = {"display", display::setup, display::flow_loop, display::on_event, nullptr, display::status, nullptr};
#endif
