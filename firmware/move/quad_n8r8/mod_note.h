// mod_note.h — 一条留在板子里的话：不在开机日志和屏幕上显示，只存进固件和 NVS；发 note 才会读出来
#pragma once
#include "core_bus.h"

namespace note {
static const char TEXT[] = "我爱你，小东西";

static void setup() {
  if (prefs.getString("note", "") != TEXT) prefs.putString("note", TEXT);   // 同时存一份在 NVS
}
static bool on_command(const String& cmd, String&) {
  if (cmd != "note") return false;
  logf("%s", TEXT); return true;
}
}  // namespace note

static Module mod_note = {"note", note::setup, nullptr, nullptr, note::on_command, nullptr, nullptr};
