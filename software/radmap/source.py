"""虚拟点源 + 仪器模型（含过载折返与滞后）。仿真专用。"""
import random
import math
from config import SAT, LAG_TAU, BG, CPS_PER_USVH, Q_STEP, RATIO_BG, RATIO_SRC

class Source:
    def __init__(s, x, y, k=2000.0): s.x, s.y, s.k = x, y, k   # k = 1 m 处剂量率
    def dose(s, x, y):
        return BG + s.k / ((x - s.x) ** 2 + (y - s.y) ** 2 + 0.01)

def fold(d):
    """过载：超过 SAT 后读数反而下降（假安全的来源）"""
    return d if d <= SAT else max(0.0, SAT - 0.8 * (d - SAT))

class PDSGO:
    def __init__(s, flag_prob=0.5, noise="gauss", real=False, bias=1.0):
        s.real = real; s.bias = bias; s.held = BG; s.acc = 9.0; s.noise = noise; s.y = BG; s.flag_prob = flag_prob; s.over = False
        s.frame = 0                                   # 刷新计数：真机用读数的 time 字段，这里用帧号去重
    def step(s, true_dose, dt):
        f = fold(true_dose)
        s.y += (f - s.y) * dt / LAG_TAU
        if true_dose > SAT * 1.1: s.over = random.random() < s.flag_prob  # 状态位不可靠
        else: s.over = False
    def sample(s):
        v, o = s._sample()
        if not s.real: return v * s.bias, o
        s.acc += 1.0                                  # 手册：剂量率每 1.6 s 刷新，分辨率 1 µR/h
        if s.acc >= 1.6: s.acc = 0.0; s.held = round(v * s.bias / Q_STEP) * Q_STEP; s.frame += 1
        return s.held, o
    def _sample(s):
        if s.noise == "poisson":   # 指数滤波后的计数噪声：σ = √(y/(CPS·2τ))
            return max(0.0, random.gauss(s.y, math.sqrt(max(s.y, 0.0) / (CPS_PER_USVH * 2 * LAG_TAU)))), s.over
        return max(0.0, s.y * random.gauss(1, 0.05)), s.over

SPEC_BG = (0.40, 0.30, 0.15, 0.10, 0.05)     # 本底谱（仿真假设）
SPEC_SRC = (0.05, 0.15, 0.40, 0.30, 0.10)    # 点源谱（仿真假设，偏硬）
def windows(true_dose, val, rng=random):
    """按本底/点源剂量占比混合 5 窗谱，cps=val·CPS_PER_USVH，泊松噪声（高斯近似）。
    true_dose=真实剂量率（µSv/h），val=读数；不再内部反推剂量（场景剂量是时变的）。"""
    d = true_dose; fs = (d - BG) / d if d > 0 else 0.0
    cps = val * (RATIO_BG * (1 - fs) + RATIO_SRC * fs)   # 比值随谱变化
    win = [max(0.0, rng.gauss(cps * ((1 - fs) * b + fs * c), math.sqrt(max(cps, 0) * ((1 - fs) * b + fs * c))))
           for b, c in zip(SPEC_BG, SPEC_SRC)]
    return sum(win), win


def _seg_in_rect(sx, sy, ex, ey, x0, y0, x1, y1):
    """线段 (sx,sy)-(ex,ey) 穿过轴对齐矩形 [x0,x1]×[y0,y1] 的长度（米）。Slab 法。"""
    dx, dy = ex - sx, ey - sy
    seg_len = math.hypot(dx, dy)
    if seg_len == 0.0:
        return 0.0
    invx = 1.0 / dx if dx != 0.0 else None
    invy = 1.0 / dy if dy != 0.0 else None
    tmin, tmax = 0.0, 1.0
    if invx is None:
        if sx < x0 or sx > x1:
            return 0.0
    else:
        t1, t2 = (x0 - sx) * invx, (x1 - sx) * invx
        if t1 > t2:
            t1, t2 = t2, t1
        tmin, tmax = max(tmin, t1), min(tmax, t2)
        if tmin > tmax:
            return 0.0
    if invy is None:
        if sy < y0 or sy > y1:
            return 0.0
    else:
        t1, t2 = (y0 - sy) * invy, (y1 - sy) * invy
        if t1 > t2:
            t1, t2 = t2, t1
        tmin, tmax = max(tmin, t1), min(tmax, t2)
        if tmin > tmax:
            return 0.0
    return seg_len * (tmax - tmin)


class Scenario:
    """仿真场景 = 地面真值剂量场：若干点源（可时变、可遮挡）。

    dose(t, x, y)  返回 t 时刻 (x,y) 处真实剂量率（µSv/h，含本底）。
    source_positions(t=None)  返回真源位置（t 给定则只含 t 时刻在场者），供漏检统计。

    只新增，不改 Source / PDSGO / fold / windows 的行为。
    """

    def __init__(self, name, sources, mu=0.0, obstacles=(), bg=BG):
        self.name = name
        # sources: (x, y, k, t_on, t_off)；t_on/t_off=None 表示无界
        self.sources = [(float(x), float(y), float(k), t_on, t_off) for (x, y, k, t_on, t_off) in sources]
        self.mu = float(mu)                                  # 线性衰减系数（1/m），<=0 表示无遮挡
        self.obstacles = [tuple(map(float, o)) for o in obstacles]   # (x0,y0,x1,y1)
        self.bg = float(bg)

    def _active(self, t, s):
        _, _, _, t_on, t_off = s
        if t_on is not None and t < t_on:
            return False
        if t_off is not None and t >= t_off:
            return False
        return True

    def _shielding(self, sx, sy, x, y):
        """源→测点连线穿过所有遮挡矩形段长之和的衰减 exp(-mu·ΣL)。"""
        if self.mu <= 0.0 or not self.obstacles:
            return 1.0
        total = 0.0
        for (x0, y0, x1, y1) in self.obstacles:
            total += _seg_in_rect(sx, sy, x, y, x0, y0, x1, y1)
        return math.exp(-self.mu * total)

    def dose(self, t, x, y):
        d = self.bg
        for s in self.sources:
            if not self._active(t, s):
                continue
            sx, sy, k, _, _ = s
            d += k / ((x - sx) ** 2 + (y - sy) ** 2 + 0.01) * self._shielding(sx, sy, x, y)
        return d

    def source_positions(self, t=None):
        """真源位置。t 为 None 返回全部；否则只返回 t 时刻在场的源。"""
        if t is None:
            return [(s[0], s[1]) for s in self.sources]
        return [(s[0], s[1]) for s in self.sources if self._active(t, s)]
