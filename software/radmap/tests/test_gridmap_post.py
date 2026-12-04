"""10-02：每格 Gamma–泊松共轭后验 + 读数随时间降权（RadMap(mode="post")）。

全部测行为（L01）：只调公开接口，看算出来的数和概率，不匹配源码文字。

单位约定（为什么不在 cps 域）：见 gridmap.py 顶部注释与 config.POST_* 的说明——
把 KEEP（µSv/h）换成 cps 需要一个固定系数，而 config 里本底谱 349 cps/(µSv/h)
与 Cs-137 规格 110 差 3.2 倍，固定系数必然错（硬边界③：cps 不换算剂量率）。
所以后验状态直接放在 µSv/h 域，每次读数用它自己的局部标度 c_i = N/(τ·val)。
"""
import math
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap
from poisson_ub import gamma_cdf, gamma_quantile
from config import (
    BG, KEEP, SAFE, POST_A0, POST_B0, POST_N_MAX, POST_P_RISK, POST_T_HALF,
)
from bench.scenarios import scenario_s4
from run_sim import run


def _prior_only_bound():
    """没有任何读数的格子（纯先验）的地图值。"""
    return gamma_quantile(1.0 - POST_P_RISK, POST_A0, POST_B0)


class TestPosteriorWidth(unittest.TestCase):
    """计数信息只决定后验的宽度，均值跟着读数走。"""

    def test_same_reading_with_twice_the_counts_narrows_relative_width(self):
        a = RadMap("post", sys=0.0)
        a.add(1.0, 1.0, 1.0, tau=1.0, counts=100, t=0.0)
        b = RadMap("post", sys=0.0)
        b.add(1.0, 1.0, 1.0, tau=1.0, counts=200, t=0.0)
        wa = (a.get(1.0, 1.0) - a.mean(1.0, 1.0)) / a.mean(1.0, 1.0)
        wb = (b.get(1.0, 1.0) - b.mean(1.0, 1.0)) / b.mean(1.0, 1.0)
        # 计数翻倍 → 形状参数约翻倍 → 相对宽度约除以 √2
        self.assertLess(wb, 0.80 * wa, "计数翻倍后相对宽度没变窄（wb=%.4f wa=%.4f)" % (wb, wa))
        self.assertGreater(wb, 0.60 * wa, "相对宽度缩得比 √2 多得多，形状参数可能算错")

    def test_posterior_mean_tracks_the_reading(self):
        m = RadMap("post", sys=0.0)
        for _ in range(5):
            m.add(1.0, 1.0, 2.0, tau=1.0, counts=64, t=0.0)
        self.assertAlmostEqual(m.mean(1.0, 1.0), 2.0, delta=0.05)

    def test_cell_with_no_reading_has_no_map_value_but_a_defined_prior_probability(self):
        m = RadMap("post", sys=0.0)
        self.assertIsNone(m.get(3.0, 3.0))                       # 没测过 → 没有值（不是 0，L02）
        self.assertAlmostEqual(m.p_exceed(3.0, 3.0, BG), 1.0 - gamma_cdf(BG, POST_A0, POST_B0), places=9)


class TestRiskDecision(unittest.TestCase):
    """判定量是概率，阈值是有物理意义的风险值；地图值是与之等价的分位。"""

    def test_map_value_is_the_level_whose_exceedance_probability_is_the_risk(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 1.0, tau=1.0, counts=64, t=0.0)
        v = m.get(1.0, 1.0)
        self.assertAlmostEqual(m.p_exceed(1.0, 1.0, v), POST_P_RISK, delta=0.15 * POST_P_RISK)

    def test_probability_is_monotone_in_the_limit(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 5.0, tau=1.0, counts=64, t=0.0)
        self.assertGreater(m.p_exceed(1.0, 1.0, 1.0), m.p_exceed(1.0, 1.0, 10.0))

    def test_ub_mode_keeps_working_as_the_ab_control(self):
        m = RadMap("ub", sys=0.2)
        m.add(1.0, 1.0, 0.05, counts=1)
        self.assertGreater(m.get(1.0, 1.0), 0.05)
        self.assertIsNone(m.p_exceed(1.0, 1.0, 1.0), "ub 模式没有概率判定，应返回 None 而不是编一个数")


