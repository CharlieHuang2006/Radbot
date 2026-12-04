"""10-08 总表：`guard_bayes`（单格后验 + 路径先验 + 反演 + GMRF + 五窗）vs 旧模式，S0–S4+S3b × 20 种子。

为什么单独一张表，不并进 `bench/run_bench.py`：
- 10-12 的基线表要能逐行对比（判据是「假安全 720 行 0 变化」），加一个模式会让对比脚本失去对象；
- `guard_bayes` 每次跑要调 20–40 次反演 + GMRF（实测 5–25 s/跑），和基线表混跑会把基线表从几分钟拖到半小时。

输出：
- `bench/results_bayes.json`：逐种子明细 + 每源反演检出（`inv_detect`）
- `bench/results_bayes.md`：guard_bayes vs 每个场景现有最佳旧模式（假安全→漏检→假热→覆盖率排序挑）

指标口径与 `bench/run_bench.py` 一致（复用 `miss_count`/`miss_by_source`/`coverage`），另外加：
- `inv_detect`：每个真源是否被**某一次**反演在 1 m 内、且 max(σx,σy) ≤ INV_MERGE_SIGMA 标出（Gary 20:44：只计 σ≤1 m 的源）
- `inv_merged` / `gmrf_s` / `gmrf_vetoed`：并入次数、GMRF 耗时、被残差否决的格次
"""
import json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import INV_MERGE_SIGMA, INV_MERGE_MIN_SNR, INV_MERGE_MIN_K, INV_MODEL_TTL
from run_sim import run
from bench.scenarios import SCENARIOS, SEEDS, LOC, DETECT_RADIUS
from bench.run_bench import miss_count, miss_by_source, coverage, active_sources, _summary

MODE = "guard_bayes"



def inv_detect(res, scn, radius=DETECT_RADIUS, sigma_max=INV_MERGE_SIGMA):
    """每个真源是否被反演标出：某次反演的源在 radius 内、且 max(σx,σy) ≤ sigma_max。

    只计 σ 可信的源（Gary 20:44 裁决）：σ 不可信的源位置就是猜的，不能算「标出」。
    σ 未知也不算（L02：未知不是 0）。
    """
    out = []
    for s in active_sources(scn, res["t"]):
        hit = False
        for h in res.get("inv_hist") or []:
            for q in h.get("sources") or []:
                sx, sy = q.get("sigma_x"), q.get("sigma_y")
                if sx is None or sy is None: continue
                if max(sx, sy) > sigma_max: continue
                if math.hypot(q["x"] - s[0], q["y"] - s[1]) <= radius:
                    hit = True; break
            if hit: break
        out.append((round(s[2], 1), 0 if hit else 1))
    return out


