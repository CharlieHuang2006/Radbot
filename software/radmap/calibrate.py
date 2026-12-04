"""校准 CPS_PER_USVH 并输出谱硬度图。python3 calibrate.py <log.jsonl>
日志：datalog.py 的 jsonl，或 pdsgo.py read 的输出行（dose_rate_uSv_h / cps / window_cps）。"""
import sys, json, math
from datalog import replay, hardness
from config import AREA, CELL

def load(path):
    for line in open(path):
        try: r = json.loads(line)
        except ValueError: continue
        if "usvh" in r and "cps" in r: yield r["usvh"], r["cps"]
        elif r.get("ok") and "dose_rate_uSv_h" in r: yield r["dose_rate_uSv_h"], r["cps"]

def fit(pairs, vmax=400.0):
    p = [(d, c) for d, c in pairs if 0 < d < vmax]       # 排除过载折返区
    if len(p) < 20: return None
    sxx = sum(d * d for d, c in p); sxy = sum(d * c for d, c in p)
    k = sxy / sxx                                         # 过原点最小二乘 cps = k·dose
    res = [c - k * d for d, c in p]; sd = math.sqrt(sum(e * e for e in res) / (len(p) - 1))
    return k, sd, len(p)

if __name__ == "__main__":
    path = sys.argv[1]; f = fit(list(load(path)))
    print("CPS_PER_USVH 拟合：", "样本不足" if not f else "k=%.1f cps/(µSv/h)  残差σ=%.1f cps  n=%d" % f)
    m = replay(path, "ub") if any('"k"' in l for l in open(path)) else None   # 无位姿的日志（如 collect_web）不画图
    if m and m.spec:
        nx, ny = int((AREA[2] - AREA[0]) / CELL), int((AREA[3] - AREA[1]) / CELL)
        for j in range(ny - 1, -1, -1):
            row = ""
            for i in range(nx):
                a = m.spec.get((i, j)); h = hardness(a[0]) if a and a[1] >= 3 else None
                row += " " if h is None else "." if h < .35 else ":" if h < .5 else "+" if h < .6 else "#"
            print(row)
        print("谱硬度 . <.35  : <.5  + <.6  # ≥.6   (空白=样本<3 s)")
