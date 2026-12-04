// mod_udp_signed.h — 签名 UDP 积木：把事件用 HMAC-SHA256 签名后发给电脑（mac/pdsgo_receiver.py）
//
// 包格式: "PDSGO1 <boot> <seq> <epoch> <sig>\n<JSON 行>"
//   boot  = 开机时硬件随机数生成的 8 位十六进制，seq = 本次开机后的包序号（从 1 开始递增）
//   epoch = NTP 对过时的 Unix 秒，没对时是 0（接收端默认不收没对时的包）
//   sig   = HMAC-SHA256(key, "<boot>.<seq>.<epoch>." + JSON 行) 的十六进制
// 接收端验签、查时间、查序号，伪造、篡改、录下来再放都没用。读数不加密（局域网能看到，但改不了）。
// 没设密钥一律不发，不发明文。日志事件包成 {"log":"…"}，等对上时以后再发（不然电脑会丢掉）。
// 指令: udp <IP:端口> | off、key <64 位十六进制> | off
#pragma once
#include <WiFi.h>
#include <WiFiUdp.h>
#include <esp_random.h>
#include <mbedtls/md.h>
#include "core_bus.h"
#include "util_json.h"

namespace udp_signed {

static WiFiUDP udp;
static String host;
static uint16_t port = 0;
static uint8_t key[32];              // 只能从串口设置，不会打印出来
static bool has_key = false;
static char boot_id[9];
static uint32_t seq = 0;
static String pending_logs[24];      // 对时之前的日志先存着
static int n_pending = 0;

static void to_hex(const uint8_t* b, size_t n, char* out) {
  static const char* H = "0123456789abcdef";
  for (size_t i = 0; i < n; i++) { out[2 * i] = H[b[i] >> 4]; out[2 * i + 1] = H[b[i] & 15]; }
  out[2 * n] = 0;
}

// 密钥指纹：SHA-256(key) 的前 4 字节，用来核对板子和电脑上的密钥是不是同一个，不会泄露密钥
static String fingerprint() {
  uint8_t d[32];
  char h[9];
  mbedtls_md(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, sizeof key, d);
  to_hex(d, 4, h);
  return h;
}

static bool ready() {
  return port && host.length() && has_key && WiFi.status() == WL_CONNECTED;
}

static void send(const String& line) {
  uint32_t s = ++seq;
  unsigned long epoch = time_known() ? (unsigned long)time(nullptr) : 0;
  String msg = String(boot_id) + "." + String(s) + "." + String(epoch) + "." + line;
  uint8_t mac[32];
  char sig[65];
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, sizeof key,
                  (const uint8_t*)msg.c_str(), msg.length(), mac);
  to_hex(mac, sizeof mac, sig);
  if (udp.beginPacket(host.c_str(), port)) {
    udp.printf("PDSGO1 %s %lu %lu %s\n", boot_id, (unsigned long)s, epoch, sig);
    udp.print(line);
    udp.endPacket();
  }
}

static String log_json(const String& text) {
  Json j;
  add_time(j);
  j.str("log", text);
  return j.end();
}

static void setup() {
  host = prefs.getString("udp_host", "");
  port = prefs.getUShort("udp_port", 0);
  has_key = prefs.getBytes("key", key, sizeof key) == sizeof key;
  snprintf(boot_id, sizeof boot_id, "%08lx", (unsigned long)esp_random());
}

static void loop() {
  if (!n_pending || !ready() || !time_known()) return;
  for (int i = 0; i < n_pending; i++) send(pending_logs[i]);
  n_pending = 0;
}

static void on_event(const Event& e) {
  if (e.kind == EV_LOG) {
    String line = log_json(e.json);
    if (ready() && time_known()) send(line);
    else if (n_pending < 24) pending_logs[n_pending++] = line;
    return;
  }
  if (!ready()) return;                               // 没密钥 / 没 Wi-Fi / 没目标：不发
  send(e.json);
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "udp") {
    String a = next_arg(args);
    int colon = a.lastIndexOf(':');
    long p = colon > 0 ? a.substring(colon + 1).toInt() : 0;
    if (a == "off") {
      host = "";
      port = 0;
      logf("UDP 已关闭");
    } else if (colon > 0 && p > 0 && p < 65536) {
      host = a.substring(0, colon);
      port = p;
      logf("UDP 发送到 %s:%u", host.c_str(), port);
    } else {
      logf("格式: udp 192.168.1.10:9870");
      return true;
    }
    prefs.putString("udp_host", host);
    prefs.putUShort("udp_port", port);
  } else if (cmd == "key") {
    String a = next_arg(args);
    a.toLowerCase();
    if (a == "off") {
      memset(key, 0, sizeof key);
      has_key = false;
      prefs.remove("key");
      logf("签名密钥已清除，之后不发 UDP");
      return true;
    }
    uint8_t k[32];
    bool ok = a.length() == 64;
    for (int i = 0; ok && i < 32; i++) {
      char hx[3] = {a[2 * i], a[2 * i + 1], 0};
      char* end;
      k[i] = strtoul(hx, &end, 16);
      ok = *end == 0 && isxdigit((uint8_t)hx[0]);
    }
    if (!ok) { logf("格式: key 后面跟 64 位十六进制（32 字节）"); return true; }
    memcpy(key, k, sizeof k);
    memset(k, 0, sizeof k);
    has_key = true;
    prefs.putBytes("key", key, sizeof key);
    logf("签名密钥已保存，指纹 %s", fingerprint().c_str());
  } else {
    return false;
  }
  return true;
}

static void status() {
  if (port) logf("UDP 发送到 %s:%u", host.c_str(), port);
  else logf("UDP: 未设置");
  if (has_key) logf("签名密钥: 已设置，指纹 %s（和电脑上 pdsgo_receiver.py 显示的应该一样）", fingerprint().c_str());
  else logf("签名密钥: 未设置（不设就不发 UDP）");
}

static void help() {
  logf("  udp <IP:端口> | off   把每条 JSON 同时签名后用 UDP 发给电脑");
  logf("  key <64 位十六进制>   UDP 签名密钥（用 pdsgo_receiver.py --send-key 自动发，不用手抄）；key off 清除");
}

}  // namespace udp_signed

static Module mod_udp_signed = {"udp_signed", udp_signed::setup, udp_signed::loop, udp_signed::on_event,
                                udp_signed::on_command, udp_signed::status, udp_signed::help};
