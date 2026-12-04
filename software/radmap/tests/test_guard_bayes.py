"""10-08：组合模式 guard_bayes（单格后验 + 路径先验 + 物理反演 + 五窗落盘）。

测行为：反演真的被周期调用、模型场只许抬高地图值、同种子可复现、五窗判定落盘且限值未知时写 null（不是 0）。
10-05（GMRF）在 10-08 接入：残差修正只许抬高模型场，越界否决（见 TestGmrfResidualCorrection）。
"""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap
import run_sim
from run_sim import run, _merge_model, _residual_corr, _source_trusted, _coalesce, _support_cells
from bench.scenarios import scenario_s0
from config import SAT, SAFE, KEEP, INV_MODEL_TTL


class TestInverterIsCalled(unittest.TestCase):
    def test_guard_bayes_runs_the_inverter_periodically(self):
        res = run("guard_bayes", "rtk", seed=0, scenario=scenario_s0())[0]
        self.assertGreaterEqual(res["inv_calls"], 10, "反演没被周期调用（inv_calls=%r）" % res["inv_calls"])
        self.assertEqual(res["inv_fail"], 0, "反演抛过异常（inv_fail=%d）" % res["inv_fail"])
        self.assertIsNotNone(res["inv_k"], "没有反演结果")

    def test_reference_modes_do_not_call_the_inverter(self):
        res = run("guard_post", "rtk", seed=0, scenario=scenario_s0())[0]
        self.assertEqual(res["inv_calls"], 0)


class TestModelMergeIsConservative(unittest.TestCase):
    def _map(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 2.0, tau=1.0, counts=64, t=0.0)     # 该格自测 2 µSv/h
        return m

    def test_merge_raises_a_cell_when_the_model_says_higher(self):
        """模型抬高圈内**没测过**的格；已实测的格不动（那张图 (1,1) 自测 2 µSv/h）。"""
        m = self._map()
        before = m.get(1.0, 1.0)
        strong = {"bg": 0.2, "sources": [{"x": 1.0, "y": 1.0, "k": 100.0,
                                         "sigma_x": 0.1, "sigma_y": 0.1, "sigma_k": 1.0}]}   # 10-08：σ 可信才并
        _merge_model(m, strong)
        self.assertTrue(m.extra, "模型说更高的格一格都没抬")
        self.assertGreater(max(m.extra.values()), 0.2, "抬起来的值不高于本底")
        self.assertAlmostEqual(m.get(1.0, 1.0), before, places=12, msg="实测格被模型改了")

    def test_merge_never_lowers_a_cell(self):
        m = self._map()
        before = m.get(1.0, 1.0)
        weak = {"bg": 0.0, "sources": []}
        _merge_model(m, weak)
        self.assertAlmostEqual(m.get(1.0, 1.0), before, places=12)

    def test_merge_keeps_the_saturation_floor(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 500.0, tau=1.0, hard=True, counts=55000, t=0.0)
        _merge_model(m, {"bg": 0.2, "sources": []})
        self.assertGreaterEqual(m.get(1.0, 1.0), 500.0)


class TestReproducible(unittest.TestCase):
    def test_same_seed_twice_gives_the_same_numbers(self):
        keys = ("t", "cells", "false_safe", "false_hot", "retreats", "inv_calls")
        a = run("guard_bayes", "rtk", seed=3, scenario=scenario_s0())[0]
        b = run("guard_bayes", "rtk", seed=3, scenario=scenario_s0())[0]
        self.assertEqual({k: a[k] for k in keys}, {k: b[k] for k in keys})

    def test_with_merging_switched_off_the_numbers_equal_guard_post_path(self):
        """10-08 的开关仍在：INV_MERGE=False 时反演只记录不判定——判定链与 guard_post_path 完全相同。

        （默认现在是 True，所以这里显式关掉，测的是「开关真的关得住」，不是默认值。）
        """
        keys = ("t", "cells", "false_safe", "false_hot", "retreats")
        old = run_sim.INV_MERGE
        run_sim.INV_MERGE = False
        try:
            a = run("guard_bayes", "rtk", seed=1, scenario=scenario_s0())[0]
        finally:
            run_sim.INV_MERGE = old
        b = run("guard_post_path", "rtk", seed=1, scenario=scenario_s0())[0]
        self.assertEqual({k: a[k] for k in keys}, {k: b[k] for k in keys})
        self.assertEqual(a["inv_merged"], 0, "关掉开关后不该并任何一次")


