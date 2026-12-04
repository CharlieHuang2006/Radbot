"""window_limits 的行为测试（10-06，Gary 追加 2 口径）。

核心口径：**没有手册逐窗限值 → 限值和判定都"未知"，不拿本底推导顶上**。
Currie 只作独立对照函数，测试单独验它，且验它没接进判定。
"""
import math
import unittest

import window_limits as wl


class TestLimitsAreUnknownUntilManual(unittest.TestCase):
    """限值只能来自手册原文；手册没有 → "未知"。"""

    def test_every_window_reports_unknown_limit(self):
        out = wl.window_limits([300, 200, 100, 50, 40], 300.0,
                               [290, 210, 95, 45, 38], 300.0)
        for w in out["windows"]:
            self.assertEqual(w["l_c"], "未知", w)
            self.assertEqual(w["l_d"], "未知", w)

    def test_every_window_verdict_is_none(self):
        # None = 判不了，不是 False（L02：未知不是"没超"）
        out = wl.window_limits([300, 200, 100, 50, 40], 300.0,
                               [290, 210, 95, 45, 38], 300.0)
        for w in out["windows"]:
            self.assertIsNone(w["exceeds"], w)

    def test_huge_reading_still_not_judged(self):
        # 读数再大也不能拿本底推导的 L_C 去判超限（用户答复②）
        out = wl.window_limits([99999] * 5, 1.0, [1] * 5, 300.0)
        for w in out["windows"]:
            self.assertIsNone(w["exceeds"], w)
            self.assertEqual(w["l_c"], "未知", w)

    def test_background_does_not_create_a_limit(self):
        # 有本底、本底很干净、本底翻倍 —— 限值都还是"未知"
        a = wl.window_limits([100] * 5, 100.0, [90] * 5, 100.0)
        b = wl.window_limits([100] * 5, 100.0, [45] * 5, 100.0)
        for x, y in zip(a["windows"], b["windows"]):
            self.assertEqual(x["l_c"], "未知")
            self.assertEqual(y["l_c"], "未知")

    def test_source_names_the_manual_and_the_certificate(self):
        out = wl.window_limits([1] * 5, 1.0, None, None)
        for w in out["windows"]:
            self.assertIn("等手册", w["source"], w)
            self.assertIn("证书无逐窗限值", w["source"], w)

    def test_source_never_claims_a_derived_limit(self):
        for bg, tb in ((None, None), ([1] * 5, 10.0)):
            out = wl.window_limits([1] * 5, 1.0, bg, tb)
            for w in out["windows"]:
                self.assertNotIn("本底推导", w["source"], w)
                self.assertNotIn("来源：本底", w["source"], w)

    def test_source_is_never_empty_even_with_missing_inputs(self):
        out = wl.window_limits([None, 1, 2, 3, 4], 0.0, [None] * 5, 0.0)
        for w in out["windows"]:
            self.assertTrue(w["source"], w)
            self.assertIn("证书无逐窗限值", w["source"], w)

    def test_top_level_limits_field_says_unknown(self):
        out = wl.window_limits([1] * 5, 1.0, None, None)
        self.assertIn("等手册", out["limits"])


class TestMissingBackgroundIsUnknownNotZero(unittest.TestCase):
    """L02：缺本底不是 0 限值；读数照报，限值/判定仍是\"未知\"。"""

    def test_missing_background_gives_unknown_and_keeps_reading(self):
        out = wl.window_limits([300, 200, 100, 50, 40], 300.0, None, None)
        for w in out["windows"]:
            self.assertEqual(w["l_c"], "未知", w)
            self.assertEqual(w["l_d"], "未知", w)
            self.assertIsNone(w["exceeds"], w)
            self.assertIsNone(w["net_cps"], w)          # 没本底就不报净计数率
            self.assertTrue(w["source"], w)
        self.assertAlmostEqual(out["windows"][0]["cps"], 1.0, places=12)

    def test_run_sim_call_signature_still_works(self):
        # run_sim.py:105 就是这么调的（win, 1.0, None, None），必须不抛
        out = wl.window_limits([1.0, 2.0, 3.0, 4.0, 5.0], 1.0, None, None)
        self.assertEqual([w["window"] for w in out["windows"]], [1, 2, 3, 4, 5])
        self.assertAlmostEqual(out["windows"][4]["cps"], 5.0, places=12)

    def test_zero_or_negative_exposure_is_unknown(self):
        for exp in (0.0, -1.0):
            out = wl.window_limits([100] * 5, exp, [100] * 5, 300.0)
            for w in out["windows"]:
                self.assertIsNone(w["cps"], w)
                self.assertEqual(w["l_c"], "未知", w)
                self.assertIsNone(w["exceeds"], w)
                self.assertTrue(w["source"], w)


