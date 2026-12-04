// mod_telemetry.h — 状态遥测：不主动发，Mac 签名问一句（cmd_udp 收到 "status"），这里提供回复内容
// 内容：舵机板是否在线（I2C 实测）、本地保险、S3 链路、指令收发计数、Wi-Fi 信号、步态和当前输出
#pragma once
#include <WiFi.h>
#include "core_bus.h"
#include "util_json.h"
#include "drive_types.h"
#include "mod_pca9685.h"
#include "mod_cmd_udp.h"
#include "mod_s3link.h"

namespace telemetry {
static String provider() {
  Wire.beginTransmission(0x40);
  bool pca_up = Wire.endTransmission() == 0;               // 现场探一次，不看开机时的旧结果
  int freed = 0;                                           // 现场读 8 个通道的 FULL_OFF 位：1 = 已解锁
  if (pca_up) for (int ch = 0; ch < 8; ch++) if (pca::rd(0x09 + 4 * ch) & 0x10) freed |= 1 << ch;
  Json j;
  j.integer("epoch", time_known() ? (long)time(nullptr) : 0)
   .integer("up_ms", millis())
   .boolean("pca_online", pca_up)
   .boolean("pca_init_ok", pca::ok)
   .integer("mode1", pca_up ? pca::rd(0x00) : -1)
   .integer("released_mask", freed)
   .integer("t_wifi", g_t_wifi).integer("t_time", g_t_time).integer("t_s3", g_t_s3).integer("chk_fail", g_chk_fail).integer("chk_ms", g_chk_ms)
   .integer("rx_ok", cmd_udp::n_ok).integer("rx_bad", cmd_udp::n_bad)
   .integer("rssi", WiFi.RSSI())
   .integer("s3_lines", s3link::n_lines)
   .integer("s3_age_ms", g_hazard.t_ms ? (long)(millis() - g_hazard.t_ms) : -1)
   .num("rate_uSv_h", g_hazard.rate, 4)
   .boolean("fault", g_hazard.fault).boolean("inhibit", g_hazard.inhibit)
   .num("drive_v", g_drive.v, 2).num("drive_w", g_drive.w, 2).str("why", g_drive.why)
   // IMU（2026-11-19 加）：imu_age_ms = -1 表示没读到过；chip 为空 = 没找到
   .str("imu", g_motion.chip).integer("imu_age_ms", g_motion.t_ms ? (long)(millis() - g_motion.t_ms) : -1)
   .num("ax", g_motion.ax, 3).num("ay", g_motion.ay, 3).num("az", g_motion.az, 3)
   .num("gx", g_motion.gx, 1).num("gy", g_motion.gy, 1).num("gz", g_motion.gz, 1).num("imu_dyn", g_motion.dyn, 3);
  return j.end();
}
static void loop() {                                       // 记录开机里程碑，排查自检失败
  uint32_t now = millis();
  if (!g_t_wifi && WiFi.status() == WL_CONNECTED) { g_t_wifi = now; logf("milestone: Wi-Fi connected at %lu ms", (unsigned long)now); }
  if (!g_t_time && time_known()) { g_t_time = now; logf("milestone: time synced at %lu ms", (unsigned long)now); }
  if (!g_t_s3 && g_hazard.t_ms) { g_t_s3 = now; logf("milestone: first S3 data at %lu ms", (unsigned long)now); }
}
static void setup() { cmd_udp::tlm_provider = provider; }
}  // namespace telemetry

static Module mod_telemetry = {"telemetry", telemetry::setup, telemetry::loop, nullptr, nullptr, nullptr, nullptr};
