// RadBot r6 底盘 — 零件建模源码（从 chassis_v5/v5_parts.scad 按依赖抽出，2026-11-30）
// 共用的常量和工具模块在 ../arm/arm_parts.scad 里，这里 include 进来，不重复定义。
// 导出单件:  ../arm/scad -o out.stl -D 'part="beam_v5"' chassis_parts.scad
include <../arm/arm_parts.scad>

 ride = 70;

/* ---------- 沿用 v4 的几何 ---------- */
DL_X = 206; DL_Y = 108; DL_T = 6.0;  CAR_H = 70; PDS_W = 58.90; PDS_H = 26.98;   // PDS-GO 实测
STS_L = 45.2; STS_W = 24.7; STS_H = 35.0; MG90_W = 12.2; MG90_H = 22.5; M2_TAP = 1.7; M2_HEAD = 4.2;  HORN_D = 21.0; HORN_T_STS = 2.49;  STS_SHAFT = 11.5;

function P2(a, r) = [r*cos(a), 0, r*sin(a)]; MG996_W = 19.7; MG996_EAR = 49; L2_5 = 70; L3_5 = 32; MG996_EARZ = 26.5; MG90_EAR = 27.5; MG90_EARZ = 15.9; BRG_d = 30; BRG_W = 7; PIN5 = 6; RL5 = 30; SB5_R = 14; SB5_Y = 31; E5_Z1 = 12; E5_Z2 = 24; E5_B = 6; HORN90_TA = 2.32; W5_A = E5_M*(E5_Z1 + W5_Z2)/2; H90_TIP = 4.9 + 0.4; H90_LT = 36/2 - 4.9/2 + 0.5; H90_BOSS = 9.83; MG_NW = 5.4; MG_ND = 5; MG_OPEN = 6.5; UP_W0 = 0; UP_WIN = 22; UP_WT = 2; AXP_FL = 3.1; AXP_S = 14; AXP_C = 0.2; AXP_B = 14; WR6_RG = 0.15; WR6_RY = 9.1; WR6_RT = 3; WR6_X0 = -7; WR6_RD = 8; HD5_D = 50; HD5_T = 6; HD5_FT = 3; HD5_FL = 8; HC_X1 = 13.5; HC_XB = true; HC_XT = 3; HC_XW = 3.6; HC_LIP = 3;  GR_P = 6;  GR_N = 3;  GR_SX1 = 18; JW5_WB = 20; JW5_H = 34; JW5_T = 3; JW5_D = 10; JW5_TOP = -2;

/* --- 主动悬挂: STS3215 包裹式口袋挂在 deck 下 (deck 原 STS 座孔 2x2 30x20, x=±WB/2), 输出轴沿 -y, v4 lever 装盘上 ---
   车高 = 杠杆销高 + LEVER·sin(θ); 前后各一只, 独立 => 车高 + 俯仰调平; 横滚仍由 v4 交叉拉杆被动耦合. */
module sts_mount() {
  IL = STS_L + 2*FIT; IH = STS_H + 2*FIT; IW = STS_W + 2*FIT; F = 4;
  CXs = STS_L/2 - STS_SHAFT;                          // 本体中心 x (轴在 x=0)
  difference() {
    union() {
      translate([CXs, IH/2 - 2, 0]) slab(F) offset(r=R) offset(delta=-R) square([IL+2*WALL+16, IH+2*WALL], center=true);
      translate([CXs - IL/2 - WALL, -2 - WALL, F]) cube([IL+2*WALL, IH+2*WALL, IW+4]);
    }
    translate([CXs - IL/2, -2, F]) cube([IL, IH, IW+10]);                                // 口袋 (底开口, 从下塞)
    translate([0, -10, F + IW/2]) rotate([90,0,0]) cylinder(d=22, h=20, center=true);     // 输出凸台窗
    translate([0, 0, F+IW/2]) rotate([90,0,0]) cylinder(d=12, h=40, center=true);
    translate([CXs, IH/2 - 2, 0]) m2_grid(2,2, IL+2*WALL+6, 24, M2_CLEAR);   // 法兰 M2 x4 在口袋两端外 (原 30x20 有两孔落在法兰外, 2026-11-13 改)
    for (x=[-12,12]) translate([CXs + x, IH/2 - 2, F + IW + 2]) rotate([90,0,0]) cylinder(d=M2_CLEAR, h=IH+20, center=true);  // 托底 M2 横穿
    translate([CXs + IL/2 - 1, IH/2 - 8, F+4]) cube([10, 10, 10]);                        // 舵机线
    // r6.3: 背墙 (法向 y) 承舵机反扭的墙内剪力 => Warren 桁架; 法兰根部 3 + 托底横销上方留实心
    if (LITE6) translate([CXs - IL/2 + 1, IH - 2 + WALL/2, F]) rotate([90,0,0]) linear_extrude(WALL + 2, center=true) truss_x(IL - 2, IW, rim=3, web=2.6);
  }
} NR5_H = WALL + PDS_H + 2; AD5_T = 6;


/* ======================================================================
   r5 底盘 —— 臂以外的整车 (2026-11-13). 车体坐标 x 前 y 左 z 上, 地面 z=0, 车高档 CAR_H=70 (deck 底).
   v4 留下的三个洞, 这里补上:
   1) 转向轴要穿过轮心平面 (主销偏距 ≤8, OPTIONS_OFFROAD §0), 所以转向舵机只能在轮子正上方:
      steer_tower 从横梁肢端立起、悬臂伸到轮顶, MG90S 倒挂 (轴朝下); knuckle 吊在 MG90S 盘上, 内侧口袋装轮驱 MG996R.
   2) v4 beam 的横滚销孔沿梁长方向, 根本不穿过两片耳 (耳在 ±y). beam_v5 改成单块轴承座, 孔沿车体 x.
   3) STS 挪到 x=±STS5_X 杠杆朝外, 让横梁中心回到 ≈±100 (原孔位 ±95 + 杠杆 69 会把轴距撑到 330).
   ====================================================================== */
WHEEL5_D = 110; AXLE5_Z = WHEEL5_D/2;
STS5_X = 25; STS5_Y = 11;                           // STS 轴 x; 座 y 偏 = 让横滚轴落在车体中线
// 平行四边形悬挂 (2026-11-13 用户定车高 70~90): 杠杆 L=50 + 下方惰杆 (平行, 低 PH5) + 立块 carrier5 => 横梁平移不俯仰, 后倾恒 0.
//   90 mm: θ = -asin(20/50) = -23.6°, 横梁前后只挪 50(1-cos) = 4.2. 70 mm: θ=0, 车重压 susp_stop, STS 不出力.
LEV5_L = 50; PH5 = 16;                       // θ=0 时横梁中心 x = 100 (杠杆端销 → 立块横滚座 7..11 → 1 隙 → 轴承座 10 → 中心 3)
STS5_Z = CAR_H - (4 + (STS_W + 2*FIT)/2);           // STS 轴高 53.3 (sts_mount 倒挂)
BEAM5_Z = STS5_Z - 15;                              // 横梁底 (横滚销在梁底 +15)
BAR5 = 54;                                          // 横杆半长 = deck 半宽, 再往外是 30° 斜肢 (让开 Ø110 胎的扫掠圆)
PX5 = 75 + 45*cos(30); PY5 = 45*sin(30);           // 转向轴 (梁坐标) = v4 肢端, 轮距/轴距稳定性数字不变
TWR5_R = 72;                                        // 塔到转向轴: 立柱根部朝轮面在 y=+12, 72-12 = 60 > 胎 55 (66 时撞, clash_test.scad)
SW5 = sqrt(pow(WHEEL5_D/2, 2) + pow(12.5, 2));        // 轮 (胎宽 25) 绕转向轴的扫掠半径 56.4
TY5 = PY5 - TWR5_R;                                 // 塔座 y (梁坐标, 朝车体中心)
KN5_YF = 1 + 2.27 - 5.41 - 0.5;                     // knuckle: MG996R 壳体轴侧面 y (盘嵌进轮毂凸台窝, 盘面 y=+3.27, 盘+柱高 5.41, 隙 0.5)
KT5_Z = 62;                                         // knuckle 顶板顶面离轮轴 (胎顶 55 + 3 隙 + 板 4)
SEAT5 = 26;                                         // 梁上塔座高 (r6: = 箱形斜肢高)
TWR5_H0 = (AXLE5_Z - BEAM5_Z - SEAT5) + KT5_Z + MG90_UP + (MG90_H - MG90_EARZ) - 4;   // 塔臂板底 (塔坐标)
NX5 = DL_X/2 - 4 - PDS_W/2;                         // 探头中心 x (同 assembly_r5)
LIPO5 = [-42.5, -DL_Y/2 + 2 + 16.5];  PB5 = [-33, DL_Y/2 - 2 - 62.53/2];  /* r7.2: -47.5 → -33, 原来压进 rtk_mast (x ≤ -81); PCA9685 挪到充电宝顶上 */   // 电池槽中心: LiPo 右后纵放 / 充电宝左后
MZ5 = [-38, LIPO5[1]]; MZ5_IN = 10;                 // 夹层中心 (避开 nose 耳), 铜柱内缩 10

