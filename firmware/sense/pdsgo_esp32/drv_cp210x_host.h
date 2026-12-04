// drv_cp210x_host.h — 驱动积木：ESP32 原生 USB 当主机，驱动 CP210x USB 转串口芯片（PDS-GO 底座里那颗）
//
// 对外接口（别的积木只用这些）:
//   usbh_begin()                 启动 USB 主机，开机调用一次
//   usbh_ok                      USB 主机有没有启动成功
//   usbh_open() / usbh_gen()     CP210x 是否已打开；每接上一次 gen 加 1
//   usbh_serial()                底座的 USB 序列号
//   cp210x_configure(baud)       设波特率 8N1、DTR/RTS 拉低、开始接收
//   usbh_write(data, n)          发字节
//   usbh_read(buf, cap, wait_ms) 收字节（最多等 wait_ms）
//   usbh_rx_clear()              丢掉还没读的字节
//   诊断用：usbh_ignored_*、usbh_enum_*
#pragma once
#include <Arduino.h>
#include <esp_intr_alloc.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/stream_buffer.h>
#include <usb/usb_host.h>
#include "core_bus.h"

static const uint16_t CP210X_VID = 0x10C4;
static const uint16_t CP210X_PID = 0xEA60;     // 厂商 PC 软件在 COM 模式下查找的就是 VID_10C4&PID_EA60

// CP210x 厂商请求（Silicon Labs AN571）
enum : uint8_t { CP_IFC_ENABLE = 0x00, CP_SET_LINE_CTL = 0x03, CP_SET_MHS = 0x07, CP_PURGE = 0x12, CP_SET_BAUDRATE = 0x1E };

static bool usbh_ok = false;
static usb_host_client_handle_t g_client;
static usb_device_handle_t g_dev = nullptr;          // 只在 USB 客户端任务里改
static uint8_t g_iface = 0, g_ep_in = 0, g_ep_out = 0;
static uint16_t g_mps_in = 64;
static char g_usb_serial[32] = "";
static usb_transfer_t *g_xin, *g_xout, *g_xctrl;
static volatile bool g_in_busy = false, g_out_busy = false, g_ctrl_busy = false;
static volatile usb_transfer_status_t g_out_status, g_ctrl_status;
static SemaphoreHandle_t g_out_done, g_ctrl_done;
static SemaphoreHandle_t g_submit_lock;              // "提交传输" 和 "设备拔出后关闭" 互斥，防止往已关闭的设备上提交
static StreamBufferHandle_t g_rx;                    // 底座发来的字节
static volatile bool g_dev_open = false;             // 已打开设备并认领接口
static volatile uint32_t g_dev_gen = 0;
static volatile int g_new_addr = -1;                 // 回调里记下，客户端任务里处理
static usb_device_handle_t volatile g_gone_hdl = nullptr;
static volatile uint32_t g_ignored_vidpid = 0, g_ignored_seq = 0;
static volatile uint32_t g_enum_seen = 0, g_enum_vidpid = 0;
static volatile uint8_t g_enum_class = 0, g_enum_nconf = 0;

static bool usbh_open() { return g_dev_open; }
static uint32_t usbh_gen() { return g_dev_gen; }
static const char* usbh_serial() { return g_usb_serial; }

// ---------------------------------------------------------------- 回调（在 USB 客户端任务里跑）
static void client_event_cb(const usb_host_client_event_msg_t* msg, void*) {
  if (msg->event == USB_HOST_CLIENT_EVENT_NEW_DEV) g_new_addr = msg->new_dev.address;
  else if (msg->event == USB_HOST_CLIENT_EVENT_DEV_GONE) g_gone_hdl = msg->dev_gone.dev_hdl;
}

// 接收传输一直挂着，收到数据就放进流缓冲区，然后马上重新提交
static void in_cb(usb_transfer_t* x) {
  if (x->status == USB_TRANSFER_STATUS_COMPLETED) {
    if (x->actual_num_bytes > 0) xStreamBufferSend(g_rx, x->data_buffer, x->actual_num_bytes, 0);
    if (g_dev_open && usb_host_transfer_submit(x) == ESP_OK) return;
  }
  g_in_busy = false;
}

static void out_cb(usb_transfer_t* x) {
  g_out_status = x->status;
  g_out_busy = false;
  xSemaphoreGive(g_out_done);
}

static void ctrl_cb(usb_transfer_t* x) {
  g_ctrl_status = x->status;
  g_ctrl_busy = false;
  xSemaphoreGive(g_ctrl_done);
}

