"""整车分层爆炸图: 分色 z-buffer + 中文标注. 用法: python vehicle_explode.py STL目录 输出.png (读 vehicle_explode.scad 各组 stl)"""
import sys, numpy as np, cv2
sys.argv, (D, OUT) = ['x'], sys.argv[1:3]
from stl_render import load
from PIL import Image, ImageDraw, ImageFont
NEW, OLD = "【新】", "【卡上】"
P = [("nose",    (120,120,120), "NOSE_R5 探头托 (底盘件)\n   PDS-GO 从上放进去"),
     ("adeck",   (70,110,160),  "01 ARM_DECK 桥板 [已打印]\n   压在探头托导轨顶, M2×4"),
     ("ybase",   (60,140,200),  "02 YAW_BASE 偏航座 [打印中]\n   竖装 MG996R①, 法兰 M2×4 进桥板"),
     ("srv",     (150,150,150), "① 偏航 MG996R (装在偏航座里)"),
     ("ycap",    (90,160,120),  "03 YAW_CAP 盖: 罩舵机上半截, 顶压 6806"),
     ("shoulder",(210,140,40),  "04 SHOULDER_R5 转台: 套 6806 内圈 + 偏航舵盘\n   卧装肩 MG996R②, 立柱顶挂肩皮筋"),
     ("upper",   (70,120,190),  "05 UPPER_R5 大臂 120: 盒壁加强\n   肘 MG90S③, 末端 φ8 短轴, 肘皮筋柱"),
     ("pine",    (220,90,80),   "07 PINION_E 12T (肘): 一字舵盘窝, M2×6"),
     ("g24",     (230,150,60),  "08 GEAR24 24T: 套 φ8 短轴, 3×M2×8 锁小臂 (2:1)"),
     ("guard",   (120,170,210), "06 ELBOW_GUARD 齿轮罩: 共用肘舵机耳螺丝 M2×8"),
     ("fore",    (90,170,80),   "09 FORE_R5 小臂 70: 远端腕 MG90S④ 反装\n   腕端一体 φ8 轴"),
     ("pinw",    (200,80,110),  "07 PINION_E 12T (腕): 第二个, 同件"),
     ("wrist",   (160,110,200), "10 WRIST_R5 腕节 + 一体 18T (1.5:1)\n   末端法兰装滚转 28BYJ⑤"),
     ("hand",    (60,160,150),  "11 HAND_R5 手掌: 滚转轴 D 孔, 掌上开合 28BYJ⑥"),
     ("pinr",    (220,120,170), "08 PINION_R5 小齿轮 (和 24T 同盘): 套开合轴"),
     ("m2",      (140,140,140), "② 肩 MG996R: 卧装转台侧墙"),
     ("m3",      (140,140,140), "③ 肘 MG90S: 穿大臂两板"),
     ("m4",      (140,140,140), "④ 腕 MG90S: 小臂远端反装"),
     ("m5",      (140,140,140), "⑤ 滚转 28BYJ-48: 腕节法兰"),
     ("m6",      (140,140,140), "⑥ 开合 28BYJ-48: 掌上"),
     ("jaws",    (200,160,60),  "12 JAW_R5 ×2 宽爪: 锯齿 + V 槽, 塞进掌底槽")]
W, H, az, el = 1900, 1500, 22, 20
a, e = np.radians(az), np.radians(el)
Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
Rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
M = Rx @ Rz
T = {n: load(f"{D}/{n}.stl") for n, *_ in P}
allp = np.concatenate([t.reshape(-1, 3) for t in T.values()]) @ M.T
lo, hi = allp[:, [0, 2]].min(0), allp[:, [0, 2]].max(0)
s = 0.72 * min(W / (hi[0] - lo[0]), (H - 120) / (hi[1] - lo[1]))
cx, cy = W / 2 + 170 - (lo[0] + hi[0]) / 2 * s, 170 + (H) / 2 + (lo[1] + hi[1]) / 2 * s
def proj(p):
    q = np.asarray(p, float) @ M.T
    return np.stack([q[..., 0] * s + cx, cy - q[..., 2] * s], -1), q[..., 1]
