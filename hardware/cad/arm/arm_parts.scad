// RadBot r6.8 机械臂 — 零件建模源码（从 chassis_v5/v5_parts.scad 按依赖抽出，2026-11-28）
// 只含臂件及其依赖的常量/工具模块；nose_r5 是臂座骑的车头探头托，作为装配接口保留。
// 导出单件:  ./scad -o out.stl -D 'part="upper_r5"' arm_parts.scad
// v5 新增打印件 (2026-11-12, 按 RADBOT_V5.md 方案 B)。v4 的 deck_low / beam / crosslink / hub / wheg 照旧用。
// 风格约定 (简明但不死板): 全部直边倒 C 角; 唯一的"表情"是 30° 斜面 (= 肢体外偏角 SPLAY), 用在车头、塔身、减重槽;
//   减重槽一律平行四边形, 不开圆孔; 同一个圆角半径 R 贯穿. 不加装饰.
// 导出: ../scad -D 'part="nose"' -o nose.stl v5_parts.scad     (part 见文件末)
// 螺丝只用 M2. 标 <<< 实测 的尺寸装前用卡尺核对.
// ---------- 紧固件: 全 M2 系列 (用户 2026-11-12 定, 见 RADBOT_V5 §4.5) ----------
//   过孔 Ø2.3 (M2_CLEAR) | 自攻进 PLA Ø1.7 (M2_TAP) | 头让位 Ø4.2x90° (M2_HEAD) | 螺母对边 4.0
//   长度只用 M2x6/8/10/12; 转动副 = M2 螺丝当销 + 两侧 M2x0.5 尼龙垫片, 双螺母压紧.
//   强度不是问题 (M2 单剪 ~1200 N, 实际 7 N); 唯一要盯的是 Ø2.3 过孔在 3 mm 板上的旷量.
//   例外 (舵机自带, 不进本表): STS3215/MG996R 舵盘中心 M3, 壳耳 M3/Ø4.3; MG90S 壳耳 M2.
//   图上 Ø8 的孔是舵盘凸台让位, 不是螺丝孔.

part = "none";
$fn = 48;

/* ---------- 风格常量 ---------- */
C  = 1.5;     // 倒角
R  = 3;       // 圆角
A  = 30;      // 签名斜角 (= SPLAY)
WALL = 3;           // 固定车高两档: 支座孔位
PDS_L = 100.12; PDS_W = 58.90; PDS_H = 26.98;       // STS3215
MG90_L = 22.8; MG90_W = 12.2; MG90_H = 22.5;    // MG90S
FIT = 0.35;
M2_CLEAR = 2.3; M2_TAP = 1.7; M2_HEAD = 4.2;  HORN_D = 21.0;   // 2026-11-13 用户定: MG996R 180/360 与 STS 圆盘统一 Ø21, 不再试配
HORN_T_BIG = 2.27;   // 盘厚 (MG996R / STS 主动盘, 用户卡尺)
// 盘接口 (MG996R / STS): Ø21.4 盘窝定心 + 中心孔, 不开分布圆螺孔 —— 装配时拿舵盘当钻模配钻 M2 (用户自己扩孔).
// BCD 常量只剩留档件 (r3/r4) 和 MG90S (HORN_BCD_SMALL) 在用.
module horn_seat(t) translate([0,0,-0.01]) cylinder(d=HORN_D + 0.4, h=t + 0.01);                        // 快换板 20x20, M2 x4

/* ================= 通用 ================= */
module m2_grid(nx, ny, px, py, d=M2_CLEAR)
  for (i=[0:nx-1], j=[0:ny-1]) translate([(i-(nx-1)/2)*px, (j-(ny-1)/2)*py, 0]) cylinder(d=d, h=60, center=true);

// 倒角板: 2D 轮廓 -> 厚 t, 上下边倒 C
module slab(t, c=C) { cc = min(c, t/3);        // 薄板倒角自动缩小, 否则 3 mm 板只剩缩进的那层
  hull() { translate([0,0,cc]) linear_extrude(t-2*cc) children();
           linear_extrude(t) offset(delta=-cc) children(); } }
// 签名减重槽: 倾 A 度的平行四边形, 长 l 宽 w
module slot(l, w) polygon([[-l/2, -w/2], [l/2, -w/2], [l/2 + w*tan(A), w/2], [-l/2 + w*tan(A), w/2]]);

/* ================= 1. 车头探头托 nose =================
   PDS-GO 横放在车头前缘, 托板螺到 deck_low 前端上表面. 前壁按 A 外倾 (碰撞时先吃力, 也是车头表情),
   两侧 8 mm 导轨 + 两道束带槽, 后缘 USB 出线口. 探头中心离地 ≈ CAR_H + DL_T + 3 + PDS_H/2 ≈ 90. */
NOSE_STRAP = 24;   // 束带槽长 (20 mm 魔术贴 + 4)
module nose() {
  L = PDS_L + 2*FIT; W = PDS_W + 2*FIT; RAIL = 8;
  difference() {
    union() {
      // 底板: 后沿直, 前两角按 A 切掉 (俯视车头)
      slab(WALL) offset(r=R) offset(delta=-R)
        polygon([[-L/2-WALL, -W/2-WALL], [L/2+WALL, -W/2-WALL],
                 [L/2+WALL, W/2+WALL - 18*tan(A)], [L/2+WALL-18, W/2+WALL], [-L/2-WALL+18, W/2+WALL], [-L/2-WALL, W/2+WALL-18*tan(A)]]);
      // 前壁 (车头朝 +Y), 外倾 A
      translate([0, W/2, WALL]) rotate([A,0,0]) translate([-L/2, 0, 0]) cube([L, WALL, RAIL+6]);   // 夹在两导轨之间
      // 侧导轨
      for (s=[-1,1]) translate([s*(L/2+WALL/2) - WALL/2, -W/2-WALL, 0]) cube([WALL, W+WALL, WALL+RAIL]);
      // 后沿两个固定耳 (螺到 deck 前缘)
      for (s=[-1,1]) translate([s*(L/2-12), -W/2-WALL-6, 0]) slab(WALL) offset(r=R) square([20-2*R, 12], center=true);
    }
    translate([-L/2, -W/2, WALL]) cube([L, W, 40]);                 // 探头口袋
    // 束带槽 x2 (20 mm 魔术贴)
    for (k=[-1,1]) translate([k*L/4, 0, -1]) cube([3, NOSE_STRAP, 20], center=true);   // 2026-11-27: 原来槽长 W+16 横贯整块底板, 打出来断成三块 (用户实物) => 封闭长孔
    // 后缘 USB 出线口 (底座接口在探头后端中间, 按实物挪)
    translate([0, -W/2-WALL, WALL+4]) cube([14, 2*WALL+2, 20], center=true);
    // 固定孔 M2 x4
    for (s=[-1,1]) translate([s*(L/2-12), -W/2-WALL-6, 0]) m2_grid(2,1, 12, 0.001, M2_CLEAR);
    // 底板减重: 三道签名槽
    for (i=[-1:1]) translate([i*28, 0, -1]) linear_extrude(10) slot(16, 30);
  }
}   // 推杆长 (曲柄→摇臂), a1=20/a2=-40 姿态下算得 188.8
MG996_SHAFT = 10;  // 夹爪: 开口 85 => 每爪行程 42.5; MG90S 180° => 齿轮 r ≥ 42.5/π = 13.5

// 带两端孔的扁杆 (连杆通用): 长 L (孔距), 宽 w, 厚 t, 中段签名槽
module bar(L, w=12, t=4, d=M2_CLEAR) difference() {
  slab(t) hull() { circle(d=w); translate([L,0]) circle(d=w); }
  for (x=[0,L]) translate([x,0,0]) cylinder(d=d, h=30, center=true);
  n = max(0, floor((L-2*w)/20));
  for (i=[0:n-1]) translate([w + i*20 + 10 + (L-2*w-n*20)/2, 0, -1]) linear_extrude(10) slot(10, w-6);
}   // 腕 1.5:1, 摇臂朝手节 +60°
MG996_L = 40.7; MG996_W = 19.7; MG996_EAR = 49;


