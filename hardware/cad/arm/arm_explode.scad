// r6.8 机械臂爆炸图 (臂平伸, 偏航 0). which 选组, 供 arm_explode.py 分色渲染. 2026-11-21
include <arm_parts.scad>
part = "none"; which = "all";
module g(n) if (which == n || which == "all") children();
EZ_N = -70; EZ_D = -35; EZ_C = 40; EZ_S = 85;
ZA = 150; EX = 30;
zT = WALL + MG996_EARZ + CAP5 + 0.5;
Yu = SH5_YU; Yf = Yu + E5_ZG + E5_B + E5_GAP; Yw = Yf - W5_AX;
S = [0, 0, zT + AXZ5 + ZA];
g("nose")  translate([0,0,-NR5_H + EZ_N]) rotate([0,0,-90]) nose_r5();
g("adeck") translate([0,0,-AD5_T + EZ_D]) arm_deck();
rotate([0,0,90]) {
  g("ybase") yaw_base();
  g("srv") translate([-(MG996_L/2 - MG996_SHAFT), 0, WALL + MG996_H/2 - 4]) cube([MG996_L, MG996_W, MG996_H - 8], center=true);
  g("ycap") translate([0,0,WALL + MG996_EARZ + EZ_C]) yaw_cap();
}
g("shoulder") translate([0,0,zT + EZ_S]) shoulder_r5();
// 臂各节: 沿 y (板法向) 依次拉开
g("upper") translate(S) translate([0, Yu, 0]) rotate([-90,0,0]) upper_r5();
g("pine")  translate(S + [L1_5 - E5_A, 0, 30]) translate([0, Yu + E5_ZG - HORN90_T, 0]) rotate([-90,0,0]) rotate(180/E5_Z1) pinion_e();
g("g24")   translate(S + [L1_5 + 10, 0, 62]) translate([0, Yu + E5_ZG + E5_LIFT, 0]) rotate([-90,0,0]) gear24_r5();
g("guard") translate(S + [0, 0, 105]) translate([0, Yu + 20, 0]) rotate([-90,0,0]) elbow_guard_r5();
g("fore")  translate(S + [L1_5 + EX, 0, 150]) translate([0, Yf + 30, 0]) rotate([-90,0,0]) fore_r5();
g("pinw")  translate(S + [L1_5 + EX + L2_5 - W5_A, 0, 112]) translate([0, Yf + W5_SF + 30, 0]) rotate([-90,0,0]) mirror([0,0,1]) pinion_e();
g("wrist") translate(S + [L1_5 + L2_5 + 2*EX, 0, 150]) translate([0, Yw + 30, 0]) rotate([-90,0,0]) wrist_r5();
R0 = S + [L1_5 + L2_5 + L3_5 + 3 + 1.5 + 3*EX + 20, 0, 0];
translate(R0 + [0,0,150]) translate([0, Yw + WR5_ZR + 30, 0]) rotate([0,-90,0]) translate([0,0,-40]) {
  g("hand")  hand_r5();
  g("pinr")  translate([0,0,-25]) pinion_r5();
  g("jaws")  { translate([-(JW5_T+0.9+5), PIN5, -50]) jaw_r5(); translate([JW5_T+0.9+5, -PIN5, -50]) rotate([0,0,180]) jaw_r5(); }
}
// 电机占位 (装在各自零件上, 不单独拉开)
SX5 = -(MG996_L/2 - MG996_SHAFT);
CXu = (L1_5 - E5_A) - (MG90_L/2 - MG90_SHAFT); CXf = (L2_5 - W5_A) - (MG90_L/2 - MG90_SHAFT);
g("m2") translate([0,0,zT + EZ_S]) translate([SX5, SH5_Y - MG996_H/2, AXZ5]) cube([MG996_L, MG996_H, MG996_W], center=true);
g("m3") translate(S) translate([0, Yu, 0]) rotate([-90,0,0]) translate([CXu, 0, 23 - MG90_H/2]) cube([MG90_L, MG90_W, MG90_H], center=true);
g("m4") translate(S + [L1_5 + EX, 0, 150]) translate([0, Yf + 30, 0]) rotate([-90,0,0]) translate([CXf, 0, 4.65]) cube([MG90_L, MG90_W, MG90_H], center=true);
g("m5") translate(S + [L1_5 + L2_5 + 2*EX, 0, 150]) translate([0, Yw + 30, 0]) rotate([-90,0,0]) translate([L3_5-BYJ_H, -BYJ_OFF, WR5_ZR]) rotate([0,90,0]) cylinder(d=BYJ_D, h=BYJ_H);
g("m6") translate(R0 + [0,0,150]) translate([0, Yw + WR5_ZR + 30, 0]) rotate([0,-90,0]) translate([0,0,-40]) translate([-BYJ_OFF, 0, 6]) cylinder(d=BYJ_D, h=BYJ_H);
