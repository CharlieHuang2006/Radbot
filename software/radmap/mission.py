"""任务状态机：车道扫描 RUN；超阈值/疑似饱和/前方禁区 → RETREAT 沿来路退 → RETURN 回车道起点 → 下一车道。
step_measure=True 时 RUN 为走-停-测：目标是格中心（x、y 都取 (k+0.5)·cell，不是格边界——RTK ±2 cm 在边界上
会把一次测量劈到两格），到格后进入 MEASURE 子状态（measuring），
由 dwell.Dwell 按梯度决定何时走；retreat 条件在 MEASURE 中照样立即抢占。"""
import math
from config import *
from dwell import Dwell

SKIP_GIVEUP_S = 120.0   # 10-09：START/RETURN 态被堵后，最多纠缠这么久就放弃这条车道（记 unreachable 后换道）。
                        # 没有这个上限会 livelock：退开方向被边界夹住、读数一直高时永远退不开也永远不收工。
AT_START = 1.5          # 10-12：离车道这一端 ≤ 这么远才算"到了端点被堵"，否则算"路上过不去"（两种情况要分开报，
                        # 报告里才能说清是热区挡住了车道，还是根本走不过去）


def _away(x, y, trig, d):
    """从触发点朝外 d 米的点（夹在区域边距内）。方向退化用 +x。10-09。"""
    vx, vy = x - trig[0], y - trig[1]
    n = math.hypot(vx, vy)
    if n < 1e-6:
        vx, vy, n = 1.0, 0.0, 1.0
    tx, ty = x + d * vx / n, y + d * vy / n
    return (min(max(tx, AREA[0] + 0.5), AREA[2] - 0.5),
            min(max(ty, AREA[1] + 0.5), AREA[3] - 0.5))