class TestFreshness(unittest.TestCase):
    """读数随时间失去可信度：没有新读数时，超限概率向后验先验回落。"""

    def test_forgetting_pulls_the_exceedance_probability_back_to_the_prior(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 100.0, tau=1.0, counts=4000, t=0.0)
        hot = m.p_exceed(1.0, 1.0, 0.5, t=0.0)
        prior = 1.0 - gamma_cdf(0.5, POST_A0, POST_B0)
        self.assertGreater(hot, 0.9, "热格测完不回高概率，判定量没接上读数")
        later = m.p_exceed(1.0, 1.0, 0.5, t=30.0 * POST_T_HALF)
        self.assertLess(later, hot)
        self.assertAlmostEqual(later, prior, delta=0.02 * max(prior, 0.01),
                               msg="10 个半衰期后没回到先验（later=%.4f prior=%.4f）" % (later, prior))

    def test_forgetting_also_lowers_the_map_value(self):
        """10-11 改了口径：忘记会先把值降到 SAFE（未知），再往下就没有意义了。

        旧断言是"降到先验界 0.66 µSv/h"——那等于"没再测过 ⇒ 这里变干净了"，正是 L02 的反面；
        S4 里源搬走后 43 个这样的格报 SAFE 而真值 102。现在的语义：值不低于 SAFE（不宣称安全），
        概率判定量回落到先验（数据本身不再提供信息）。
        """
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 100.0, tau=1.0, counts=4000, t=0.0)
        fresh = m.get(1.0, 1.0, t=0.0)
        later = m.get(1.0, 1.0, t=30.0 * POST_T_HALF)
        self.assertLess(later, fresh)
        self.assertEqual(later, SAFE, "过期格应报 SAFE（未知），不是报一个比真实更低的数")
        prior = 1.0 - gamma_cdf(0.5, POST_A0, POST_B0)
        self.assertAlmostEqual(m.p_exceed(1.0, 1.0, 0.5, t=30.0 * POST_T_HALF), prior,
                               delta=0.02 * max(prior, 0.01),
                               msg="10 个半衰期后概率没回到先验（数据已经不再提供信息）")

    def test_new_reading_after_the_gap_still_wins(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 100.0, tau=1.0, counts=4000, t=0.0)
        m.add(1.0, 1.0, 30.0, tau=1.0, counts=1200, t=30.0 * POST_T_HALF)
        self.assertAlmostEqual(m.mean(1.0, 1.0), 30.0, delta=3.0)


class TestCensoring(unittest.TestCase):
    """饱和/折返读数（hard）只当下限，不进 (α, β)。"""

    def test_hard_reading_only_sets_the_floor(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 500.0, tau=1.0, hard=True, counts=55000, t=0.0)
        self.assertGreaterEqual(m.get(1.0, 1.0), 500.0)
        self.assertAlmostEqual(m.mean(1.0, 1.0), 500.0, delta=1e-9)   # 后验没动，均值取了下限

    def test_hard_reading_does_not_bias_the_next_soft_posterior(self):
        with_hard = RadMap("post", sys=0.0)
        with_hard.add(1.0, 1.0, 500.0, tau=1.0, hard=True, counts=55000, t=0.0)
        with_hard.add(1.0, 1.0, 0.6, tau=1.0, counts=64, t=1.0)
        soft_only = RadMap("post", sys=0.0)
        soft_only.add(1.0, 1.0, 0.6, tau=1.0, counts=64, t=1.0)
        # 看未截断的后验水平：删失读数若混进均值，这里会跳到 ~250
        self.assertAlmostEqual(with_hard.post_level(1.0, 1.0, t=1.0),
                               soft_only.post_level(1.0, 1.0, t=1.0), places=12)
        self.assertAlmostEqual(with_hard.post_level(1.0, 1.0, t=1.0), 0.6, delta=0.05)


class TestMissingCounts(unittest.TestCase):
    """L02：缺失不是 0。计数缺失 / 计数为 0 都不能让后验假装变窄。"""

    def test_zero_counts_does_not_raise_and_does_not_narrow(self):
        tight = RadMap("post", sys=0.0)
        tight.add(1.0, 1.0, 0.5, tau=1.0, counts=64, t=0.0)
        zero = RadMap("post", sys=0.0)
        zero.add(1.0, 1.0, 0.5, tau=1.0, counts=0, t=0.0)
        self.assertGreaterEqual(zero.get(1.0, 1.0), tight.get(1.0, 1.0))

    def test_missing_counts_is_not_treated_as_zero_counts(self):
        missing = RadMap("post", sys=0.0)
        missing.add(1.0, 1.0, 0.5, tau=1.0, counts=None, t=0.0)
        # 完全不知道计数 → 后验应该还是先验，不能因为"读到 0 个计数"而收紧
        self.assertAlmostEqual(missing.get(1.0, 1.0), _prior_only_bound(), places=9)

    def test_counts_beyond_the_instrument_noise_floor_add_nothing(self):
        a = RadMap("post", sys=0.0)
        a.add(1.0, 1.0, 1.0, tau=1.0, counts=POST_N_MAX, t=0.0)
        b = RadMap("post", sys=0.0)
        b.add(1.0, 1.0, 1.0, tau=1.0, counts=10 * POST_N_MAX, t=0.0)
        self.assertAlmostEqual(a.get(1.0, 1.0), b.get(1.0, 1.0), places=9)

    def test_zero_reading_does_not_blow_up(self):
        m = RadMap("post", sys=0.0)
        m.add(1.0, 1.0, 0.0, tau=1.0, counts=0, t=0.0)     # 局部标度 1/val 会除 0
        self.assertGreater(m.get(1.0, 1.0), 0.0)


class TestS4Scenario(unittest.TestCase):
    """S4（源中途换位置）：去掉时间处理（衰减 + 时效），这条必须变红——这是 10-02/10-11 的变异靶子。"""

    def test_forgetting_lowers_false_safe_when_the_source_moves(self):
        fresh = run("guard_post", "rtk", seed=0, scenario=scenario_s4())[0]
        never_forget = run("guard_post", "rtk", seed=0, scenario=scenario_s4(),
                           post_t_half=1e9, post_stale_after=1e9)[0]
        self.assertLess(fresh["false_safe"], never_forget["false_safe"],
                        "时间处理（衰减 + 10-11 时效）对 S4 的假安全没用：fresh=%d never=%d"
                        % (fresh["false_safe"], never_forget["false_safe"]))


if __name__ == "__main__":
    unittest.main()
