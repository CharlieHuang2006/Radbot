// board.h — 板子差异（只放引脚和串口，别的积木按需读这里的常量）
#pragma once
#include <Arduino.h>
#include <driver/gpio.h>

#if CONFIG_IDF_TARGET_ESP32S2
#define BRIDGE_MODE 1         // LOLIN S2 Mini：读数经排针串口交给 S3 转发
#elif CONFIG_IDF_TARGET_ESP32S3
#define BRIDGE_MODE 0         // Freenove ESP32-S3：直连
#else
#error "只支持 ESP32-S2（桥接）和 ESP32-S3（直连）：要有 USB OTG 才能当主机"
#endif

#if BRIDGE_MODE
static const int LINK_TX = 39, LINK_RX = 37;   // 接 S3 的 GPIO41 / GPIO42（LOLIN S2 Mini 板型的默认 TX/RX）
static const int LED_PIN = 15;                 // S2 mini 板载单色灯
static const bool HAS_OLED = false;            // 屏幕接在 S3 上
#else
static const int RGB_PIN = 48;                 // 板载 WS2812
static const bool HAS_OLED = true;


// ---- CAN 总线（v5）：MOVE ↔ SENSE ↔ 第三块 S3，TWAI，500 kbit/s，GPIO4/5
// 两板同一对脚：4/5 在 SENSE 上也没被占（OLED 的候选 I2C 是 21/47、0/1、8/9；
// 矩阵 17/18；CH343 走 USB；PDS-GO 走原生 USB 19/20）。
// 收发器 3.3 V 逻辑（SN65HVD230 / TJA1051T-3.3），总线两端各 120 Ω，共地。
static const int CAN_TX = 4, CAN_RX = 5;
static const uint32_t CAN_BITRATE = 500000;
static const uint8_t CAN_SELF = 2;            // 2 = SENSE（见 can_frame.h CAN_NODE_SENSE）
#endif

static void board_serial_begin() {
#if BRIDGE_MODE
  Serial.begin(115200, SERIAL_8N1, LINK_RX, LINK_TX);  // UART0 改到排针上接 S3；原生 USB 留给底座
  gpio_pullup_en((gpio_num_t)LINK_RX);                // 没接 S3 时 RX 不悬空，免得收到乱码指令
#else
  Serial.begin(115200);                               // CH343 串口口
#endif
}
