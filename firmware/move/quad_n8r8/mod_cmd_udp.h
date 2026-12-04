// mod_cmd_udp.h — 接收上位机（Mac）的签名运动指令 → g_cmd
// 包: "RGCMD1 <id> <seq> <epoch> <sig>\n<v> <w>"
//   sig = HMAC-SHA256(key, "<id>.<seq>.<epoch>.<v> <w>")，key 与 udp_signed 方向无关，单独一把（指令不能和读数共用密钥）
//   校验: 验签、|epoch - 现在| ≤ 5 秒（要 NTP 对时）、同一 id 下 seq 必须递增 → 伪造、篡改、重放都没用
//   没设密钥 / 没对时：一律不收
// 指令: cmdkey <64 位十六进制> | off、cmdport <端口>（默认 9100）
#pragma once
#include <WiFi.h>
#include <WiFiUdp.h>
#include <mbedtls/md.h>
#include "core_bus.h"
#include "util_json.h"
#include "drive_types.h"

namespace cmd_udp {
static WiFiUDP udp;
static uint8_t key[32];
static bool has_key = false;
static uint16_t port = 9100;
static String cur_id; static uint32_t last_seq = 0;
static uint32_t n_ok = 0, n_bad = 0;
static bool listening = false;
static String (*tlm_provider)() = nullptr;   // 遥测积木在 setup 里挂上来，返回状态 JSON
static bool (*body_hook)(const char*) = nullptr;   // 别的积木挂上来处理自己的指令体，认得就返回 true

static void hex(const uint8_t* b, size_t n, char* out) {
  static const char* H = "0123456789abcdef";
  for (size_t i = 0; i < n; i++) { out[2*i] = H[b[i] >> 4]; out[2*i+1] = H[b[i] & 15]; } out[2*n] = 0;
}
static bool consteq(const char* a, const char* b, size_t n) { uint8_t d = 0; for (size_t i = 0; i < n; i++) d |= a[i] ^ b[i]; return d == 0; }

static void handle(char* buf, int len) {
  buf[len] = 0;
  char* nl = strchr(buf, '\n'); if (!nl) { n_bad++; return; }
  *nl = 0; const char* body = nl + 1;
  char tag[8], id[20], sig[80]; unsigned long seq, epoch;
  if (sscanf(buf, "%7s %19s %lu %lu %79s", tag, id, &seq, &epoch, sig) != 5 || strcmp(tag, "RGCMD1") || strlen(sig) != 64) { n_bad++; return; }
  if (!has_key || !time_known()) { n_bad++; return; }
  String msg = String(id) + "." + String(seq) + "." + String(epoch) + "." + body;
  uint8_t mac[32]; char want[65];
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, sizeof key, (const uint8_t*)msg.c_str(), msg.length(), mac);
  hex(mac, 32, want);
  if (!consteq(want, sig, 64)) { n_bad++; return; }
  long dt = (long)time(nullptr) - (long)epoch;
  if (dt > 5 || dt < -5) { n_bad++; return; }
  if (cur_id == id && seq <= last_seq) { n_bad++; return; }
  cur_id = id; last_seq = seq;
  if (!strncmp(body, "status", 6)) {                         // 状态查询：签名回复给发请求的地址（Mac 先发，防火墙状态跟踪放行回包）
    String js = tlm_provider ? tlm_provider() : String("{}");
    String m2 = "tlm." + js; uint8_t mac2[32]; char sig2[65];
    mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, sizeof key, (const uint8_t*)m2.c_str(), m2.length(), mac2);
    hex(mac2, 32, sig2);
    if (udp.beginPacket(udp.remoteIP(), udp.remotePort())) { udp.printf("RGTLM1 %s\n", sig2); udp.print(js); udp.endPacket(); }
    return;
  }
  if (body_hook && body_hook(body)) { n_ok++; return; }      // 其他积木的指令体，已验签
  float v = 0, w = 0;
  if (sscanf(body, "%f %f", &v, &w) != 2) { n_bad++; return; }
  g_cmd.v = constrain(v, -1.0f, 1.0f); g_cmd.w = constrain(w, -1.0f, 1.0f); g_cmd.t_ms = millis(); n_ok++;
}

static void loop() {
  if (!has_key) return;
  if (!listening && WiFi.status() == WL_CONNECTED) { udp.begin(port); listening = true; logf("指令 UDP 监听 %u", port); }
  if (listening && WiFi.status() != WL_CONNECTED) { udp.stop(); listening = false; }
  if (!listening) return;
  int n = udp.parsePacket();
  if (n > 0 && n < 200) { char buf[220]; int r = udp.read(buf, sizeof buf - 1); if (r > 0) handle(buf, r); }
  else if (n > 0) udp.flush();
}

static void setup() {
  port = prefs.getUShort("cmd_port", 9100);
  has_key = prefs.getBytes("cmdkey", key, sizeof key) == sizeof key;
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "cmdkey") {
    String a = next_arg(args);
    if (a == "off" || !a.length()) { has_key = false; prefs.remove("cmdkey"); logf("指令密钥已清除，不再收指令"); return true; }
    if (a.length() != 64) { logf("格式: cmdkey <64 位十六进制>"); return true; }
    for (int i = 0; i < 32; i++) key[i] = strtoul(a.substring(2*i, 2*i+2).c_str(), nullptr, 16);
    has_key = true; prefs.putBytes("cmdkey", key, sizeof key); logf("指令密钥已设置");
  } else if (cmd == "cmdport") {
    port = next_arg(args).toInt(); prefs.putUShort("cmd_port", port);
    if (listening) { udp.stop(); listening = false; } logf("指令端口 %u", port);
  } else return false;
  return true;
}
static void status() { logf("指令 UDP: 端口 %u，密钥 %s，%s，收 %lu / 拒 %lu", port, has_key ? "已设" : "未设", listening ? "监听中" : "未监听", (unsigned long)n_ok, (unsigned long)n_bad); }
static void help() { logf("  cmdkey <64 hex> | off  运动指令签名密钥；cmdport <端口> 默认 9100"); }
}  // namespace cmd_udp

static Module mod_cmd_udp = {"cmd_udp", cmd_udp::setup, cmd_udp::loop, nullptr, cmd_udp::on_command, cmd_udp::status, cmd_udp::help};