/* ======================================================================
   r5 臂 (2026-11-13, 用户手绘定稿, 取代 r3-B): 6 轴, 每个电机都装在它前一节上 (不带着自己转), 越往外越小.
   ① 偏航 MG996R 竖装在 yaw_base, 6806 轴承吃弯矩, 舵机只出扭矩 → 转台带 ② 肩 MG996R (卧装) 转大臂;
   ③ 肘 MG90S 在大臂末端转小臂; ④ 腕 MG90S 在小臂末端转腕节 (反装, 让手回到中线);
   ⑤ 28BYJ-48 在腕节末端转手 (滚转); ⑥ 28BYJ-48 在手上, m1 小齿轮推两根齿条, 平行开合.
   两只 STS3215 下臂, 去做主动悬挂 (sts_mount + v4 lever, 每轴一只).
   ====================================================================== */
L1_5 = 120; L2_5 = 70; L3_5 = 32;           // 肩→肘, 肘→腕 (r6.6: 60 → 70, 腕舵机后移让开肘齿轮罩), 腕→滚转法兰
MG996_H = 42.9; MG996_EARZ = 26.5;           // MG996R 总高 / 耳面离底 <<< 实测
MG90_SHAFT = 6.0; MG90_EAR = 27.5; MG90_EARZ = 15.9;   // MG90S 轴距端 / 耳孔距 / 耳面离底 <<< 实测
BYJ_D = 28; BYJ_H = 19; BYJ_OFF = 8;   // 28BYJ-48: 体径/厚/轴偏心/耳距/凸台
BRG_D = 42; BRG_d = 30; BRG_W = 7;           // 6806-2RS 30x42x7 (需购, 偏航轴承)
AXZ5 = 26;                                   // 肩轴离转台底
// r7.4 (2026-11-23, 用户: 圆盘照轮子那套, 盘底是平的): 盘高全臂统一. 转向节: 壳轴侧面 → 盘外面 = 3.27 - KN5_YF = 5.91 (盘+柱 5.41 + 隙 0.5);
// 壳轴侧面离耳面 = MG996_H - 6 - MG996_EARZ = 10.4 => 耳面 → 盘外面 16.31. 原来偏航板底高了 3.7, 大臂盘窝底远了 5.4.
MG_DISC = (MG996_H - 6 - MG996_EARZ) + 5.91;   // 耳面 (朝壳底那面) → 盘外平面
YAW_PAD = 4.0;                                 // 转台套筒里盘窝的底往下垫 (计算值 3.69 + 0.31 余量 => 板底离盖顶 0.81)
SH5_Y = 2;                                   // 肩 MG996R 花键顶 y (舵机体在 -Y)
SH5_YU = SH5_Y - (MG996_H - MG996_EARZ) + MG_DISC - 2.27;   // 大臂本件 z=0 面 (= 盘的舵机侧面) 的 y: -0.36 (原来 SH5_Y + 3 = 5)
CAP5 = 19.5; PIN5 = 6; RL5 = 30;               // 手: 开口 36, 小齿轮 m1 z12 (r6), 齿条长 30
SB5_A = 30; SB5_R = 14; SB5_Y = 31;    /* r6.9: 27 → 31, 舵机从 +y 插入时顶面到 y 28.5, 立柱原来挡 1.5 */           // r6.8 肩重力补偿皮筋: 挂点在肩轴正上方 30 / 大臂挂钉离肩轴 14 / 立柱 y 起点 (大臂外侧, 挂钉扫不到)
SPR5 = 8;                                    // 肘重力补偿橡皮筋挂点 (离肘轴, 在齿轮和舵机之间)
BAND5 = true;                                // 肘橡皮筋挂点开关 (2026-11-21 试过 false, 用户要求加回)
E5_M = 1.5; E5_Z1 = 12; E5_Z2 = 24; E5_B = 6;  // 肘 2:1 正齿轮: m1.5, 12T 主动 (MG90S 盘上) / 24T 从动 (小臂上), 齿宽 6
E5_A = E5_M*(E5_Z1+E5_Z2)/2;                 // 中心距 27: 肘 MG90S 轴在大臂上离肘轴 27 (朝肩)
HORN90_T = 3.46; HORN90_TA = 2.32;           // Sesame / MG90S 一字盘: 大头深 / 臂深 (2026-11-13 实测)
MG90_UP = 6;                                 // MG90S 盘外面高出壳体轴侧面 (转向塔 kp_disc, 2026-11-18 实物装配 OK). r8.1: 全臂都用这个数
E5_ZG = 16 + (MG90_H - MG90_EARZ) + MG90_UP;  // 齿轮平面底 = 盘外面 (大臂本件 z, 耳面 16): 28.6 (r8.1 前写死 28, 和转向塔差 0.6 > E5_LIFT 0.5, 24T 会蹭盘托)
E5_LIFT = 0.5;                               // r6.6: 24T 底面抬离 12T 盘托顶面 (原来两面共面, 在重叠的月牙区互相蹭)
E5_GAP = 2.7;                                // 24T 顶与小臂下板之间的缝 (r6.4 2.2 + 抬高 0.5), 齿轮罩顶板 (1.4) 插在里面
// r6.6 腕 1.5:1: 12T (= pinion_e, MG90S 一字盘) → 18T 在腕节上. 腕 MG90S 在小臂里反装 (耳压下板底面), 齿轮平面在小臂下方
W5_Z2 = 18; W5_A = E5_M*(E5_Z1 + W5_Z2)/2;     // 中心距 22.5
W5_SF = 16 - (E5_ZG - HORN90_T);               // 腕 12T 盘的舵机侧面 (小臂本件 z) = 大臂肘的镜像 -8.54
W5_GT = W5_SF - HORN90_T - E5_LIFT;            // 18T 顶面 -12.5 (低于盘托 0.5)
W5_AX = -W5_GT + 6.5 + 4;                      // 腕短轴向下伸出长度 23: 18T 厚 6.5 + 腕板 4
// r6.4 MG90S 一字盘 (用户 2026-11-15 实测, 同 kp_disc): 全长 36, 凸台 7.61 x 9.83, 端宽 4.9; 深度 HORN90_T 大头 / HORN90_TA 臂
H90_HUB = 7.61 + 0.4; H90_TIP = 4.9 + 0.4; H90_LT = 36/2 - 4.9/2 + 0.5; H90_BOSS = 9.83;
module horn90_2d() hull() { circle(d=H90_HUB); for (k=[-1,1]) translate([k*H90_LT, 0]) circle(d=H90_TIP); }
module horn90_pocket() {     // 一字盘窝: 盘的舵机侧面贴本件 z=0, 往 +z 挖; 盘沿 x
  translate([0,0,-0.01]) linear_extrude(HORN90_TA + 0.01) horn90_2d();
  translate([0,0,-0.01]) linear_extrude(HORN90_T + 0.01) intersection() { horn90_2d(); square([H90_BOSS + 0.4, 20], center=true); }
}
module sector(r, a0, a1) polygon(concat([[0,0]], [for (a=[a0:5:a1]) [r*cos(a), r*sin(a)]], [[r*cos(a1), r*sin(a1)]]));

module dshaft(h=12) intersection() { cylinder(d=5.25, h=h); translate([-3, -1.6-0.1, 0]) cube([6, 3.2+0.2, h]); }  // 28BYJ 5 mm 双平轴孔

