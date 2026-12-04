"""帧判稳：dwell 跟梯度不跟预算。两帧之差小于泊松噪声 → 仪器已稳 → go；在变（上升沿或下降沿）→ hold，3τ 兜底。
上升沿提前走是 false-safe 方向，所以"在变就不走"是硬规则。"""
import math
from config import LAG_TAU, UB_K, Q_STEP

class Dwell:
    def __init__(s, tau=LAG_TAU, refresh=1.6, k=UB_K, qstep=Q_STEP):
        s.tau, s.refresh, s.k, s.qstep = tau, refresh, k, qstep
        s.t0 = 0.0; s.frames = []
    def start(s, t):
        s.t0 = t; s.frames = []; s.last_frame = None
    def elapsed(s, t): return t - s.t0
    def feed(s, t, val, cps, frame=None):
        """返回 "hold" | "go"。
        只计 start 之后 ≥ 1 个刷新周期的样本（到格时的保持值描述的是来路，不是这一格）；
        去重：给了仪器帧号就按帧号（同一帧的两份拷贝不是"一致"），否则按时间间隔 ≥ refresh。"""
        fresh = s.elapsed(t) >= s.refresh - 1e-9
        if frame is not None: new = frame != s.last_frame
        else: new = not s.frames or t - s.frames[-1][0] >= s.refresh - 1e-9
        if fresh and new:
            s.frames.append((t, val)); s.last_frame = frame
        if s.elapsed(t) >= 3 * s.tau: return "go"
        if len(s.frames) < 2: return "hold"
        (_, v1), (_, v2) = s.frames[-2], s.frames[-1]
        n = max(cps or 0.0, 0.0) * s.refresh
        mean = 0.5 * (v1 + v2)
        thr = 2 * s.qstep if n <= 0 else max(s.k * math.sqrt(2) * mean / math.sqrt(n), 2 * s.qstep)
        return "go" if abs(v2 - v1) < thr else "hold"
