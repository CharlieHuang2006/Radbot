"""compare_ub.py — A/B the per-cell bound: old normal (N + K√N) vs Gamma posterior, same seeds.

python3 tools/compare_ub.py            # prints a table; writes tools/compare_ub_result.json

Metrics per run, over all mapped cells, against the simulator's ground truth at cell centre:
  false_safe   true ≥ KEEP but map < SAFE           (the error that counts)
  false_hot    true < SAFE but map ≥ KEEP           (costs a detour)
  under        map < true                           (bound failed to cover the truth)
  t            mission time (s), retreats           (cost of being more conservative)
"""
import json, os, sys, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import run_sim as R
from config import AREA, KEEP, SAFE

def score(m, src):
    under = 0
    for (i, j), v in m.v.items():
        cx, cy = AREA[0] + (i + .5) * m.cell, AREA[1] + (j + .5) * m.cell
        if v < src.dose(cx, cy): under += 1
    return under

def main():
    seeds = range(1, 21)
    cases = [(loc, k) for loc in ("rtk", "gps") for k in (300.0, 2000.0)]   # weak / strong source
    out = []
    for loc, k in cases:
        for stat in ("normal", "gamma"):
            rows = []
            for sd in seeds:
                r, m, src = R.run("guard_ub", loc, seed=sd, noise="poisson", k=k, ub_stat=stat)
                rows.append(dict(fs=r["false_safe"], fh=r["false_hot"], under=score(m, src), cells=r["cells"],
                                 t=r["t"], retreats=r["retreats"], peak=r["peak"]))
            agg = {key: sum(x[key] for x in rows) for key in ("fs", "fh", "under", "cells")}
            agg.update(t_mean=round(st.mean(x["t"] for x in rows)), retreats=sum(x["retreats"] for x in rows),
                       peak_max=max(x["peak"] for x in rows))
            out.append(dict(loc=loc, k=k, stat=stat, runs=len(rows), **agg))
    print(f"{'loc':4} {'source':>6} {'bound':7} {'false_safe':>10} {'false_hot':>9} {'under/cells':>13} {'t_mean':>7} {'retreats':>8}")
    for o in out:
        print(f"{o['loc']:4} {o['k']:>6.0f} {o['stat']:7} {o['fs']:>10} {o['fh']:>9} {o['under']:>6}/{o['cells']:<6} {o['t_mean']:>7} {o['retreats']:>8}")
    json.dump(out, open(os.path.join(HERE, "compare_ub_result.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
