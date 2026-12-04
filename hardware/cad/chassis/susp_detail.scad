// 悬挂区（一侧）细节装配：e=0 装配位，e=1 沿安装方向拆开
include <chassis_parts.scad>
which = "all"; e = 0;
module g(n) if (which == n || which == "all") children();
CXs = STS_L/2 - STS_SHAFT;
g("sts_mount")   translate([0,0,40*e]) translate([STS5_X, STS5_Y, CAR_H]) mirror([0,0,1]) sts_mount();
g("susp_stop")   translate([0,-25*e,40*e]) translate([STS5_X, STS5_Y - 9.5, CAR_H]) mirror([0,0,1]) susp_stop();
g("idler_mount") translate([0,-40*e,40*e]) translate([STS5_X, 0, CAR_H]) mirror([0,0,1]) idler_mount();
g("sts")         translate([0,0,15*e]) translate([STS5_X + CXs, STS5_Y + STS_H/2 - 2, STS5_Z]) dummy([0,0,0], [STS_L, STS_H, STS_W]);
g("lever")       translate([0,-15*e,0]) translate([STS5_X, STS5_Y - 6, STS5_Z]) rotate([90,0,0]) lever_v5();
g("idler")       translate([0,-45*e,-15*e]) translate([STS5_X, -6, STS5_Z - PH5]) rotate([90,0,0]) idler5();
g("carrier")     translate([35*e,-30*e,0]) translate([STS5_X + LEV5_L, 0, STS5_Z]) carrier5();