module yaw_base() {   // 偏航舵机座: MG996R 竖装, 耳压框沿 (M2 自攻进框沿); 法兰 M2 x4 到 deck (deck 需按此补孔)
  IL = MG996_L + 2*FIT; IW = MG996_W + 2*FIT; OL = 62; OW = IW + 2*WALL + 8; HZ = WALL + MG996_EARZ;
  SX = -(MG996_L/2 - MG996_SHAFT);
  translate([SX,0,0]) difference() {
    union() {
      slab(WALL) offset(r=R) square([OL+18-2*R, OW+18-2*R], center=true);
      linear_extrude(HZ) offset(r=R) offset(delta=-R) polygon([[-OL/2,-OW/2],[OL/2,-OW/2],[OL/2,OW/2],[-OL/2,OW/2]]);
    }
    translate([-IL/2, -IW/2, WALL]) cube([IL, IW, 100]);
    for (s=[-1,1], t=[-1,1]) translate([s*MG996_EAR/2, t*KN_EARX, HZ-8]) cylinder(d=M2_TAP, h=20);    // 舵机耳 (r6.9: ±5.8, 给出线槽留壁, 同转向节)
    for (s=[-1,1], t=[-1,1]) translate([s*(OL/2-5), t*(OW/2-3.5), HZ-10]) cylinder(d=M2_TAP, h=20);    // 盖 4 角
    m2_grid(2,2, OL+8, OW+8, M2_CLEAR);                                                                 // 法兰到 deck
    translate([-OL/2-1, -6, WALL]) cube([10, 12, 10]);                                                  // (旧) 远端线口, 留着无害
    // r6.9 出线槽: MG996R 线和输出轴在同一头 (+x, 2026-11-15 转向节教训), 护套在壳底上 0.5..5.5 伸出 4 => 端墙沿插入方向 (+z) 开通
    translate([IL/2 - 1, -KN_SLOT/2, WALL]) cube([OL/2 - IL/2 + 2, KN_SLOT, 100]);
    if (!LITE6) for (s=[-1,1]) translate([0, s*(OW/2), HZ*0.5]) rotate([90,0,0]) linear_extrude(10, center=true) slot(18, 10);
    // r6.3: 偏航反扭 (MG996R 堵转 1.1 N·m) 经耳 → 框沿 → 长墙剪力 => 长墙开 Warren 桁架 (原来只是 5 深凹槽, 不减重)
    if (LITE6) for (s=[-1,1]) translate([-OL/2 + 8, s*(IW/2 + (WALL + 4)/2), WALL]) rotate([90,0,0]) linear_extrude(WALL + 6, center=true) truss_x(OL - 16, HZ - WALL - 9.5, rim=2.5, web=2.2);
  }
}
module yaw_cap() {    // 盖: 罩住舵机上半截, 顶上 6806 外圈座 (轴承压入, 内圈悬空给转台套筒)
  IL = MG996_L + 2*FIT; IW = MG996_W + 2*FIT; OL = 62; OW = IW + 2*WALL + 8; SX = -(MG996_L/2 - MG996_SHAFT);
  difference() {
    union() {
      translate([SX,0,0]) linear_extrude(CAP5) offset(r=R) offset(delta=-R) square([OL, OW], center=true);
      cylinder(d=BRG_D+8, h=CAP5);
    }
    translate([SX-IL/2, -IW/2, -1]) cube([IL, IW, CAP5-BRG_W+1]);                    // 舵机上半截
    translate([0,0,CAP5-BRG_W]) cylinder(d=BRG_D+0.2, h=BRG_W+1);                    // 外圈座
    cylinder(d=36, h=100, center=true);                                              // 内圈 + 套筒让位
    translate([SX,0,0]) for (s=[-1,1], t=[-1,1]) translate([s*(OL/2-5), t*(OW/2-3.5), 0]) {
      cylinder(d=M2_CLEAR, h=100, center=true); translate([0,0,CAP5-3]) cylinder(d=M2_HEAD, h=10); }
    translate([SX-OL/2-1, -6, -1]) cube([10, 12, 8]);
  }
}
module shoulder_r5() {   // 转台 + 肩 MG996R 卧装支架. 本件原点 = 偏航轴 @ 盘底; 套筒向下插 6806 内圈
  T = 4; SX5 = -(MG996_L/2 - MG996_SHAFT);
  YE = SH5_Y - (MG996_H - MG996_EARZ); YB = SH5_Y - MG996_H;
  ZB = AXZ5 - MG996_W/2 - FIT;                          // 舵机体下表面
  difference() {
    union() {
      slab(T) offset(r=R) offset(delta=-R) hull() { circle(d=56); translate([SX5-24, YB-4]) square([48, 1]); }
      translate([0,0,-BRG_W]) cylinder(d=BRG_d, h=BRG_W+0.5);
      translate([SX5-30, YE-WALL, 0]) cube([60, WALL, AXZ5 + MG996_W/2 + 6]);          // 耳墙 (法向 Y)
      for (s=[-1,1]) translate([SX5 + s*27 - WALL/2, YB-2, 0]) cube([WALL, YE-YB+2, ZB]);   // 托肋
      translate([SX5-20, YB-2, 0]) cube([40, WALL, ZB]);
      for (s=[-1,1]) let(X = SX5 + (s > 0 ? 28.5 : -28.5 - WALL)) hull() { translate([X, YE-WALL, T]) cube([WALL, 0.1, AXZ5]); translate([X, YE+12, T]) cube([WALL, 0.1, 1]); }  // 墙前斜撑 (A 角的意思); r6.9: -x 那根原来往里多占 WALL, 压到耳片尖 (耳全长 ≈54)
      // r6.8 肩重力补偿: 收分立柱 (根 18 → 顶 8, 等强度悬臂) 立在大臂外侧 y SB5_Y..+6, 顶上挂钉朝 -y 伸进皮筋平面.
      // 挂点在肩轴正上方 => 皮筋力臂 ∝ cos(仰角), 和重力矩同形; 水平 12.7 mm, 竖直 0. 0.7 kg·cm 只要 5.4 N
      slab(T) hull() { circle(d=24); translate([0, SB5_Y + 3]) square([22, 8], center=true); }       // 转台伸出的立柱座
      hull() { translate([-9, SB5_Y, 0]) cube([18, 6, T + 0.1]); translate([-4, SB5_Y, AXZ5 + SB5_A - 4]) cube([8, 6, 8]); }
      translate([0, SB5_Y + 0.5, AXZ5 + SB5_A]) rotate([90,0,0]) { LP = SB5_Y + 0.5 - (22.5 + SH5_YU - 5); cylinder(d1=8, d2=5, h=LP*0.6); cylinder(d=5, h=LP); translate([0,0,LP - 1]) cylinder(d=8, h=1); }   // r7.4: 大臂往里 5.4, 挂钉跟着加长 (根部收分 8→5)   // 挂钉 y 22.5..27, 外端头 Ø8
    }
    translate([0,0,-BRG_W-1]) cylinder(d=HORN_D + 0.4, h=BRG_W + 1 - YAW_PAD);         // 套筒 = 盘窝 (Ø21.4 定心); r7.4 窝底 = -YAW_PAD, 盘外平面贴它
    cylinder(d=8, h=30, center=true);
    translate([SX5 - (MG996_L+2*FIT)/2, YE-WALL-1, AXZ5 - (MG996_W+2*FIT)/2]) cube([MG996_L+2*FIT, WALL+2, MG996_W+2*FIT]);
    for (s=[-1,1], t=[-1,1]) translate([SX5 + s*MG996_EAR/2, YE, AXZ5 + t*KN_EARX]) rotate([90,0,0]) cylinder(d=M2_TAP, h=20, center=true);   // r6.9 耳螺丝 ±5.8
    translate([SX5 + (MG996_L+2*FIT)/2 - 1, YE-WALL-1, AXZ5 - KN_SLOT/2]) cube([4.6 + 1, WALL+2, KN_SLOT]);   // r6.9 耳墙出线缺口: 护套 (轴端, 伸出 4) 要穿过耳墙
    for (i=[-1,1]) translate([i*14, 14, -1]) linear_extrude(10) slot(10, 10);
  }
}

// 正齿轮 (梯形齿近似渐开线, PLA 打印够用): 模数 m, 齿数 z, 厚 h, 孔 bore
module spur(m, z, h, bore=0) {
  rp = m*z/2; rr = rp - 1.25*m; rt = rp + m; ha = 90/z;
  difference() {
    linear_extrude(h) union() {
      circle(r=rr);
      for (i=[0:z-1]) rotate(i*360/z) polygon([[rr*cos(-ha*1.25), rr*sin(-ha*1.25)], [rt*cos(-ha*0.5), rt*sin(-ha*0.5)],
                                               [rt*cos(ha*0.5), rt*sin(ha*0.5)], [rr*cos(ha*1.25), rr*sin(ha*1.25)]]);
    }
    if (bore > 0) translate([0,0,-1]) cylinder(d=bore, h=h+2);
  }
}
module pinion_e() difference() {   // r6.4: 肘 12T + 一字盘托. 本件 z=0 = 盘的舵机侧面 (盘窝从底面挖), 齿轮在 z HORN90_T 以上 (= 原 E5_ZG)
  union() {
    linear_extrude(HORN90_T) offset(r=2) horn90_2d();                 // 盘托: 只比盘大 2 (扫掠半径 20.65), 不能再厚 —— 上面是 24T 平面
    translate([0,0,HORN90_T]) spur(E5_M, E5_Z1, E5_B, 0);
  }
  horn90_pocket();                                                     // 扭矩靠盘窝侧壁 (同 kp_disc), 中心螺丝只管不掉
  cylinder(d=2.6, h=60, center=true);                                  // 盘中心螺丝 M2x6, 穿齿轮底 1 mm
  translate([0,0,HORN90_T + 1]) cylinder(d=4.8, h=20);                 // 螺丝头沉孔
}

