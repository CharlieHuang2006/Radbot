"""仿真"放氯化钾"：用真实本底日志作基线，叠加 K-40(1.46 MeV) 的响应，检验 window_test 能否看出来，
并看不同的"窗口边界假设"下 5 个窗的表现有何不同。K-40 响应是粗模型：80% 康普顿连续谱(0~1244 keV，近似平坦) + 20% 全能峰(1460 keV)。"""
import json, math, random
import window_test as w
HYP = {"对数等分": [50, 101, 204, 412, 833, 1700], "线性等分": [50, 380, 710, 1040, 1370, 1700]}
def split(edges, comp=0.8, peak=0.2, E=1460, edge=1244):
    f = [0.0] * 5
    for i in range(5):
        lo, hi = edges[i], edges[i + 1]
        f[i] += comp * max(0, min(hi, edge) - max(lo, 50)) / (edge - 50)
        if lo <= E < hi: f[i] += peak
    return f
def poisson(lam):
    return max(0, round(random.gauss(lam, math.sqrt(lam)))) if lam > 30 else sum(1 for _ in range(1) if False) + _pois(lam)
def _pois(l):
    L, k, p = math.exp(-l), 0, 1.0
    while True:
        p *= random.random()
        if p <= L: return k
        k += 1
def run(added_cps, secs, edges, seed=1):
    random.seed(seed)
    bg = [r["window_cps"] for r in map(json.loads, open("logs/bg_indoor.jsonl")) if r.get("ok")]
    mean = [sum(r[i] for r in bg) / len(bg) for i in range(5)]
    f = split(edges)
    base = [[poisson(m) for m in mean] for _ in range(secs)]
    samp = [[poisson(m + added_cps * fi) for m, fi in zip(mean, f)] for _ in range(secs)]
    return f, base, samp
if __name__ == "__main__":
    for name, edges in HYP.items():
        f, b, s = run(15.0, 600, edges)
        print("\n=== 假设：%s  边界 %s keV" % (name, edges))
        print("K-40 在各窗的占比：", ["%.0f%%" % (x * 100) for x in f], "（假设总增加 15 cps，采 600 s）")
        w.compare(b, s)
    print("\n=== 灵敏度：W5 最少要多久才能看出（z>3），对数等分假设")
    for add in (2, 5, 15):
        for secs in (60, 300, 1200):
            f, b, s = run(add, secs, HYP["对数等分"]); a = sum(r[4] for r in b) / secs; c = sum(r[4] for r in s) / secs
            z = (c - a) / math.sqrt(a / secs + c / secs); print("加 %2d cps, 采 %4ds: W5 z=%+.1f %s" % (add, secs, z, "可见" if z > 3 else "看不出"))