// 枚举过滤回调（1.4 关键修正）：Arduino 预编译的 ESP-IDF 打开了 CONFIG_USB_HOST_ENABLE_ENUM_FILTER_CALLBACK，
// 不提供这个回调时枚举会卡在半路（端口已启用、主机库算 1 个设备，但永远枚举不完，也不报错），底座永远打不开。
// 设备交出完整设备描述符之后、设置配置之前调用；一律放行并选配置 1，顺便记下来给诊断积木看
static bool enum_filter_cb(const usb_device_desc_t* dd, uint8_t* bConfigurationValue) {
  g_enum_vidpid = ((uint32_t)dd->idVendor << 16) | dd->idProduct;
  g_enum_class = dd->bDeviceClass;
  g_enum_nconf = dd->bNumConfigurations;
  g_enum_seen = g_enum_seen + 1;
  *bConfigurationValue = 1;
  return true;
}

// ---------------------------------------------------------------- 打开 / 关闭设备（USB 客户端任务里）
static void usb_str_to_ascii(const usb_str_desc_t* d, char* out, size_t cap) {
  size_t n = 0;
  if (d) {
    const uint8_t* p = (const uint8_t*)d;
    for (int i = 2; i + 1 < p[0] && n + 1 < cap; i += 2) out[n++] = (p[i + 1] == 0 && p[i] >= 0x20 && p[i] < 0x7F) ? p[i] : '?';
  }
  out[n] = 0;
}

static void open_device(uint8_t addr) {
  usb_device_handle_t d;
  esp_err_t oe = usb_host_device_open(g_client, addr, &d);
  if (oe != ESP_OK) { logf("USB: 打开地址 %u 的设备失败: %s", addr, esp_err_to_name(oe)); return; }
  const usb_device_desc_t* dd = nullptr;
  usb_host_get_device_descriptor(d, &dd);
  if (dd) logf("USB: 地址 %u = %04X:%04X，类 %02X，%u 个配置", addr, dd->idVendor, dd->idProduct,
               dd->bDeviceClass, dd->bNumConfigurations);
  if (g_dev || !dd || dd->idVendor != CP210X_VID || dd->idProduct != CP210X_PID) {
    if (dd) g_ignored_vidpid = ((uint32_t)dd->idVendor << 16) | dd->idProduct;
    g_ignored_seq = g_ignored_seq + 1;
    usb_host_device_close(g_client, d);
    return;
  }
  // 在配置描述符里找第一个有一对批量端点的接口（CP2102 只有接口 0）
  const usb_config_desc_t* cd = nullptr;
  usb_host_get_active_config_descriptor(d, &cd);
  int iface = -1, cur = -1, alt = 0;
  uint8_t in = 0, out = 0;
  uint16_t mps = 64;
  const uint8_t* b = (const uint8_t*)cd;
  for (int i = 0; cd && i + 2 <= cd->wTotalLength && b[i] >= 2; i += b[i]) {
    if (b[i + 1] == USB_B_DESCRIPTOR_TYPE_INTERFACE && b[i] >= 9) {
      if (in && out) break;
      cur = b[i + 2];
      alt = b[i + 3];
      in = out = 0;
    } else if (b[i + 1] == USB_B_DESCRIPTOR_TYPE_ENDPOINT && b[i] >= 7 && cur >= 0 && alt == 0 && (b[i + 3] & 3) == 2) {
      if (b[i + 2] & 0x80) { in = b[i + 2]; mps = b[i + 4] | (b[i + 5] << 8); }
      else out = b[i + 2];
      iface = cur;
    }
  }
  esp_err_t ce = (in && out) ? usb_host_interface_claim(g_client, d, iface, 0) : ESP_ERR_NOT_FOUND;
  logf("USB: 接口 %d，IN 0x%02X，OUT 0x%02X，认领接口: %s", iface, in, out, esp_err_to_name(ce));
  if (ce != ESP_OK) {
    g_ignored_vidpid = ((uint32_t)CP210X_VID << 16) | CP210X_PID;
    g_ignored_seq = g_ignored_seq + 1;
    usb_host_device_close(g_client, d);
    return;
  }
  usb_device_info_t info;
  if (usb_host_device_info(d, &info) == ESP_OK) usb_str_to_ascii(info.str_desc_serial_num, g_usb_serial, sizeof g_usb_serial);
  else g_usb_serial[0] = 0;
  xSemaphoreTake(g_submit_lock, portMAX_DELAY);
  g_dev = d;
  g_iface = iface;
  g_ep_in = in;
  g_ep_out = out;
  g_mps_in = mps ? mps : 64;
  g_dev_gen = g_dev_gen + 1;
  g_dev_open = true;
  xSemaphoreGive(g_submit_lock);
}

