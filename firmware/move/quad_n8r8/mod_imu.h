// mod_imu.h — 可选 IMU（I2C 0x68/0x69，和舵机板共用 SDA GPIO8 / SCL GPIO9）：感觉到"被外界推了一下"
// 2026-11-19：实装的是 BMI160（CHIP_ID 寄存器 0x00 = 0xD1），不是 MPU6050。两者地址相同、寄存器完全不同：
//   BMI160：CMD 0x7E 写 0x11 开加速度、0x15 开陀螺；数据小端，陀螺 0x0C..0x11（默认 ±2000°/s，16.4 LSB/°/s），
//           加速度 0x12..0x17（默认 ±2 g，16384 LSB/g）。
//   MPU6050：PWR_MGMT 0x6B 写 0 唤醒；加速度 0x3B 起大端。WHO_AM_I 0x75。
// 先读 0x00 认 BMI160，不是再按 MPU6050 走。之前一律按 MPU6050 读 → BMI160 上读出来的是垃圾。
// 没接就安静跳过，每 5 秒找一次。判断：机器人没在走、走完 1.5 秒后、开机序列走完后，估算位移/姿态扰动（下面 loop 前的说明），≥ 5 mm 记为被推
// 指令: imu（看状态）、push / disturb <mm> / lift（模拟，测试屏幕表情）
#pragma once
#include <Wire.h>
#include "core_bus.h"
#include "drive_types.h"

namespace imu {
static bool has = false, init = false, bmi = false; static uint8_t addr = 0;
static float bx = 0, by = 0, bz = 1, dyn = 0;
static uint32_t t_find = 0, t_read = 0, t_move = 0, t_cool = 0, n_push = 0;

static bool rd(uint8_t reg, uint8_t* b, int n) {
  Wire.beginTransmission(addr); Wire.write(reg); if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)addr, n) != n) return false;
  for (int i = 0; i < n; i++) b[i] = Wire.read(); return true;
}
static void wr(uint8_t reg, uint8_t v) { Wire.beginTransmission(addr); Wire.write(reg); Wire.write(v); Wire.endTransmission(); }
static void find() {
  for (uint8_t a : {0x68, 0x69}) {
    Wire.beginTransmission(a); if (Wire.endTransmission() != 0) continue;
    addr = a; uint8_t id;
    if (rd(0x00, &id, 1) && id == 0xD1) {                                                             // BMI160
      wr(0x7E, 0x11); delay(5);                                                                       // 加速度 normal（手册要 ≥3.8 ms）
      wr(0x7E, 0x15); delay(81);                                                                      // 陀螺 normal（≥80 ms）
      uint8_t pm = 0; rd(0x03, &pm, 1);                                                               // PMU_STATUS：acc bits5:4、gyr bits3:2 都应为 01
      bmi = true; g_motion.chip = "BMI160";
      has = true; init = false; logf("IMU BMI160 at 0x%02X (CHIP_ID 0xD1, PMU 0x%02X)", a, pm); return;
    }
    uint8_t who; if (!rd(0x75, &who, 1)) continue;                                                    // MPU6050 系
    wr(0x6B, 0x00);                                                                                   // 唤醒，默认 ±2 g
    bmi = false; g_motion.chip = "MPU6050";
    has = true; init = false; logf("IMU MPU6050 at 0x%02X (WHO_AM_I 0x%02X)", a, who); return;
  }
}
// ---- 扰动估计（2026-11-19）：用户规则"一般的小抖动不用生气，明显的位置和姿态抖动（大于 5 毫米）才有反应"
// 光看加速度峰值（旧做法 0.18 g）分不清"台面一震"和"被推走一截"：25 Hz 的台面嗡嗡声加速度可以很大，位移只有 0.1 mm。
// 所以估的是"这次扰动里机身最多偏离了多少毫米"：
//   1. 陀螺零偏：静止时慢慢学（BMI160 零偏可达 1~3 °/s；不扣的话重力估计一直被转歪 → 假加速度永不停）
//   2. 重力向量用陀螺跟着转（g' = g − ω×g·dt）；平时安静就慢慢拉向加速度计，事件里冻结（不然慢推的加速度被它吃掉）
//   3. 线加速度 a − g 过 2 阶 10 Hz 低通后双积分；事件 = 变动开始 → 安静 350 ms（最长 3 s 一结算）
//   4. 结束时机身静止，真速度 = 0 → 末速度当常值偏差，回溯扣掉（p(t) − v_end·t²/2T），取整段的峰值 = 位移抖动幅度
//   5. 姿态：陀螺积分转角的峰值 × 力臂 IMU_LEVER_MM，换成"机身边缘挪了多少毫米"；mm = max(位移, 姿态)
// 合成数据验证（tools/face_proto/proto_disturb_sim.py，30 个噪声种子，BMI160 手册噪声）：推 6/8/20 mm、来回 ±7 mm、
// 倾斜 4° 全部 ≥5 mm；台面嗡嗡、10 Hz ±0.5 mm、手抖 ±2 mm、轻敲、推 3 mm 全部 <5 mm。
// 已知盲区：很慢的推（6 mm 用了 1 s 以上）加速度埋在噪声里，看不到；5 Hz ±1° 的快摇约 1/8 会误报。
// MPU6050 路径没读陀螺：没有零偏/转动补偿，转动会算进位移里，偏敏感（只是备用芯片）。
static const float IMU_LEVER_MM = 100.0f;          // 姿态 → 毫米 的力臂（机身半长量级）：5 mm ≈ 2.9°
static const int EVN = 300;                         // 事件最长 3 s × 100 Hz
static float gvx = 0, gvy = 0, gvz = 1, gbx = 0, gby = 0, gbz = 0, f1[3], f2[3];
static uint32_t n_learn = 0;                        // 学零偏用掉的静止样本数（够 200 才开始判断扰动）
static bool ev = false, ev_fl = false; static uint32_t ev_t0 = 0, ev_quiet = 0, t_prev = 0, t_lowg = 0, t_tilt = 0, t_liftcool = 0;
static float vx, vy, vz, qx, qy, qz, rx, ry, rz, rpk; static float evp[EVN][3]; static int evn = 0;

