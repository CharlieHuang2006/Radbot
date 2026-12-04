"""guard_ub_adaptive 近距强源早停的复现（10-08 追加要求，Atlas）。

10-01 末尾记录：S3 强源原放 (3,2)（离起点近）会让 guard_ub_adaptive 在 t≈44 早停。
本脚本把那个几何单独拎出来跑，打印每步的任务状态，用来定位根因。不改任何生产代码。

跑法：python3 bench/repro_adaptive_earlystop.py
"""
import math
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import AREA, DT, STOP, VMAX, WMAX, KEEP, LAG_COMP
from source import PDSGO, windows, Scenario
from locator import Locator
from robot import Robot
from gridmap import RadMap, cell_for_sigma
from guard import Guard
from mission import Mission

SRC = (3.0, 2.0, 2000.0)     # 10-01 里触发早停的位置：离起点 (1.0, 0.5) 约 2.5 m


def trace(seed=0, tmax=600):
    import random
    random.seed(seed)
    scn = Scenario("repro", [SRC + (None, None)])
    dev = PDSGO(noise="gauss", real=True); lo = Locator("rtk"); r = Robot(1.0, 0.5)
    cell = cell_for_sigma(lo.sigma)
    m = RadMap("ub", cell=cell); g = Guard(True)
    mis = Mission(STOP, cell=cell, step_measure=True)
    est = (r.x, r.y); t = 0.0; val = 0.2; sus = False; nexts = 0.0; cps = None; t_read = None
    log = []
    while t < tmax:
        td = scn.dose(t, r.x, r.y)
        dev.step(td, DT)
        p = lo.sample(t, r.x, r.y)
        if p:
            est = (p[1], p[2]); m.add_pose(t, *est)
        if t >= nexts:
            nexts += 1.0
            val, over = dev.sample(); sus = g.check(val, over, *est)
            cps, _ = windows(td, val)
            if m.hist:
                px, py = m.pose_at(t - LAG_COMP)
                m.add(px, py, 500.0 if sus else val, hard=sus, counts=cps)
        blocked = m.keepout(est[0] + 0.5 * math.cos(r.th), est[1] + 0.5 * math.sin(r.th), KEEP,
                            inflate=2 if cell > 0.5 else 1)
        before = (mis.state, mis.k, mis.skip, mis.retreats)
        nd = len(mis.dwells)
        tgt, done = mis.update(est, val, sus, blocked, t=t, cps=cps, frame=dev.frame)
        if before != (mis.state, mis.k, mis.skip, mis.retreats):
            log.append((round(t, 1), before, (mis.state, mis.k, mis.skip, mis.retreats),
                        "val=%.1f sus=%s blocked=%s" % (val, sus, blocked)))
        if done:
            return t, mis, log, len(m.measured)
        if mis.measuring: r.step(0.0, 0.0, DT); t += DT; continue
        dx, dy = tgt[0] - est[0], tgt[1] - est[1]
        err = (math.atan2(dy, dx) - r.th + math.pi) % (2 * math.pi) - math.pi
        v = VMAX * max(0.3, 1 - max(0.0, val - 60.0) / (STOP - 60.0)) if abs(err) < 0.5 else 0.0
        r.step(v, max(-WMAX, min(WMAX, 2 * err)), DT); t += DT
    return t, mis, log, len(m.measured)


if __name__ == "__main__":
    for seed in (0, 1, 2):
        t, mis, log, ncell = trace(seed)
        done = mis.k >= len(mis.ys)          # 区别「真收工」和「跑到 600 s 上限」（trace 的上限，不是任务的）
        print("seed=%d  %s  格数=%d  retreats=%d  k=%d/%d  unreachable=%d  最终 state=%s"
              % (seed, ("收工 t=%.1f s" % t) if done else "到 600 s 上限仍未收工",
                 ncell, mis.retreats, mis.k, len(mis.ys),
                 len(getattr(mis, "unreachable", [])), mis.state))
        for item in log[:6]:
            print("   ", item)
        if len(log) > 6:
            print("    ... 共 %d 次状态/计数变化" % len(log))
    print()
    print("同一几何、把脚本自己的上限放到 3000 s（看真实收工时间）：")
    for seed in (0, 1, 2):
        t, mis, log, ncell = trace(seed, tmax=3000)
        done = mis.k >= len(mis.ys)
        print("  seed=%d  %s  格数=%d  unreachable=%d/8"
              % (seed, ("收工 t=%.0f s" % t) if done else "3000 s 仍未收工",
                 ncell, len(getattr(mis, "unreachable", []))))
    print()
    print("同一几何（强源 (3,2) k=2000）各模式 3 个种子（10-12 后：从另一端重进 + 覆盖率）：")
    from run_sim import run
    from bench.run_bench import miss_count, coverage
    for mode in ("naive", "guard", "guard_ub", "guard_ub_adaptive", "guard_post", "guard_post_path"):
        tot = dict(fs=0, fh=0, miss=0, cells=0, t=0, un=0, part=0, cov=0.0)
        for seed in (0, 1, 2):
            r, m, scn = run(mode, "rtk", seed=seed, scenario=Scenario("repro", [SRC + (None, None)]))
            tot["fs"] += r["false_safe"]; tot["fh"] += r["false_hot"]
            tot["miss"] += miss_count(m, scn, r["t"], measured_only=True)
            tot["cells"] += r["cells"]; tot["t"] += r["t"]; tot["un"] += r["unreachable"]
            tot["part"] += r.get("partial", 0); tot["cov"] += coverage(m)
        print("  %-18s 假安全=%.2f 假热=%.2f 漏检(实测)=%d/3 覆盖=%4.1f%% 收工=%.0f s 不可达车道=%.1f 部分覆盖=%.1f"
              % (mode, tot["fs"] / 3, tot["fh"] / 3, tot["miss"], tot["cov"] / 3,
                 tot["t"] / 3, tot["un"] / 3, tot["part"] / 3))

