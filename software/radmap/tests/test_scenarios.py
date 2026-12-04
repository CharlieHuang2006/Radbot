"""第 10 轮仿真场景（S0–S4）行为测试（Atlas，10-01）。

测的是真剂量场的行为（衰减、弱源量级、多源叠加、时变切换），不匹配源码文字（L01）。
"""
import math, unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import BG
from source import Scenario
from bench.scenarios import (
    scenario_s0, scenario_s1, scenario_s2, scenario_s3, scenario_s3b, scenario_s4,
    S1_SRC, S2_SRC, S3_STRONG, S3_WEAK, S3B_STRONG, S3B_WEAK, S4_A, S4_B, S4_T,
)


class TestS1Shielding(unittest.TestCase):
    def test_dose_behind_wall_is_less_than_unobstructed(self):
        s = scenario_s1()
        behind = s.dose(0.0, 13.5, 8.2)              # 墙后
        open_s = Scenario("open", [S1_SRC + (None, None)])
        open_d = open_s.dose(0.0, 13.5, 8.2)         # 同源、无墙
        self.assertLess(behind, open_d)
        self.assertGreater(behind, BG)               # 仍高于本底，衰减不归零

    def test_same_distance_through_wall_is_cooler(self):
        s = scenario_s1()
        behind = s.dose(0.0, 13.5, 8.2)              # 距源 2.5 m，穿墙
        front = s.dose(0.0, 8.5, 8.2)                # 距源 2.5 m，不穿墙
        self.assertLess(behind, front)


class TestS2WeakSource(unittest.TestCase):
    def test_1m_dose_is_a_few_times_background(self):
        s = scenario_s2()
        d = s.dose(0.0, S2_SRC[0] + 1.0, S2_SRC[1])
        # 1 m 处剂量 = BG + k/1.01，应在 2~6 倍本底之间（弱源，能被本底淹没）
        self.assertGreater(d, 2 * BG)
        self.assertLess(d, 6 * BG)


class TestS3TwoSources(unittest.TestCase):
    def test_two_sources_and_weak_adds_dose(self):
        s = scenario_s3()
        self.assertEqual(len(s.source_positions()), 2)
        wx, wy = S3_WEAK[0] + 0.3, S3_WEAK[1]
        both = s.dose(0.0, wx, wy)
        strong_only = Scenario("strong", [S3_STRONG + (None, None)]).dose(0.0, wx, wy)
        self.assertGreater(both, strong_only)


class TestS4TimeVarying(unittest.TestCase):
    def test_field_changes_after_switch(self):
        s = scenario_s4()
        before = s.dose(S4_T - 1.0, S4_A[0], S4_A[1])     # 源还在 A
        after_a = s.dose(S4_T + 1.0, S4_A[0], S4_A[1])    # A 已无源
        after_b = s.dose(S4_T + 1.0, S4_B[0], S4_B[1])    # B 出现源
        self.assertGreater(before, after_a)
        self.assertGreater(after_b, after_a)
        # 末态真源只有 B
        self.assertEqual(s.source_positions(S4_T + 1.0), [(S4_B[0], S4_B[1])])


class TestMaskedWeakSource(unittest.TestCase):
    """S3b：强源尾巴把弱源彻底盖住（Gary 10-08 追加的几何，已定不许改）。"""

    def test_strong_tail_dominates_the_weak_source(self):
        scn = scenario_s3b()
        sx, sy, sk = S3B_STRONG
        wx, wy, wk = S3B_WEAK
        self.assertLessEqual(math.hypot(sx - wx, sy - wy), 8.0, "两源相距超过 8 m，几何被改了")
        # 弱源自己 1 m 处的贡献
        own = wk / ((1.0) ** 2 + 0.01)
        tail = sk / ((sx - wx) ** 2 + (sy - wy) ** 2 + 0.01)
        self.assertLess(own, 0.2 * tail, "弱源没有被强源尾巴盖住，遮掩强度不够")
        # 真值场在弱源处 ≈ 强源尾巴
        self.assertAlmostEqual(scn.dose(0.0, wx + 1.0, wy) - BG, tail + own, delta=0.05 * tail)


if __name__ == "__main__":
    unittest.main()

