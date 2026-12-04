"""STL -> PNG 等轴预览 (z-buffer, 无 GL; 沙箱里 openscad 不能出图时用).
用法: python stl_render.py a.stl b.stl ...   需 numpy + opencv (faceid 环境)."""
import sys, struct, numpy as np, cv2

def load(p):
    b = open(p, 'rb').read()
    if b[:5] == b'solid' and b'facet' in b[:300]:
        v = [list(map(float, l.split()[1:4])) for l in b.decode(errors='ignore').splitlines() if l.strip().startswith('vertex')]
        return np.array(v).reshape(-1, 3, 3)
    n = struct.unpack('<I', b[80:84])[0]
    a = np.frombuffer(b[84:84 + n * 50], dtype=np.dtype([('n', '<3f'), ('v', '<9f'), ('a', '<u2')]))
    return a['v'].reshape(-1, 3, 3).astype(float)

def render(tri, out, W=720, H=540, az=35, el=28):
    a, e = np.radians(az), np.radians(el)
    Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    P = (tri.reshape(-1, 3) @ Rz.T @ Rx.T).reshape(-1, 3, 3)          # x 右, y 深 (相机在 -y), z 上
    xy = P[:, :, [0, 2]]; lo = xy.reshape(-1, 2).min(0); hi = xy.reshape(-1, 2).max(0)
    s = 0.86 * min(W / (hi[0] - lo[0] + 1e-9), H / (hi[1] - lo[1] + 1e-9))
    px = (xy - lo) * s; px[:, :, 1] = H - px[:, :, 1]
    px += [(W - (hi[0] - lo[0]) * s) / 2, -(H - (hi[1] - lo[1]) * s) / 2]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]); n /= np.linalg.norm(n, axis=1)[:, None] + 1e-12
    L = np.array([0.4, -0.5, 0.75]); L /= np.linalg.norm(L)
    sh = 0.35 + 0.65 * np.abs(n @ L)
    zb = np.full((H, W), np.inf); img = np.full((H, W, 3), 245, np.uint8)
    base = np.array([168, 112, 44], float)                            # BGR 钢蓝
    for i in range(len(P)):
        (x0, y0), (x1, y1), (x2, y2) = px[i]; d = P[i, :, 1]
        xmin, xmax = int(max(min(x0, x1, x2), 0)), int(min(max(x0, x1, x2), W - 1))
        ymin, ymax = int(max(min(y0, y1, y2), 0)), int(min(max(y0, y1, y2), H - 1))
        if xmin > xmax or ymin > ymax: continue
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < 1e-9: continue
        X, Y = np.meshgrid(np.arange(xmin, xmax + 1) + 0.5, np.arange(ymin, ymax + 1) + 0.5)
        l0 = ((y1 - y2) * (X - x2) + (x2 - x1) * (Y - y2)) / det
        l1 = ((y2 - y0) * (X - x2) + (x0 - x2) * (Y - y2)) / det
        l2 = 1 - l0 - l1
        m = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not m.any(): continue
        z = l0 * d[0] + l1 * d[1] + l2 * d[2]
        sub = zb[ymin:ymax + 1, xmin:xmax + 1]; upd = m & (z < sub)
        sub[upd] = z[upd]; img[ymin:ymax + 1, xmin:xmax + 1][upd] = (base * sh[i]).astype(np.uint8)
    cv2.imwrite(out, img)

for p in sys.argv[1:]:
    t = load(p); render(t, p[:-4] + '.png')
    lo, hi = t.reshape(-1, 3).min(0), t.reshape(-1, 3).max(0)
    print("%-16s %6.1f x %5.1f x %5.1f mm  tris %d" % (p, *(hi - lo), len(t)))
