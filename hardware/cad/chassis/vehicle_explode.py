"""整车分层爆炸图: 分色 z-buffer + 中文标注. 用法: python vehicle_explode.py STL目录 输出.png (读 vehicle_explode.scad 各组 stl)"""
import sys, numpy as np, cv2
sys.argv, (D, OUT) = ['x'], sys.argv[1:3]
from stl_render import load
from PIL import Image, ImageDraw, ImageFont
NEW, OLD = "【新·待定】", "【卡上】"
P = [("arm",    (200,90,60),  NEW+"机械臂 r5 (10 种 11 件)\n   ARM_DECK 上: 偏航座/罩→转台→大臂→小臂→腕→掌+爪"),
     ("adeck",  (230,150,40), NEW+"ARM_DECK 桥板 ×1\n   压 nose_r5 导轨顶, M2×4"),
     ("mezz",   (150,110,200),NEW+"MEZZ_V5 夹层 ×1\n   铜柱 25 上, 放 MOVE/SENSE 两块 S3"),
     ("nose",   (60,160,150), NEW+"NOSE_R5 车头导轨 ×1\n   夹 PDS-GO, M2×4 到 deck"),
     ("mast",   (110,130,160),OLD+"RTK_MAST 桅杆 ×1"),
     ("deck",   (70,120,190), NEW+"DECK_V5 主底板 ×1"),
     ("smount", (190,80,140), NEW+"悬挂座 (挂 deck 底)\n   STS_MOUNT×2  SUSP_STOP×2  IDLER_MOUNT×2"),
     ("susp",   (220,120,170),NEW+"悬挂连杆 (平行四边形)\n   LEVER_V5×2  IDLER5×2  CARRIER5×2"),
     ("beam",   (110,130,160),OLD+"BEAM ×2 横梁"),
     ("crank",  (90,170,80),  NEW+"CRANK5×2 + CROSSLINK5×1\n   两横梁联动 (CRANK_SPACER 在卡上)"),
     ("tower",  (110,130,160),OLD+"STEER_TOWER ×4"),
     ("knuckle",(110,130,160),OLD+"KNUCKLE ×4 (+KINGPIN/KP_BUSH/KP_DISC)"),
     ("wheel",  (110,130,160),OLD+"前 MARS_WHEEL ×2 / 后爪轮 ×2"),
     ("dummy",  (175,175,175),"")]
W, H, az, el = 1800, 1900, 30, 14
a, e = np.radians(az), np.radians(el)
Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
Rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
M = Rx @ Rz
T = {n: load(f"{D}/{n}.stl") for n, *_ in P}
allp = np.concatenate([t.reshape(-1, 3) for t in T.values()]) @ M.T
lo, hi = allp[:, [0, 2]].min(0), allp[:, [0, 2]].max(0)
s = 0.55 * min(W / (hi[0] - lo[0]), (H - 120) / (hi[1] - lo[1]))
cx, cy = W / 2 - (lo[0] + hi[0]) / 2 * s, 60 + (H) / 2 + (lo[1] + hi[1]) / 2 * s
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
im = Image.fromarray(img[:, :, ::-1]); dr = ImageDraw.Draw(im)
f = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 22)
ft = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 32)
dr.text((30, 22), "RadBot r6 · 整车分层爆炸图 (车高 70, 往下依次装)", font=ft, fill=(30,30,30))
dr.text((30, 66), "灰蓝 = 已切片在卡上;  彩色 = 新切片、等你定;  浅灰 = 舵机/电池/探头等外购件占位", font=f, fill=(90,90,90))
items = []
for n, col, txt in P:
    if not txt: continue
    v = T[n].reshape(-1, 3); (pp, _) = proj(v); i = np.argmin(pp[:, 1]) if n in ("arm", "mast") else None
    anc = pp[i] if i is not None else proj(v.mean(0))[0]
    items.append((anc, n, col, txt))
ly = {"L": 120, "R": 120}
for anc, n, col, txt in sorted(items, key=lambda q: q[0][1]):
    side = "L" if anc[0] < W / 2 else "R"
    lines = txt.split("\n"); w = max(dr.textlength(t, font=f) for t in lines)
    tx = 24 if side == "L" else W - 24 - w
    ty = max(ly[side], anc[1] - 14 * len(lines)); ty = min(ty, H - 30 * len(lines) - 10)
    for k, t in enumerate(lines): dr.text((tx, ty + 29 * k), t, font=f, fill=col if k == 0 else (60,60,60))
    ex = tx + w + 8 if side == "L" else tx - 8
    dr.line([(ex, ty + 14), tuple(anc)], fill=col, width=2); dr.ellipse([anc[0]-5, anc[1]-5, anc[0]+5, anc[1]+5], fill=col)
    ly[side] = ty + 29 * len(lines) + 20
im.save(OUT)