// r7.2 (2026-11-22, 用户 MG90S 实物照片): 线从输出轴那一头的端面出, 靠壳底 (约 1.5..4.5), 耳螺丝孔就在它正上方 => 不能开通槽.
// 装法: 先把插头穿过口袋; 舵机后退 0.75 (耳板口袋远端 +0.4) 直放, 线夹在轴端 1.5 的缝里过耳板; 壳底到另一片板时往轴端推 0.75, 再到底, 线进另一片板的缺口.
// 线从两板之间 -y 侧绕过机体往近端走 (机体旁 4.5 宽的槽), 进盒壁里面. 所以 +x 那段盒壁的 -y 侧不做.
MG_GAP = 0.4; MG_NW = 5.4; MG_ND = 5; MG_OPEN = 6.5;      // 耳板扩量 / 缺口宽 / 缺口深 / -y 盒壁让开
module mg90_pocket(CX, ez, oz) {   // ez = 耳板底 z, oz = 另一片板底 z (板厚 4)
  BX = (MG90_L + 2*FIT)/2; BY = (MG90_W + 2*FIT)/2;
  translate([CX,0,0]) {
    cube([2*BX, 2*BY, 60], center=true);
    for (s=[-1,1]) translate([s*MG90_EAR/2, 0, 0]) cylinder(d=M2_TAP, h=60, center=true);
    translate([-BX - MG_GAP, -BY, ez - 0.5]) cube([MG_GAP + 1, 2*BY, 5]);                        // 耳板远端: 舵机后退
    translate([BX - 1, -BY, ez - 0.5]) cube([MG_GAP + 1, BY + MG_NW/2, 5]);                       // 耳板轴端: 线的过道 (不碰螺丝孔)
    translate([BX - 1, -MG_NW/2, oz - 0.5]) cube([MG_ND + 1, MG_NW, 5]);                         // 另一片板: 线缺口
  }
}
// r7.3 (2026-11-22): 大臂根部. 舵盘只压下板, 原来盒壁 x 15.5 才开始 => 13.5..15.5 单板受弯 (FEA 侧碰裕度 0.44). 肩轮毂做实到上板 + 盒壁从轮毂里长出来.
UP_HUB = true; UP_W0 = 0; UP_WIN = 22; UP_WT = 2;     // 实心轮毂 / 盒壁起点 x / 第一扇桁架窗起点 x / 盒壁厚
// r8.2 (2026-11-23, 用户: 改): Ø8 短轴竖着打, 受弯拉层间 (裕度 0.52 / 0.85) => 单独的轴躺着打 (D 形, 平面贴床, 轴向应力在层内), 插进两板之间 Ø14 座 14 深,
// M2x16 横穿锁住. 弯矩在座里变成两片板的面内力偶. 平面朝 -y: 板法向的弯矩绕 y, 应力在 ±x, 平面不削危险处.
AXP_D = 8; AXP_FL = 3.1; AXP_S = 14; AXP_C = 0.2; AXP_B = 14;        // 轴径 / 平面离轴心 / 插深 / 直径余量 / 座外径
AXP_LE = E5_ZG + E5_B + E5_GAP + 4 - 2;                              // 肘轴全长 (大臂 z 2 → 41.3)
AXP_LW = AXP_S + W5_AX;                                              // 腕轴全长 (小臂 z 14 → -W5_AX)
module axp_2d(c=0) difference() { circle(d=AXP_D + c, $fn=96); translate([-10, -20 - AXP_FL - c/2]) square([20, 20]); }
module axle_pin(L) difference() {                                      // z=0 = 插座底
  linear_extrude(L) axp_2d();
  translate([0, 0, AXP_S - 8]) rotate([90,0,0]) cylinder(d=M2_CLEAR, h=20, center=true);        // M2 横锁 (座内, 离根部 8)
  translate([0, 0, L - 12]) cylinder(d=M2_TAP, h=13);                                             // 端头 M2 + 垫片
  translate([0, 0, L - 0.6]) difference() { cylinder(d=20, h=2); translate([0,0,-0.01]) cylinder(d1=AXP_D, d2=AXP_D - 2, h=1); }
}
module axp_socket() {                                                  // 插座 (轴从 +z 插入, 座口在本件 z=0, 往 -z 深 AXP_S)
  translate([0, 0, -AXP_S]) linear_extrude(AXP_S + 1) axp_2d(AXP_C);
  translate([0, 0, -8]) { rotate([90,0,0]) cylinder(d=M2_TAP, h=40, center=true); rotate([-90,0,0]) translate([0,0,0]) cylinder(d=M2_CLEAR, h=20); translate([0, AXP_B/2 - 0.8, 0]) rotate([-90,0,0]) cylinder(d=M2_HEAD + 0.4, h=20); }   // 头在 +y, 尾攻 -y
}
module upper_r5() {   // 大臂: 两片 4 板 (z 0 / 12). 近端 MG996R 盘; 肘轴在 L1_5 (上板长出 Ø8 短轴, 小臂套在上面);
                      // 肘 MG90S 后移 E5_A 穿两板, 盘上 12T 推小臂 24T = 2:1; 两轴之间一根橡皮筋挂柱
  CX = (L1_5 - E5_A) - (MG90_L/2 - MG90_SHAFT);
  BX = (MG90_L + 2*FIT)/2;
  module outl() hull() { circle(d=HORN_D+6); translate([CX,0]) square([MG90_L+10, MG90_W+10], center=true); translate([L1_5,0]) circle(d=20); }
  difference() {
    union() {
      for (z=[0,12]) translate([0,0,z]) slab(4) outl();
      for (x=[L1_5*0.3, L1_5*0.55]) translate([x,-4,0]) cube([6,8,16]);
      // r6.4 盒壁: 两板之间沿两条长边各 2 mm 立壁 => 开口双板 → 闭口箱 (torque tube).
      // 偏航堵转侧向弯矩 1 N·m: 原来两板各自弯 46.9 MPa (> 20 许用), 箱形 6.1 MPa (Kt 1.5)
      for (r=[[UP_W0, CX - BX - 1.5], [CX + BX + 1.5, L1_5 - 9]]) translate([0,0,4]) linear_extrude(8)
        intersection() { difference() { outl(); offset(delta=-UP_WT) outl(); } difference() { translate([r[0], -50]) square([r[1] - r[0], 100]); translate([CX + BX, -60]) square([MG_OPEN, 60]); } }
      translate([L1_5,0,0]) cylinder(d=AXP_B, h=16);                                 // 肘轴座 (两板之间实心, r8.2 插轴)
      cylinder(d=HORN_D + 6, h=UP_HUB ? 16 : 4 + HORN_T_BIG);                        // 盘座: 盘窝下留 4; r7.3 做实到上板
      translate([SB5_R, 0, 16]) { cylinder(d=5, h=5); translate([0,0,4]) cylinder(d=8, h=1); }   // r6.8 肩皮筋挂钉 (外侧板朝外 5, 端头 Ø8)
      if (BAND5) translate([L1_5-SPR5, MG90_W/2+5, 0]) cylinder(d=8, h=16);          // 橡皮筋挂柱
    }
    horn_seat(HORN_T_BIG); cylinder(d=8, h=60, center=true);
    mg90_pocket(CX, 12, 0);
    translate([L1_5,0,16]) axp_socket();                                            // r8.2 肘轴插座 (从上插, 底留 2)
    if (BAND5) translate([L1_5-SPR5, MG90_W/2+5, 0]) cylinder(d=M2_CLEAR, h=60, center=true);
    if (BAND5) for (z=[6, 10]) translate([L1_5-SPR5, MG90_W/2+5, z]) rotate_extrude($fn=32) translate([4, 0]) circle(r=0.9, $fn=12);   // r6.7 双皮筋: 挂柱两道槽, 两根皮筋分开不打架
    if (!LITE6) for (x=[L1_5*0.16, L1_5*0.43]) translate([x, 0, -1]) linear_extrude(40) slot(13, 8);
    // r6.3: 大臂板在运动平面内受重力弯矩 (起重机臂架) => 两片板都开 Warren 桁架; 两根撑柱 (x=36, 66) 处留节点
    if (LITE6) for (z=[0,12]) translate([0,0,z - 1]) linear_extrude(6) difference() {
      intersection() {
        offset(delta=-3) outl();
        translate([UP_WIN, -12]) truss_x(CX - (MG90_L+2*FIT)/2 - 3 - UP_WIN, 24, rim=0.01, web=2.6);
      }
      for (x=[L1_5*0.3, L1_5*0.55]) translate([x+3, 0]) square([6 + 4, 8 + 4], center=true);
      translate([SB5_R, 0]) square(12, center=true);                                 // 挂钉根部留实心
    }
  }
}
module fore_r5() {    // 小臂 (r6.6): 两片 4 板, 近端套大臂 Ø8 短轴 (24T 单独件螺在下板底); 腕 MG90S 反装在中段, 盘上 12T 推腕节 18T (1.5:1);
                      // 远端腕轴 = Ø8 短轴从下板向下伸出 W5_AX, 端头 M2 + 垫片压住腕节
  CX = (L2_5 - W5_A) - (MG90_L/2 - MG90_SHAFT);
  difference() {
    union() {
      for (z=[0,12]) translate([0,0,z]) slab(4) hull() { circle(d=16); if (BAND5) translate([-SPR5-6, 0]) circle(d=9); translate([CX,0]) square([MG90_L+10, MG90_W+10], center=true); translate([L2_5,0]) circle(d=20); }
      translate([14, -4, 0]) cube([6,8,16]);                                           // 撑柱 (舵机前移后挪到 x 14)
      translate([L2_5,0,0]) cylinder(d=AXP_B, h=16);                                   // 腕轴座 (两板之间实心, r8.2 插轴)
      // 两长边盒壁 (同大臂), 舵机两侧之外
      for (r=[[9, CX - (MG90_L+2*FIT)/2 - 1.5], [CX + (MG90_L+2*FIT)/2 + 1.5, L2_5 - 7]]) if (r[1] > r[0]) translate([0,0,4]) linear_extrude(8)
        intersection() { difference() { hull() { circle(d=16); translate([CX,0]) square([MG90_L+10, MG90_W+10], center=true); translate([L2_5,0]) circle(d=20); }
                                        offset(delta=-2) hull() { circle(d=16); translate([CX,0]) square([MG90_L+10, MG90_W+10], center=true); translate([L2_5,0]) circle(d=20); } }
                         difference() { translate([r[0], -50]) square([r[1] - r[0], 100]); translate([CX + (MG90_L+2*FIT)/2, -60]) square([MG_OPEN, 60]); } }
    }
    // r6.4: 24T 拆成 gear24_r5 (罩顶板要插在 24T 和本件下板之间, 一体就装不进去); M2x8 x3 从两板之间拧进 24T 轮毂
    translate([0,0,-1]) cylinder(d=8.3, h=6);                                          // 套短轴
    translate([0,0,12-1]) cylinder(d=M2_HEAD+2, h=10);                                // 上板让出压轴螺丝
    for (a=[0:120:359]) rotate(a) translate([6.5,0,0]) { cylinder(d=M2_CLEAR, h=30, center=true); translate([0,0,11]) cylinder(d=M2_HEAD+0.6, h=10); }
    if (BAND5) translate([-SPR5-6,0,0]) cylinder(d=M2_CLEAR, h=60, center=true);
    mg90_pocket(CX, 0, 12);
    translate([L2_5,0,0]) rotate([0,180,0]) axp_socket();                              // r8.2 腕轴插座 (从下插, 顶留 2)
  }
}
WR5_ZR = -13;  /* r7.0: -12 → -13, 步进要后退 10 才抽得出轴, 原来体顶只差 0.2 就碰腕板 */                                // r6.6 滚转轴 z (腕节本件): 步进体整个落到腕板外侧, 让开 18T 和 12T 盘托
// r8.0 (2026-11-23, 用户: 两只步进换成 MG90S). ⑤ 滚转 MG90S 在法兰上 (轴 +x, 轴端朝上, 从 +x 装入, 耳压法兰 +x 面), 机体藏在腕板下面 => 法兰 35 → 22.
// 弯矩不给舵机轴: 法兰上两段承弯弧 (±y, r 11..13.4) 顶住手笼顶面, 中心 M2 受拉 (M/r, 0.4 N·m → 33 N), 舵机只出扭矩.
MG90_HS = E5_ZG - 16 - HORN90_T;      // MG90S 耳面 (朝壳底) → 盘的舵机侧面 = 8.54. 全臂一个数 <<< 待实测
WR6_XF = 22; WR6_RG = 0.15; WR6_RY = 9.1; WR6_RT = 3; WR6_X0 = -7; WR6_RD = 8;           // 法兰 +x 面 (耳面) / 承弯环与手笼顶的间隙
module inRoll() multmatrix([[0,0,1,WR6_XF],[0,-1,0,0],[1,0,0,WR5_ZR],[0,0,0,1]]) children();      // MG90S 本件 (轴在原点, 耳面 z=0, 轴端 +x) → 腕节
module mg90_earcut(t=4, gap=MG_GAP) translate([-(MG90_L/2 - MG90_SHAFT), 0, 0]) {                    // 单片耳板的口袋 (耳面 z=0, 板往 -z 厚 t)
  BX = (MG90_L + 2*FIT)/2; BY = (MG90_W + 2*FIT)/2;
  translate([-BX - gap, -BY, -t - 0.5]) cube([2*BX + gap, 2*BY, t + 1]);
  translate([BX - 1, -BY, -t - 0.5]) cube([gap + 1, BY + MG_NW/2, t + 1]);
  for (s=[-1,1]) translate([s*MG90_EAR/2, 0, -t - 0.5]) cylinder(d=M2_TAP, h=t + 1);
}
module wrist_r5() {
  ZR = WR5_ZR; XF = WR6_XF; T = 4; W2 = 13.5; ZB = ZR - (MG90_L/2 - MG90_SHAFT) - 18.2;
  difference() {
    union() {
      slab(4) hull() { circle(d=22); translate([XF - 4, -W2]) square([4, 2*W2]); }                 // 腕板 (机体顶 z -7, 板可以做全宽)
      translate([0,0,4]) spur(E5_M, W5_Z2, 6.5, 0);                                                 // 18T
      translate([XF - T, 0, 0]) rotate([90,0,90]) linear_extrude(T) offset(r=2) offset(delta=-2) polygon([[-W2, 4], [W2, 4], [W2, ZR - 8], [9.2, ZB], [-9.2, ZB], [-W2, ZR - 8]]);   // 法兰
      for (s=[-1,1]) translate([0, s*WR6_RY + WR6_RT/2, 0]) rotate([90,0,0]) linear_extrude(WR6_RT) polygon([[XF - T + 0.1, 0.1], [WR6_X0, 0.1], [4, -WR6_RD], [XF - T - 7, -WR6_RD - 1.5], [XF - T + 0.1, -18]]);   // 两根长筋: 从腕轴处 0 起收分 (不直角断头), 夹在机体两侧; 线从机体顶上沿 -x 走
      inRoll() difference() {                                                                       // 承弯环
        cylinder(r=13.4, h=MG90_HS - WR6_RG, $fn=96); translate([0,0,-1]) cylinder(r=11, h=30, $fn=96);
        translate([-30, -6.9, -1]) cube([60, 13.8, 40]);                                             // 舵机从 +x 装入: 上下断开, 剩 ±y 两段弧 (臂的重力弯矩绕 z, 正好由 ±y 两段扛)
      }
    }
    translate([0,0,-1]) cylinder(d=8.3, h=20);                                                       // 套腕短轴
    for (a=[0:120:359]) rotate(a+60) translate([10,0,4 + 1.5]) linear_extrude(10) rotate(90) slot(4, 4);
    inRoll() mg90_earcut(T);
  }
}
// r7.0 (2026-11-22, 用户步进实物照片): 原来笼和掌一体, 笼内高 21 < 机体 19 + 轴 10, 步进装不进 (byj_insert_check.py 搜不到路径).
// 拆成两件: 掌 hand_palm_r5 (步进从上放入) + 笼架 hand_cage_r5 (后盖上, 外翻脚 M2x8 x4 拧进掌). 掌翻面打 / 笼架侧躺打, 都不用支撑.
// 出线: 蓝线盒朝 -x (偏心轴对面), 线从 x=-26, z 6..10 径向出来, 那一侧全空; 再沿笼架 -x 边上到笼顶扎带槽.
// r8.0: 手 = 掌 + 笼架, 开合也是 MG90S (轴朝下, 轴在原点, 轴端朝 -y). 从 -x 侧滑进笼架的搁板 (开口槽), 两颗耳螺丝从下往上拧; 再装盘和小齿轮; 笼架盖到掌上 (脚 M2x8 x4).
// 笼架顶面 = 滚转一字盘窝 (沿 y) + 承弯环的顶面. 装配: 笼架先拧到滚转盘 (螺丝从笼里往上), 再滑入开合舵机.
HD5_W = 2*(RL5+4); HD5_D = 50; HD5_T = 6; HD5_FT = 3; HD5_FL = 8;
HC_X0 = -14; HC_X1 = 13.5; HC_XB = true; HC_XT = 3; HC_XW = 3.6; HC_LIP = 3;
PG_L = 6.3;                                                  // 小齿轮 pinion_g 齿长 (z 0.1..6.4)
HG_ZH = 0.1 + PG_L + HORN90_T;                               // 开合盘的舵机侧面 z (9.86)
HG_ZS = HG_ZH + MG90_HS;                                     // 搁板底 = 耳面
HG_ZI = HG_ZS + MG90_EARZ + 0.6;                             // 笼顶内面 (壳底上方 0.6)
HG_FL = 3;                                                   // 滚转盘窝底厚
HD5_H = HG_ZI + HG_FL + HORN90_T;   // MG90S 本件 (轴在原点, 耳面 z=0, 轴端 +x) → 手: 轴端 -y, 轴 -z
module hand_feet_xy() for (s=[-1,1], x=[-7,7]) translate([x, s*(HD5_D/2 + HD5_FL/2), 0]) children();
module hand_notch() for (s=[-1,1]) translate([0, s*(HD5_D/2 + HD5_FL), 0]) rotate(45) cube([7, 7, 60], center=true);
// r8.4 (2026-11-25, 用户手绘): 夹爪防脱。齿条槽开在掌底面, 齿条只是"躺"在槽里 —— 槽底下 (z<0) 那块地方正是爪自己的颈
//   (y 1.4..9.4, z -2.5..2, 随爪一起滑), 掌在齿条正下方没有料, 所以"从下面垫一条挡住齿条"没有可用尺寸 (垫料会先撞颈)。
//   挡料只能放在槽顶面 (掌 z 4.3..6, 1.7 厚): 掌开一条 2.3 宽 (= M2 杆径) 的长槽, 爪滑座 (齿条体) 钻 3 个 Ø1.7 自攻孔,
//   M2x6 从掌上表面穿槽拧进滑座, 螺丝头 Ø4.2 压在掌上表面。爪照旧只沿 x 滑 (全行程都在槽长内), 往下被螺丝头挡住掉不出来。
//   齿条 / 齿形 / 爪形 / 掌外形一个数没动。
PK5_D  = 4.3;                         // 齿条槽深 (从掌底 z=0 往上) = 齿条 4 厚 + 0.3 → 槽顶面 z = 4.3
GR_X0  = 9;  GR_P = 6;  GR_N = 3;     // 3 个自攻孔在爪坐标的 x: 9 / 15 / 21 (避开颈, 颈只到 x=3)
GR_Y   = 5.4;                         // 孔中线在爪坐标的 y = 齿条体中线 (1.4..9.4), 装配后 y = 11.4
GR_W   = M2_CLEAR;                    // 掌上槽宽 = M2 杆径 2.3 (螺杆 Ø2.0 才过得去)
GR_SX0 = -18;  GR_SX1 = 18;           // 槽在掌坐标的 x: 螺孔装配后 0.1 / 6.1 / 12.1, 行程 -12..+3 → -11.9..15.1, 两头各留 6.1 / 2.9
GR_SY  = PIN5 + GR_Y;                 // 槽中线装配 y = 11.4
module hand_palm_r5() difference() {
  W = HD5_W; D = HD5_D; T = HD5_T;
  union() { slab(T) offset(r=R) offset(delta=-R) square([W, D], center=true); slab(T) offset(r=2) offset(delta=-2) translate([HC_X0, -D/2 - HD5_FL]) square([HC_X1 - HC_X0, D + 2*HD5_FL]); }
  for (s=[-1,1]) translate([-W/2-1, (s>0 ? PIN5-1.4 : -PIN5-9.4) - 0.3, -1]) cube([W+2, 10.8 + 0.6, PK5_D + 1]);   // 齿条滑槽 (深 PK5_D)
  for (s=[-1,1]) translate([GR_SX0, s*GR_SY - GR_W/2, PK5_D - 0.1]) cube([GR_SX1 - GR_SX0, GR_W, T - PK5_D + 1.1]);   // r8.4 防脱槽: 穿透槽顶面 (z 4.2..6), 宽 = M2 杆径
  translate([0,0,-1]) cylinder(r=PIN5+1.6, h=30);                                                                   // 小齿轮从上穿到底
  for (s=[-1,1], x=[-1,1]) translate([x*(W/2-4), s*(PIN5+11.5), 0]) cylinder(d=M2_TAP, h=30, center=true);
  hand_feet_xy() cylinder(d=M2_TAP, h=30, center=true);
  hand_notch();
  for (x=[-1,1]) translate([x*(W/2-12), 0, -1]) linear_extrude(10) rotate(90) slot(10, 8);
}
module hand_cage_r5() {
  D = HD5_D; T = HD5_T; LX = HC_X1 - HC_X0; YI = D/2 - 3; ZI = HG_ZI; ZS = HG_ZS; BX = (MG90_L + 2*FIT)/2; BY = (MG90_W + 2*FIT)/2; CY = MG90_L/2 - MG90_SHAFT;
  module rod(p, q) hull() for (k=[p, q]) translate([HC_X1 - HC_XT, k[0], k[1]]) rotate([0,90,0]) cylinder(d=HC_XW, h=HC_XT, $fn=24);
  module win(z0, z1) if (z1 - z0 > 5) for (s=[-1,1]) translate([0, s*(D/2 - 1.5), 0]) rotate([90,0,0]) linear_extrude(5, center=true) offset(r=1) offset(delta=-1) polygon([[7.5, z0], [7.5, z1], [max(-8, 7.5 - (z1-z0)), (z0+z1)/2]]);   // 立柱三角窗, 尖朝 -x (打印朝上)
  difference() {
    union() {
      for (s=[-1,1]) { translate([HC_X0, s*(D/2-1.5) - 1.5, T]) cube([LX, 3, ZI - T]);
        translate([HC_X0, s > 0 ? YI : -D/2 - HD5_FL, T]) cube([LX, HD5_FL + 3, HD5_FT]); }
      translate([HC_X0, -D/2, ZI]) cube([LX, D, 3]);                                                       // 笼顶
      translate([0,0,ZI + 2.9]) linear_extrude(HD5_H - ZI - 2.9) intersection() { translate([HC_X0, -D/2]) square([LX, D]); union() { circle(r=14.5, $fn=96); rotate(90) offset(r=3) horn90_2d(); } }   // 盘座 + 承弯面
      translate([HC_X0, -YI - 0.1, ZS]) cube([LX, 2*YI + 0.2, 4]);                                          // 搁板
      rotate([90,0,0]) translate([0,0,-D/2]) linear_extrude(D) polygon([[HC_X0, ZI+2.5], [HC_X0+2.2+HC_LIP, ZI+3], [HC_X0+2.2, ZI+3+HC_LIP], [HC_X0, ZI+3+HC_LIP]]);   // -x 边 45° 翻边 (低于顶面, 不碰环)
      if (HC_XB) intersection() { union() { rod([-YI-1, HG_ZH + 2.4], [YI+1, ZI+1]); rod([YI+1, HG_ZH + 2.4], [-YI-1, ZI+1]); } translate([-50, -D/2, T]) cube([100, D, ZI + 3 - T]); }   // X 斜撑 (抬到盘托扫掠之上)
    }
    translate([HC_X0 - 1, CY - BX, ZS - 1]) cube([-HC_X0 + 1 + BY, 2*BX, 6]);                               // 开合舵机从 -x 滑入
    for (s=[-1,1]) translate([0, CY + s*MG90_EAR/2, ZS - 1]) cylinder(d=M2_TAP, h=6);
    translate([0,0,HD5_H]) mirror([0,0,1]) rotate(90) horn90_pocket();                                       // 滚转一字盘窝
    translate([0,0,ZI - 1]) cylinder(d=2.6, h=30); translate([0,0,ZI - 1]) cylinder(d=4.8, h=1 + HG_FL - 1.8);   // 盘中心 M2: 头下留 1.8 (受拉点), 头露出 0.4 < 间隙 0.6
    hand_feet_xy() translate([0,0,-1]) cylinder(d=M2_CLEAR, h=20);
    translate([0,0,-30 + HD5_T + HD5_FT]) hand_notch();
    win(T + 4.5, ZS - 2.5); win(ZS + 6.5, ZI - 3);
    for (s=[-1,1]) translate([HC_X0 + 2, s*(D/2 - 1.5) - 3, ZI - 9]) cube([2, 6, 4]);                        // 扎带槽
  }
}
module hand_r5() { hand_palm_r5(); hand_cage_r5(); }
module byj_washer() difference() { union() { cylinder(d=6.4, h=1.2); cylinder(d=4.0, h=1.8); } translate([0,0,-1]) cylinder(d=M2_CLEAR, h=5); }   // 旧: 步进耳垫 (r8.0 不用)
// r6.5 夹爪 (用户 2026-11-21 圈图): 收分梯形指 —— 顶宽 44 → 尖宽 20, 外侧筋深 7 → 0.5 (等强度悬臂, 同料吸能约为等截面 3 倍);
// 外侧三角筋 (两边筋 + 颈下筋 + 两根斜筋 = Warren); 内侧横向锯齿 + 中线竖 V 槽 (圆柱件自动对中). 本件 y=0 = 齿条节线
JW5_W = 44; JW5_WB = 20; JW5_H = 34; JW5_T = 3; JW5_D = 10; JW5_TOP = -2;        // r8.4: 装配里左爪的 x 偏置 = -8.9 (assembly_r5 用同一个数)
module jaw_r5() {     // 齿条 + 颈 + 收分夹指 (一体). 齿朝 -y (对小齿轮); 夹面 = +x 面
  ZT = JW5_TOP; ZB = ZT - JW5_H; YC = -PIN5; DO = JW5_D - JW5_T;          // 夹指中心对正手掌中线
  function wz(z) = JW5_WB + (JW5_W - JW5_WB) * (z - ZB) / JW5_H;          // z 处宽度
  function yz(f, z) = YC + f * wz(z) / 2;                                   // f=-1..1 横向位置
  module bar(f0, f1, t=2.4) hull() {                                        // 从顶 (f0) 到尖 (f1) 的收分筋, 深度 DO → 0.5
    translate([-DO, yz(f0, ZT) - t/2, ZT - 2]) cube([DO, t, 2]);
    translate([-0.5, yz(f1, ZB) - t/2, ZB]) cube([0.5, t, 2]);
  }
  difference() {
    union() {
      translate([0, 1.4, 0]) cube([RL5, 8, 4]);                                            // 齿条体 y 1.4..9.4 (相对节线)
      for (i=[0:floor(RL5/3.1416)-1]) translate([i*3.1416 + 0.8, 1.4, 0]) linear_extrude(4) polygon([[0,0],[0.8,-2.2],[1.4,-2.2],[2.3,0]]);
      translate([-DO, 1.4, ZT - 0.5]) cube([JW5_T + DO, 8, 4 - ZT + 0.5]);                // 颈 (r6.6: 沿齿条加长 4 → 10, 齿条体也往外伸 7; 在掌槽里滑)
      hull() { translate([0, YC - JW5_W/2, ZT - 0.01]) cube([JW5_T, JW5_W, 0.01]); translate([0, YC - JW5_WB/2, ZB]) cube([JW5_T, JW5_WB, 0.01]); }   // 梯形夹板
      hull() { translate([-DO, YC - JW5_W/2, ZT - 2.5]) cube([DO, JW5_W, 2.5]); }          // 顶横梁 (连颈 + 三根筋)
      bar(-1, -1); bar(1, 1);                                                               // 两边筋
      hull() { translate([-DO, 3.9, ZT - 2]) cube([DO, 3, 2]); translate([-0.5, 3.9, ZB]) cube([0.5, 3, 2]); }   // 颈下筋 (正对颈, 颈根截面 4 → 11 深)
      bar(-1, 0.15); bar(1, -0.15);                                                         // 两根斜筋 (三角)
      // 内侧锯齿: 平面朝下、斜面朝上 => 东西往下滑会被齿平面挡住. 节距 2, 齿高 0.9, 宽随指收分
      for (k=[0:floor((JW5_H - 2)/2)-1]) let(z = ZB + 1 + 2*k) translate([JW5_T, YC, z])
        rotate([90,0,0]) linear_extrude(wz(z + 1) - 3, center=true) polygon([[0,0],[0.9,0],[0,1.8]]);
    }
    translate([0, 0, ZB - 1]) linear_extrude(JW5_H + 2) polygon([[JW5_T - 1.5, YC], [JW5_T + 2, YC - 4], [JW5_T + 2, YC + 4]]);   // 竖 V 槽 深 1.5 宽 7
    for (i=[0:GR_N-1]) translate([GR_X0 + i*GR_P, GR_Y, -1]) cylinder(d=M2_TAP, h=6);   // r8.4 防脱螺丝孔 Ø1.7 自攻 (穿 4 厚齿条体, 从掌上表面拧下来)
    translate([JW5_T + 0.9, YC - 30, ZB - 1]) rotate([0, -35, 0]) cube([5, 60, 5]);         // 指尖内侧倒角: 好铲起贴地的薄件
  }
}
// r6.4 肘 24T (单独打): 顶上 E5_GAP 高 Ø20 轮毂顶住小臂下板, 小臂里 M2x8 x3 拧下来
module gear24_r5() difference() {
  union() { spur(E5_M, E5_Z2, E5_B, 0); cylinder(d=20, h=E5_B + E5_GAP - E5_LIFT); }   // 装在 E5_ZG + E5_LIFT
  translate([0,0,-1]) cylinder(d=8.3, h=30);
  for (a=[0:120:359]) rotate(a) translate([6.5,0,-1]) cylinder(d=M2_TAP, h=30);
  for (a=[0:120:359]) rotate(a+60) translate([10,0,-1]) linear_extrude(E5_B - 1.5) rotate(90) slot(5, 5);   // 减重 (顶上留 2.5 皮)
  if (BAND5) translate([-SPR5-6,0,0]) cylinder(d=M2_CLEAR, h=60, center=true);         // 皮筋挂螺丝, 与小臂同位
}
// r6.4 肘齿轮罩 (大臂坐标, 跟大臂不动): 侧裙围住 12T + 盘托 + 24T; 顶板插进 24T 顶和小臂下板之间的缝;
// 底下两根横梁压在肘 MG90S 两耳上, 共用耳螺丝 (M2x6 → 换 M2x8). 先装 12T + 24T, 再装罩, 最后装小臂
module elbow_guard_r5() {
  PC = L1_5 - E5_A; CX = PC - (MG90_L/2 - MG90_SHAFT);
  RF = H90_LT + H90_TIP/2 + 2;                     // 盘托扫掠半径
  RG = E5_M*(E5_Z2 + 2)/2;                         // 24T 齿顶半径 19.5
  Z0 = 16 + 2.6;                                   // 耳面之上 (MG90S 耳厚约 2.5)
  ZR = E5_ZG + E5_LIFT + E5_B + 0.4; TR = E5_GAP - E5_LIFT - 0.8;   // 顶板 z / 厚 1.4 (上下各 0.4 间隙)
  module ins() hull() { translate([PC,0]) circle(r=RF + 1.2); translate([L1_5,0]) circle(r=RG + 1.2); }
  difference() {
    union() {
      translate([0,0,Z0]) linear_extrude(ZR + TR - Z0) difference() { offset(r=1.6) ins(); ins(); }
      translate([0,0,ZR]) linear_extrude(TR) difference() {
        ins();
        translate([L1_5,0]) circle(r=11.5);                          // 24T 轮毂 (Ø20) 穿过
        if (BAND5) translate([L1_5,0]) sector(17.5, 215, 335);                  // 皮筋挂螺丝扫过的弧 (小臂 −140…−50°)
      }
      translate([0,0,Z0]) linear_extrude(2) intersection() { offset(r=1) ins(); for (s=[-1,1]) translate([CX + s*MG90_EAR/2 - 2.2, -50]) square([4.4, 100]); }   // r8.3: 伸进侧裙 1 (原来只贴面, 有一根是断开的块)
    }
    for (s=[-1,1]) translate([CX + s*MG90_EAR/2, 0, 0]) cylinder(d=M2_CLEAR, h=100, center=true);
    // r6.6 让位缺口: 小臂折到 125…140° 时腕 MG90S 伸出小臂下板的一截 (小臂 z ≥ -6.6) 扫过罩子 +y 侧. 只在 +y 侧、z 29.6 以上开口;
    // 12T 本体 (r10.5) 上面的顶板保留, 盘托 (z ≤ 28) 仍被侧裙围住
    translate([PC - 13, 14.5, E5_ZG + E5_B + E5_GAP - 6.6 - 0.5]) cube([25, 20, 20]);
  }
}
module pinion_r5() difference() {
  n = round(2*PIN5); linear_extrude(4) union() { circle(r=PIN5-1); for (i=[0:n-1]) rotate(i*360/n) translate([PIN5-1-0.4,0]) square([2.4, 1.5], center=true); }
  translate([0,0,-1]) dshaft(10);
}