static void close_device() {
  xSemaphoreTake(g_submit_lock, portMAX_DELAY);
  g_dev_open = false;                                 // 之后主循环不会再提交新传输
  xSemaphoreGive(g_submit_lock);
  // 拔出后挂着的传输会以 NO_DEVICE 结束；保险起见把批量端点停下来清空
  if (g_in_busy) { usb_host_endpoint_halt(g_dev, g_ep_in); usb_host_endpoint_flush(g_dev, g_ep_in); }
  if (g_out_busy) { usb_host_endpoint_halt(g_dev, g_ep_out); usb_host_endpoint_flush(g_dev, g_ep_out); }
  uint32_t t0 = millis();
  while ((g_in_busy || g_out_busy || g_ctrl_busy) && millis() - t0 < 2000)
    usb_host_client_handle_events(g_client, pdMS_TO_TICKS(10));
  usb_host_interface_release(g_client, g_dev, g_iface);
  usb_host_device_close(g_client, g_dev);
  g_dev = nullptr;
}

// NEW_DEV 通知只发给"设备识别完成那一刻已经注册的客户端"。底座开机前就插着的话通知会错过，
// 所以除了等通知，还要定期查一遍已经连着的设备列表，没试过的地址都试着打开一次
static void scan_existing_devices() {
  static uint8_t tried[8];
  static int ntried = 0;
  static uint32_t last = 0;
  if (g_dev || millis() - last < 2000) return;
  last = millis();
  uint8_t addrs[8];
  int n = 0;
  if (usb_host_device_addr_list_fill(sizeof addrs, addrs, &n) != ESP_OK) return;
  if (n == 0) { ntried = 0; return; }                 // 设备都拔了，下次插上重新试
  for (int i = 0; i < n && !g_dev; i++) {
    bool seen = false;
    for (int k = 0; k < ntried; k++) seen |= tried[k] == addrs[i];
    if (seen) continue;
    if (ntried < (int)sizeof tried) tried[ntried++] = addrs[i];
    open_device(addrs[i]);
  }
}

static void usb_lib_task(void*) {
  for (;;) {
    uint32_t flags;
    usb_host_lib_handle_events(portMAX_DELAY, &flags);
  }
}

static void usb_client_task(void*) {
  for (;;) {
    usb_host_client_handle_events(g_client, pdMS_TO_TICKS(50));
    usb_device_handle_t gone = g_gone_hdl;
    if (gone) {
      g_gone_hdl = nullptr;
      if (gone == g_dev) close_device();
    }
    int addr = g_new_addr;
    if (addr >= 0) {
      g_new_addr = -1;
      open_device(addr);
    }
    scan_existing_devices();
  }
}

// ---------------------------------------------------------------- 对外接口（主循环里调用）
static bool usbh_begin() {
  g_rx = xStreamBufferCreate(2048, 1);
  g_out_done = xSemaphoreCreateBinary();
  g_ctrl_done = xSemaphoreCreateBinary();
  g_submit_lock = xSemaphoreCreateMutex();
  usb_host_config_t hc = {};
  hc.intr_flags = ESP_INTR_FLAG_LEVEL1;
  hc.enum_filter_cb = enum_filter_cb;
  esp_err_t e = usb_host_install(&hc);
  if (e != ESP_OK) { logf("USB 主机启动失败: %s", esp_err_to_name(e)); return false; }
  xTaskCreatePinnedToCore(usb_lib_task, "usb_lib", 4096, nullptr, 10, nullptr, 0);
  usb_host_client_config_t cc = {};
  cc.is_synchronous = false;
  cc.max_num_event_msg = 5;
  cc.async.client_event_callback = client_event_cb;
  cc.async.callback_arg = nullptr;
  e = usb_host_client_register(&cc, &g_client);
  if (e != ESP_OK) { logf("USB 客户端注册失败: %s", esp_err_to_name(e)); return false; }
  if (usb_host_transfer_alloc(512, 0, &g_xin) != ESP_OK || usb_host_transfer_alloc(64, 0, &g_xout) != ESP_OK ||
      usb_host_transfer_alloc(sizeof(usb_setup_packet_t) + 64, 0, &g_xctrl) != ESP_OK) {
    logf("USB 传输缓冲区分配失败");
    return false;
  }
  g_xin->callback = in_cb;
  g_xout->callback = out_cb;
  g_xctrl->callback = ctrl_cb;
  xTaskCreatePinnedToCore(usb_client_task, "usb_client", 4096, nullptr, 9, nullptr, 0);
  usbh_ok = true;
  return true;
}

