// pdsgo_types.h — PDS-GO 读数的约定（读数积木产生，显示积木等使用）
#pragma once
#include "util_json.h"

static const double UR_TO_USV = 0.0105;        // μR → μSv，与厂商 PC 软件相同

// 实时读数里的状态字节
static const BitName STATUS_BITS[] = {
  {0x01, "LowBattery"}, {0x02, "LowCounts"}, {0x04, "BiasFail"},
  {0x08, "RateAlarm"}, {0x10, "HighBKG"}, {0x20, "OverLoad"}, {0x40, "DoseAlarm"}, {0x80, "DangerRateAlarm"},
};
static const uint8_t FAULT_MASK = 0x07;        // 低 3 位是探测仪自身故障，其余是辐射报警

// gsf 返回的系统标志
static const BitName SYSTEM_FLAG_BITS[] = {
  {0x01, "units_R"}, {0x02, "alarm_latching"}, {0x04, "high_resolution"}, {0x08, "buzzer"},
  {0x10, "rate_alarm_enabled"}, {0x20, "user_alarm_enabled"}, {0x80, "display_dose"},
};

struct Reading {
  double windows[5];
  double rate_ur, bkg_ur, dose_ur;
  bool has_dose;
  uint8_t status;
};