/* --- 臂座: 加高的探头托 nose_r5 + 跨在 PDS-GO 上方的桥板 arm_deck (2026-11-13) ---
   原来肩/偏航座在 x=+120, 与 nose (x 38~101) 干涉 (B/C 也是). 改成: nose 两端导轨加厚到 6、加高过探头顶 2 mm,
   arm_deck 6 厚压在导轨顶 (M2 x4), 偏航轴在探头正上方 (车体 x≈69.5). 探头从上面放进去再盖桥板. */
NR5_RW = 6; NR5_H = WALL + PDS_H + 2; AD5_T = 6;
module nose_r5() {
  L = PDS_L + 2*FIT; W = PDS_W + 2*FIT;
  difference() {
    union() {
      nose();
      for (s=[-1,1]) translate([s>0 ? L/2 : -L/2-NR5_RW, -W/2-WALL, 0]) cube([NR5_RW, W+WALL, NR5_H]);
    }
    translate([-L/2, -W/2, WALL]) cube([L, W, 40]);
    for (s=[-1,1], t=[-1,1]) translate([s*(L/2+NR5_RW/2), t*(W/2-8), NR5_H-10]) cylinder(d=M2_TAP, h=11);
    if (!LITE6) for (s=[-1,1]) translate([s*(L/2+NR5_RW/2), 0, NR5_H*0.55]) rotate([0,90,0]) linear_extrude(10, center=true) rotate(90) slot(16, 10);
    // r6.3: 导轨 = 立墙, 臂反扭变成墙内剪力 => Warren 桁架 (板内受力时三角最省, Gibson-Ashby). 顶 12 (压条螺丝) 和底板留实心
    if (LITE6) for (s=[-1,1]) translate([s*(L/2+NR5_RW/2), -W/2-WALL, NR5_H - 12]) rotate([0,90,0]) linear_extrude(10, center=true) tri_truss(NR5_H - 12 - WALL + 3, W + WALL, rim=3, web=3);
  }
}
module arm_deck() {   // 车体坐标 (x 前 y 左), 原点 = 偏航轴 = 探头中心正上方, 板底 z=0
  L = PDS_L + 2*FIT; W = PDS_W + 2*FIT;
  OL = 62; OW = MG996_W + 2*FIT + 2*WALL + 8; SX = -(MG996_L/2 - MG996_SHAFT);
  module outl() offset(r=R) offset(delta=-R) polygon([[-W/2-WALL, -L/2-NR5_RW], [W/2+4, -L/2-NR5_RW], [W/2+4, L/2+NR5_RW], [-W/2-WALL, L/2+NR5_RW]]);
  module holes() {
    for (s=[-1,1], t=[-1,1]) translate([t*(W/2-8), s*(L/2+NR5_RW/2), 0]) { cylinder(d=M2_CLEAR, h=30, center=true); translate([0,0,AD5_T-2]) cylinder(d=M2_HEAD, h=5); }
    rotate([0,0,90]) translate([SX,0,0]) m2_grid(2,2, OL+8, OW+8, M2_TAP);     // yaw_base 法兰 (舵机长边沿 y)
    translate([-W/2-WALL+8, 0, -1]) cylinder(d=10, h=20);                       // 臂线束下穿孔
  }
  difference() {
    slab(AD5_T) outl();
    holes();
    if (!LITE6) for (y=[-1,1]) translate([-14, y*36, -1]) linear_extrude(10) rotate(90) slot(14, 10);
    // r6.3: 6 厚板跨两导轨 (简支 112) 受臂重 + 偏航反扭, 实心裕度 7.7 => 格栅 (肋 3) 后仍 ≈2; 导轨压条 (两端 10) 和偏航座法兰 4 孔留实心
    if (LITE6) translate([0,0,-1]) linear_extrude(AD5_T + 2) lite_cut(120, 120, 22, 3) {
      intersection() { offset(delta=-4) outl(); square([200, L - 2*4], center=true); }
      offset(r=5) projection() holes();
    }
  }
}