// ---- 1. 底板 deck_v5: 探头前置 (nose_r5 M2 x4)、电池后移、STS 座新孔、硬限位、桅杆、夹层 ----
DK_LIP = 10; DK_LIPW = 2.4;   // r7: 1.6 -> 2.4 (往外长 DK_OUT, 电池余量不变)
DK_P = 22; DK_WEB = 3; DK_RIM = 6;                 // 格栅边长 / 肋宽 / 实心边带 (r6.3: 26 / 3 / 5; r7 = arm_deck 配方)
DK_LIPWIN = true;  DK_WINH = 4;                     // r7: 束带窗 (翻边连续) / 窗高
DK_OUT = 0.8; DK_TAPER = true;                      // r7: 长边外扩 / 翻边断头做 45° 斜收 (不再直角断开)
                         // r6.3 deck 顶面周边翻边 (高 10 宽 1.6 = 电池外沿到板边的全部余量), 让开 nose / 桅杆 / 束带
module deck_keepers() for (b=[[LIPO5[0], LIPO5[1], 105, 33], [PB5[0], PB5[1], 90.92, 62.53]])     // 四角挡边 (高 4)
  translate([b[0], b[1], DL_T]) difference() {
    translate([0,0,2]) cube([b[2]+4, b[3]+4, 4], center=true);
    cube([b[2]+0.8, b[3]+0.8, 10], center=true);
    cube([b[2]-20, b[3]+10, 10], center=true); cube([b[2]+10, b[3]-16, 10], center=true);
  }
module deck_outline() offset(r=R) offset(delta=-R) square([DL_X, DL_Y + 2*DK_OUT], center=true);   // r7: 长边外扩 DK_OUT (翻边加厚往外长, 电池位不动)
module deck_v5() {
  difference() {
    union() {
      slab(DL_T) deck_outline();
      deck_keepers();
      if (LITE6) translate([0,0,DL_T - 0.01]) linear_extrude(DK_LIP + 0.01) difference() {   // 翻边: 板离中性轴最远处加料 (I ∝ h³)
        deck_outline(); offset(delta=-DK_LIPW) deck_outline();
        translate([NX5, 0]) square([PDS_W + 2*FIT + 2*WALL + 2, 200], center=true);             // nose_r5 (含导轨) 占位
        translate([-DL_X/2 + 10, 0]) square([30, 40], center=true);                               // 桅杆脚
        if (!DK_LIPWIN) for (b=[[LIPO5[0], -1, 105], [PB5[0], 1, 90.92]], k=[-1,1]) translate([b[0] + k*b[2]/4, b[1]*DL_Y/2]) square([24, 10], center=true);   // 束带绕板边处开口
      }
    }
    deck_v5_holes();
    // r7 (2026-11-21, 用户实物): 翻边不再断开 => 束带从翻边根部的窗口穿过 (窗顶是 24 mm 桥), 翻边上半截连续成梁
    if (LITE6 && DK_LIPWIN) for (b=[[LIPO5[0], -1, 105], [PB5[0], 1, 90.92]], k=[-1,1])
      translate([b[0] + k*b[2]/4, b[1]*(DL_Y/2 - DK_LIPW/2), DL_T + DK_WINH/2 - 0.5]) cube([24, DK_LIPW + 2, DK_WINH + 1], center=true);
    if (LITE6 && DK_TAPER) {                                                                    // 翻边断头 45° 斜收: 应力不在断口集中, 也不留直角悬臂片
      HW = (PDS_W + 2*FIT + 2*WALL + 2)/2;
      for (s=[-1,1]) translate([NX5 - HW, s*(DL_Y/2 + DK_OUT), DL_T]) rotate([90,0,0])
        linear_extrude(2*DK_LIPW + 2, center=true) polygon([[0.01, -0.01], [-DK_LIP - 0.5, DK_LIP + 0.5], [1, DK_LIP + 0.5], [1, -0.01]]);
      for (s=[-1,1]) translate([-DL_X/2, s*20, DL_T]) rotate([90,0,90])
        linear_extrude(2*DK_LIPW + 2, center=true) polygon([[0, -0.01], [s*(DK_LIP + 0.5), DK_LIP + 0.5], [-s, DK_LIP + 0.5], [-s, -0.01]]);
    }
    if (LITE6) translate([0,0,-1]) linear_extrude(DL_T + 1.01) lite_cut(DL_X, DL_Y, DK_P, DK_WEB) {
      offset(delta=-DK_RIM) deck_outline();
      union() { offset(r=4.5) projection() deck_v5_holes(); offset(r=1.5) projection() deck_keepers();
                translate([-DL_X/2 + 10, 0]) square([30, 40], center=true); }
    }
  }
}
module deck_v5_holes() {
  CXs = STS_L/2 - STS_SHAFT; IL = STS_L + 2*FIT; IH = STS_H + 2*FIT;
  {
    for (b=[[LIPO5[0], LIPO5[1], 105], [PB5[0], PB5[1], 90.92]], k=[-1,1])          // 束带槽
      translate([b[0]+k*b[2]/4, b[1], 0]) cube([3, 22, 20], center=true);
    // nose_r5 耳孔 (nose 本地 → 车体: x = NX5 + y_l, y = -x_l)
    for (s=[-1,1], d=[-6,6]) translate([NX5 - (PDS_W/2+FIT) - WALL - 6, -(s*((PDS_L+2*FIT)/2 - 12) + d), 0]) cylinder(d=M2_TAP, h=20, center=true);
    // STS 座 (sts_mount 法兰孔) + 硬限位 (susp_stop), 后轴 = 前轴绕 z 转 180
    for (r=[0,180]) rotate([0,0,r]) {
      translate([STS5_X + CXs, STS5_Y + IH/2 - 2, 0]) m2_grid(2,2, IL+2*WALL+6, 24, M2_TAP);
      for (x=[28, 52]) translate([STS5_X + x, STS5_Y - 9.5, 0]) cylinder(d=M2_TAP, h=20, center=true);
      for (x=[-8, 8]) translate([STS5_X + x, -12, 0]) cylinder(d=M2_TAP, h=20, center=true);          // idler_mount
    }
    translate([MZ5[0], MZ5[1], 0]) m2_grid(2,2, 140-2*MZ5_IN, 27, M2_TAP);           // 夹层铜柱 25
    translate([-DL_X/2 + 10, 0, 0]) m2_grid(1,2, 1, 28, M2_TAP);                    // RTK 桅杆 (r6 收分管)
    // 减重: 签名槽, 只开在没有重件的前中段 (r6.3 由格栅取代)
    if (!LITE6) for (j=[-1,1]) translate([12, j*28, -1]) linear_extrude(10) rotate(90) slot(14, 8);
  }
}