static void finish_event(uint32_t now) {
  float T = evn * 0.01f, best = 0, bxv = 0, byv = 0;
  if (T > 0) for (int k = 0; k < evn; k++) {                                                        // 回溯扣掉常值偏差，找峰值
    float t = (k + 1) * 0.01f, c = t * t / (2 * T);
    float x = evp[k][0] - c * vx, y = evp[k][1] - c * vy, z = evp[k][2] - c * vz, m = x * x + y * y + z * z;
    if (m > best) { best = m; bxv = x; byv = y; }
  }
  float disp = sqrtf(best) * 1000, pose = rpk * IMU_LEVER_MM, n = sqrtf(bxv * bxv + byv * byv);
  g_disturb.disp_mm = disp; g_disturb.pose_mm = pose; g_disturb.mm = fmaxf(disp, pose);
  g_disturb.dx = n > 1e-6f ? bxv / n : 0; g_disturb.dy = n > 1e-6f ? byv / n : 0;
  g_disturb.t_done = now ? now : 1; g_disturb.n++;
  if (g_disturb.mm >= 5.0f) { g_push_t = now; n_push++; }
  if (g_disturb.mm >= 3.0f) logf("disturb %.1f mm (disp %.1f, pose %.1f) over %.2f s%s", g_disturb.mm, disp, pose, (now - ev_t0) / 1000.0f, g_disturb.mm >= 5 ? "  -> angry" : "");
  ev = false;
}

