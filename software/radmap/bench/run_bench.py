"""第 10 轮基准（Atlas，10-01）：多场景 × 多种子跑 run_sim 各模式。

输出：
- bench/results.json：逐种子明细（`rows`，全确定），加 `timing`（墙钟，非确定）
- bench/results.md：按 (场景, 模式) 聚合的汇总表

第一指标 false_safe（假安全）；另报 false_hot（假热）、miss（源漏检）、sat_s、peak、耗时。

可复现：run() 开头 random.seed(seed)，无其它随机源；`rows` 同种子两次逐字相同。
`timing` 是墙钟，不参与可复现性对比。
"""
import json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import AREA
from run_sim import run
from bench.scenarios import SCENARIOS, MODES, SEEDS, LOC, DETECT_USVH, DETECT_RADIUS


def miss_count(m, scenario, t_end, measured_only=False):
    """源漏检（工单定义）：每个真源（t_end 时仍在场）1 m 内没有任何格被标为高于本底显著，算漏检一次。

    高于本底显著 = 格值 ≥ DETECT_USVH（=1.0 µSv/h = 5×BG）；1 m = DETECT_RADIUS。
    measured_only=True：只认"本格自己测到过"的格，排除路径先验注入出来的高值（10-03 起两套数都报）。
    """
    misses = 0
    if measured_only:
        cells = [(k, m.v[k]) for k in getattr(m, "measured", set()) if k in m.v]
    else:
        cells = list(m.v.items())
    for (sx, sy) in scenario.source_positions(t_end):
        found = False
        for (i, j), v in cells:
            cx = AREA[0] + (i + 0.5) * m.cell
            cy = AREA[1] + (j + 0.5) * m.cell
            if math.hypot(cx - sx, cy - sy) <= DETECT_RADIUS and v >= DETECT_USVH:
                found = True
                break
        if not found:
            misses += 1
    return misses


def coverage(m):
    """10-12（Gary 追加）：覆盖率 = 实测格 / 全图格（%）。全图格按地图自己的 cell 算。
    零漏检会掩盖"根本没走"：S3b 的弱源就在没走的车道上。"""
    nx = int((AREA[2] - AREA[0]) / m.cell)
    ny = int((AREA[3] - AREA[1]) / m.cell)
    return round(100.0 * len(getattr(m, "measured", ())) / (nx * ny), 1)


def active_sources(scn, t_end):
    """t_end 时仍在场的真源（按强度 k 降序：强源在前）。"""
    out = [s for s in scn.sources
           if (s[3] is None or t_end >= s[3]) and (s[4] is None or t_end < s[4])]
    return sorted(out, key=lambda s: -s[2])


def miss_by_source(m, scn, t_end):
    """10-12（Gary 20:44 追加）：漏检**按源分列**，返回 [(k, 是否漏检), ...]（强源在前）。

    为什么必须分列：`miss_count` 只报"几个源没测到"。keepout 模式里强源 1 m 内永远没有实测格
    （keepout 半径 = √(k/SAFE)，k=2000 时 4.47 m），于是每跑都被算成 1 个漏检，被误读成
    "弱源漏检"——S3b 的弱源其实 20/20 都测到了。分列之后这种误读不会再发生。
    """
    cells = [(k, m.v[k]) for k in getattr(m, "measured", set()) if k in m.v]
    out = []
    for s in active_sources(scn, t_end):
        found = False
        for (i, j), v in cells:
            cx = AREA[0] + (i + 0.5) * m.cell
            cy = AREA[1] + (j + 0.5) * m.cell
            if math.hypot(cx - s[0], cy - s[1]) <= DETECT_RADIUS and v >= DETECT_USVH:
                found = True
                break
        out.append((round(s[2], 1), 0 if found else 1))
    return out


def bench_one(scn, mode, seed):
    """跑一次，返回 (确定性指标 dict, 墙钟秒)。"""
    t0 = time.time()
    res, m, _ = run(mode, LOC, seed=seed, scenario=scn)
    wall = time.time() - t0
    row = {
        "scenario": scn.name,
        "mode": mode,
        "seed": seed,
        "false_safe": res["false_safe"],
        "false_hot": res["false_hot"],
        "miss": miss_count(m, scn, res["t"]),
        "miss_measured": miss_count(m, scn, res["t"], measured_only=True),
        "miss_src": miss_by_source(m, scn, res["t"]),      # 10-12：按源分列（强源/弱源），修"漏检=弱源漏检"的误读
        "nsrc": len(scn.source_positions(res["t"])),
        "sat_s": res["sat_s"],
        "peak": res["peak"],
        "cells": res["cells"],
        "coverage": coverage(m),          # 10-12：实测格 / 全图格（%）。没走的地方既不算假安全也不算漏检，会掩盖"没走"
        "t": res["t"],
        "retreats": res["retreats"],
        "unreachable": res.get("unreachable", 0),
        "partial": res.get("partial", 0),
        "stale": res.get("stale_cells", 0),     # 10-08 验收：过期格（>400 s 未复测 = 未知，只有 post 系有格龄）
    }
    return row, round(wall, 3)


