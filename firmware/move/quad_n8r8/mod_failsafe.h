// mod_failsafe.h — 把 g_cmd 处理成 g_drive：指令超时就停；本地辐射保险只禁止"前进"，后退和原地转向照常（要靠它退回安全点）
#pragma once
#include "core_bus.h"
#include "drive_types.h"

namespace failsafe {
static uint32_t timeout_ms = 500;

static void loop() {
  uint32_t now = millis();
  DriveOut o;
  if (now - g_cmd.t_ms > timeout_ms) { o.v = o.w = 0; o.why = "cmd-timeout"; }
  else { o.v = g_cmd.v; o.w = g_cmd.w; o.why = "ok"; }
  if (g_hazard.inhibit && o.v > 0) { o.v = 0; o.why = "hazard-no-forward"; }
  g_drive = o;
}
static bool on_command(const String& cmd, String& args) {
  if (cmd != "timeout") return false;
  long t = next_arg(args).toInt(); timeout_ms = constrain(t, 200L, 5000L); prefs.putUInt("to_ms", timeout_ms);
  logf("指令超时 %u ms", (unsigned)timeout_ms); return true;
}
static void setup() { timeout_ms = prefs.getUInt("to_ms", 500); }
static void status() { logf("保险: 超时 %u ms，前进禁止=%d", (unsigned)timeout_ms, g_hazard.inhibit); }
static void help() { logf("  timeout <ms>          上位机指令超时（200-5000，默认 500）"); }
}  // namespace failsafe

static Module mod_failsafe = {"failsafe", failsafe::setup, failsafe::loop, nullptr, failsafe::on_command, failsafe::status, failsafe::help};