class TestWindowsAreIndependent(unittest.TestCase):
    """单窗缺读数 / 单窗极热，都不许改动其他窗的读数与判定。"""

    def test_one_missing_window_does_not_poison_others(self):
        base = wl.window_limits([100, 200, 300, 400, 500], 10.0,
                                [90, 190, 290, 390, 490], 10.0)
        out = wl.window_limits([100, 200, None, 400, 500], 10.0,
                               [90, 190, 290, 390, 490], 10.0)
        self.assertIsNone(out["windows"][2]["cps"])
        self.assertIsNone(out["windows"][2]["exceeds"])
        for i in (0, 1, 3, 4):
            self.assertAlmostEqual(out["windows"][i]["cps"],
                                   base["windows"][i]["cps"], places=12)
            self.assertAlmostEqual(out["windows"][i]["net_cps"],
                                   base["windows"][i]["net_cps"], places=12)
            self.assertEqual(out["windows"][i]["l_c"], "未知")
            self.assertIsNone(out["windows"][i]["exceeds"])

    def test_one_hot_window_does_not_change_other_windows(self):
        base = wl.window_limits([100, 200, 300, 400, 500], 10.0,
                                [90, 190, 290, 390, 490], 10.0)
        out = wl.window_limits([100, 200, 1e9, 400, 500], 10.0,
                               [90, 190, 290, 390, 490], 10.0)
        self.assertGreater(out["windows"][2]["net_cps"], 1e5)
        self.assertIsNone(out["windows"][2]["exceeds"])     # 没手册限值 → 仍不判
        for i in (0, 1, 3, 4):
            self.assertAlmostEqual(out["windows"][i]["cps"],
                                   base["windows"][i]["cps"], places=12)
            self.assertIsNone(out["windows"][i]["exceeds"])
            self.assertEqual(out["windows"][i]["l_c"], "未知")


class TestCurrieIsReferenceOnly(unittest.TestCase):
    """Currie 只作对照函数：算术要对，但它不是判定依据。"""

    def test_matches_closed_form_for_equal_times(self):
        # 本底 100 计数 / 300 s，样品同 → σ0 = √(2·100) 计数，L_C = 1.6449·σ0 / 300 s
        lc, ld = wl.currie_limits(100.0 / 300.0, 300.0, 300.0)
        k = 1.6448536269514722
        self.assertAlmostEqual(lc, k * math.sqrt(200.0) / 300.0, places=9)
        self.assertGreater(ld, lc)

    def test_undefined_background_gives_none_not_zero(self):
        for rate, t, tb in ((0.0, 300.0, 300.0), (1.0, 0.0, 300.0),
                            (1.0, 300.0, 0.0)):
            self.assertEqual(wl.currie_limits(rate, t, tb), (None, None))

    def test_currie_values_are_never_written_into_the_verdict(self):
        # 读数远超 Currie L_C（1 s 里 99999 计数）：若有人把对照接进判定，这条会红
        bg = [1] * 5
        lc, _ld = wl.currie_limits(1.0 / 300.0, 1.0, 300.0)
        self.assertGreater(99999.0 - 1.0 / 300.0, lc)       # 确实超了对照限
        out = wl.window_limits([99999] * 5, 1.0, bg, 300.0)
        for w in out["windows"]:
            self.assertIsNone(w["exceeds"], w)
            self.assertEqual(w["l_c"], "未知", w)
            self.assertNotIn("Currie", w["source"].replace("Currie 对照不接判定", ""), w)


if __name__ == "__main__":
    unittest.main()