static void loop() {
  uint32_t now = millis();
  if (!has) { if (now - t_find > 5000) { t_find = now; find(); } return; }
  if (now - t_read < 10) return; t_read = now;                                                      // 100 Hz（BMI160 默认 ODR）
  float ax, ay, az, wrx = 0, wry = 0, wrz = 0;
  if (bmi) {
    uint8_t b[12]; if (!rd(0x0C, b, 12)) { has = false; g_motion.chip = ""; return; }                 // gyr xyz + acc xyz，小端
    auto le = [&](int i) { return (int16_t)(b[i] | (b[i + 1] << 8)); };
    g_motion.gx = le(0) / 16.4f; g_motion.gy = le(2) / 16.4f; g_motion.gz = le(4) / 16.4f;
    wrx = g_motion.gx; wry = g_motion.gy; wrz = g_motion.gz;
    ax = le(6) / 16384.0f; ay = le(8) / 16384.0f; az = le(10) / 16384.0f;
  } else {
    uint8_t b[6]; if (!rd(0x3B, b, 6)) { has = false; g_motion.chip = ""; return; }
    ax = (int16_t)((b[0] << 8) | b[1]) / 16384.0f; ay = (int16_t)((b[2] << 8) | b[3]) / 16384.0f; az = (int16_t)((b[4] << 8) | b[5]) / 16384.0f;
  }
  float dt = t_prev ? (now - t_prev) / 1000.0f : 0.01f; if (dt > 0.03f) dt = 0.03f; t_prev = now;
  if (!init) { bx = ax; by = ay; bz = az; gvx = ax; gvy = ay; gvz = az; f1[0] = f1[1] = f1[2] = f2[0] = f2[1] = f2[2] = 0; n_learn = 0; init = true; return; }
  dyn = sqrtf((ax - bx) * (ax - bx) + (ay - by) * (ay - by) + (az - bz) * (az - bz));
  // 原始量（telemetry 用）：和"被推"检测同一个基线
  g_motion.ax = ax; g_motion.ay = ay; g_motion.az = az;
  g_motion.dx = ax - bx; g_motion.dy = ay - by; g_motion.dz = az - bz;
  g_motion.dyn = dyn; g_motion.t_ms = now ? now : 1;

  // 1+2. 零偏、重力
  const float D2R = 0.0174533f;
  float wdx = wrx - gbx, wdy = wry - gby, wdz = wrz - gbz, wdps = sqrtf(wdx * wdx + wdy * wdy + wdz * wdz);
  float wx = wdx * D2R, wy = wdy * D2R, wz = wdz * D2R;
  float kx = wy * gvz - wz * gvy, ky = wz * gvx - wx * gvz, kz = wx * gvy - wy * gvx;
  gvx -= kx * dt; gvy -= ky * dt; gvz -= kz * dt;
  float amag = sqrtf(ax * ax + ay * ay + az * az);
  bool still = fabsf(amag - 1) < 0.015f && (wdps < 2 || n_learn < 200);                            // 零偏还没学好时只看加速度
  if (!ev) { float kc = still ? 0.05f : (bmi ? 0.002f : 0.02f); gvx += kc * (ax - gvx); gvy += kc * (ay - gvy); gvz += kc * (az - gvz); }
  if (still && !ev && bmi) { gbx += 0.02f * (wrx - gbx); gby += 0.02f * (wry - gby); gbz += 0.02f * (wrz - gbz); n_learn++; }
  if (!bmi && still) n_learn++;
  float l[3] = {(ax - gvx) * 9.81f, (ay - gvy) * 9.81f, (az - gvz) * 9.81f};
  for (int i = 0; i < 3; i++) { f1[i] += 0.39f * (l[i] - f1[i]); f2[i] += 0.39f * (f1[i] - f2[i]); }   // 2 阶 ~10 Hz 低通
  float lraw = sqrtf(l[0] * l[0] + l[1] * l[1] + l[2] * l[2]), lm = sqrtf(f2[0] * f2[0] + f2[1] * f2[1] + f2[2] * f2[2]);

  bool moving = fabsf(g_drive.v) > 0.05f || fabsf(g_drive.w) > 0.05f;
  if (moving) { t_move = now; bx = ax; by = ay; bz = az; ev = false; return; }                     // 自己在走：不判断，基线跟着走
  bool armed = (g_boot_done || now > 60000) && now - t_move > 1500 && n_learn >= 200;

  // 被抱起 / 翻倒：自由落体 > 60 ms，或相对静止基线倾斜 > 40° 持续 300 ms
  float bm = sqrtf(bx * bx + by * by + bz * bz), cosang = bm > 0.1f && amag > 0.1f ? (ax * bx + ay * by + az * bz) / (amag * bm) : 1;
  if (amag < 0.55f) { if (!t_lowg) t_lowg = now; } else t_lowg = 0;
  if (cosang < 0.766f) { if (!t_tilt) t_tilt = now; } else t_tilt = 0;
  if (armed && now > t_liftcool && ((t_lowg && now - t_lowg > 60) || (t_tilt && now - t_tilt > 300))) {
    g_disturb.t_lift = now; t_liftcool = now + 2500; logf("lifted / tipped (|a| %.2f g, cos %.2f)", amag, cosang);
  }

  // 3~5. 事件
  bool active = lm > 0.06f || lraw > 0.15f || wdps > 4;                                             // 原始量也能触发：滤波有滞后，别漏掉冲量的头
  if (!ev && active && armed) { ev = true; ev_fl = false; ev_t0 = ev_quiet = now; vx = vy = vz = qx = qy = qz = rx = ry = rz = rpk = 0; evn = 0; }
  if (ev) {
    vx += f2[0] * dt; vy += f2[1] * dt; vz += f2[2] * dt; qx += vx * dt; qy += vy * dt; qz += vz * dt;
    rx += wx * dt; ry += wy * dt; rz += wz * dt; float rr = sqrtf(rx * rx + ry * ry + rz * rz); if (rr > rpk) rpk = rr;
    if (evn < EVN) { evp[evn][0] = qx; evp[evn][1] = qy; evp[evn][2] = qz; evn++; }
    if (active) ev_quiet = now;
    if (!ev_fl && lraw > 3.0f) { ev_fl = true; g_disturb.t_flinch = now; float n = sqrtf(l[0] * l[0] + l[1] * l[1]); g_disturb.fx = n > 0.01f ? l[0] / n : 0; g_disturb.fy = n > 0.01f ? l[1] / n : 0; }
    if (now - ev_quiet > 350 || evn >= EVN) finish_event(now);                                        // 3 s 还在动：先结算一次，下一拍重新开始
  }
  if (dyn < 0.05f) { bx += 0.01f * (ax - bx); by += 0.01f * (ay - by); bz += 0.01f * (az - bz); }    // 静止时基线缓慢跟随（100 Hz，时间常数同旧的 50 Hz×0.02）
}
static bool on_command(const String& cmd, String& args) {
  if (cmd == "push" || cmd == "disturb") {                                                         // push = 模拟 8 mm；disturb <mm> [dx dy] 任意值（测表情阈值）
    String a = next_arg(args); float mm = a.length() ? a.toFloat() : 8; String x = next_arg(args), y = next_arg(args);
    uint32_t now = millis(); g_disturb.mm = g_disturb.disp_mm = mm; g_disturb.pose_mm = 0; g_disturb.dx = x.length() ? x.toFloat() : 1; g_disturb.dy = y.length() ? y.toFloat() : 0;
    g_disturb.t_done = now; g_disturb.n++; if (mm >= 5) g_push_t = now; logf("simulated disturbance %.1f mm", mm); return true;
  }
  if (cmd == "lift") { g_disturb.t_lift = millis(); logf("simulated lift"); return true; }
  if (cmd == "imu") {
    if (!has) { logf("IMU not found"); return true; }
    logf("%s at 0x%02X  acc %.3f %.3f %.3f g  gyr %.1f %.1f %.1f dps  dyn %.3f g  pushes(>=5mm) %lu  last %.1f mm (disp %.1f pose %.1f)  gyro bias %.2f %.2f %.2f dps", g_motion.chip, addr,
         g_motion.ax, g_motion.ay, g_motion.az, g_motion.gx, g_motion.gy, g_motion.gz, dyn, (unsigned long)n_push, g_disturb.mm, g_disturb.disp_mm, g_disturb.pose_mm, gbx, gby, gbz);
    return true;
  }
  return false;
}
static void status() { if (has) logf("IMU %s at 0x%02X, pushes %lu", g_motion.chip, addr, (unsigned long)n_push); else logf("IMU not found (optional BMI160/MPU6050 on the shared I2C)"); }
static void help() { logf("  imu / push / disturb <mm> / lift   IMU 状态；模拟一次扰动（push = 8 mm，<5 mm 不生气）/ 被抱起"); }
}  // namespace imu

static Module mod_imu = {"imu", nullptr, imu::loop, nullptr, imu::on_command, imu::status, imu::help};
