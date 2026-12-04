/*
  pdsgo_esp32 — 在 ESP32 上读取 Rotem / Mirion PDS-GO 辐射探测仪（pdsgo.py 的 ESP32 移植版），积木式

  板子：Freenove ESP32-S3 WROOM（直连）或 LOLIN S2 Mini（桥接，见 ../PLAN_S2_BRIDGE.md），差异都在 board.h
  接线（S3）：PDS-GO 底座 → 原生 USB 口（GPIO19/20，板子当 USB 主机）；电脑 / 电源 → CH343 串口口
  只读：只发白名单里的读取指令，不会改动探测仪的校准、报警阈值等设置

  ┌──────────────── 积木 ────────────────┐
  │ core_bus.h      底座：模块接口、事件、指令、日志       │
  │ board.h         板子差异                               │
  │ util_json.h     JSON 工具                               │
  │ pdsgo_types.h   读数结构（读数积木和显示积木之间的约定）│
  │ drv_cp210x_host.h  USB 主机 + CP210x 驱动               │
  │ mod_serial_out.h   串口输出 / 指令输入                  │
  │ mod_display.h      板载灯 + 小屏幕                      │
  │ mod_wifi.h         Wi-Fi、对时、扫描                    │
  │ mod_udp_signed.h   签名 UDP 发给电脑                    │
  │ mod_pdsgo.h        探测仪协议、定时读数                 │
  │ mod_usbdiag.h      USB 底层诊断、卡住自动恢复           │
  └──────────────────────────────────────┘
  拆掉一块：删掉下面 MODULES[] 里那一行（和它的 #include）。加一块：写一个 mod_xxx.h，在下面登记。
  积木之间只通过事件（读数 / 错误 / info / usbdiag / 日志）和串口指令打交道，互不调用。

  串口输出（115200）：一行一条 JSON；以 # 开头的是日志。串口指令：发 help 查看

  Arduino IDE 设置：
    S3：ESP32S3 Dev Module，USB Mode = Hardware CDC and JTAG，USB CDC On Boot = Disabled，
        Flash Size = 16MB，PSRAM = OPI PSRAM，Partition Scheme = 16M Flash (3MB APP/9.9MB FATFS)
    S2 mini：LOLIN S2 Mini，USB CDC On Boot = Disabled
  库：Adafruit SSD1306、Adafruit GFX
*/

#include "board.h"
#include "core_bus.h"
#include "mod_serial_out.h"
#include "mod_display.h"
#include "mod_wifi.h"
#include "mod_udp_signed.h"
#include "mod_pdsgo.h"
#include "mod_usbdiag.h"
#if !BRIDGE_MODE
#include "src/canlink/mod_can.h"         // CAN 总线（TWAI 4/5）：1 Hz 心跳；S2 桥接没有这对脚
#endif

// 积木登记表：顺序 = 开机顺序 = 事件分发顺序
Module* const MODULES[] = {
  &mod_serial_out,   // 串口：排第一，后面的积木开机日志才有地方打
  &mod_display,      // 灯和屏幕
  &mod_wifi,         // Wi-Fi：排在 USB 主机前面，排除射频初始化影响 USB PHY 的可能
  &mod_udp_signed,   // 签名 UDP
  &mod_pdsgo,        // 启动 USB 主机，读探测仪
  &mod_usbdiag,      // USB 诊断
#if !BRIDGE_MODE
  &mod_can,          // CAN 总线：1 Hz 心跳 + 以后把剂量率发到总线上（P2）
#endif
};
const size_t MODULE_COUNT = sizeof MODULES / sizeof MODULES[0];

void setup() { core_setup(); }
void loop() { core_loop(); }