class TestSigmaGate(unittest.TestCase):
    """10-08 + Gary 19:55：只采信 max(σx,σy) ≤ 1 m 的源；σ 未知不算 0。"""

    def _map(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 0.2, tau=1.0, counts=64, t=0.0)
        return m

    def test_source_with_a_large_sigma_is_not_merged(self):
        m = self._map()
        before = m.get(1.0, 1.0)
        res = {"bg": 0.2, "sources": [{"x": 1.0, "y": 1.0, "k": 100.0,
                                       "sigma_x": 2.0, "sigma_y": 0.1, "sigma_k": 1.0}]}
        _merge_model(m, res)
        # 必须 refresh 后再看地图值：`_merge_model` 只写 extra，refresh 才把模型格搬进 v（10-08）。
        # 不 refresh 时这条断言在「σ 门槛整个删掉」的实现下**照样绿**（变异实测：11 格进了 extra，
        # get 仍不变）——那就测不到门槛，只是测了「extra 不直接改 v」。
        m.refresh(m.now)
        self.assertAlmostEqual(m.get(1.0, 1.0), before, places=12)
        self.assertEqual(m.model_cells, set(), "σ 不可信的源还是把地图铺了")

    def test_source_with_a_small_sigma_is_merged(self):
        m = self._map()
        res = {"bg": 0.2, "sources": [{"x": 1.0, "y": 1.0, "k": 100.0,
                                       "sigma_x": 0.5, "sigma_y": 0.6, "sigma_k": 1.0}]}
        _merge_model(m, res)
        self.assertTrue(m.extra, "σ 可信的源没被并进来")

    def test_source_without_sigma_is_not_trusted(self):
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 400.0}))
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 400.0, "sigma_x": 0.1}))

    def test_source_without_a_strength_is_not_trusted(self):
        """σ 量的是位置，不量「有没有源」：S2 种子0 的空场拟合 k=0、σ=0.75 m，只按 σ 会被当成可信源。"""
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 400.0,
                                          "sigma_x": 0.1, "sigma_y": 0.2}))                    # 没有 σ_k
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 0.0,
                                          "sigma_x": 0.75, "sigma_y": 0.75, "sigma_k": 1.0}))
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 400.0,
                                          "sigma_x": 0.1, "sigma_y": 0.2, "sigma_k": 300.0}))  # 强度不显著
        self.assertTrue(_source_trusted({"x": 1.0, "y": 1.0, "k": 400.0,
                                         "sigma_x": 0.1, "sigma_y": 0.2, "sigma_k": 100.0}))

    def test_a_source_below_the_hotspot_threshold_is_not_merged(self):
        """k<KEEP 的源构不成热点核心：模型只能补实测进不去的核心，并它只赚假热。

        实测（10-08 S3 种子0-2）：k=77/33 的弱拟合并进来后假热 0→3~5，漏检一格没降。
        """
        self.assertFalse(_source_trusted({"x": 1.0, "y": 1.0, "k": 77.0,
                                          "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}))
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 0.2, tau=1.0, counts=64, t=0.0)
        _merge_model(m, {"bg": 0.2, "sources": [{"x": 1.0, "y": 1.0, "k": 33.0,
                                                 "sigma_x": 0.1, "sigma_y": 0.1, "sigma_k": 1.0}]})
        self.assertEqual(m.extra, {}, "k<KEEP 的弱源还是铺进场了")

    def test_merge_never_puts_a_cell_above_sat(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 0.2, tau=1.0, counts=64, t=0.0)
        res = {"bg": 0.2, "sources": [{"x": 1.0, "y": 1.0, "k": 1e6,
                                       "sigma_x": 0.1, "sigma_y": 0.1, "sigma_k": 1.0}]}
        _merge_model(m, res)
        self.assertLessEqual(m.get(1.0, 1.0), SAT * (1.0 + 0.2) + 1e-9)


class TestMergeScopeAndStaleness(unittest.TestCase):
    """10-08：模型只补 keepout 圈内；模型场每轮重写（不是证据，不累积）。"""

    def test_only_the_keepout_core_is_filled(self):
        m = RadMap("post", sys=0.0)
        res = {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 100.0,
                                       "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}   # keepout 圈 √(100/100)=1 m
        _merge_model(m, res, [(0.0, 20.0, 9.3, 200.0, 1.0, False)])
        self.assertTrue(m.extra, "圈内一格都没填")
        for (i, j) in m.extra:
            cx, cy = 0.5 * (i + 0.5), 0.5 * (j + 0.5)
            self.assertLessEqual(math.hypot(cx - 20.0, cy - 10.0), 1.0 + 1e-9)

    def test_a_measured_cell_is_never_overridden_by_the_model(self):
        # 本格读数放在 (19,10)（格 (38,20)）：它落在源的 keepout 圈内，也是 field_grid 的合法格；
        # 放 (20,10) 会落到 i=40（AREA 右边界外）——field_grid 不产这一格，测试就成了空转。
        m = RadMap("post", sys=0.0)
        m.add(19.0, 10.0, 0.3, tau=1.0, counts=64, t=0.0)
        before = m.get(19.0, 10.0)
        res = {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 100.0,
                                       "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}
        _merge_model(m, res, [(0.0, 19.0, 9.3, 200.0, 1.0, False)])
        self.assertIn((38, 20), _support_cells([(0.0, 19.0, 9.3, 200.0, 1.0, False)]),
                      "测试点不在支撑域里，测不到「实测格不被模型覆盖」")
        self.assertAlmostEqual(m.get(19.0, 10.0), before, places=12)
        self.assertNotIn((38, 20), m.extra, "模型把有本格读数的格当成自己的外推格写进去了")

    def test_model_field_never_blocks_the_robot(self):
        """Gary 19:00 裁决①：模型场不参与 keepout（外推挡路实测 20 s 假完成）。

        这是安全相关取舍，必须有测试守着：keepout 一旦读 with_extra，这条就变红。
        """
        m = RadMap("post", sys=0.0)
        res = {"bg": 0.2, "sources": [{"x": 10.0, "y": 8.0, "k": 400.0,
                                       "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}
        _merge_model(m, res, [(0.0, 10.0, 8.0, 200.0, 1.0, False)])
        m.refresh(0.0)
        self.assertTrue(any(v >= KEEP for v in m.extra.values()), "模型场没铺出热格，测试前提不成立")
        self.assertFalse(m.keepout(10.0, 8.0, KEEP), "模型场把路挡了（运动决策只许用实测/邻居先验）")

    def test_clear_drops_the_previous_model_claim(self):
        m = RadMap("post", sys=0.0)
        strong = {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 100.0,
                                          "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}
        _merge_model(m, strong)
        self.assertTrue(m.extra)
        _merge_model(m, {"bg": 0.2, "sources": []}, clear=True)
        self.assertEqual(m.extra, {}, "上一轮的模型场没被清掉（源搬走了还留着）")


class TestSourceCoalesce(unittest.TestCase):
    """反演把一个真源拆成两个相邻的：按同一个源算，k 相加，不重复铺场。"""

    def test_close_sources_become_one_with_summed_k(self):
        src = [{"x": 17.2, "y": 2.8, "k": 77.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0},
               {"x": 15.8, "y": 3.8, "k": 33.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]
        out = _coalesce(src)
        self.assertEqual(len(out), 1, "相距 1.7 m 的两个源没合成一个")
        self.assertEqual(out[0]["k"], 110.0)

    def test_far_sources_stay_separate(self):
        src = [{"x": 8.0, "y": 8.0, "k": 77.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0},
               {"x": 8.0, "y": 16.0, "k": 33.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]
        self.assertEqual(len(_coalesce(src)), 2, "真实的双源被合成一个了")

    def test_the_region_between_them_is_not_double_counted(self):
        """q=17,2.8 k=770 + q=15.8,3.8 k=330：中间区域按单个 1100 的源算，不能铺两遍。"""
        src = [{"x": 17.2, "y": 2.8, "k": 770.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0},
               {"x": 15.8, "y": 3.8, "k": 330.0, "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]
        m = RadMap("post", sys=0.0, cell=0.5)
        _merge_model(m, {"bg": 0.0, "sources": src}, [(0.0, 16.0, 3.0, 40.0, 1.0, False)], sys=0.0)
        self.assertTrue(m.extra)
        for (i, j), v in m.extra.items():
            d = math.hypot(0.5 * (i + 0.5) - 17.2, 0.5 * (j + 0.5) - 2.8)
            self.assertLessEqual(v, 1.2 * 0.93 * 1100.0 / max(d * d, 1e-9) + 1e-6,
                                 "%r 被当成两个源叠加了（%.0f）" % ((i, j), v))


class TestGmrfResidualCorrection(unittest.TestCase):
    """10-05 接进 guard_bayes：残差只许抬高模型场，且外推区不碰。"""

    def _model(self):
        # k=400：keepout 圈 √(400/100)=2 m，圈内既有低值格（可被抬高）又有高值格（会撞 SAT）
        return {"bg": 0.2, "sources": [{"x": 8.0, "y": 8.0, "k": 400.0,
                                         "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}

    def _meas(self, factor):
        """模型在源附近给的值 × factor 当作实测（factor>1 = 模型低估）。"""
        from invert import model_field
        res = self._model(); out = []
        for i in range(6):
            x, y = 6.0 + 0.4 * i, 8.0
            out.append((0.0, x, y, model_field(res, x, y) * factor, 1.0, False))
        return out

    def test_underestimating_model_gets_a_factor_above_one(self):
        res = self._model(); corr, _, _ = _residual_corr(res, self._meas(2.0))
        self.assertTrue(corr)
        self.assertGreater(max(corr.values()), 1.05)
        self.assertLessEqual(max(corr.values()), 3.0)

    def test_overestimating_model_is_not_lowered(self):
        res = self._model(); corr, _, _ = _residual_corr(res, self._meas(0.5))
        self.assertTrue(all(v >= 1.0 for v in corr.values()))

    def test_far_cells_are_left_alone(self):
        res = self._model(); corr, _, _ = _residual_corr(res, self._meas(2.0))
        self.assertNotIn((0, 0), corr, "没测过的地方不该被修正")

    def test_correction_only_raises_the_merged_field(self):
        """有修正的格只会更高；没测过的格仍是 1（不碰）。比 extra（没证据的格 get 是 None，不是 0）。"""
        res = self._model(); meas = self._meas(2.0)
        m = RadMap("post", sys=0.0); _merge_model(m, res, meas)
        m2 = RadMap("post", sys=0.0)
        corr, _, _ = _residual_corr(res, meas)
        _merge_model(m2, res, meas, corr=corr)
        for c in m.extra:
            self.assertGreaterEqual(m2.extra.get(c, 0.0), m.extra[c])
        self.assertGreater(m2.extra.get((12, 16), 0.0), m.extra.get((12, 16), 0.0))

    def test_guard_bayes_actually_runs_the_gmrf(self):
        res = run("guard_bayes", "rtk", seed=0, scenario=scenario_s0())[0]
        self.assertGreater(res["inv_merged"], 0)
        self.assertTrue(res["inv_merge"])
        self.assertGreater(res["gmrf_calls"], 0, "GMRF 没被调用（gmrf_calls=%r）" % res["gmrf_calls"])
        self.assertGreater(res["gmrf_s"], 0.0)
        self.assertTrue(res["inv_hist"], "没有逐次反演记录")
        self.assertTrue(any(h["sources"] for h in res["inv_hist"]))


class TestSourceAgreementGate(unittest.TestCase):
    """σ 合格不等于位置/强度对：10-08 实测 S3 种子0 有一个 σ=0.86 m 的源，偏 1.7 m、k 偏 1.6 倍，
    照它铺场把实测 12.5 的格推到 157（假热 20）。所以再查一次支撑它的实测。"""

    def _res(self):
        return {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 400.0,
                                        "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}

    def _meas(self, ratio):
        from invert import model_field
        res = self._res()
        return [(0.0, 18.0 + 0.4 * i, 9.2, model_field(res, 18.0 + 0.4 * i, 9.2) * ratio, 1.0, False)
                for i in range(5)]

    def test_model_rejected_by_the_measurements_is_not_merged(self):
        m = RadMap("post", sys=0.0)
        _merge_model(m, self._res(), self._meas(0.05))      # 实测只有模型的 5%：这个源在撒谎
        self.assertEqual(m.extra, {}, "实测否掉的源还是铺进场了")

    def test_model_backed_by_the_measurements_is_merged(self):
        m = RadMap("post", sys=0.0)
        _merge_model(m, self._res(), self._meas(1.0))
        self.assertTrue(m.extra, "实测支持的可信源没并进来")


class TestResidualVeto(unittest.TestCase):
    """GMRF 残差说模型在这一带高估 >INV_MERGE_VETO 倍 ⇒ 这些格不采信（不并、也不压低已有的值）。"""

    def _res(self):
        return {"bg": 0.2, "sources": [{"x": 8.0, "y": 8.0, "k": 400.0,
                                        "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}

    def _meas(self, ratio):
        from invert import model_field
        res = self._res()
        return [(0.0, 6.0 + 0.4 * i, 8.0, model_field(res, 6.0 + 0.4 * i, 8.0) * ratio, 1.0, False)
                for i in range(6)]

    def test_cells_where_the_model_over_predicts_are_vetoed(self):
        res = self._res(); meas = self._meas(0.2)
        corr, veto, _ = _residual_corr(res, meas)
        self.assertTrue(veto, "模型高估 5 倍却没有一格被否决")
        m = RadMap("post", sys=0.0)
        _merge_model(m, res, meas, corr=corr, veto=veto)
        for c in veto:
            self.assertNotIn(c, m.extra, "被残差否决的格还是并进来了")


class TestModelFieldIsVisibleToTheMap(unittest.TestCase):
    """10-08：模型场填的格必须出现在地图值里。不写时 guard_bayes 逐种子数字与 guard_post_path
    完全相同（模型场在基准里完全不可见，INV_MERGE 等于没开）。"""

    def _merge(self, m, clear=False):
        res = {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 400.0,
                                        "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}
        meas = [(0.0, 20.0, 9.3, 200.0, 1.0, False)]
        _merge_model(m, res, meas, clear=clear)

    def test_model_only_cells_show_up_after_refresh(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 0.2, tau=1.0, counts=64, t=0.0)
        self._merge(m); m.refresh(0.0)
        self.assertTrue(m.model_cells, "模型填的格没有进地图值")
        for k in m.model_cells:
            self.assertIn(k, m.v)
            self.assertGreaterEqual(m.v[k], SAFE, "只靠模型的格报成了「安全」（L02/10-11）")

    def test_a_model_cell_can_be_reported_hot(self):
        m = RadMap("post", sys=0.0)
        self._merge(m); m.refresh(0.0)
        self.assertGreaterEqual(max(m.v[k] for k in m.model_cells), KEEP,
                                "模型说热的格在图上不热（源位置标不出来）")

    def test_cleared_model_claims_leave_the_map(self):
        m = RadMap("post", sys=0.0)
        self._merge(m); m.refresh(0.0)
        self.assertTrue(m.model_cells)
        _merge_model(m, {"bg": 0.2, "sources": []}, clear=True); m.refresh(0.0)
        self.assertEqual(m.model_cells, set(), "模型场清了，图上还留着上一轮的预测")
        self.assertEqual([k for k in m.v if k not in m.tl], [], "模型格没从地图值里撤掉")


class TestModelTtlIsDerived(unittest.TestCase):
    """TTL 必须从「反演间隔」和「走完一趟要多久」推出来，不许是基准上挑的数字（Gary 20:44/补充要求）。"""

    def test_ttl_is_a_whole_number_of_inversion_intervals(self):
        from config import INV_EVERY
        self.assertAlmostEqual(INV_MODEL_TTL / INV_EVERY, round(INV_MODEL_TTL / INV_EVERY))

    def test_ttl_tolerates_one_missed_inversion(self):
        from config import INV_EVERY
        self.assertGreaterEqual(INV_MODEL_TTL, 2.0 * INV_EVERY,
                                "一次反演没过闸门就把整片模型场抹掉 = 合并闪烁")

    def test_ttl_is_shorter_than_one_full_pass_of_the_area(self):
        from config import AREA, VMAX
        pass_s = (AREA[2] - AREA[0]) / VMAX
        self.assertLess(INV_MODEL_TTL, pass_s,
                        "预测比走完一整趟还老就不能再当现状（10-11）")


class TestModelFieldExpires(unittest.TestCase):
    """模型场带时间戳：超过 INV_MODEL_TTL 没被重新支撑就撤格。

    撤掉 = 回到「没证据」，不是回到「安全」（所以撤掉的格不能留在 v 里冒充 SAFE 以下的判定）。
    为什么要 TTL：逐窗拟合时好时坏，S1 种子0 只有 1 个窗口过闸门、写进 18 格，下一轮没源就没了，
    收工时模型格=0 —— 等于这一单什么都没做。
    """

    def _res(self):
        return {"bg": 0.2, "sources": [{"x": 20.0, "y": 10.0, "k": 400.0,
                                        "sigma_x": 0.2, "sigma_y": 0.2, "sigma_k": 1.0}]}

    def _meas(self):
        return [(0.0, 20.0, 9.3, 200.0, 1.0, False)]

    def test_model_cells_survive_while_fresh(self):
        m = RadMap("post", sys=0.0)
        _merge_model(m, self._res(), self._meas(), t=0.0)
        m.refresh(INV_MODEL_TTL - 1.0)
        self.assertTrue(m.model_cells, "还没过期的预测被撤了")

    def test_a_cell_that_stays_supported_keeps_its_timestamp(self):
        """值只许涨 ⇒ 后面几轮通常不涨；时间戳必须跟着「还被支撑」走，否则一直在支持的格也会过期。"""
        m = RadMap("post", sys=0.0)
        _merge_model(m, self._res(), self._meas(), t=0.0)
        _merge_model(m, self._res(), self._meas(), t=INV_MODEL_TTL - 10.0)
        m.refresh(INV_MODEL_TTL + 100.0)      # 距第一次 280 s（>TTL），距第二次 110 s（<TTL）
        self.assertTrue(m.model_cells, "模型还在支持的格被当成过期撤掉了")

    def test_model_cells_expire(self):
        m = RadMap("post", sys=0.0)
        _merge_model(m, self._res(), self._meas(), t=0.0)
        m.refresh(0.0)
        self.assertTrue(m.model_cells)
        m.refresh(INV_MODEL_TTL + 1.0)
        self.assertEqual(m.model_cells, set(), "预测过期了还挂在图上")
        self.assertEqual([k for k in m.v if k not in m.tl], [], "过期预测的格没从地图值里撤掉")


class TestFiveWindowLog(unittest.TestCase):
    def test_window_decisions_are_written_with_unknown_limits(self):
        fd, path = tempfile.mkstemp(suffix=".jsonl"); os.close(fd)
        try:
            run("guard_bayes", "rtk", seed=0, tmax=40.0, log=path, scenario=scenario_s0())
            with open(path) as f:
                rows = [json.loads(l) for l in f if l.strip()]
        finally:
            os.remove(path)
        wins = [r for r in rows if r["k"] == "win"]
        self.assertTrue(wins, "没有写五窗判定记录")
        self.assertEqual(len(wins[0]["w"]), 5)
        for w in wins:
            for cps, l_c, exceeds in w["w"]:
                self.assertIsNone(l_c, "限值未知时不能编一个数")
                self.assertIsNone(exceeds, "限值未知时不能给判定")
                self.assertTrue(cps is None or cps >= 0.0)


if __name__ == "__main__":
    unittest.main()
