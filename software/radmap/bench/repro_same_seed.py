"""10-08 验收：`guard_bayes` 同种子跑两次必须一模一样（除墙钟耗时）。

为什么单独一个脚本：`bench_bayes.py` 一次跑 120 个种子对（≈40 min），而"可复现"只需要
两个模式共用同一条随机源、不引入第二处随机（GMRF / 反演都是确定性的）。这个脚本跑的是
**整条链路**（定位噪声、计数噪声、反演、GMRF、任务决策），不是单测里的小函数。

用法：`python3 bench/repro_same_seed.py [S0,S4] [0,1]`
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from run_sim import run
from bench.scenarios import SCENARIOS, LOC
from bench.run_bench import miss_count, coverage

# 参与比对的字段：影响判定/地图的全都在；wall time 天然不同，排除。
FIELDS = ("false_safe", "false_hot", "t", "sat_s", "peak", "cells", "retreats",
          "unreachable", "partial", "stale_cells", "inv_calls", "inv_fail",
          "inv_merged", "model_peak", "gmrf_calls", "gmrf_vetoed")


def once(scn, seed):
    res, m, _ = run("guard_bayes", LOC, seed=seed, scenario=scn)
    out = {f: res.get(f) for f in FIELDS}
    out["miss"] = miss_count(m, scn, res["t"])
    out["coverage"] = coverage(m)
    out["inv_hist"] = res.get("inv_hist")
    return out


def main(argv):
    names = [x for x in (argv[0].split(",") if argv else ["S0", "S4"])]
    seeds = [int(x) for x in (argv[1].split(",") if len(argv) > 1 else ["0", "1"])]
    by = {s.name: s for s in SCENARIOS}
    bad = 0
    for name in names:
        for seed in seeds:
            a = once(by[name], seed)
            b = once(by[name], seed)
            diff = [k for k in a if a[k] != b[k]]
            print("%s seed=%d 一致" % (name, seed) if not diff else
                  "%s seed=%d 不一致: %s" % (name, seed, {k: (a[k], b[k]) for k in diff}), flush=True)
            bad += bool(diff)
    print("结论：%d 对全一致" % (len(names) * len(seeds)) if not bad else "结论：%d 对不一致" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
