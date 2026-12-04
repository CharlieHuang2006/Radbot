// board.h — N8R8（Freenove ESP32-S3 WROOM）的引脚。N8R8 的 8MB PSRAM 是 OPI，GPIO35-37 不能用
#pragma once
#include <Arduino.h>

static const int I2C_SDA = 8, I2C_SCL = 9;      // Wire：PCA9685（0x40）、IMU（0x68）
// 2026-11-17：OLED 挪走后 8/9 少了 OLED 模块的上拉，400 kHz 下读写时好时坏（MODE1 读成 0x61、I2C 中断崩溃）→ 降到 100 kHz。加 4.7k 上拉后可回 400k。
static const uint32_t I2C_HZ = 100000;
// OLED 单独一路 Wire1（2026-11-17 用户改线）。48 同时是板载 WS2812 数据脚：灯会乱闪，固件不用它；所以只跑 100 kHz。
static const int OLED_SDA = 47, OLED_SCL = 48;
static const uint32_t OLED_HZ = 100000;
static const int LINK_RX = 1, LINK_TX = 17;     // UART1 ↔ S3（S3 的 GPIO43 TX → 这里 GPIO1；共地）
static const uint32_t LINK_BAUD = 115200;


// ---- CAN 总线（v5）：MOVE ↔ SENSE ↔ 第三块 S3 的控制/遥测总线，TWAI，500 kbit/s
// 收发器：SN65HVD230 / TJA1051T-3.3（3.3 V 逻辑，别用 5 V 的 TJA1050 直连 S3）。
// 接法：TX→CTX，RX→CRX，两端各一个 120 Ω 终端（只在总线的两个物理末端各装一个），共地。
// 为什么是 4/5：MODULE_MAP 里这两个脚是空的，且都不是 strapping 脚、不碰 PSRAM(35-37)、
// 不碰 USB(19/20)、不碰 I2C(8/9)、不碰两根串口(1/17、6/7)。占用了 ADC1_CH3/CH4，本机不用这两个通道。
// 顺序：CAN 是所有新功能的前置（hazard 迁 CAN、STS3215 让出 UART1），所以先做它。
static const int CAN_TX = 4, CAN_RX = 5;
static const uint32_t CAN_BITRATE = 500000;   // 与 can_frame.h 的 ID 表一起冻结；改这个要三块板一起改
static const uint8_t CAN_SELF = 1;            // 本板在 CAN 上的 node（1 = MOVE，见 can_frame.h CAN_NODE_MOVE）
#define CAN_HAS_DRIVE_STATE 1                 // 心跳里的 hazard/moving 状态位取自 g_hazard / g_drive（MOVE 专有）

static void board_serial_begin() { Serial.begin(115200); }   // CH343 串口口
