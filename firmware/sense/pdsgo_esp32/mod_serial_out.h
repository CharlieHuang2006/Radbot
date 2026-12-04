// mod_serial_out.h — 串口积木：所有事件打到串口（115200），并从串口收指令
//
// 输出: 读数 / 错误 / info / usbdiag 各一行 JSON；日志以 "# " 开头（程序解析时跳过）
// 输入: 一行一条指令，交给 core_command 分发
// 排在 MODULES[] 第一个：它的 setup 打开串口，后面的积木开机日志才有地方打
#pragma once
#include "board.h"
#include "core_bus.h"

namespace serial_out {

static void setup() {
  board_serial_begin();
  delay(200);
  Serial.println();
  logf("pdsgo_esp32 %s — PDS-GO 辐射探测仪读取程序（只读，不修改设备设置）。发 help 查看指令", FW_VERSION);
}

static void loop() {
  static String line;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (line.length()) core_command(line);
      line = "";
    } else if (line.length() < 200) {
      line += c;
    }
  }
}

static void on_event(const Event& e) {
  if (!e.serial) return;                               // 只走 UDP 的观测数据（见 core_bus.h Event.serial）
  if (e.kind == EV_LOG) {
    if (e.idf) return;                                 // ESP-IDF 的日志它自己已经打到串口了
    Serial.print("# ");
    Serial.println(e.json);
  } else {
    Serial.println(e.json);
  }
}

}  // namespace serial_out

static Module mod_serial_out = {"serial", serial_out::setup, serial_out::loop, serial_out::on_event, nullptr, nullptr, nullptr};
