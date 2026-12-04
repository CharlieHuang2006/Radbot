// mod_wifi.h — Wi-Fi 积木：连 Wi-Fi、NTP 对时、扫描
//
// 指令: wifi <名称> <密码> | off、scan、tz <POSIX 时区>
// 别的积木不直接调用它，只看 WiFi.status() 和 time_known()
#pragma once
#include <WiFi.h>
#include "core_bus.h"
#include "util_json.h"

namespace wifi {

static String ssid, pass;
static String tz = "JST-9";          // POSIX 时区，只影响 "time" 字段

static void apply() {
  setenv("TZ", tz.c_str(), 1);
  tzset();
  if (ssid.length()) {
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(ssid.c_str(), pass.c_str());
    configTzTime(tz.c_str(), "pool.ntp.org", "time.google.com");
    logf("正在连接 Wi-Fi \"%s\"", ssid.c_str());
  } else if (WiFi.getMode() != WIFI_OFF) {
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
  }
}

static void setup() {
  ssid = prefs.getString("ssid", "");
  pass = prefs.getString("pass", "");
  tz = prefs.getString("tz", "JST-9");
  apply();
}

static void loop() {
  static wl_status_t last = WL_IDLE_STATUS;
  wl_status_t s = WiFi.status();
  if (s == last) return;
  if (s == WL_CONNECTED) logf("Wi-Fi 已连接，IP %s", WiFi.localIP().toString().c_str());
  else if (last == WL_CONNECTED) logf("Wi-Fi 断开，自动重连中");
  last = s;
}

static bool on_command(const String& cmd, String& args) {
  if (cmd == "wifi") {
    String a = next_arg(args);
    if (a == "off" || !a.length()) {
      ssid = pass = "";
    } else {
      ssid = a;
      pass = next_arg(args);
    }
    prefs.putString("ssid", ssid);
    prefs.putString("pass", pass);
    if (!ssid.length()) logf("Wi-Fi 已关闭");
    apply();
  } else if (cmd == "tz") {
    String t = next_arg(args);
    if (!t.length()) { logf("格式: tz JST-9"); return true; }
    tz = t;
    prefs.putString("tz", tz);
    setenv("TZ", tz.c_str(), 1);
    tzset();
    logf("时区 %s", tz.c_str());
  } else if (cmd == "scan") {
    if (WiFi.getMode() == WIFI_OFF) WiFi.mode(WIFI_STA);
    if (WiFi.status() != WL_CONNECTED) WiFi.disconnect(false, false);   // 正在连接时扫不了（返回 -2），先停下
    int n = WiFi.scanNetworks();
    logf("看到 %d 个 Wi-Fi（ESP32 只能连 2.4GHz）:", n);
    for (int i = 0; i < n; i++)
      logf("  \"%s\"  信号 %d dBm  信道 %d%s", WiFi.SSID(i).c_str(), WiFi.RSSI(i), WiFi.channel(i),
           WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "  无密码" : "");
    WiFi.scanDelete();
    if (ssid.length() && WiFi.status() != WL_CONNECTED) WiFi.begin(ssid.c_str(), pass.c_str());
  } else {
    return false;
  }
  return true;
}

static void status() {
  if (ssid.length())
    logf("Wi-Fi \"%s\": %s %s", ssid.c_str(), WiFi.status() == WL_CONNECTED ? "已连接" : "未连接",
         WiFi.status() == WL_CONNECTED ? WiFi.localIP().toString().c_str() : "");
  else
    logf("Wi-Fi: 未设置");
  logf("时区 %s，%s", tz.c_str(), time_known() ? "已对时" : "未对时（没有 time 字段）");
}

static void help() {
  logf("  wifi <名称> <密码>    连 Wi-Fi（名称有空格就加双引号）；wifi off 关掉");
  logf("  scan                  列出附近的 Wi-Fi");
  logf("  tz <POSIX 时区>       比如 JST-9、CST-8，只影响 time 字段");
}

}  // namespace wifi

static Module mod_wifi = {"wifi", wifi::setup, wifi::loop, nullptr, wifi::on_command, wifi::status, wifi::help};
