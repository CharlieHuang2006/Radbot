"""10-09 / 10-12：被堵车道必须出现在基准表里（不许静默完成，也不能只在内存里）。

10-09：_summary 要给出 `unreachable_mean`，results.md 要有一列。
10-12：`miss` 只报"几个源漏检"，keepout 模式强源永远漏 → 每次都被读成"弱源漏检"。
故加 `miss_by_source`（按源分列）与 `coverage`／`partial`，表里强源/弱源各一列。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench.run_bench import _summary, active_sources, miss_by_source
from bench.scenarios import SEEDS, scenario_s3b


def row(scn, mode, seed, un, **kw):
    r = dict(scenario=scn, mode=mode, seed=seed, false_safe=0, false_hot=0, miss=0,
             miss_measured=0, nsrc=1, sat_s=0, peak=0, cells=1, t=100, retreats=0,
             unreachable=un)
    r.update(kw)
    return r


class TestBenchSummaryUnreachable(unittest.TestCase):
    def test_unreachable_is_summarised(self):
        rows = [row("S0", "guard", s, 2 if s < 5 else 0) for s in SEEDS]
        sm = _summary(rows)
        self.assertIn("unreachable_mean", sm[("S0", "guard")],
                      "汇总表没有 unreachable 列：被堵车道在结果里看不见")
        self.assertAlmostEqual(sm[("S0", "guard")]["unreachable_mean"], 10.0 / len(SEEDS), places=2)

    def test_partial_and_coverage_are_summarised(self):
        rows = [row("S3", "guard", s, 0, partial=3, coverage=36.5) for s in SEEDS]
        sm = _summary(rows)[("S3", "guard")]
        self.assertAlmostEqual(sm["partial_mean"], 3.0, places=2, msg="表里没有部分覆盖车道数")
        self.assertAlmostEqual(sm["coverage_mean"], 36.5, places=2, msg="表里没有覆盖率")


class TestMissBySource(unittest.TestCase):
    """按源分列：S3b 强源 (8,8) keepout 半径 4.47 m ⇒ 1 m 内不可能有实测格，永远是"漏"；
    弱源 (8,15) 才是有没有走到的问题。分不清这两件事就是 10-08 那次误判的根源。"""

    def test_strong_and_weak_are_counted_separately(self):
        from run_sim import run
        scn = scenario_s3b()
        r, m, _ = run("guard_post", "rtk", seed=0, scenario=scn)
        ms = miss_by_source(m, scn, r["t"])
        self.assertEqual([k for k, _ in ms], [2000.0, 5.0], "源要按强度降序（强源在前）")
        self.assertEqual(ms[0][1], 1, "强源 1 m 内不该有实测格（keepout 4.47 m），应记漏检")
        self.assertEqual(ms[1][1], 0, "弱源 1 m 内应有实测格（10-12 验收 ≥18/20）")

    def test_active_sources_respects_the_time_window(self):
        from source import Scenario
        scn = Scenario("tmp", [(1.0, 1.0, 2000.0, None, 100.0), (2.0, 2.0, 5.0, 50.0, None)])
        self.assertEqual([round(s[2]) for s in active_sources(scn, 0.0)], [2000],
                         "t=0 时只有第一个源在场")
        self.assertEqual([round(s[2]) for s in active_sources(scn, 120.0)], [5],
                         "t=120 时第一个源已关、第二个源已开")
        self.assertEqual([round(s[2]) for s in active_sources(scn, 60.0)], [2000, 5],
                         "两个源同时在场的时刻要都列出来，且强源在前")


if __name__ == "__main__":
    unittest.main()