// ---- 2. 夹层 mezz_v5: v4 mezz 铜柱内缩 6 → 10 (前铜柱让开 nose 耳) ----
module mezz_v5() {
  module holes() { m2_grid(2,2, 140-2*MZ5_IN, 27, M2_CLEAR);
    for (i=[-2:2], j=[-1:1]) translate([i*25, j*18, 0]) cylinder(d=M2_CLEAR, h=20, center=true); }
  difference() {
    slab(2.5) offset(r=R) offset(delta=-R) square([140, 48], center=true);
    holes();
    if (!LITE6) for (i=[-1,1]) translate([i*34, 0, -1]) linear_extrude(10) slot(30, 8);
    // r6.3: 只托两块 S3 (≈20 g), 格栅开在 15 孔安装网格之间, 每孔留 Ø8 实心
    if (LITE6) translate([0,0,-1]) linear_extrude(5) lite_cut(150, 60, 20, 2.6, s=1.2) {
      offset(delta=-3.5) square([140, 48], center=true); offset(r=3) projection() holes(); }
  }
}

// ---- 3. 杠杆 lever_v5: = v4 lever, 端头改成横穿孔 Ø1.7 (沿厚度, 平行四边形铰点; M2x12 从立块一侧拧进) ----
module lever_v5() {
  T = 6;
  difference() {
    union() { hull() { cylinder(d=HORN_D+6, h=T); translate([50,0,0]) cylinder(d=12, h=T); } cylinder(d=HORN_D+6, h=T+2); }
    translate([0,0,-1]) cylinder(d=6, h=40);
    horn_seat(HORN_T_STS);
    translate([LEV5_L,0,0]) cylinder(d=M2_TAP, h=40, center=true);
    // r6.3: STS 推杠杆是板内弯曲 (盘根 M ≈ 38 N × 36 = 1.4 N·m, 实心 2 MPa) => 中段 Warren 桁架, 弦 3 / 腹杆 2.6
    if (LITE6) translate([0,0,-1]) linear_extrude(T + 2) intersection() {
      offset(delta=-3) hull() { circle(d=HORN_D+6); translate([50,0]) circle(d=12); }
      translate([HORN_D/2 + 6, -12]) truss_x(44 - HORN_D/2 - 6, 24, rim=0.01, web=2.6);
    }
  }
}

// ---- 3b. 惰杆 idler5 (x2): 与杠杆等长平行, 两端 Ø2.3 (转在螺杆上) ----
module idler5() difference() {
  hull() { cylinder(d=10, h=6); translate([LEV5_L,0,0]) cylinder(d=10, h=6); }
  for (x=[0, LEV5_L]) translate([x,0,0]) cylinder(d=M2_CLEAR, h=20, center=true);
  translate([LEV5_L/2, 0, -1]) linear_extrude(10) slot(14, 4);
}
// ---- 3c. 惰杆座 idler_mount (x2): 挂 deck 底, 舌片下伸到 STS 轴下 PH5, M2 横穿自攻. 本件 z 朝下为正 (装配 mirror), y = 车体 y ----
module idler_mount() difference() {
  union() {
    translate([0, -12, 0]) slab(3) offset(r=2) offset(delta=-2) square([26, 10], center=true);
    translate([0, -14.5, 0]) rotate([90,0,0]) linear_extrude(4, center=true)
      hull() { translate([-6, 0]) square([12, 1]); translate([0, CAR_H - STS5_Z + PH5]) circle(d=10); }
  }
  for (x=[-8, 8]) translate([x, -12, 0]) cylinder(d=M2_CLEAR, h=20, center=true);
  translate([0, -14.5, CAR_H - STS5_Z + PH5]) rotate([90,0,0]) cylinder(d=M2_TAP, h=10, center=true);
}
// ---- 3d. 立块 carrier5 (x2): 平行四边形连杆 + 横滚座. 原点 = 杠杆端销, y = 车体 y (横滚轴 y=0).
//      板 (y -5.5..-1.5) 外贴杠杆、内贴惰杆; x 7..11 横滚座 (M2 沿 x 自攻, 横梁轴承座转在螺杆上) ----
module carrier5() difference() {
  union() {
    translate([0, -1.5, 0]) rotate([90,0,0]) linear_extrude(4)
      hull() { circle(d=10); translate([0, -PH5]) circle(d=10); translate([7, -6]) square([4, 12]); }
    translate([7, -5.5, -6]) cube([4, 11, 12]);
  }
  translate([0, 0, 0]) rotate([90,0,0]) cylinder(d=M2_CLEAR, h=30, center=true);           // 杠杆销 (拧进杠杆)
  translate([0, 0, -PH5]) rotate([90,0,0]) cylinder(d=M2_TAP, h=30, center=true);          // 惰杆销 (拧进立块)
  translate([9, 0, 0]) rotate([0,90,0]) cylinder(d=M2_TAP, h=10, center=true);             // 横滚销
}

// ---- 4. 横梁 beam_v5 (x2, 后梁 = 同件转 180): 横杆 ±54 + 30° 斜肢 + 横肢到塔座; 中心轴承座孔沿梁坐标 y (= 车体 x) ----
module beam_v5() {      // r6 (2026-11-14): 主杆加高 16 + 三角镂空; 斜肢 = 空心箱 (Ø14 hull, 高 26, 壁 2.5); 塔座 = 空心箱带螺丝柱
  BW = 14; BH = 16; LH = SEAT5; LW = 14; LT = 2.5; K = [BAR5 + (-TY5)*tan(30), TY5];
  module limb(a, b, d, h, z0=0) hull() { translate([a[0], a[1], z0]) cylinder(d=d, h=h); translate([b[0], b[1], z0]) cylinder(d=d, h=h); }
  difference() {
    union() {
      translate([0,0,BH/2]) cube([2*BAR5, BW, BH], center=true);
      for (s=[-1,1]) {
        difference() { union() { limb([s*BAR5, 0], [s*K[0], K[1]], LW, LH); limb([s*K[0], K[1]], [s*PX5, TY5], LW, LH); }
          translate([s*PX5, PY5, -1]) cylinder(r=SW5 + 1.2, h=LH + 2, $fn=180); }                             // 让开轮扫掠 (肢加高后 45° 转向时碰)
        translate([s*PX5, TY5, 0]) linear_extrude(SEAT5) offset(r=R) offset(delta=-R) square([26, 24], center=true);   // 塔座
      }
      translate([0, -8, 0]) slab(20) offset(r=2) offset(delta=-2) square([12, 10], center=true);             // 横滚轴承座 (销高不变; r6.1 落到梁底, 打印不悬空)
      // r6.1: 曲柄座 (Ø16x4) 拆成垫片 crank_spacer, 梁底才是平的 (原来整根梁底悬空 4 mm 打印)
    }
    for (s=[-1,1]) {                                                                                        // 箱内腔
      difference() {
        union() { limb([s*BAR5, 0], [s*K[0], K[1]], LW - 2*LT, LH - 2*LT, LT); limb([s*K[0], K[1]], [s*PX5, TY5], LW - 2*LT, LH - 2*LT, LT);
                  translate([s*PX5, TY5, LT]) linear_extrude(SEAT5 - 2*LT) square([26 - 2*LT, 24 - 2*LT], center=true); }
        translate([s*PX5, TY5, 0]) for (i=[-1,1], j=[-1,1]) translate([i*7, j*7, 0]) cylinder(d=6.5, h=SEAT5);   // 螺丝柱
        translate([s*PX5, PY5, -1]) cylinder(r=SW5 + 1.2 + LT, h=LH + 2, $fn=180);                          // 削过的地方壁厚不变
        translate([s > 0 ? BAR5 - 100 : -BAR5, -BW, -1]) cube([100, 2*BW, LH + 2]);                                     // 腔不进主杆
      }
      translate([s*PX5, TY5, 0]) m2_grid(2,2, 14, 14, M2_TAP);
      // r6.1: 主杆不镂空 (平放打印时孔是水平的, 孔顶要架 20 mm 桥会垂; 主杆是冲击下最吃力的截面 9.5 MPa, 实心更好)
    }
    translate([0, 0, 15]) rotate([90,0,0]) cylinder(d=M2_CLEAR, h=40, center=true);                          // 横滚销
    translate([0,0,-5]) m2_grid(2,1, 10, 0.001, M2_TAP);   // 曲柄垫片 + 曲柄的 M2 拧进梁
  }
}