// 提交一个传输并等它完成；成功返回 true
static bool submit_wait(usb_transfer_t* x, volatile bool& busy, SemaphoreHandle_t done,
                        volatile usb_transfer_status_t& status, bool control, uint32_t timeout_ms) {
  xSemaphoreTake(g_submit_lock, portMAX_DELAY);
  if (!g_dev_open || busy) { xSemaphoreGive(g_submit_lock); return false; }
  xSemaphoreTake(done, 0);                            // 清掉上一次超时后才到的完成信号
  x->device_handle = g_dev;
  busy = true;
  esp_err_t e = control ? usb_host_transfer_submit_control(g_client, x) : usb_host_transfer_submit(x);
  if (e != ESP_OK) busy = false;
  xSemaphoreGive(g_submit_lock);
  if (e != ESP_OK || xSemaphoreTake(done, pdMS_TO_TICKS(timeout_ms)) != pdTRUE) return false;
  return status == USB_TRANSFER_STATUS_COMPLETED;
}

static bool cp_ctrl(uint8_t req, uint16_t value, const void* data = nullptr, uint16_t len = 0) {
  if (g_ctrl_busy) return false;                      // 上一次超时的还没结束，不能改它的缓冲区
  usb_setup_packet_t* s = (usb_setup_packet_t*)g_xctrl->data_buffer;
  s->bmRequestType = 0x41;                            // 主机→设备，厂商请求，接收者 = 接口
  s->bRequest = req;
  s->wValue = value;
  s->wIndex = g_iface;
  s->wLength = len;
  if (len) memcpy(g_xctrl->data_buffer + sizeof(usb_setup_packet_t), data, len);
  g_xctrl->num_bytes = sizeof(usb_setup_packet_t) + len;
  g_xctrl->bEndpointAddress = 0;
  return submit_wait(g_xctrl, g_ctrl_busy, g_ctrl_done, g_ctrl_status, true, 1000);
}

static bool usbh_start_in() {
  xSemaphoreTake(g_submit_lock, portMAX_DELAY);
  bool ok = g_in_busy;
  if (!ok && g_dev_open) {
    g_xin->device_handle = g_dev;
    g_xin->bEndpointAddress = g_ep_in;
    g_xin->num_bytes = g_mps_in;                      // 接收长度必须是最大包长的整数倍
    g_in_busy = true;
    ok = usb_host_transfer_submit(g_xin) == ESP_OK;
    if (!ok) g_in_busy = false;
  }
  xSemaphoreGive(g_submit_lock);
  return ok;
}

static void usbh_rx_clear() {
  uint8_t tmp[64];
  while (xStreamBufferReceive(g_rx, tmp, sizeof tmp, 0) > 0) {}
}

// 115200 8N1、无流控、DTR/RTS 低电平（与厂商 PC 软件一致），然后开始接收
static bool cp210x_configure(uint32_t baud) {
  bool ok = cp_ctrl(CP_IFC_ENABLE, 0x0001) &&
            cp_ctrl(CP_SET_BAUDRATE, 0, &baud, 4) &&
            cp_ctrl(CP_SET_LINE_CTL, 0x0800) &&       // 8 数据位、无校验、1 停止位
            cp_ctrl(CP_SET_MHS, 0x0300) &&            // DTR=0、RTS=0（高字节是写入掩码）
            cp_ctrl(CP_PURGE, 0x000F) &&
            usbh_start_in();
  if (ok) {
    delay(100);
    usbh_rx_clear();
  }
  return ok;
}

static bool usbh_write(const char* data, size_t n) {
  if (g_out_busy || n > g_xout->data_buffer_size) return false;
  memcpy(g_xout->data_buffer, data, n);
  g_xout->num_bytes = n;
  g_xout->bEndpointAddress = g_ep_out;
  return submit_wait(g_xout, g_out_busy, g_out_done, g_out_status, false, 500);
}

static size_t usbh_read(char* buf, size_t cap, uint32_t wait_ms) {
  if (!g_in_busy) usbh_start_in();                    // 接收传输出错停下了就重新挂上
  return xStreamBufferReceive(g_rx, buf, cap, pdMS_TO_TICKS(wait_ms));
}
