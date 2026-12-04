// mod_usbdiag.h — USB 诊断积木：读 USB 控制器端口寄存器，报告底座有没有在线上露面；卡住时自动恢复
//
// 发布: EV_USBDIAG（状态变了马上发，没变每分钟一次）
// 恢复: 端口检测到设备但 15 秒没枚举完，给根端口断电再上电
// 日志: 插了不是底座的 USB 设备时报一句
// 只读寄存器、只调用 USB 主机库的公开接口；拆掉这块不影响读数
#pragma once
#include <usb/usb_host.h>
#include "core_bus.h"
#include "util_json.h"
#include "drv_cp210x_host.h"

namespace usbdiag {

static const uint32_t USB_HPRT = 0x60080000 + 0x440;   // ESP32-S3 USB OTG 基址 0x60080000（技术参考手册），HPRT 偏移 0x440

static void report_ignored() {
  static uint32_t seen = 0;
  if (g_ignored_seq == seen) return;
  seen = g_ignored_seq;
  logf("忽略 USB 设备 %04X:%04X（不是 PDS-GO 底座，或者认领接口失败）",
       (unsigned)(g_ignored_vidpid >> 16), (unsigned)(g_ignored_vidpid & 0xFFFF));
}

static void loop() {
  static uint32_t last = 0, stuck_since = 0, last_cycle = 0;
  if (!usbh_ok) return;
  report_ignored();
  if (millis() - last < 5000) return;
  last = millis();
  // connected = 端口检测到设备，dp/dm = 两根数据线电平，enabled = 复位成功，speed: 1 = 全速，2 = 低速
  uint32_t h = REG_READ(USB_HPRT);
  usb_host_lib_info_t li = {};
  usb_host_lib_info(&li);
  uint8_t addrs[8];
  int listed = 0;
  usb_host_device_addr_list_fill(sizeof addrs, addrs, &listed);   // 只包含枚举完成的设备
  bool conn = h & 1;
  char hx[12];
  snprintf(hx, sizeof hx, "0x%08lx", (unsigned long)h);
  Json d;
  d.str("hprt", hx)
   .boolean("connected", conn)
   .boolean("enabled", h & (1 << 2))
   .boolean("power", h & (1 << 12))
   .boolean("dp", h & (1 << 10))
   .boolean("dm", h & (1 << 11))
   .integer("speed", (h >> 17) & 3)
   .integer("devices", li.num_devices)
   .integer("enumerated", listed)
   .integer("enum_desc_seen", g_enum_seen)
   .boolean("dock_open", usbh_open());
  if (g_enum_seen) {
    char v[12];
    snprintf(v, sizeof v, "%04X:%04X", (unsigned)(g_enum_vidpid >> 16), (unsigned)(g_enum_vidpid & 0xFFFF));
    d.str("enum_vidpid", v).integer("enum_class", g_enum_class).integer("enum_nconf", g_enum_nconf);
  }
  static String last_diag;
  static uint32_t last_sent = 0;
  String diag = d.end();
  if (diag != last_diag || millis() - last_sent > 60000) {
    last_diag = diag;
    last_sent = millis();
    Json j;
    add_time(j);
    j.raw("usbdiag", diag);
    String line = j.end();
    publish(Event{EV_USBDIAG, line});
  }
  // 卡住：端口有设备但一直没枚举完（控制传输没有超时，会永远卡着）
  if (conn && listed == 0) {
    if (!stuck_since) stuck_since = millis();
    if (millis() - stuck_since > 15000 && millis() - last_cycle > 30000) {
      last_cycle = millis();
      stuck_since = 0;
      logf("USB 端口检测到设备但 15 秒没枚举完（devices=%d），给根端口断电再上电重试", li.num_devices);
      usb_host_lib_set_root_port_power(false);
      delay(300);
      esp_err_t e = usb_host_lib_set_root_port_power(true);
      if (e != ESP_OK) logf("根端口重新上电失败: %s", esp_err_to_name(e));
    }
  } else {
    stuck_since = 0;
  }
}

}  // namespace usbdiag

static Module mod_usbdiag = {"usbdiag", nullptr, usbdiag::loop, nullptr, nullptr, nullptr, nullptr};