def _summary(rows):
    """按 (scenario, mode) 聚合：假安全/假热/饱和取 20 种子均值，漏检取 总和/可能。"""
    by = {}
    for r in rows:
        key = (r["scenario"], r["mode"])
        b = by.setdefault(key, {"fs": 0.0, "fh": 0.0, "miss": 0, "miss_m": 0, "possible": 0,
                                "sat": 0.0, "un": 0, "cov": 0.0, "t": 0.0, "part": 0, "st": 0,
                                "ms": [0, 0], "ps": [0, 0]})
        b["fs"] += r["false_safe"]; b["fh"] += r["false_hot"]
        b["miss"] += r["miss"]; b["miss_m"] += r.get("miss_measured", r["miss"])
        b["possible"] += r["nsrc"]
        b["sat"] += r["sat_s"]
        b["un"] += r.get("unreachable", 0)
        b["cov"] += r.get("coverage", 0.0)          # 10-12
        b["t"] += r["t"]                            # 10-12：任务时长变化要写实数
        b["part"] += r.get("partial", 0)
        b["st"] += r.get("stale", 0)                # 10-08：过期格（未知，不是安全）
        for i, (_k, missed) in enumerate(r.get("miss_src", [])):    # 10-12：按源分列（强源在前）
            if i < 2:
                b["ms"][i] += missed
                b["ps"][i] += 1
    n = len(SEEDS)
    out = {}
    for (scn, mode), b in by.items():
        out[(scn, mode)] = {
            "false_safe_mean": round(b["fs"] / n, 2),
            "false_hot_mean": round(b["fh"] / n, 2),
            "miss": b["miss"],
            "miss_measured": b["miss_m"],
            "possible": b["possible"],
            "sat_s_mean": round(b["sat"] / n, 1),
            "unreachable_mean": round(b["un"] / n, 2),   # 10-09：被堵车道数，收工不等于干完
            "partial_mean": round(b["part"] / n, 2),      # 10-12：进去过、被堵在中途的车道
            "coverage_mean": round(b["cov"] / n, 1),      # 10-12：覆盖率 %（实测格 / 全图格）
            "stale_mean": round(b["st"] / n, 1),          # 10-08：过期格（只有 post 系有格龄）
            "t_mean": round(b["t"] / n, 0),               # 10-12：收工时刻均值（s）
            "miss_strong": b["ms"][0], "possible_strong": b["ps"][0],   # 10-12：按源分列（强源）
            "miss_weak": b["ms"][1], "possible_weak": b["ps"][1],      # 10-12：按源分列（弱源，只有 ≥2 源的场景有）
        }
    return out


def run_all(seeds=None):
    """跑全部场景×模式×种子，返回 (rows, timing)。"""
    seeds = SEEDS if seeds is None else seeds
    rows, timing = [], []
    n_total = len(SCENARIOS) * len(MODES) * len(seeds)
    done = 0
    for scn in SCENARIOS:
        for mode in MODES:
            for seed in seeds:
                row, wall = bench_one(scn, mode, seed)
                rows.append(row)
                timing.append({"scenario": scn.name, "mode": mode, "seed": seed, "runtime_s": wall})
                done += 1
                if done % 40 == 0:
                    print("  %d/%d ..." % (done, n_total), flush=True)
    return rows, timing


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    rows, timing = run_all()
    with open(os.path.join(here, "results.json"), "w") as f:
        json.dump({"rows": rows, "timing": timing}, f, sort_keys=True, indent=1)

    sm = _summary(rows)
    rt = {}
    for t in timing:
        rt.setdefault((t["scenario"], t["mode"]), []).append(t["runtime_s"])
    lines = ["# 第 10 轮基线表（%d 种子；loc=%s，noise=gauss）" % (len(SEEDS), LOC), "",
             "漏检两列按源分列（10-12，Gary 20:44）：强源 = 该场景 k 最大的源；弱源 = 次强的源（单源场景写 —）。"
             "keepout 模式里强源 1 m 内永远没有实测格（keepout 半径 √(k/SAFE)），所以\"源漏检\"总数恒含强源那 1 个，"
             "不能当成弱源漏检。",
             "",
             "| 场景 | 模式 | 假安全(均) | 假热(均) | 源漏检 | 漏检(仅实测格) | 漏检强源 | 漏检弱源 | 饱和s(均) | 不可达车道(均) | 部分覆盖车道(均) | 覆盖率% | 过期格 | 收工s(均) | 平均耗时s |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for scn in SCENARIOS:
        for mode in MODES:
            s = sm[(scn.name, mode)]
            rts = rt[(scn.name, mode)]
            weak = ("%d/%d" % (s["miss_weak"], s["possible_weak"])) if s["possible_weak"] else "—"
            st = ("%.1f" % s["stale_mean"]) if mode.startswith("guard_post") else "—"
            lines.append("| %s | %s | %.2f | %.2f | %d/%d | %d/%d | %d/%d | %s | %.1f | %.2f | %.2f | %.1f | %s | %.0f | %.3f |" % (
                scn.name, mode, s["false_safe_mean"], s["false_hot_mean"],
                s["miss"], s["possible"], s["miss_measured"], s["possible"],
                s["miss_strong"], s["possible_strong"], weak,
                s["sat_s_mean"], s["unreachable_mean"], s["partial_mean"], s["coverage_mean"], st,
                s["t_mean"], sum(rts) / len(rts)))
    md = "\n".join(lines) + "\n"
    with open(os.path.join(here, "results.md"), "w") as f:
        f.write(md)
    print(md)


if __name__ == "__main__":
    main()