def _sigma_stats(res, sigma_max=INV_MERGE_SIGMA, min_snr=INV_MERGE_MIN_SNR):
    """反演源的位置 σ 分布（10-14 的口径：max(σx,σy)），只统计**强度显著**的源。

    为什么要进表：σ≤1 m 是 Gary 19:55 定的采信门槛，如果场景里所有窗口的 σ 都 >1 m，
    那 INV_MERGE 等于没开——这件事必须在表里看得见，不能只写一句「没效果」。
    k=0 / k<2σ_k 的拟合并未声称「这里有个源」，它们的 σ 再小也不算数（10-08：S2 空场给 k=0、σ=0.75）。
    """
    sigs, hits = [], 0
    for h in res.get("inv_hist") or []:
        ok = False
        for q in h.get("sources") or []:
            sx, sy, k, sk = q.get("sigma_x"), q.get("sigma_y"), q.get("k"), q.get("sigma_k")
            if sx is None or sy is None or k is None or sk is None: continue
            if not (float(k) > 0.0 and float(k) >= float(min_snr) * float(sk)): continue
            s = max(float(sx), float(sy)); sigs.append(s)
            if s <= sigma_max: ok = True
        hits += 1 if ok else 0
    sigs.sort()
    med = round(sigs[len(sigs) // 2], 2) if sigs else None
    return med, hits, len(sigs)


def bench_one(scn, seed):
    """跑一次 guard_bayes，返回与 run_bench 同口径的一行（外加反演/GMRF 指标）。"""
    t0 = time.time()
    res, m, _ = run(MODE, LOC, seed=seed, scenario=scn)
    wall = time.time() - t0
    sig_med, trusted_calls, n_sig = _sigma_stats(res)
    return {"scenario": scn.name, "mode": MODE, "seed": seed,
            "false_safe": res["false_safe"], "false_hot": res["false_hot"],
            "miss": miss_count(m, scn, res["t"]),
            "miss_measured": miss_count(m, scn, res["t"], measured_only=True),
            "miss_src": miss_by_source(m, scn, res["t"]),
            "inv_detect": inv_detect(res, scn),
            "nsrc": len(scn.source_positions(res["t"])),
            "sat_s": res["sat_s"], "peak": res["peak"], "cells": res["cells"],
            "coverage": coverage(m), "t": res["t"], "retreats": res["retreats"],
            "unreachable": res.get("unreachable", 0), "partial": res.get("partial", 0),
            "stale": res.get("stale_cells", 0),          # 10-08 验收：过期格（>2×20m/0.1m/s 未复测=未知，10-11）
            "inv_calls": res["inv_calls"], "inv_merged": res["inv_merged"],
            "gmrf_calls": res["gmrf_calls"], "gmrf_s": res["gmrf_s"],
            "gmrf_vetoed": res.get("gmrf_vetoed", 0), "runtime_s": round(wall, 3),
            "inv_sigma_med": sig_med, "inv_trusted_calls": trusted_calls, "inv_sigma_n": n_sig,
            "model_cells": res.get("model_peak", 0)}


def bench_bayes(seeds=None, partial_path=None):
    """跑全部场景 × 种子。每跑完一行就把已完成的行落盘（`partial_path`）。

    为什么：10-08 总表 120 跑 ≈ 40 min，21:53 有过一次进程被外部中止、整张表作废。
    落盘的不是最终表，只是「已经跑完的种子」；重跑时可用 `--seeds` 或人工挑种子补。
    """
    seeds = SEEDS if seeds is None else seeds
    rows = []
    for scn in SCENARIOS:
        for seed in seeds:
            row = bench_one(scn, seed)
            rows.append(row)
            print("  %s seed=%d fs=%s fh=%s miss=%s/%s t=%s (%.1f s)" % (
                scn.name, seed, row["false_safe"], row["false_hot"], row["miss"],
                row["nsrc"], row["t"], row["runtime_s"]), flush=True)
            if partial_path:
                with open(partial_path, "w") as f:
                    json.dump({"rows": rows}, f, sort_keys=True, indent=1)
    return rows



def _agg(rows):
    """按场景聚合 guard_bayes（口径同 run_bench._summary，加反演检出/耗时）。"""
    by = {}
    for r in rows:
        b = by.setdefault(r["scenario"], {"n": 0, "fs": 0.0, "fh": 0.0, "miss": 0, "miss_m": 0,
                                          "possible": 0, "cov": 0.0, "t": 0.0, "sat": 0.0,
                                          "un": 0, "part": 0, "stale": 0, "wall": 0.0, "merged": 0, "gmrf_s": 0.0,
                                          "det": 0, "det_possible": 0, "ds": [0, 0], "dp": [0, 0],
                                          "ms": [0, 0], "ps": [0, 0],
                                          "sig": [], "tc": 0, "mc": 0})
        b["n"] += 1; b["fs"] += r["false_safe"]; b["fh"] += r["false_hot"]
        b["miss"] += r["miss"]; b["miss_m"] += r.get("miss_measured", r["miss"])
        b["possible"] += r["nsrc"]; b["cov"] += r.get("coverage", 0.0); b["t"] += r["t"]
        b["sat"] += r["sat_s"]; b["un"] += r.get("unreachable", 0); b["part"] += r.get("partial", 0)
        b["stale"] += r.get("stale", 0)
        b["has_stale"] = b.get("has_stale", False) or ("stale" in r)   # 旧跑没记格龄 ⇒ 表里不能写 0.0（那是「没量」）
        b["wall"] += r.get("runtime_s", 0.0); b["merged"] += r.get("inv_merged", 0)
        b["gmrf_s"] += r.get("gmrf_s", 0.0)
        if r.get("inv_sigma_med") is not None: b["sig"].append(r["inv_sigma_med"])
        b["tc"] += r.get("inv_trusted_calls", 0); b["mc"] += r.get("model_cells", 0)
        for i, (_k, missed) in enumerate(r.get("inv_detect", [])):
            b["det"] += (0 if missed else 1); b["det_possible"] += 1
            if i < 2:                                  # 按 k 降序：0 = 强源，1 = 弱源（S3/S3b 才有弱源）
                b["ds"][i] += (0 if missed else 1); b["dp"][i] += 1
        for i, (_k, missed) in enumerate(r.get("miss_src", [])):
            if i < 2: b["ms"][i] += missed; b["ps"][i] += 1
    out = {}
    for scn, b in by.items():
        n = b["n"]
        sigs = sorted(b["sig"])
        out[scn] = {"false_safe_mean": round(b["fs"] / n, 2), "false_hot_mean": round(b["fh"] / n, 2),
                    "inv_sigma_med": (sigs[len(sigs) // 2] if sigs else None),
                    "inv_trusted_calls_mean": round(b["tc"] / n, 1),
                    "model_cells_mean": round(b["mc"] / n, 1),
                    "miss": b["miss"], "miss_measured": b["miss_m"], "possible": b["possible"],
                    "coverage_mean": round(b["cov"] / n, 1), "t_mean": round(b["t"] / n, 0),
                    "sat_s_mean": round(b["sat"] / n, 1), "unreachable_mean": round(b["un"] / n, 2),
                    "partial_mean": round(b["part"] / n, 2), "runtime_mean": round(b["wall"] / n, 1),
                    "stale_mean": round(b["stale"] / n, 1), "stale_measured": bool(b.get("has_stale")),
                    "inv_merged_mean": round(b["merged"] / n, 1), "gmrf_s_mean": round(b["gmrf_s"] / n, 2),
                    "detected": b["det"], "det_possible": b["det_possible"],
                    "det_strong": b["ds"][0], "det_strong_possible": b["dp"][0],
                    "det_weak": b["ds"][1], "det_weak_possible": b["dp"][1],
                    "miss_strong": b["ms"][0], "possible_strong": b["ps"][0],
                    "miss_weak": b["ms"][1], "possible_weak": b["ps"][1]}
    return out


def _old_best(old_rows):
    """每个场景挑现有最佳旧模式：假安全 → 漏检 → 假热 → 覆盖率（越大越好）。"""
    sm = _summary(old_rows)
    best = {}
    for (scn, mode), s in sm.items():
        key = (s["false_safe_mean"], s["miss"], s["false_hot_mean"], -s["coverage_mean"])
        if scn not in best or key < best[scn][0]:
            best[scn] = (key, mode, s)
    return best


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    seeds = SEEDS
    if argv and not argv[0].startswith("-"):
        seeds = [int(x) for x in argv[0].split(",")]
    here = os.path.dirname(os.path.abspath(__file__))
    rows = bench_bayes(seeds, partial_path=os.path.join(here, "results_bayes_partial.json"))
    with open(os.path.join(here, "results_bayes.json"), "w") as f:
        json.dump({"rows": rows}, f, sort_keys=True, indent=1)
    write_report(rows, seeds, here)


def write_report(rows, seeds, here=None):
    """把结果行写成 results_bayes.md。纯函数：拿 results_bayes.json 就能重排版，不必重跑 40 min。"""
    here = here or os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "results.json")) as f:
        old = json.load(f)["rows"]

    agg = _agg(rows)
    best = _old_best(old)
    lines = ["# 10-08 组合模式总表（%d 种子；loc=%s，noise=gauss）" % (len(seeds), LOC), "",
             "`guard_bayes` = 单格 Gamma 后验 + 路径先验 + 物理反演（INV_MERGE 只并可信源：位置 σ≤%.1f m、强度 k≥2σ_k 且 k≥KEEP=%.0f、与已测格相符、2 m 内合成一个、只填 keepout 圈内）" % (INV_MERGE_SIGMA, INV_MERGE_MIN_K),
             " + GMRF 残差修正（只升不降、残差否决）+ 五窗落盘。模型格是预测不是证据：带时间戳，%.0f s 没再被支撑就撤格（撤掉=回到「没证据」，不写安全）。" % INV_MODEL_TTL,
             "「旧最佳」= 该场景在 10-12 基线表（同一批 20 种子）里按 假安全→漏检→假热→覆盖率 最好的旧模式。",
             "「反演标出」= 真源被**某一次**反演的源落在 1 m 内、且该源 max(σx,σy) ≤ %.1f m（Gary 20:44 口径；σ 不可信不算标出）。强源 = 该场景 k 最大的源，弱源 = 次强的源（单源场景写 —）。" % INV_MERGE_SIGMA,
             "",
             "| 场景 | 模式 | 假安全(均) | 假热(均) | 源漏检 | 漏检(仅实测) | 漏检强源 | 漏检弱源 | 反演标出强源 | 反演标出弱源 | 反演源σ中位 | 合格源次(均) | 模型格(均) | 覆盖率% | 过期格 | 不可达 | 部分 | 收工s | 耗时s(均) | 并入次 | GMRF s |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for scn in SCENARIOS:
        g = agg[scn.name]
        weak = ("%d/%d" % (g["miss_weak"], g["possible_weak"])) if g["possible_weak"] else "—"
        sig = ("%.2f" % g["inv_sigma_med"]) if g["inv_sigma_med"] is not None else "—"
        ds = "%d/%d" % (g["det_strong"], g["det_strong_possible"]) if g["det_strong_possible"] else "—"
        dw = "%d/%d" % (g["det_weak"], g["det_weak_possible"]) if g["det_weak_possible"] else "—"
        lines.append("| %s | %s | %.2f | %.2f | %d/%d | %d/%d | %d/%d | %s | %s | %s | %s | %.1f | %.1f | %.1f | %.1f | %.2f | %.2f | %.0f | %.1f | %.1f | %.2f |" % (
            scn.name, MODE, g["false_safe_mean"], g["false_hot_mean"], g["miss"], g["possible"],
            g["miss_measured"], g["possible"], g["miss_strong"], g["possible_strong"], weak,
            ds, dw, sig, g["inv_trusted_calls_mean"], g["model_cells_mean"],
            g["coverage_mean"], g["stale_mean"], g["unreachable_mean"],
            g["partial_mean"], g["t_mean"], g["runtime_mean"], g["inv_merged_mean"], g["gmrf_s_mean"]))
        _key, omode, o = best[scn.name]
        oweak = ("%d/%d" % (o["miss_weak"], o["possible_weak"])) if o["possible_weak"] else "—"
        # 过期格只有 post 系（有格龄、10-11 时效）才有意义；max/ub 的格值不随时间变老，写 —
        # 旧跑（10-12 基线）根本没记格龄，别把「没量过」写成 0.0
        if not o.get("stale_measured"): o_stale = "—（旧跑未测）"
        elif not omode.startswith("guard_post"): o_stale = "—"
        else: o_stale = "%.1f" % o["stale_mean"]
        lines.append("| %s | %s（旧最佳） | %.2f | %.2f | %d/%d | %d/%d | %d/%d | %s | — | — | — | — | — | %.1f | %s | %.2f | %.2f | %.0f | — | — | — |" % (
            scn.name, omode, o["false_safe_mean"], o["false_hot_mean"], o["miss"], o["possible"],
            o["miss_measured"], o["possible"], o["miss_strong"], o["possible_strong"], oweak,
            o["coverage_mean"], o_stale, o["unreachable_mean"], o["partial_mean"], o["t_mean"]))

    hard = []
    for scn in SCENARIOS:
        g = agg[scn.name]; _k, _omode, o = best[scn.name]
        hard.append((scn.name, g["false_safe_mean"], o["false_safe_mean"],
                     g["false_safe_mean"] <= o["false_safe_mean"]))
    lower = [t[0] for t in hard if t[1] < t[2]]
    # 门槛 2 的另一半：漏检严格下降也算（比较同一旧最佳模式的源漏检总数）
    miss_drop = []
    for scn in SCENARIOS:
        g = agg[scn.name]; _k, _omode, o = best[scn.name]
        if g["miss"] < o["miss"]:
            miss_drop.append(scn.name)
    hit = sorted(set(lower) | set(miss_drop))
    need = [s for s in ("S1", "S2", "S4") if s in hit]
    detail = []
    for s in ("S1", "S2", "S4"):
        g = agg[s]; _k2, _m2, o2 = best[s]
        detail.append("%s 假安全 %.2f→%.2f、源漏检 %d→%d%s" % (
            s, o2["false_safe_mean"], g["false_safe_mean"], o2["miss"], g["miss"],
            "（降）" if (g["false_safe_mean"] < o2["false_safe_mean"] or g["miss"] < o2["miss"]) else "（未降）"))
    lines += ["", "## 硬门槛（工单 §验收）", "",
              "1. 每个场景 `guard_bayes` 假安全 ≤ 该场景旧最佳：" +
              ("全部满足" if all(t[3] for t in hard) else "不满足 " + ", ".join(t[0] for t in hard if not t[3])),
              "2. S1/S2/S4 中至少两个的假安全或漏检严格下降：" +
              ("满足（%d 个）" % len(need) if len(need) >= 2 else "未满足（只有 %d 个）" % len(need)) +
              "；" + "；".join(detail)]
    md = "\n".join(lines) + "\n"
    with open(os.path.join(here, "results_bayes.md"), "w") as f:
        f.write(md)
    print(md)


if __name__ == "__main__":
    main()