// ---- 6. 转向节 knuckle (x4, 同一件): 顶板螺 MG90S 盘 (转向轴 = 本件 z), 内侧竖板 → 口袋装轮驱 MG996R ----
//      本件原点 = 转向轴 ∩ 轮轴, x 滚动方向, +y 朝外 (轮心平面 y=0), 轮轴在 z=0
// 三角镂空 (Warren 桁架) 2D: 在 [0,a]x[0,b] 里挖三角孔, 节间沿 b 方向; 边框 rim, 腹杆 web. 2026-11-14 用户要求: 板件一律三角镂空省料保强度
module tri_truss(a, b, rim=3, web=2.4, rr=0.8, ratio=2) {          // 节间长 = 2x 宽 => 斜腹杆 45° (纯剪最优, Michell)
  ai = a - 2*rim; bi = b - 2*rim; n = max(1, round(bi / (ai * ratio))); L = bi / n;
  if (ai > 3*web && bi > 3*web) translate([rim, rim])
    for (i=[0:n-1]) {
      tri = [ [[0, i*L], [0, (i+1)*L], [ai, (i+0.5)*L]],
              [[ai, (i+0.5)*L], [0, (i+1)*L], [ai, min(bi, (i+1.5)*L)]] ];
      tri0 = [[ai, 0], [0, 0], [ai, 0.5*L]];
      for (t = (i == 0 ? concat([tri0], tri) : tri)) intersection() {
        square([ai, bi]);
        offset(r=rr) offset(delta=-(web/2 + rr)) polygon(t);
      }
    }
}