// ---- 5. 转向塔 steer_tower (x4, 同一件): 座 → 30° 收分立柱 → 悬臂到轮顶, MG90S 倒挂 (耳压臂板上面) ----
//      本件原点 = 塔座顶面中心, +y 指向转向轴 (距 TWR5_R), z 上
// r6.1 (2026-11-15): 盒形 -> C 形槽: 一片 6 mm 三角镂空腹板 (x=-12..-6) + 上下翼缘 / 后封板 / 斜撑 / 头部隔板, 全在腹板一侧.
//   打印腹板贴床: 三角孔竖直穿, 翼缘全是竖墙, 没有跨空腔的"屋顶" (盒形侧放时那片顶墙会下垂). 衬套拆成 kp_bush 竖着打 (孔才圆).
module steer_tower() {
  AX = AXLE5_Z - BEAM5_Z - SEAT5; R0 = TWR5_R; WX = 12; WT = 6; T = 2;
  ZB = KP_SZ0 + AX + 1.5;  ZM = KPD_Z0 + AX - 1;  ZE0 = EARP_Z0 + AX; ZT = EARP_Z1 + AX;
  YD = R0 - (KPD_D/2 + 1.5);  BX = MG90_L/2 - MG90_SHAFT;
  prof = [[-12,0],[12,0],[12,4],[21,ZB],[R0+12,ZB],[R0+12,ZM],[YD,ZM],[YD,ZT],[-12,ZT]];
  difference() {
    union() {
      linear_extrude(4) offset(r=R) offset(delta=-R) square([24, 24], center=true);                       // 脚板 (宽 = 腹板外面, 打印时不顶起腹板)
      translate([-WX, 0, 0]) rotate([90,0,90]) linear_extrude(WT) polygon(prof);                           // 腹板 (板内受弯)
      translate([-WX, -12, 0]) cube([2*WX, T, ZT]);                                                      // 后封板
      hull() { translate([-WX, 12 - 2.5, 0]) cube([2*WX, 2.5, 4]); translate([-WX, 21 - 2.5, ZB]) cube([2*WX, 2.5, 2.5]); }   // 斜撑板
      translate([-WX, 18, ZB]) cube([2*WX, R0 + 12 - 18, 2.5]);                                         // 下翼缘
      translate([-WX, 18, ZM - 2.5]) cube([2*WX, R0 + 12 - 18, 2.5]);                                   // 中隔板 = 轴套上挡
      translate([-WX, -12, ZE0]) cube([2*WX, R0 + 20 + 12, 4]);                                          // 上翼缘 = 耳板
      translate([0, R0, ZB]) linear_extrude(ZM - ZB) offset(r=1) offset(delta=-1) square([2*WX, 24], center=true);   // 轴套座
      translate([-WX, YD - 2, ZM - 2.5]) cube([2*WX, 2, ZE0 - ZM + 2.5]);                                  // 头部立筋: 耳板悬臂下的支撑 (在转接盘扫掠 r22.5 外)
    }
    translate([0, R0, KP_SZ0 + AX - 1]) linear_extrude(KB_L + 1) offset(delta=0.15) kp_hex();   // 轴套六角座 (平边朝 ±x: 侧放时顶上是 11 mm 短桥)
    translate([0, R0, 0]) cylinder(d=KP_D + 1, h=200);                                                 // 主销穿过中隔板
    translate([-WX - 1, R0, KP_SZ0 + AX + KB_L/2]) rotate([0,90,0]) cylinder(d=M2_CLEAR, h=WT + 2);   // 轴套锁销 M2 (从腹板外侧)
    m2_grid(2,2, 14, 14, M2_CLEAR);
    translate([0, 0, ZE0 - 1]) m2_grid(2,2, 14, 14, 5);
    translate([0, R0 - BX, ZE0]) cube([MG90_W + 2*FIT, MG90_L + 2*FIT, 20], center=true);
    for (k=[-1,1]) translate([0, R0 - BX + k*MG90_EAR/2, ZE0]) cylinder(d=M2_TAP, h=20, center=true);
    translate([0, R0 - BX - MG90_L/2 - 4, ZE0]) cylinder(d=5, h=20, center=true);
    translate([-WX - 1, 0, 0]) {                                                                        // 腹板三角镂空 (竖直贯穿)
      multmatrix([[0,0,1,0],[1,0,0,-10],[0,1,0,4],[0,0,0,1]]) linear_extrude(WT + 2) tri_truss(22, ZE0 - 4, 3.5, 3, ratio=1);
      multmatrix([[0,0,1,0],[1,0,0,21],[0,1,0,ZB + 2.5],[0,0,0,1]]) linear_extrude(WT + 2) tri_truss(YD - 21 - 1, ZE0 - ZB - 2.5, 3.5, 3, ratio=1);
    }
  }
}
module kp_hex() rotate(30) circle(d=20/cos(30), $fn=6);        // 六角 对边 20, 平边朝 ±x
// 轴套 kp_bush: 竖着打 (孔圆, 层垂直于轴: 只受径向压, 不怕层间); 六角止转, 顶住中隔板, M2 横销防掉
KB_CLR = 0.8;   // 轴套孔径余量 (原 0.4 太紧)
module kp_bush() {
  H = KB_L;
  difference() {
    linear_extrude(H) kp_hex();
    translate([0,0,-1]) cylinder(d=KP_D + KB_CLR, h=H + 2, $fn=64);   // 2026-11-18 用户: 轴孔做大 (0.4 -> 0.8)
    translate([0,0,-0.01]) cylinder(d1=KP_D + 3.6, d2=KP_D + KB_CLR, h=1.6, $fn=64);   // 让主销根部倒角
    translate([-12, 0, H/2]) rotate([0,90,0]) cylinder(d=M2_TAP, h=4.5);            // 锁销 (只进壁, 不进孔)
  }
}
KN_LIP = 3; KN_RIM = 5; KN_WEB = 4; KN_TRUSS = true;  // 2026-11-14: 加筋板(危险截面)外翻边 3 + 弦 5 + 腹杆 4 => 比同外形实心强 1.16x, 每克强 1.24x (prototype/PROTOTYPE_knuckle_section.py B5); 舱侧壁不翻边
KN_TOP = 4;                                           // 顶板 58..66 实心 (r6: 顶面 = 主销推力面)
// ---- r6 主销 (2026-11-14): 转向轴仍过轮心 (360°), 塔头立式衬套双支点, MG90S 经一字盘 + 转接盘只给扭矩 ----
KP_D = 14; KP_L = 16; KP_GAP = 0.3;
KP_Z0 = KT5_Z + KN_TOP;                               // 转向节顶面 = 推力面 (66)
KP_SZ0 = KP_Z0 + KP_GAP; KP_SZ1 = KP_SZ0 + KP_L;     // 衬套 (塔头) 66.3..82.3
// HORN90_T / HORN90_TA 挪到 E5_ 常量旁 (r6.6: 顶层表达式要先定义)
KPD_D = 42; KPD_BORE = 5; KPD_T = KPD_BORE + 2.04 + HORN90_T;
KPD_Z0 = KP_SZ1 + KP_GAP;                             // 转接盘底 82.6
KB_L = KPD_Z0 - 3.5 - KP_SZ0;                        // 轴套长 12.8 (顶住中隔板 2.5, 再上 1 mm 是转接盘)
KP_TOP = KPD_Z0 + KPD_BORE;                           // 主销顶 87.6
HF_Z = KPD_Z0 + KPD_T - HORN90_T;                     // 盘窝底 89.64
MG90_FACE = HF_Z + MG90_UP;                           // MG90S 壳体轴侧面 95.64
EARP_Z1 = MG90_FACE + (MG90_H - MG90_EARZ); EARP_Z0 = EARP_Z1 - 4;   // 塔头耳板
// 主销 kingpin (r6.1, 2026-11-15): 单独打印, 平躺 (一侧平面贴床, 层沿轴 => 弯曲沿层内); 下端 8 mm 插进转向节顶板 D 形孔, M2 横销锁死.
//   原来和转向节一体, 侧放打印时轴悬空 9 mm 下垂 (用户实测). 本地 z=0 = 转向节顶面 (推力面), 向下伸 KP_SOCK 进顶板.
KP_SOCK = 8; KP_FLAT = 5.5;                           // 插进顶板深度 / D 平面离轴心 (= 顶端双平面)
module kingpin() {
  H = KP_TOP - KP_Z0;
  difference() {
    intersection() {
      translate([0, 0, -KP_SOCK]) cylinder(d=KP_D, h=H + KP_SOCK);
      translate([-KP_D, -KP_FLAT, -KP_SOCK - 1]) cube([2*KP_D, KP_D + KP_FLAT, H + KP_SOCK + 2]);                // 一侧通长平面 (贴床 + 插座止转)
      union() { translate([0, 0, -KP_SOCK - 1]) cylinder(d=KP_D + 1, h=H + KP_SOCK - KPD_BORE + 1);
                translate([-KP_D, -KP_FLAT, -KP_SOCK - 1]) cube([2*KP_D, 2*KP_FLAT, H + KP_SOCK + 2]); }        // 顶 5 mm 双平面 (套转接盘)
    }
    translate([0, 0, -KP_SOCK/2]) rotate([0,90,0]) cylinder(d=M2_TAP, h=KP_D + 2, center=true);                 // 锁顶板横销 M2x20 (沿 x)
    translate([0, 0, H - KPD_BORE/2]) rotate([90,0,0]) cylinder(d=M2_TAP, h=KP_D + 2, center=true);            // 转接盘横销 (沿 y)
  }
}
module kingpin_socket() {                             // 顶板 D 形孔; 竖板贴床打印时孔轴水平, +y 朝上 => 上方做尖顶, 不桥接
  r = KP_D/2 + 0.15;
  translate([0, 0, KP_Z0 - KP_SOCK - 1]) linear_extrude(KP_SOCK + 2) intersection() {
    hull() { circle(r=r); translate([0, r*1.414]) square(0.01, center=true); }
    translate([-KP_D, -KP_FLAT - 0.15]) square([2*KP_D, 2*KP_D]);
  }
  translate([-XO_KN - 1, 0, KP_Z0 - KP_SOCK/2]) rotate([0,90,0]) cylinder(d=M2_CLEAR, h=XO_KN + 1);              // 横销孔 (从 -x 侧面拧 M2x20)
  translate([-XO_KN - 1, 0, KP_Z0 - KP_SOCK/2]) rotate([0,90,0]) cylinder(d=M2_HEAD + 0.4, h=3);                 // 沉头
}
module tri_cols(a, b, cols, rim, web) for (k=[0:cols-1]) translate([k*a/cols, 0]) tri_truss(a/cols, b, rim, web, ratio=2);   // 分几列, 让斜杆 >=45° (打印不悬空)
// 转接盘 kp_disc: 底 = 双平面孔套主销, 顶 = Sesame 一字盘 (双向) 窝, 臂孔 M2 x2 拧盘; 盘中心螺丝不用 (舵机锁在耳板上, 盘出不来)
module kp_disc() {
  HUB = 7.61 + 0.4; TIP = 4.9 + 0.4; LT = 36/2 - 4.9/2 + 0.5; HOLE2 = 11.43; BOSS = 9.83;   // +0.5: 2026-11-17 用户要求槽南北长 +1 mm (36.4 -> 37.4). 2026-11-15 用户实测 MG90S 一字盘: 全长 36, 凸台 7.61 宽 x 9.83 长 x 3.44 厚; 端宽 4.9 / 臂厚 2.32 / 孔位沿用 Sesame (未测)
  difference() {
    cylinder(d=KPD_D, h=KPD_T, $fn=96);
    translate([0,0,-0.01]) intersection() { cylinder(d=KP_D + 0.4, h=KPD_BORE + 0.01); translate([-KP_D, -5.5 - 0.2, 0]) cube([2*KP_D, 11.4, 20]); }
    translate([0,0,KPD_T - HORN90_T]) linear_extrude(10) intersection() { hull() { circle(d=HUB); for (k=[-1,1]) translate([k*LT, 0]) circle(d=TIP); } square([BOSS + 0.4, 20], center=true); }
    translate([0,0,KPD_T - HORN90_TA]) linear_extrude(10) hull() { circle(d=HUB); for (k=[-1,1]) translate([k*LT, 0]) circle(d=TIP); }
    for (k=[-1,1]) translate([k*HOLE2, 0, KPD_T - 8]) cylinder(d=M2_TAP, h=10, $fn=16);              // 盘臂孔
    translate([0,0,KPD_BORE/2]) rotate([90,0,0]) { cylinder(d=M2_CLEAR, h=KPD_D + 2, center=true, $fn=16); for (k=[-1,1]) translate([0,0,k*(KPD_D/2 - 1)]) cylinder(d=M2_HEAD + 0.4, h=4, center=true, $fn=20); }   // 横销 M2x20 x2 (扭矩靠双平面, 销只管不掉)
    cylinder(d=3, h=30, center=true);
    for (a=[45:90:359]) rotate(a) translate([13.5, 0, -1]) cylinder(d=8, h=KPD_T - HORN90_TA, $fn=32);   // 减重 (避开盘臂和横销)
  }
} KN_SLOT = 7.4;   // 耳螺钉 x (MG996R 耳孔 ±5, Ø4.5 => M2 偏到 5.8 仍在孔内, 给出线槽留 1.3 壁) / 出线槽宽
XO_KN = (MG996_W + 2*FIT)/2 + 3 + KN_LIP;            // 转向节外表面 x (侧壁 3 + 翻边)
KN_GY = -15;                                          // 加筋板前缘 y (再往前到胎 |y|<12.5)
module knuckle() {
  BL = MG996_L + 2*FIT; BW = MG996_W + 2*FIT; T = 3;
  TW = T + KN_LIP; XO = BW/2 + TW;                  // 侧壁总厚 (壁 3 + 外翻边) / 外表面 x
  CZ = MG996_L/2 - MG996_SHAFT;                     // 壳体中心 z (轴在 z=0)
  YF = KN5_YF;                                      // 壳体轴侧面
  YB = YF - (MG996_H - 6) - FIT;                    // 壳体底
  YE = YB + MG996_EARZ;                             // 耳底面 = 口袋口 (胎内侧 -12.5, 留 3)
  ZB = CZ - BL/2 - T; ZP = CZ + BL/2 + T;
  EO = (CZ + MG996_EAR/2 + 4) - ZP;                                                                   // 耳座伸出口袋端壁的长度
  difference() {
    union() {
      translate([-BW/2 - T, YB - T, ZB]) cube([BW + 2*T, YE - YB + T, BL + 2*T]);                     // 口袋
      translate([-KN_EARX - 2.7, YE - 4, CZ - MG996_EAR/2 - 4]) cube([2*KN_EARX + 5.4, 4, MG996_EAR + 8]);   // 耳座 (上下各两颗 M2, 对准耳上两孔 x=±KN_EARX)
      for (k=[-1,1]) hull() { translate([-KN_EARX - 2.7, YE - 4, k > 0 ? ZP - 0.01 : ZB - EO]) cube([2*KN_EARX + 5.4, 4, EO + 0.01]);
                              translate([-KN_EARX - 2.7, YE - 4 - EO - 1, k > 0 ? ZP - 0.01 : ZB - 0.01]) cube([2*KN_EARX + 5.4, 0.01, 0.02]); }   // 耳座下 45° 托 (竖板贴床时不悬空)
      translate([-XO, YB - T - 4, ZB]) cube([2*XO, 4, KT5_Z - ZB]);                                     // 竖板
      translate([0, 0, KT5_Z - 4]) linear_extrude(4 + KN_TOP) offset(r=R) offset(delta=-R) hull() {      // 顶板 (宽到侧壁外面); 盘面 KT5_Z 以上再起 KN_TOP, 舵盘落进十字窝
        circle(d=26); translate([-XO, YB - T - 4]) square([2*XO, 4]); }
      for (sx=[-1,1]) translate([sx > 0 ? BW/2 : -XO, YB - T - 4, CZ + BL/2]) cube([TW, KN_GY - (YB - T - 4), KT5_Z - 2 - (CZ + BL/2)]);   // 侧加筋板: 舱顶到顶板, 把 C 形弯矩变成板内受力
    }
    translate([-BW/2, YB, CZ - BL/2]) cube([BW, 60, BL]);                                            // 口袋 (朝轮开口)
    for (k=[-1,1], sx=[-1,1]) translate([sx*KN_EARX, YE, CZ + k*MG996_EAR/2]) rotate([90,0,0]) cylinder(d=M2_TAP, h=12, center=true);
    kingpin_socket();                                                                                // 主销插座 (主销单独打印, 见 kingpin)
    translate([-KN_SLOT/2, YB - 0.5, ZB - EO - 1]) cube([KN_SLOT, YE - YB + 10, EO + T + 2]);             // 出线槽: MG996R 线和输出轴在同一头 (下端, z<0), 槽沿插入方向开通, 线从底壁向下出.
                                                                                                     //   2026-11-15 实物: 原槽开在上端 => 舵机只能倒插, 轴跑到上面. 槽在两颗耳螺钉之间.
    if (KN_TRUSS) translate([-XO, YB + 0.01, ZB]) rotate([90,0,0]) linear_extrude(T + 4 + 0.02) tri_truss(2*XO, KT5_Z - 4 - ZB, KN_RIM - 1, KN_WEB);   // 竖板+底壁 三角镂空
    if (KN_TRUSS) for (sx=[-1,1]) translate([sx*(BW/2 + T/2), 0, 0])                                    // 舱侧壁三角镂空: 竖板贴床打印 => 孔边全是竖直或 >=45°, 无悬空桥
      multmatrix([[0,0,1,-(T+0.02)/2],[0,1,0,YB - T],[1,0,0,ZB],[0,0,0,1]]) linear_extrude(T + 0.02) tri_cols(ZP - ZB, YE - (YB - T), 3, 3.5, 2.8);
    // 侧加筋板 (危险截面) 不镂空: 分列后孔太小不值, 实心最强
  }
}

