// drive_types.h — 积木之间的约定（共享状态，只由注明的积木写）
//   g_cmd    : 上位机给的目标。v、w 归一化 -1..1（v>0 前进，w>0 左转/逆时针）。由 mod_cmd_udp 写。
//   g_hazard : 本地辐射保险。由 mod_s3link 写。
//   g_drive  : 最终执行值 = g_cmd 经超时和保险处理。由 mod_failsafe 写，底盘驱动模块（待实现）只读它。
// 换底盘时只换驱动模块（读 g_drive），其余不动。
#pragma once
#include <Arduino.h>

struct DriveCmd { float v = 0, w = 0; uint32_t t_ms = 0; };
struct Hazard {
  bool fault = false;        // S3 报告 OverLoad / LowCounts（硬禁区）
  float rate = 0;            // 最新读数 µSv/h
  uint32_t t_ms = 0;         // 最近一次收到 S3 数据
  bool inhibit = false;      // 禁止前进（mod_s3link 维护）
};
struct DriveOut { float v = 0, w = 0; const char* why = "idle"; };

// 机身运动（mod_imu 写，telemetry 读）：加速度计相对"静止基线"的偏移。
// 静止时这三个数是传感器噪声而不是 0 —— 三进制矩阵要看的正是这份噪声/扰动，
// 所以这里给原始差值和模长，不给"是否被推"的判定（那个是 g_push_t）。
struct MotionState {
  float ax = 0, ay = 0, az = 0;      // 原始加速度，单位 g
  float dx = 0, dy = 0, dz = 0;      // 相对基线
  float dyn = 0;                     // |d|，和 imu 里判断"被推"用的同一个数
  float gx = 0, gy = 0, gz = 0;      // 角速度 °/s（BMI160 才有；MPU6050 路径不读陀螺，留 0）
  const char* chip = "";            // "BMI160" / "MPU6050" / ""（没找到）
  uint32_t t_ms = 0;                 // 最近一次读到 IMU（0 = 没有）
};

static DriveCmd g_cmd;
static Hazard g_hazard;
static DriveOut g_drive;
static MotionState g_motion;

// 开机自检记录（oled 写，telemetry 读；排查"自检失败"用）
static uint8_t g_chk_fail = 255;       // 255 = 还没自检；否则 bit0 PCA9685、bit1 S3、bit2 Wi-Fi、bit3 对时，哪位为 1 就是哪项没过
static uint32_t g_chk_ms = 0;          // 自检结束时开机后多少毫秒
static uint32_t g_t_wifi = 0, g_t_time = 0, g_t_s3 = 0;    // 开机后第一次 Wi-Fi 连上 / 对上时间 / 收到 S3 数据的时刻（毫秒）

// 外界推动（imu 写，oled 读）；开机序列走完后 oled 置 true，imu 才开始判断推动（开机问好时 R2 的动作本身会让机身晃）
static uint32_t g_push_t = 0;        // 最近一次检测到被推的时刻（毫秒），0 = 没有；2026-11-19 起只在扰动 ≥ 5 mm 时置位

// 外界扰动估计（imu 写，oled 的情绪调度读）。一次"事件" = IMU 从安静变动、再安静下来。
//   disp_mm：位移（双积分 + 静止时速度归零修正），pose_mm：姿态变化角 × 力臂（IMU_LEVER_MM），mm 取两者大的。
//   t_flinch：事件里加速度猛地一冲（>3 m/s²）的时刻 → 屏幕先一惊；t_done：事件结束、给出 mm 的时刻。
//   t_lift：自由落体或倾斜 >40°（被抱起来/翻倒）。dx/dy：位移方向（机身坐标，单位向量）。
struct Disturb { float mm = 0, disp_mm = 0, pose_mm = 0, dx = 0, dy = 0, fx = 0, fy = 0; uint32_t t_done = 0, t_flinch = 0, t_lift = 0, n = 0; };
static Disturb g_disturb;
static bool g_boot_done = false;

