# SPDX-License-Identifier: MIT
# English-label variant of vehicle_explode.py for the public README (labels only; geometry and projection unchanged).
"""Vehicle layered exploded view, English labels. Usage: python vehicle_explode_en.py <group-STL dir> <out.png>"""
import sys, numpy as np, cv2
sys.argv, (D, OUT) = ['x'], sys.argv[1:3]
from stl_render import load
from PIL import Image, ImageDraw, ImageFont
def _font(size):
    """Hiragino (macOS) first, then common open fonts; set RADBOT_FONT to override."""
    import os
    for p in [os.environ.get("RADBOT_FONT", ""), "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial Unicode.ttf"]:
        if p and os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default()
P = [("arm",    (200,90,60),  "Arm, 11 printed parts\n   (see arm drawings)"),
     ("adeck",  (230,150,40), "ARM_DECK bridge plate ×1\n   on NOSE_R5 rails, M2×4"),
     ("mezz",   (150,110,200),"MEZZ_V5 mezzanine ×1\n   MOVE + SENSE boards"),
     ("nose",   (60,160,150), "NOSE_R5 front cradle ×1\n   holds the PDS-GO detector, M2×4 to deck"),
     ("mast",   (120,100,170),"RTK_MAST antenna mast ×1"),
     ("deck",   (70,120,190), "DECK_V5 main deck ×1"),
     ("smount", (190,80,140), "Suspension mounts (under deck)\n   STS_MOUNT×2  SUSP_STOP×2  IDLER_MOUNT×2"),
     ("susp",   (220,120,170),"Suspension links (parallelogram)\n   LEVER_V5×2  IDLER5×2  CARRIER5×2"),
     ("beam",   (70,150,200), "BEAM ×2 cross beams"),
     ("crank",  (90,170,80),  "CRANK5×2 + CROSSLINK5×1\n   couple the two beams (+ CRANK_SPACER)"),
     ("tower",  (200,120,60), "STEER_TOWER ×4"),
     ("knuckle",(150,90,160), "KNUCKLE ×4 (+ KINGPIN / KP_BUSH / KP_DISC)"),
     ("wheel",  (90,90,110),  "Front MARS_WHEEL ×2 / rear claw wheels ×2"),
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
f = _font(22)
ft = _font(32)
dr.text((30, 22), "RadBot chassis, design rev. r6 · layered exploded view (ride height 70 mm, assembled top-down)", font=ft, fill=(30,30,30))
dr.text((30, 66), "Light grey = placeholders for bought-in parts (servos, battery, detector)", font=f, fill=(90,90,90))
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
