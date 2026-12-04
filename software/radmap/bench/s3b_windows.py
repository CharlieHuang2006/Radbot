"""10-12：把 S3b 20 个种子的闭环测量窗口落盘，给 10-13 的反演复跑。

10-13 的可检测性结论：走到弱源 1 m 内、有 1 条 1 s 读数就能分辨（z≈11.6）；从 6.8 m 外驻留要 ≥1024 条。
所以 S3b 的漏检是**覆盖问题**不是灵敏度问题（Gary 2026-11-27 19:12 裁决：不加驻留模式，靠覆盖解决）。
本脚本只负责把"机器人实际测到哪些点"原样交出来，反演吃 `(x, y, usvh, hard)` 四个量就够。

跑法：python3 bench/s3b_windows.py
输出：bench/s3b_windows.json
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import AREA, SAT
from run_sim import run
from bench.scenarios import scenario_s3b, DETECT_USVH, DETECT_RADIUS, MODES, SEEDS, LOC, S3B_STRONG, S3B_WEAK


def weak_hits(m, weak, t_end):
    """弱源 DETECT_RADIUS 内、**本格实测到**且 ≥ DETECT_USVH 的格数（10-12 的"测到"判据）。"""
    n = 0
    for (i, j) in getattr(m, "measured", ()):
        if (i, j) not in m.v:
            continue
        cx = AREA[0] + (i + 0.5) * m.cell
        cy = AREA[1] + (j + 0.5) * m.cell
        if math.hypot(cx - weak[0], cy - weak[1]) <= DETECT_RADIUS and m.v[(i, j)] >= DETECT_USVH:
            n += 1
    return n


def points(m):
    """实测格 → [x, y, µSv/h, hard]；hard=SAT 截断被折返的强读数（反演侧按删失处理）。"""
    out = []
    for (i, j) in sorted(getattr(m, "measured", ())):
        if (i, j) not in m.v:
            continue
        out.append([round(AREA[0] + (i + 0.5) * m.cell, 3),
                    round(AREA[1] + (j + 0.5) * m.cell, 3),
                    round(m.v[(i, j)], 3),
                    bool(m.v[(i, j)] >= SAT)])
    return out


def main(mode="guard_post", seeds=None):
    seeds = SEEDS if seeds is None else seeds
    scn = scenario_s3b()
    weak = S3B_WEAK[:2]
    total = int((AREA[2] - AREA[0]) / 0.5) * int((AREA[3] - AREA[1]) / 0.5)
    out = {"scenario": "S3b", "mode": mode, "loc": LOC,
           "strong": list(S3B_STRONG), "weak": list(S3B_WEAK),
           "detect_usvh": DETECT_USVH, "detect_radius": DETECT_RADIUS,
           "total_cells": total, "seeds": []}
    hit = 0
    for seed in seeds:
        r, m, _ = run(mode, LOC, seed=seed, scenario=scn)
        n = weak_hits(m, weak, r["t"])
        hit += 1 if n else 0
        out["seeds"].append({"seed": seed, "t": r["t"], "cells": r["cells"],
                             "coverage": round(100.0 * len(getattr(m, "measured", ())) / total, 1),
                             "unreachable": r["unreachable"], "partial": r.get("partial", 0),
                             "near_weak": n, "points": points(m)})
        print("  seed=%2d 收工 %5.0f s 格=%4d 覆盖=%4.1f%% 弱源1m内实测=%d 不可达=%d 部分=%d"
              % (seed, r["t"], r["cells"], out["seeds"][-1]["coverage"], n,
                 r["unreachable"], r.get("partial", 0)), flush=True)
    out["summary"] = {"seeds_with_weak_hit": hit, "n": len(seeds)}
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "s3b_windows.json"), "w") as f:
        json.dump(out, f, sort_keys=True, indent=1)
    print("弱源 1 m 内有实测格的种子：%d/%d → bench/s3b_windows.json" % (hit, len(seeds)))


if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else "guard_post"
    main(m)