// ---- r6.3 镂空 + 强化 (2026-11-18): LITE6=false 回到 r6.2 实心版 ----
LITE6 = true;
// 等边三角格栅 (NASA isogrid 的开孔版): 覆盖 [-a/2,a/2]x[-b/2,b/2] 的三角孔, 边长 p, 肋宽 web
module isogrid(a, b, p, web, rr=1) {
  h = p*sqrt(3)/2;
  for (j=[-ceil(b/h/2)-1 : ceil(b/h/2)+1], i=[-ceil(a/p/2)-2 : ceil(a/p/2)+2]) {
    x0 = i*p + (abs(j)%2)*p/2; y0 = j*h;
    for (t=[ [[x0,y0],[x0+p,y0],[x0+p/2,y0+h]], [[x0+p/2,y0+h],[x0+p,y0],[x0+1.5*p,y0+h]] ])
      offset(r=rr) offset(delta=-(web/2 + rr)) polygon(t);
  }
}
// 在 zone (第 1 个子) 里挖格栅, 让开 keep (第 2 个子); 开运算去掉 < 2*s 的碎片
module lite_cut(a, b, p, web, s=1.6) offset(r=s) offset(r=-s) difference() {
  intersection() { children(0); isogrid(a, b, p, web); }
  children(1);
}
// Warren 桁架孔, 长向沿 x: 2D 落在 [0,lx]x[0,ly] (tri_truss 的长向是第二轴, 这里对调)
module truss_x(lx, ly, rim=3, web=2.4) multmatrix([[0,1,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]]) tri_truss(ly, lx, rim=rim, web=web);
KN_EARX = 5.8; KN_SLOT = 7.4;

// ---- 零件开关 ----
if      (part=="arm_deck")       arm_deck();
else if (part=="yaw_base")       yaw_base();
else if (part=="yaw_cap")        yaw_cap();
else if (part=="shoulder_r5")    shoulder_r5();
else if (part=="upper_r5")       upper_r5();
else if (part=="elbow_guard_r5") elbow_guard_r5();
else if (part=="pinion_e")       pinion_e();
else if (part=="gear24_r5")      gear24_r5();
else if (part=="pinion_r5")      pinion_r5();
else if (part=="fore_r5")        fore_r5();
else if (part=="wrist_r5")       wrist_r5();
else if (part=="hand_r5")        hand_r5();
else if (part=="jaw_r5")         jaw_r5();
else if (part=="pin_elbow")      axle_pin(AXP_LE);
else if (part=="pin_wrist")      axle_pin(AXP_LW);
else if (part=="byj_washer")     byj_washer();
else if (part=="nose_r5")        nose_r5();
