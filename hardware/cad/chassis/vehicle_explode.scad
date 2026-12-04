// 整车分层爆炸图 (车高 70). which = 输出哪一组, 供 vehicle_explode.py 分色渲染. 2026-11-18
include <chassis_parts.scad>
part = "none"; which = "all";
module g(n) if (which == n || which == "all") children();
E_SM = 150; E_SB = 240; E_DK = 310; E_ON = 370; E_AD = 400; E_MZ = 470; E_ARM = 500; E_CR = -45;
dZ = 0; th = 0; BC = STS5_X + LEV5_L + 25;
Z = CAR_H + DL_T;  CXs = STS_L/2 - STS_SHAFT;
D = 2*BC; ca = acos((190^2 - 2500 - D^2) / (100*D)); FP = [BC + 25*cos(ca), 25*sin(ca)];
module corner6(s, front) {
  translate([s*PX5, TY5, SEAT5]) g("tower") steer_tower();
  translate([s*PX5, PY5, 0]) {
    g("dummy") translate([0, 0, AXLE5_Z - BEAM5_Z + MG90_FACE]) dummy([0, -(MG90_L/2 - MG90_SHAFT), MG90_H/2], [MG90_W, MG90_L, MG90_H]);
    translate([0, 0, AXLE5_Z - BEAM5_Z]) rotate([0,0,-s*90]) {
      g("knuckle") knuckle();
      g("dummy") dummy([0, KN5_YF - (MG996_H-6)/2, MG996_L/2 - MG996_SHAFT], [MG996_W, MG996_H - 6, MG996_L]);
      g("wheel") translate([0, 12.5, 0]) rotate([90,0,0]) if (front) mars_wheel(); else claw_wheel();
    }
  }
}
for (r=[0,180]) rotate([0,0,r]) {
  translate([0,0,E_SM]) {
    g("susp") translate([STS5_X, STS5_Y - 6, STS5_Z]) rotate([90,0,0]) lever_v5();
    g("susp") translate([STS5_X, -6, STS5_Z - PH5]) rotate([90,0,0]) idler5();
    g("susp") translate([STS5_X + LEV5_L, 0, STS5_Z]) carrier5();
  }
  translate([0,0,E_SB]) {
    g("smount") translate([STS5_X, STS5_Y, CAR_H]) mirror([0,0,1]) sts_mount();
    g("dummy")  translate([STS5_X + CXs, STS5_Y + (STS_H)/2 - 2, STS5_Z]) dummy([0,0,0], [STS_L, STS_H, STS_W]);
    g("smount") translate([STS5_X, STS5_Y - 9.5, CAR_H]) mirror([0,0,1]) susp_stop();
    g("smount") translate([STS5_X, 0, CAR_H]) mirror([0,0,1]) idler_mount();
  }
  translate([BC, 0, BEAM5_Z]) rotate([0,0,-90]) {
    g("beam") beam_v5();
    g("crank") translate([0, 0, -10 + E_CR]) rotate([0,0,ca + 90]) crank5();
    g("spacer") translate([0, 0, -4 + E_CR/2]) crank_spacer();
    for (s=[-1,1]) corner6(s, r == 0);
  }
}
g("crank") translate([FP[0], FP[1], BEAM5_Z - 16 + E_CR]) rotate([0,0,atan2(-2*FP[1], -2*FP[0])]) crosslink5();
g("deck") translate([0,0,CAR_H + E_DK]) deck_v5();
translate([0,0,E_ON]) {
  g("nose") translate([NX5, 0, Z]) rotate([0,0,-90]) nose_r5();
  g("dummy") dummy([NX5, 0, Z + WALL + PDS_H/2], [PDS_W, PDS_L, PDS_H]);
  g("dummy") dummy([LIPO5[0], LIPO5[1], Z + 8], [105, 33, 16]);
  g("dummy") dummy([PB5[0], PB5[1], Z + 22.86/2], [90.92, 62.53, 22.86]);
  g("dummy") dummy([11.5, 20.7, Z + 6], [25, 62, 12]);
  g("dummy") dummy([18, -35, Z + 8], [16, 36, 14]);
  g("mast") translate([-DL_X/2 + 10, 0, Z]) rtk_mast();
  g("dummy") dummy([-DL_X/2 + 10, 0, Z + MAST5_H + 3 + 4], [25, 25, 8]);
}
g("adeck") translate([NX5, 0, Z + NR5_H + E_AD]) arm_deck();
translate([MZ5[0], MZ5[1], Z + 25 + E_MZ]) { g("mezz") mezz_v5(); g("dummy") for (k=[-1,1]) dummy([k*35, 0, 2.5 + 7], [64, 26, 12]); }
// 机械臂 (同 assembly_r5 的臂部分, yaw 20)
P0 = [NX5, 0, Z + NR5_H + AD5_T + E_ARM]; zT = WALL + MG996_EARZ + CAP5 + 0.5;
a1 = 45; a2 = -25; a3 = -70;
translate(P0) {
  g("arm") rotate([0,0,90]) { yaw_base(); translate([0,0,WALL + MG996_EARZ]) yaw_cap(); }
  g("arm") rotate([0,0,20]) {
    translate([0,0,zT]) shoulder_r5();
    Yu = SH5_YU; S = [0, 0, zT + AXZ5]; E = S + P2(a1, L1_5); W = E + P2(a2, L2_5);
    Yf = Yu + E5_ZG + E5_B; Yw = Yf - 14;
    translate(S) rotate([0,-a1,0]) translate([0,Yu,0]) rotate([-90,0,0]) upper_r5();
    translate(S + P2(a1, L1_5 - E5_A)) rotate([0,-a1,0]) translate([0,Yu+E5_ZG,0]) rotate([-90,0,0]) rotate(180/E5_Z1) pinion_e();
    translate(E) rotate([0,-a2,0]) translate([0,Yf,0]) rotate([-90,0,0]) fore_r5();
    translate(W) rotate([0,-a3,0]) translate([0,Yw,0]) rotate([-90,0,0]) wrist_r5();
    R0 = W + P2(a3, L3_5 + 3 + 1.5);
    translate(R0) translate([0, Yw+2, 0]) rotate([0,-a3,0]) rotate([0,-90,0]) translate([0,0,-40]) {
      hand_r5(); pinion_r5(); translate([-2,0,0]) jaw_r5(); translate([2,0,0]) rotate([0,0,180]) jaw_r5(); }
  }
}