class Mission:
    def __init__(s, stop=STOP, cell=CELL, step_measure=False):
        s.stop = stop; s.cell = cell; s.step = step_measure; s.ys = []; y = 1.0
        while y < AREA[3] - 0.5: s.ys.append(y); y += 2.0
        s.k = 0; s.near = AREA[0] + 1.0; s.far = AREA[2] - 1.0
        s.state = "START"; s.crumbs = []; s.retreats = 0; s.trig = None; s.skip = False
        s.unreachable = []          # 10-09：起点/回程被堵、整条车道没走成的记录（每车道一条；不许静默完成）
        # 10-12：一条车道有两个端，只有两端都走不进去才算不可达。
        s.attempts = []             # 每次在端点/路上被堵的明细（lane/end/at/val/t/reason）
        s.retry = []                # 待从另一端重进的 (lane, end, other)
        s.retry_seen = set()        # 排进过重试队列的车道（报告用：哪些车道真的重进过）
        s.in_retry = False          # 当前正跑的是"另一端重进"，不是主扫描
        s.done_lanes = set()        # 真正走完的车道（RUN 从头走到头）
        s.entered = set()           # 从任一端进去过（RUN 起过步）的车道；进去过就不是"整条不可达"
        s.trig_t = 0.0              # 10-09：本次撤退的触发时刻（放弃时限用）
        s.measuring = False; s.dwells = []; s.measured = set(); s.dw = Dwell(); s.nx = None
        s.arrive = max(0.15, 0.3 * cell)   # 到格阈值随格放大（gps σ 3 m 时 0.15 永远到不了）
    def _c(s, v, o=0.0): return o + ((v - o) // s.cell + 0.5) * s.cell   # 含 v 的格中心
    def _lane_done(s, swap=True):
        """swap=True：车道走完，车在 far 端，下一道从这边起。swap=False：撤退后 RETURN 回到 near 端，
        下一道也从 near 端起——否则 START 会斜穿整片未测区到对面（撤退在 START 态不触发，是 false-safe 路径）。

        10-12：只有 swap=True（RUN 从头走到头）才算这条车道走成；"另一端重进"跑完就直接结束重试队列，
        不能 k+1（否则会把后面的车道又走一遍）。
        """
        if s.in_retry:
            if swap: s.done_lanes.add(s.k)     # 重试走成才算走成；重试也失败（swap=False）不记
            s.in_retry = False; s.k = len(s.ys)
        else:
            if swap: s.done_lanes.add(s.k)
            s.k += 1
        s.state = "START"; s.nx = None; s.measuring = False
        if swap: s.near, s.far = s.far, s.near

    def _ly(s, k=None):
        k = s.k if k is None else k
        return s._c(s.ys[k], AREA[1]) if s.step else s.ys[k]

    def unreachable_lanes(s):
        """10-12：两端都没进去过的车道才叫不可达。从任一端进去过（RUN 起过步）但中途被堵的是"部分覆盖"，
        不能算整条不可达——那会低估覆盖（远端重进往往已经量了 15/20 m）。
        """
        return sorted({u["lane"] for u in s.unreachable} - s.done_lanes - s.entered)

    def partial_lanes(s):
        """10-12：进去过、但没走到头的车道（被热区堵在中间）。"""
        return sorted(s.entered - s.done_lanes)

    def _note_attempt(s, t, x, y, val, blocked, sus):
        """10-12：记一次"到不了"的明细。端点被堵 vs 路上过不去，分开记（Gary 要求写清原因）。

        10-12 返工：RUN 中途被堵也要记（原来只记 START/RETURN，于是"进去过但走一半"的车道
        既不在 unreachable 里也没有任何 attempt，等于静默少走）。同一条车道的同一端只留一条明细，
        重复被堵用 n 计数。
        """
        ly = s._ly()
        reason = "blocked-at-end" if math.hypot(x - s.near, y - ly) <= AT_START else "blocked-en-route"
        old = next((a for a in s.attempts if a["lane"] == s.k and abs(a["end"] - s.near) < 1e-6), None)
        if old is not None:
            old["n"] = old.get("n", 1) + 1
        else:
            s.attempts.append({"lane": s.k, "end": s.near, "lane_y": ly, "at": (x, y), "val": val,
                               "t": t, "reason": reason, "blocked": bool(blocked), "sus": bool(sus), "n": 1})
        if not any(u["lane"] == s.k for u in s.unreachable):
            s.unreachable.append({"lane": s.k, "end": s.near, "state": s.state,
                                  "at": (x, y), "val": val, "t": t,
                                  "blocked": bool(blocked), "sus": bool(sus), "reason": reason})

    def _tried(s, lane, end):
        return any(a["lane"] == lane and abs(a["end"] - end) < 1e-6 for a in s.attempts)

    def _after_skip(s):
        """10-12：这一端没走成。另一端还没试过 → 排进重试队列（主扫描走完后从那一端重进）；
        两端都试过 → 这条车道就是走不进去，换下一条。
        """
        if s.in_retry:
            s._lane_done(swap=False)
            return
        if not s._tried(s.k, s.far):
            s.retry.append((s.k, s.far, s.near))
            s.retry_seen.add(s.k)
        s._lane_done(swap=False)

    def _next_retry(s):
        """10-12：主扫描走完（k 越过最后一条车道）后，把排队的车道从另一端重进。返回 True 表示真收工。"""
        while s.retry:
            lane, end, other = s.retry.pop(0)
            if lane in s.done_lanes or s._tried(lane, end):
                continue
            s.k = lane; s.near, s.far = end, other
            s.state = "START"; s.nx = None; s.measuring = False; s.in_retry = True
            return False
        return True

    def update(s, est, val, sus, blocked, t=None, cps=None, frame=None):
        """返回 (目标点, done)。step_measure=True 时必须传 t（秒）和 cps；frame 为仪器帧号（真机用读数 time），用于去重。"""
        if s.step and t is None: raise ValueError("step_measure=True 需要 t（秒），否则 dwell 永远 hold")
        if t is None: t = 0.0
        x, y = est
        if s.k >= len(s.ys):
            if s._next_retry(): return None, True
        ly = s._ly()
        if s.state == "RUN":
            s.entered.add(s.k)     # 10-12：人已经在车道里就算"进去过"，不依赖 START→RUN 那一次赋值
        if not s.crumbs or math.hypot(x - s.crumbs[-1][0], y - s.crumbs[-1][1]) > 0.5:
            if val < SAFE and not sus: s.crumbs.append((x, y))
        if s.state in ("RUN", "START", "RETURN") and (val > s.stop or sus or blocked):
            s.skip = s.state != "RUN"
            s._note_attempt(t, x, y, val, blocked, sus)   # 10-12：RUN 中途被堵也要留痕（否则静默少走）
            s.trig_t = t
            s.state = "RETREAT"; s.retreats += 1; s.trig = (x, y); s.measuring = False; s.nx = None
        if s.state == "RETREAT":
            # 退够了就停：读数回到 SAFE 以下、不疑似、已出触发点 2 m 圈。先判再弹屑——原先先弹后判，
            # "到达面包屑"永远不成立，每次撤退都退完整条轨迹回原点，再从原点直线斜穿回车道（false-safe 路径）。
            if val < SAFE and not sus and math.hypot(x - s.trig[0], y - s.trig[1]) >= 2.0:
                if s.skip: s._after_skip(); return (s.near, ly), False
                s.state = "RETURN"; return (s.near, ly), False
            while len(s.crumbs) > 1 and (math.hypot(x - s.crumbs[-1][0], y - s.crumbs[-1][1]) < 0.3
                    or math.hypot(s.trig[0] - s.crumbs[-1][0], s.trig[1] - s.crumbs[-1][1]) < 2.0):
                s.crumbs.pop()
            if s.skip and len(s.crumbs) <= 1:
                # 10-09：没有退路可走时也要真的退开，不能一步判完这条车道。
                # 原来这里直接 _lane_done：起点有热源时 0.8 s 就把 8 条车道全跳完、任务报完成。
                # 但退开本身要有尽头：离触发点 3 m、或超时 SKIP_GIVEUP_S，就放弃这条车道（上面已记
                # unreachable）换下一条；否则退开方向被边界夹住时永远退不开也永远不收工（实测 livelock）。
                if (math.hypot(x - s.trig[0], y - s.trig[1]) >= 3.0
                        or (t - s.trig_t) >= SKIP_GIVEUP_S):
                    s._after_skip()
                    return (s.near, ly), False
                return _away(x, y, s.trig, 3.0), False
            tgt = s.crumbs[-1] if s.crumbs else (x, y)
            if len(s.crumbs) <= 1:
                if s.skip: s._after_skip()
                else: s.state = "RETURN"
            return tgt, False
        if s.state == "RETURN":
            tgt = (s.near, ly)
            # 10-12：撤退回到近端说明这条车道没走成——可能是 RUN 中途被堵（skip=False，原先这里直接
            # _lane_done 换下一条，另一端永远不试）。统一走 _after_skip：另一端没试过就排重试。
            if math.hypot(x - tgt[0], y - tgt[1]) < 0.3: s._after_skip(); return (s.near, ly), False
            return tgt, False
        if s.state == "START":
            tgt = (s.near, ly)
            if math.hypot(x - tgt[0], y - tgt[1]) < 0.3: s.state = "RUN"; s.nx = None; s.entered.add(s.k)
            return tgt, False
        if not s.step:                                     # RUN，连续模式（原行为）
            tgt = (s.far, ly)
            if math.hypot(x - tgt[0], y - tgt[1]) < 0.3: s._lane_done()
            return tgt, False
        sign = 1.0 if s.far > s.near else -1.0             # RUN，走-停-测
        if s.nx is None:                                   # 当前格中心仍在前方就先测它，否则下一格
            c = s._c(x, AREA[0]); s.nx = c if sign * (c - x) >= 0 else c + sign * s.cell
        if s.measuring:
            if s.dw.feed(t, val, cps, frame) == "go":
                s.dwells.append(s.dw.elapsed(t)); s.last_cell = (s.nx, ly); s.measured.add(s.last_cell); s.measuring = False
                s.nx += sign * s.cell
                if sign * (s.nx - s.far) > 0: s._lane_done(); return (s.near, ly), False
                return (s.nx, ly), False
            return (x, y), False
        if math.hypot(x - s.nx, y - ly) < s.arrive:
            s.measuring = True; s.dw.start(t); s.dw.feed(t, val, cps, frame)
            return (x, y), False
        return (s.nx, ly), False