zb = np.full((H, W), np.inf); img = np.full((H, W, 3), 247, np.uint8)
L = np.array([0.4, -0.5, 0.75]); L /= np.linalg.norm(L)
for n, col, _ in P:
    tri = T[n]; px, d = proj(tri)
    nn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]); nn /= np.linalg.norm(nn, axis=1)[:, None] + 1e-12
    sh = 0.4 + 0.6 * np.abs(nn @ L); base = np.array(col[::-1], float)
    for i in range(len(tri)):
        (x0, y0), (x1, y1), (x2, y2) = px[i]; dd = d[i]
        xmin, xmax = int(max(min(x0, x1, x2), 0)), int(min(max(x0, x1, x2), W - 1))
        ymin, ymax = int(max(min(y0, y1, y2), 0)), int(min(max(y0, y1, y2), H - 1))
        if xmin > xmax or ymin > ymax: continue
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < 1e-9: continue
        X, Y = np.meshgrid(np.arange(xmin, xmax + 1) + .5, np.arange(ymin, ymax + 1) + .5)
        l0 = ((y1 - y2) * (X - x2) + (x2 - x1) * (Y - y2)) / det; l1 = ((y2 - y0) * (X - x2) + (x0 - x2) * (Y - y2)) / det; l2 = 1 - l0 - l1
        m = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not m.any(): continue
        z = l0 * dd[0] + l1 * dd[1] + l2 * dd[2]; sub = zb[ymin:ymax+1, xmin:xmax+1]; u = m & (z < sub)
        sub[u] = z[u]; img[ymin:ymax+1, xmin:xmax+1][u] = (base * sh[i]).astype(np.uint8)
def dash(p0, p1, c=(120,120,120)):
    (a0, _), (a1, _) = proj(p0), proj(p1); n = max(2, int(np.hypot(*(a1 - a0)) / 10))
    for k in range(0, n, 2):
        q0 = a0 + (a1 - a0) * k / n; q1 = a0 + (a1 - a0) * (k + 1) / n
        cv2.line(img, tuple(map(int, q0)), tuple(map(int, q1)), c, 2, cv2.LINE_AA)
im = Image.fromarray(img[:, :, ::-1]); dr = ImageDraw.Draw(im)
f = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 22)
ft = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 32)
dr.text((30, 22), "r6.8 机械臂 · 爆炸图 (臂平伸; 灰 = 电机占位 ①–⑥; 编号 = 卡上 ARM_R68 文件号)", font=ft, fill=(30,30,30))
dr.text((30, 66), "装法: 桥板 → 偏航座(舵机①) → 盖+6806 → 转台(肩舵机②) → 大臂 → 肘 12T → 24T → 齿轮罩 → 小臂 → 腕 12T → 腕节 → 手 → 小齿轮 → 两爪", font=f, fill=(90,90,90))
items = []
for n, col, txt in P:
    if not txt: continue
    v = T[n].reshape(-1, 3); (pp, _) = proj(v); i = np.argmin(pp[:, 1]) if n in ("upper","fore","wrist","hand","pine","g24","guard","pinw") else None
    anc = pp[i] if i is not None else proj(v.mean(0))[0]
    items.append((anc, n, col, txt))
ly = {"L": 150, "R": 120}
L_items = sorted([q for q in items if q[0][0] < W / 2 + 40], key=lambda q: q[0][1])
R_items = sorted([q for q in items if q[0][0] >= W / 2 + 40], key=lambda q: q[0][0])
fb = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 24)
for anc, n, col, txt in L_items:
    lines = txt.split("\n"); w = max(dr.textlength(t, font=f) for t in lines)
    tx = 24; ty = max(ly["L"], anc[1] - 14 * len(lines))
    for k, t in enumerate(lines): dr.text((tx, ty + 29 * k), t, font=f, fill=col if k == 0 else (60,60,60))
    dr.line([(tx + w + 8, ty + 14), tuple(anc)], fill=col, width=2); dr.ellipse([anc[0]-5, anc[1]-5, anc[0]+5, anc[1]+5], fill=col)
    ly["L"] = ty + 29 * len(lines) + 20
lx, lyy = 1060, 700
dr.text((lx, lyy - 44), "臂上各件 (按编号)", font=ft, fill=(30,30,30))
for k, (anc, n, col, txt) in enumerate(R_items):
    num = "ABCDEFGHIJKLMN"[k]; bx, by = anc[0], anc[1] - 70 - (k % 2) * 30
    dr.line([tuple(anc), (bx, by)], fill=col, width=2); dr.ellipse([anc[0]-5, anc[1]-5, anc[0]+5, anc[1]+5], fill=col)
    dr.ellipse([bx-17, by-17, bx+17, by+17], fill=col); dr.text((bx, by), num, font=fb, fill=(255,255,255), anchor="mm")
    dr.ellipse([lx, lyy+2, lx+30, lyy+32], fill=col); dr.text((lx+15, lyy+17), num, font=fb, fill=(255,255,255), anchor="mm")
    for j, t in enumerate(txt.split("\n")): dr.text((lx + 42, lyy + 29 * j + 2), t, font=f, fill=col if j == 0 else (60,60,60))
    lyy += 29 * len(txt.split("\n")) + 16
a = np.array(im); m = (a < 240).any(2); ys = np.where(m.any(1))[0]; im = im.crop((0, 0, W, min(H, ys.max() + 30))); im.save(OUT)
