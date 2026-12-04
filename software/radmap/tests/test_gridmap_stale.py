"""10-11：陈旧的证据不许宣称安全（S4：源搬走后，没再测过的格仍报 SAFE）。

L02：缺失不是 0 —— 一格最后一次本格读数超过时效后，"没有新证据"不等于"这里是本底"。
约定（理由见 config.POST_STALE_AFTER 与 gridmap.RadMap._value）：
时效过期的格地图值抬到 SAFE（恰好等于判安全的阈值），并单独计数（`stale_cells` / `stale()`），
这样它既不报 SAFE（不再假安全），也不到 KEEP（不挡路、不造假热）。
时效 POST_STALE_AFTER 从任务几何推出（车道长/步速 × 2 条车道 pass = 400 s），不在基准上挑。
"""
import math
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap
from poisson_ub import gamma_quantile
from config import (
    AREA, VMAX, BG, SAFE, KEEP, SAT, POST_A0, POST_P_RISK, POST_STALE_AFTER,
)
from bench.scenarios import scenario_s0, scenario_s3, scenario_s4
from run_sim import run


class TestStaleCellIsNotSafe(unittest.TestCase):
    """工单验收：一格在 t0 测得本底、之后再无证据，t0 + 时效后不再判 SAFE。"""

    def test_background_reading_older_than_the_horizon_is_not_declared_safe(self):
        m = RadMap("post", sys=0.2)
        m.add(1.0, 1.0, BG, tau=1.0, counts=400, t=0.0)
        self.assertLess(m.get(1.0, 1.0, t=0.0), SAFE, "刚测完的本底格应当判安全")
        self.assertLess(m.get(1.0, 1.0, t=POST_STALE_AFTER - 1.0), SAFE, "时效内仍是这条读数")
        self.assertGreaterEqual(m.get(1.0, 1.0, t=POST_STALE_AFTER + 1.0), SAFE,
                                "超过时效还报 SAFE：陈旧证据被当成了本底（L02）")

    def test_a_new_reading_restarts_the_clock(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, BG, tau=1.0, counts=400, t=0.0)
        self.assertGreaterEqual(m.get(1.0, 1.0, t=POST_STALE_AFTER + 10.0), SAFE)
        m.add(1.0, 1.0, BG, tau=1.0, counts=400, t=POST_STALE_AFTER + 10.0)
        fresh = m.get(1.0, 1.0, t=POST_STALE_AFTER + 10.0)
        self.assertLess(fresh, SAFE, "重新测到之后必须回到读数本身，不能还被判过期")
        self.assertEqual(m.stale(1.0, 1.0, t=POST_STALE_AFTER + 10.0), False)

    def test_stale_cell_neither_blocks_motion_nor_fabricates_false_hot(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, BG, tau=1.0, counts=400, t=0.0)
        v = m.get(1.0, 1.0, t=POST_STALE_AFTER + 1.0)
        self.assertAlmostEqual(v, SAFE, places=9, msg="过期格的值应恰为 SAFE（未知，但没到 KEEP）")
        self.assertFalse(m.keepout(1.0, 1.0, KEEP, t=POST_STALE_AFTER + 1.0),
                         "过期格把路挡死了：运动决策不该由'未知'接管")

    def test_stale_cell_does_not_certify_a_risk_below_the_tolerated_level(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, BG, tau=1.0, counts=400, t=0.0)
        p = m.p_exceed(1.0, 1.0, SAFE, t=POST_STALE_AFTER + 1.0)
        self.assertGreaterEqual(p, POST_P_RISK,
                                "地图值报了 SAFE 以上，概率判定量却还在报假安全（两个接口自相矛盾）")

    def test_censored_hot_reading_keeps_its_floor_after_expiry(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, SAT, tau=1.0, hard=True, counts=55000, t=0.0)
        self.assertGreaterEqual(m.get(1.0, 1.0, t=10.0 * POST_STALE_AFTER), SAT,
                                "删失读数只有下界：过期也不能把'≥SAT'变成安全")

    def test_horizon_follows_from_the_mission_geometry(self):
        lane = (AREA[2] - AREA[0]) / VMAX          # 一条车道 pass 的用时（20 m / 0.1 m/s = 200 s）
        self.assertAlmostEqual(POST_STALE_AFTER, 2.0 * lane, places=9,
                               msg="时效必须从任务几何推出（2 条车道 pass），不许在基准上调")


class TestStaleCellsInClosedLoop(unittest.TestCase):
    """闭环：S4 的假安全全部来自陈旧格（10-11 实测：种子 0 的 43 格证据年龄 554–1310 s）。"""

    def test_s4_false_safe_falls_when_stale_cells_stop_claiming_safety(self):
        res, m, _ = run("guard_post", "rtk", seed=0, scenario=scenario_s4())
        self.assertGreater(res["stale_cells"], 0, "S4 里没有被判过期的格：时效没生效")
        self.assertLessEqual(res["false_safe"], 10.40,
                             "S4 假安全没降到现有最佳（adaptive 10.40）以下：%d" % res["false_safe"])

    def test_stale_count_is_reported_so_the_map_cannot_hide_unknown_area(self):
        res, m, _ = run("guard_post", "rtk", seed=1, scenario=scenario_s4())
        self.assertEqual(res["stale_cells"], len(m.stale_cells(res["t"])))
        self.assertGreater(res["stale_cells"], 0)

    def test_other_scenarios_do_not_gain_false_safe_or_false_hot(self):
        # 对照（20 种子实测见工单）：这两种场景在 10-11 前后必须一样
        for scn, fs_max, fh_max in ((scenario_s0(), 0, 0), (scenario_s3(), 0, 2)):
            res, m, _ = run("guard_post", "rtk", seed=0, scenario=scn)
            self.assertLessEqual(res["false_safe"], fs_max, "%s 假安全上升" % scn.name)
            self.assertLessEqual(res["false_hot"], fh_max, "%s 假热上升" % scn.name)


if __name__ == "__main__":
    unittest.main()