// ---- 7. 轮毂 wheel_hub (x4): = v4 hub (Ø102, 六辐, MG996R 盘 4 孔) ----
module wheel_hub() {
  OD = WHEEL5_D - 8; W = 22; T = 3;
  difference() {
    union() {
      cylinder(d=OD, h=T); cylinder(d=HORN_D+10, h=10);
      for (a=[0:60:359]) rotate([0,0,a]) translate([0,-3,0]) cube([OD/2-2, 6, T+3]);
      translate([0,0,T]) difference() { cylinder(d=OD, h=W-T); cylinder(d=OD-5, h=W); }
    }
    translate([0,0,-1]) cylinder(d=6, h=40);
    translate([0,0,10]) mirror([0,0,1]) horn_seat(HORN_T_BIG);                     // 盘窝开在轮毂凸台顶 (朝舵机)
  }
}

// ---- 8b. 火星轮备选 mars_wheel (x4, 一体, 替 wheel_hub + tire): 2026-11-13 ----
//   包络 = 原胎 Ø110×25, 装法同 tire (translate([0,12.5,0]) rotate([90,0,0])), 盘窝/中心孔位置同 wheel_hub => 不碰任何件.
//   火星约束: 夜间 -120°C 橡胶/TPU 变玻璃 => 不用胎, 缓冲改由 6 根螺旋辐条弹性给 (Curiosity 用钛弹簧辐条同理);
//   沙地牵引靠 24 道人字抓地齿 (高 3, 夹角 2x30°); 无侧板开辐 => 沙土不积; 轮缘薄壁 2.
//   实飞材料映射: 轮缘/齿 Al 7075 机加, 辐条 Ti-6Al-4V; 本件 PLA 只做形状/牵引试验.
module mars_wheel() {
  W = 25; RO = WHEEL5_D/2 - 3; RI = RO - 2; G = 3;      // 轮缘外 52 / 内 50, 齿高 3
  HUB = HORN_D + 10; HZ = 11.5;                          // 凸台 Ø31, 顶面 = 原 wheel_hub 盘窝面
  tw = (W/2) * tan(30) / RO * 180 / PI;                  // 半宽上 30° 斜齿对应的扭角
  spoke = [for (t=[0:0.05:1]) [ (HUB/2 - 1 + t*(RI + 1 - HUB/2 + 1)) * cos(t*70), (HUB/2 - 1 + t*(RI + 1 - HUB/2 + 1)) * sin(t*70) ]];
  difference() {
    union() {
      difference() { cylinder(r=RO, h=W, $fn=120); translate([0,0,-1]) cylinder(r=RI, h=W+2, $fn=120); }     // 轮缘
      for (i=[0:23]) rotate(i*15) {                                                                           // 人字齿
        linear_extrude(W/2, twist= tw, slices=8) translate([RO - 0.5, -1]) square([G + 0.5, 2]);
        translate([0,0,W]) mirror([0,0,1]) linear_extrude(W/2, twist= tw, slices=8) translate([RO - 0.5, -1]) square([G + 0.5, 2]);
      }
      cylinder(d=HUB, h=HZ);                                                                                  // 凸台
      for (k=[0:5]) rotate(k*60) linear_extrude(HZ - 3)                                                       // 螺旋辐条
        for (j=[0:len(spoke)-2]) hull() { translate(spoke[j]) circle(d=2.4, $fn=12); translate(spoke[j+1]) circle(d=2.4, $fn=12); }
    }
    translate([0,0,-1]) cylinder(d=6, h=40);
    translate([0,0,HZ]) mirror([0,0,1]) horn_seat(HORN_T_BIG);
  }
}

