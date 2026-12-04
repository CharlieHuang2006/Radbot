/*
  quad_n8r8 — RadBot MOVE 板（ESP32-S3 N8R8）：指令、失效保护、辐射告警、IMU、屏幕。积木式，沿用 pdsgo_esp32 的结构
  （公开版：已去掉四足时代的步态/行走/单腿实验模块和三态实验模块；底盘驱动层尚未实现）

  数据流: Mac(radmap) --签名UDP(v,w)--> cmd_udp → g_cmd → failsafe → g_drive →（目前没有动作模块消费它，老动作已抹除）
          S3(读PDS-GO) --UART JSON--> s3link → g_hazard（本地辐射保险：只禁止前进，不挡后退）
  共享状态约定见 drive_types.h。底盘驱动模块读 g_drive（待实现）。

  接线: PCA9685 SDA=GPIO8 SCL=GPIO9（VCC 接 3.3V，舵机 V+ 接独立 5V，**只共地**）
        S3 GPIO43(TX) → 本板 GPIO1(RX)；共地（本板 GPIO17 TX 暂不用）
  Arduino: ESP32S3 Dev Module，PSRAM=OPI PSRAM，Flash 8MB，USB CDC On Boot=Disabled，UploadSpeed 115200
  首次: wifi <名> <密>；cmdkey <64hex>
*/
#include "board.h"
#include "core_bus.h"
#include "drive_types.h"
#include "mod_serial_out.h"
#include "mod_wifi.h"
#include "mod_pca9685.h"
#include "mod_cmd_udp.h"
#include "mod_s3link.h"
#include "mod_failsafe.h"
#include "mod_telemetry.h"
#include "mod_imu.h"
#include "mod_oled.h"
#include "mod_note.h"
// #include "src/canlink/mod_can.h"      // CAN 已关（2026-11-19 用户：不用 CAN，没接收发器，一直报错）。源码留着，要用再打开这行和下面那行

Module* const MODULES[] = {
  &mod_serial_out,   // 串口，排第一
  &mod_wifi,         // Wi-Fi + NTP
  &mod_pca9685,      // 舵机板
  &mod_cmd_udp,      // 上位机指令 → g_cmd
  &mod_s3link,       // S3 读数 → g_hazard
  &mod_failsafe,     // g_cmd + g_hazard → g_drive（必须在驱动模块前面）
  &mod_telemetry,    // 状态遥测（Mac 签名问，机器人签名答）
  // &mod_can,       // CAN 已关（2026-11-19），GPIO 4/5 空出来
  &mod_imu,          // 加速度计（可选，感觉被推）
  &mod_oled,         // 小屏幕（可选，没接就跳过）
  &mod_note,         // 一条留言（不显示，发 note 才读出）
};
const size_t MODULE_COUNT = sizeof MODULES / sizeof MODULES[0];

void setup() { core_setup(); }
void loop() { core_loop(); }