// ---- 8c. 变形爪轮 claw_hub + claw_seg x3 (每轮), 2026-11-13 ----
//   被动: 三段轮缘各自绕前端 M2 销转; 尾端爪尖勾住台阶 => 轮毂继续转, 这一段绕销张开 (最多 CL_OPEN), 车撑着爪翻上台阶;
//   卸载后皮筋拉回. 三段不联动: 联动时顶上那段会撞转向节顶板 (轮心上方 r 58), 后上方还有梁 (r 60).
//   包络/装法同 tire (z 0..25, 盘窝面 z 11.5 朝舵机); z>11.5 且 r<42 是舵机, 本件不进.
//   滚动方向: 本地角度减小 = 前进 (左前轮实测). 另一侧轮子是镜像装的, 打 mirror 件 (claw_seg_m / claw_hub_m).
CL_N = 3; CL_SPAN = 105; CL_RO = 52; CL_RI = 48; CL_RP = 41; CL_PA = 3; CL_OPEN = 45;
CL_DISC = 43.5; CL_STOP = [41, 25]; CL_BAND = [25, 62]; CL_HOOK = [40, 40];     // [r, 相对段起点的角]
function pol(ra) = [ra[0]*cos(ra[1]), ra[0]*sin(ra[1])];
module claw_hub() {
  difference() {
    union() {
      translate([0,0,5]) cylinder(r=CL_DISC, h=6.5, $fn=120);              // 盘顶 = 盘窝面 11.5 => 翻过来平面贴床打
      cylinder(d=HORN_D + 10, h=11.5);
      for (k=[0:CL_N-1]) rotate(k*360/CL_N) {
        translate(pol(CL_STOP)) cylinder(d=4, h=10);                      // 限位销 (z 0..5 插进爪段弧槽)
        translate(pol(CL_BAND)) { cylinder(d=4, h=10); translate([0,0,0.8]) cylinder(d=6, h=1.2); }   // 皮筋柱 + 挡边
      }
    }
    translate([0,0,-1]) cylinder(d=6, h=40);
    translate([0,0,11.5]) mirror([0,0,1]) horn_seat(HORN_T_BIG);
    for (k=[0:CL_N-1]) rotate(k*360/CL_N) translate(pol([CL_RP, CL_PA])) cylinder(d=M2_TAP, h=30, center=true);   // 销轴攻 M2
    for (k=[0:CL_N-1]) rotate(k*360/CL_N + 100) translate([30,0,4]) cylinder(r=9, h=10);   // 减重 (避开皮筋柱 62°)
  }
}
module claw_seg() {
  W = 25; P = pol([CL_RP, CL_PA]);
  tw = (W/2) * tan(30) / CL_RO * 180 / PI;
  S = pol(CL_STOP); rho = norm(S - P); a0 = atan2(S[1]-P[1], S[0]-P[0]);
  difference() {
    union() {
      rotate(CL_PA) rotate_extrude(angle=CL_SPAN - CL_PA, $fn=120) translate([CL_RI, 0]) square([CL_RO - CL_RI, W]);   // 轮缘段
      linear_extrude(4.7) hull() { translate(P) circle(d=9); rotate(CL_PA + 4) translate([CL_RI - 1, 0]) circle(d=2);
        for (a=[CL_PA + 6 : 6 : CL_HOOK[1] + 4]) rotate(a) translate([CL_RI + 1, 0]) circle(d=2);
        translate(pol(CL_HOOK)) circle(d=8); translate(S + [0,0]) circle(d=12); }                  // 舌板: 销 + 限位槽 + 皮筋钩
      for (a=[CL_PA + 9 : 12 : CL_SPAN - 6]) rotate(a) {                                                  // 人字齿
        linear_extrude(W/2, twist=tw, slices=8) translate([CL_RO - 0.5, -1]) square([3.5, 2]);
        translate([0,0,W]) mirror([0,0,1]) linear_extrude(W/2, twist=tw, slices=8) translate([CL_RO - 0.5, -1]) square([3.5, 2]); }
      rotate(CL_SPAN) linear_extrude(W) polygon([[CL_RI, 0], [CL_RO + 3, 0], [CL_RO + 3, -2], [CL_RI, -9]]);   // 爪尖 (尾端外勾)
    }
    translate(P) { cylinder(d=M2_CLEAR, h=30, center=true); translate([0,0,-1]) cylinder(d=4.2, h=3); }         // 销: M2 沉头从外侧拧
    translate(P) linear_extrude(12, center=true) for (t=[0:3:CL_OPEN - 3])                                      // 限位弧槽 (0..CL_OPEN)
      hull() { rotate(a0 + t) translate([rho, 0]) circle(d=4.4, $fn=20); rotate(a0 + t + 3) translate([rho, 0]) circle(d=4.4, $fn=20); }
    translate(pol(CL_HOOK)) linear_extrude(12, center=true) rotate(CL_HOOK[1] + 90) translate([-1, -6]) square([2, 6]);   // 皮筋槽
  }
}
// 一个轮的装配预览; open = 三段各自张开角 (0..CL_OPEN)
module claw_wheel(open=[0,0,0]) {
  claw_hub();
  for (k=[0:CL_N-1]) rotate(k*360/CL_N) translate(pol([CL_RP, CL_PA])) rotate(-open[k]) translate(-pol([CL_RP, CL_PA])) claw_seg();
}

// ---- 8. 胎 tire (x4, TPU 95A): ID 101 (过盈 1) / OD 110 / 宽 25; 胎纹 = 30° 斜槽 ----
module tire() {
  difference() {
    cylinder(d=WHEEL5_D, h=25, $fn=96);
    translate([0,0,-1]) cylinder(d=WHEEL5_D - 9, h=27, $fn=96);
    for (i=[0:23]) rotate([0,0,i*15]) translate([WHEEL5_D/2, 0, 12.5]) rotate([A,0,0]) cube([3, 4, 40], center=true);
  }
}

// ---- 9. 硬限位 susp_stop (x2): 挂 deck 底, 楔面贴杠杆上缘 => θ=0 (车高 70) 时车重压在限位上, STS 不出力 ----
//      本件 z 朝下为正 (装配时 mirror). x = 离 STS 轴径向距离
module susp_stop() {
  b = asin((14 - 6)/50); hgt = function(x) 14/cos(b) - x*tan(b);    // 杠杆上缘切线高 (Ø28 → Ø12, 长 50)
  d = function(x) CAR_H - (STS5_Z + hgt(x));
  difference() {
    union() {
      translate([40, 0, 0]) slab(3) offset(r=2) offset(delta=-2) square([32, 8], center=true);
      rotate([90,0,0]) linear_extrude(8, center=true) polygon([[34,0],[46,0],[46,d(46)],[34,d(34)]]);
    }
    for (x=[28, 52]) translate([x, 0, 0]) cylinder(d=M2_CLEAR, h=20, center=true);
  }
}

// ---- 10. RTK 桅杆 rtk_mast: 车尾中线, 天线高出臂肩 (≥50 mm 离 BEC/LiPo/舵机线, ELECTRICAL_V5 §8) ----
MAST5_H = 150;
module rtk_mast() {      // r6 (2026-11-14): 收分方管 20 -> 12, 壁 2 (旗杆/灯杆做法: 闭口管 = 抗弯抗扭都最省料); 底部 2x M2 = 翻车时的保险
  difference() {
    union() {
      slab(3) offset(r=R) offset(delta=-R) square([24, 34], center=true);
      linear_extrude(MAST5_H, scale=12/20) offset(r=1.5) offset(delta=-1.5) square(20, center=true);
      translate([0, 0, MAST5_H]) slab(3) offset(r=R) offset(delta=-R) square(40, center=true);
      for (a=[0,90,180,270]) rotate(a) translate([10, 0, 3]) rotate([90,0,0]) linear_extrude(2, center=true) polygon([[0,0],[2,0],[0,14]]);   // 根部小角撑
    }
    translate([0, 0, 3]) linear_extrude(MAST5_H - 3 - 0.01, scale=8/16) square(16, center=true);   // 管腔 (线从里面走)
    translate([0, 0, -1]) cylinder(d=5.5, h=10);
    m2_grid(1,2, 1, 28, M2_CLEAR);
    translate([0,0,MAST5_H]) m2_grid(2,2, 30, 30, M2_TAP);
    translate([0,0,MAST5_H - 1]) cylinder(d=5.5, h=10);
    translate([8, 0, 12]) rotate([0,90,0]) cylinder(d=5.5, h=10, center=true);                   // 线出口
  }
}

// ---- 11. 横滚曲柄 crank5 (x2) / 交叉拉杆 crosslink5 (x1): = v4, 曲柄改装梁底 (梁顶现在是横滚轴承座) ----
module crank_spacer() difference() { cylinder(d=16, h=4); m2_grid(2,1, 10, 0.001, M2_CLEAR); }   // r6.1 原梁底曲柄座
module crank5() difference() {
  union() { cylinder(d=16, h=6); hull() { cylinder(d=14, h=6); translate([25,0,0]) cylinder(d=9, h=6); } }
  m2_grid(2,1, 10, 0.001, M2_CLEAR); translate([25,0,0]) cylinder(d=M2_CLEAR, h=20, center=true);
}
module crosslink5() difference() {
  hull() { cylinder(d=12, h=6); translate([190,0,0]) cylinder(d=12, h=6); }
  for (x=[0,190]) translate([x,0,0]) cylinder(d=M2_CLEAR, h=20, center=true);
  for (i=[-2:2]) translate([95 + i*30, 0, -1]) linear_extrude(10) slot(14, 5);
}

// ---- 整车 (不含臂): 电子件/电池/舵机用灰盒占位 (进 STL, 便于看干涉) ----
module dummy(c, s) translate(c) cube(s, center=true);
module corner5(s, steer) {      // 梁坐标下的一个角: 塔 + 转向节 + 轮驱 + 轮; s=±1 左右端
  translate([s*PX5, TY5, SEAT5]) steer_tower();
  translate([s*PX5, PY5, 0]) {
    translate([0, 0, AXLE5_Z - BEAM5_Z + MG90_FACE]) dummy([0, -(MG90_L/2 - MG90_SHAFT), MG90_H/2], [MG90_W, MG90_L, MG90_H]);
    translate([0, 0, AXLE5_Z - BEAM5_Z]) rotate([0,0,-s*90 + steer]) {
      knuckle();
      dummy([0, KN5_YF - (MG996_H-6)/2, MG996_L/2 - MG996_SHAFT], [MG996_W, MG996_H - 6, MG996_L]);
      translate([0, 11, 0]) rotate([90,0,0]) wheel_hub();
      translate([0, 12.5, 0]) rotate([90,0,0]) tire();
    }
  }
}
// r6 整车干涉: 随车身件 (deck/桅杆/电池/夹层...) vs 横梁 + 塔 (车高 ride). 输出非空 = 撞
module r6_frames(ride) {
  dZ = ride - CAR_H; th = -asin(dZ/LEV5_L); BC = STS5_X + LEV5_L*cos(th) + 25;
  for (r=[0,180]) rotate([0,0,r]) translate([BC, 0, BEAM5_Z]) rotate([0,0,-90]) { beam_v5(); for (s=[-1,1]) translate([s*PX5, TY5, SEAT5]) steer_tower(); }
}
module vclash(ride) intersection() { translate([0,0,ride - CAR_H]) body5(); r6_frames(ride); }
module vehicle_r5(steer=0, ride=70) {
  dZ = ride - CAR_H; th = -asin(dZ/LEV5_L); BC = STS5_X + LEV5_L*cos(th) + 25;
  Z = CAR_H + DL_T;  CXs = STS_L/2 - STS_SHAFT;  IW = STS_W + 2*FIT;
  D = 2*BC; ca = acos((190^2 - 2500 - D^2) / (100*D));        // 曲柄角: 两曲柄销距 = crosslink 190
  FP = [BC + 25*cos(ca), 25*sin(ca)];
  translate([0,0,dZ]) body5();
  for (r=[0,180]) rotate([0,0,r]) {
    translate([STS5_X, STS5_Y - 6, STS5_Z + dZ]) rotate([0,-th,0]) rotate([90,0,0]) lever_v5();
    translate([STS5_X, -6, STS5_Z + dZ - PH5]) rotate([0,-th,0]) rotate([90,0,0]) idler5();
    translate([STS5_X + LEV5_L*cos(th), 0, STS5_Z]) carrier5();
    translate([BC, 0, BEAM5_Z]) rotate([0,0,-90]) {
      beam_v5();
      translate([0, 0, -10]) rotate([0,0,ca + 90]) crank5();
      translate([0, 0, -4]) crank_spacer();
      for (s=[-1,1]) corner5(s, steer);
    }
  }
  translate([FP[0], FP[1], BEAM5_Z - 16]) rotate([0,0,atan2(-2*FP[1], -2*FP[0])]) crosslink5();
  echo(str("r5 底盘 车高 ", ride, ": θ ", th, " 轴距(转向轴) ", 2*(BC + PY5), " 轮距 ", 2*PX5, " 塔顶 z ", BEAM5_Z + SEAT5 + TWR5_H0 + 4 + MG90_EARZ,
           " 横梁底 z ", BEAM5_Z, " 天线顶 z ", Z + dZ + MAST5_H + 11));
}
module body5() {      // 随车身走的件 (车高 70 位置)
  Z = CAR_H + DL_T;  CXs = STS_L/2 - STS_SHAFT;
  translate([0,0,CAR_H]) deck_v5();
  translate([NX5, 0, Z]) rotate([0,0,-90]) nose_r5();
  translate([NX5, 0, Z + NR5_H]) arm_deck();
  dummy([NX5, 0, Z + WALL + PDS_H/2], [PDS_W, PDS_L, PDS_H]);                                // PDS-GO
  dummy([LIPO5[0], LIPO5[1], Z + 8], [105, 33, 16]);                                           // LiPo 2S (备用包槽)
  dummy([PB5[0], PB5[1], Z + 22.86/2], [90.92, 62.53, 22.86]);                                 // 充电宝 (5 V)
  dummy([-12, 20.7, Z + 22.86 + 1 + 6], [25, 62, 12]);                                                     // PCA9685
  dummy([18, -35, Z + 8], [16, 36, 14]);                                                        // 6 V BEC + 端子排
  translate([MZ5[0], MZ5[1], Z + 25]) { mezz_v5();
    for (k=[-1,1]) dummy([k*35, 0, 2.5 + 7], [64, 26, 12]); }                                  // MOVE / SENSE (S3 N8R8)
  translate([-DL_X/2 + 10, 0, Z]) rtk_mast();
  dummy([-DL_X/2 + 10, 0, Z + MAST5_H + 3 + 4], [25, 25, 8]);                                    // RTK 天线
  for (r=[0,180]) rotate([0,0,r]) {
    translate([STS5_X, STS5_Y, CAR_H]) mirror([0,0,1]) sts_mount();
    translate([STS5_X + CXs, STS5_Y + (STS_H)/2 - 2, STS5_Z]) dummy([0,0,0], [STS_L, STS_H, STS_W]);
    translate([STS5_X, STS5_Y - 9.5, CAR_H]) mirror([0,0,1]) susp_stop();
    translate([STS5_X, 0, CAR_H]) mirror([0,0,1]) idler_mount();
  }
}

// ---- 零件开关 ----
if      (part=="sts_mount")   sts_mount();
else if (part=="deck_v5")     deck_v5();
else if (part=="mezz_v5")     mezz_v5();
else if (part=="lever_v5")    lever_v5();
else if (part=="beam_v5")     beam_v5();
else if (part=="steer_tower") steer_tower();
else if (part=="knuckle")     knuckle();
else if (part=="mars_wheel")  mars_wheel();
else if (part=="claw_hub")    claw_hub();
else if (part=="claw_seg")    claw_seg();
else if (part=="claw_hub_m")  mirror([1,0,0]) claw_hub();
else if (part=="claw_hub_print") rotate([180,0,0]) claw_hub();
else if (part=="claw_hub_m_print") rotate([180,0,0]) mirror([1,0,0]) claw_hub();
else if (part=="kp_disc")     kp_disc();
else if (part=="kp_bush")     kp_bush();
else if (part=="crank_spacer") crank_spacer();
else if (part=="steer_tower_print") rotate([0,-90,0]) steer_tower();   // 腹板 (x=-12 面) 贴床: 悬臂弯曲沿层内, 无屋顶
else if (part=="knuckle_print") rotate([90,0,0]) knuckle();   // r6.1: 竖板贴床 (口袋朝上、侧壁竖直, 不悬空); 顶板 8 实心后跨层应力 2.6 < 7.5
else if (part=="kingpin")     kingpin();
else if (part=="kingpin_print") translate([0,0,KP_FLAT]) rotate([90,0,0]) kingpin();   // 平躺, D 平面贴床
else if (part=="claw_seg_m")  mirror([1,0,0]) claw_seg();
else if (part=="claw_wheel")  claw_wheel([0,0,0]);
else if (part=="claw_wheel_open") claw_wheel([CL_OPEN,0,0]);
else if (part=="susp_stop")   susp_stop();
else if (part=="rtk_mast")    rtk_mast();
else if (part=="crank5")      crank5();
else if (part=="crosslink5")  crosslink5();
else if (part=="vehicle_r5")  vehicle_r5();
else if (part=="vehicle_r5_90") vehicle_r5(ride=90);
else if (part=="idler5")      idler5();
else if (part=="idler_mount") idler_mount();
else if (part=="carrier5")    carrier5();
else if (part=="vclash")      vclash(ride);
