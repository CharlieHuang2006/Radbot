"""10-03：路径上的格子用共轭 Gamma 先验串起来（RadMap(mode="post", post_path=True)）。

行为测试（L01）：从热格/本底格走进新格，看新格在**首次读数之前**的值与超限概率。
注入规则（见 gridmap._enter）：证据量 = 上一格的 (α − k0)，乘 w(d)=exp(−d/POST_PATH_SCALE)，
受 POST_PATH_N_MAX 封顶，只在首次进入时注入一次；注入随 T_half 一起淡出；
未测格的值不低于本底先验的保守界（不能让先验把格子"洗"得比本底还安全）。
"""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap
from poisson_ub import gamma_quantile
from config import (
    BG, KEEP, SAFE, POST_A0, POST_B0, POST_N_MAX, POST_PATH_N_MAX, POST_PATH_SCALE, POST_P_RISK, POST_T_HALF,
)

CELL_C = 0.25      # 每格中心坐标（AREA 从 0 起，CELL=0.5）
A = (0.25, 0.25)
B = (0.75, 0.25)


def _prior_bound(sys=0.0):
    return gamma_quantile(1.0 - POST_P_RISK, POST_A0, POST_B0) + sys * (POST_A0 / POST_B0)


def _walk(m, cells, t=0.0):
    """沿路径逐格 add_pose（进入每一格）。"""
    for (x, y) in cells:
        m.add_pose(t, x, y)


def _hot_map(sys=0.0, path=True, scale=POST_PATH_SCALE, n_max=POST_PATH_N_MAX):
    m = RadMap("post", sys=sys, post_path=path, post_path_scale=scale, post_path_n_max=n_max)
    for i in range(3):                       # 在 A 格测三次强读数
        m.add(A[0], A[1], 20.0, tau=1.0, counts=POST_N_MAX, t=float(i))
    return m


class TestPathPriorRaises(unittest.TestCase):
    def test_entering_a_new_cell_from_a_hot_cell_raises_its_probability_above_the_flat_prior(self):
        m = _hot_map()
        fresh = RadMap("post", sys=0.0, post_path=True)
        before = m.get(B[0], B[1])
        self.assertIsNone(before)                                     # 进格之前还没有值
        _walk(m, [A, B], t=10.0)
        after = m.get(B[0], B[1])
        self.assertIsNotNone(after)
        self.assertGreater(m.post_level(B[0], B[1], t=10.0), POST_A0 / POST_B0,
                           "从热格走进新格，后验水平没有高于本底")
        self.assertGreater(m.p_exceed(B[0], B[1], 1.0, t=10.0),
                           fresh.p_exceed(B[0], B[1], 1.0, t=10.0),
                           "从热格走进新格，超限概率没有高于平先验")

    def test_entering_from_a_background_cell_never_looks_safer_than_the_flat_prior(self):
        m = RadMap("post", sys=0.0, post_path=True)
        for i in range(3):                        # A 格测到本底
            m.add(A[0], A[1], BG, tau=1.0, counts=POST_N_MAX, t=float(i))
        _walk(m, [A, B], t=10.0)
        self.assertGreaterEqual(m.get(B[0], B[1]), _prior_bound() - 1e-12,
                                "本底格注入的先验把新格洗得比本底先验还安全")
        self.assertGreaterEqual(m.get(B[0], B[1]), SAFE,
                                "没测过的格在图上被标成安全值")

    def test_unmeasured_cell_never_claims_to_be_safe(self):
        """值 < SAFE 就是"这片安全"。没测过的格没有这个证据，必须顶到 SAFE（不顶到 KEEP，免得造假热）。"""
        m = _hot_map()
        _walk(m, [A, B], t=10.0)
        self.assertGreaterEqual(m.get(B[0], B[1]), SAFE)
        self.assertLess(m.get(B[0], B[1]), KEEP, "顶到 KEEP 会凭空制造假热")
        m.add(B[0], B[1], 0.3, tau=1.0, counts=64, t=11.0)     # 本格测到了，就不再受这条限制
        self.assertLess(m.get(B[0], B[1]), SAFE)

    def test_system_term_still_applies_with_path_on(self):
        """系统项加在"地图值"上（post_level 是水平，不含系统项），开了路径先验也不能丢。"""
        hot = RadMap("post", sys=0.2, post_path=True)
        plain = RadMap("post", sys=0.0, post_path=True)
        for m in (hot, plain):
            for i in range(3):
                m.add(A[0], A[1], 20.0, tau=1.0, counts=POST_N_MAX, t=float(i))
            _walk(m, [A, B], t=10.0)
            m.add(5.25, 0.25, 1.0, tau=1.0, counts=64, t=10.0)   # 一个实测格
        self.assertGreater(hot.get(5.25, 0.25), plain.get(5.25, 0.25))


class TestDiscount(unittest.TestCase):
    def test_discount_shrinks_with_distance(self):
        """沿一列走 4 格：远处新格的注入水平必须低于 1 格外的（w(d) 随距离减小）。"""
        near = _hot_map()
        far = _hot_map()
        _walk(near, [A, B], t=10.0)
        _walk(far, [A, (0.75, 0.25), (0.75, 0.75), (0.25, 0.75), (0.25, 1.25)], t=10.0)
        self.assertGreater(near.post_level(B[0], B[1], t=10.0), far.post_level(0.25, 1.25, t=10.0),
                           "走 4 格后注入水平没有比 1 格时低（w(d) 没起作用）")

    def test_single_hop_transfer_is_discounted_too(self):
        """1 格跳也要折扣：w(d) 同时收样本数和水平，否则强源永远整份搬过去。"""
        near = _hot_map()
        nodisc = _hot_map(scale=1e9)
        _walk(near, [A, B], t=10.0)
        _walk(nodisc, [A, B], t=10.0)
        self.assertGreater(nodisc.post_level(B[0], B[1], t=10.0), near.post_level(B[0], B[1], t=10.0),
                           "单跳没有被折扣（w 只作用在样本数上不够）")

    def test_no_discount_makes_distance_stop_mattering(self):
        """w≡1 时远处仍只按"每跳与 k0 混合"衰减；有折扣时远处掉得快得多。"""
        def ratio(scale):
            near = _hot_map(scale=scale); far = _hot_map(scale=scale)
            _walk(near, [A, B], t=10.0)
            _walk(far, [A, (0.75, 0.25), (0.75, 0.75), (0.25, 0.75), (0.25, 1.25)], t=10.0)
            return far.post_level(0.25, 1.25, t=10.0) / near.post_level(B[0], B[1], t=10.0)
        with_discount, without = ratio(POST_PATH_SCALE), ratio(1e9)
        self.assertLess(with_discount, 0.5 * without,
                        "距离折扣没让远处证据掉得更快：有折扣 %.3f vs 不折扣 %.3f" % (with_discount, without))

    def test_injected_sample_count_is_capped(self):
        m = _hot_map()
        _walk(m, [A, B], t=10.0)
        # 上限 = POST_PATH_N_MAX 个等效计数：与"只测到这么多"的格子水平相近
        capped = RadMap("post", sys=0.0, post_path=True, post_path_n_max=POST_PATH_N_MAX)
        capped.add(B[0], B[1], 20.0, tau=1.0, counts=POST_PATH_N_MAX, t=10.0)
        got = m.post_level(B[0], B[1], t=10.0)
        self.assertGreater(got, 0.5 * capped.post_level(B[0], B[1], t=10.0))
        self.assertLess(got, 1.5 * capped.post_level(B[0], B[1], t=10.0))


class TestInjectionIsFirstTimeOnly(unittest.TestCase):
    def test_existing_readings_are_not_overwritten(self):
        m = _hot_map()
        for i in range(3):
            m.add(B[0], B[1], 0.6, tau=1.0, counts=64, t=float(i))
        before = m.get(B[0], B[1], t=10.0)          # 同一时刻取，排除时间衰减的影响
        _walk(m, [A, B], t=10.0)
        self.assertAlmostEqual(m.get(B[0], B[1]), before, places=12)

    def test_injection_happens_once_not_per_visit(self):
        """热格变热后再走回来，已经注入过的格不能被二次抬高（只在首次进入时注入）。"""
        m = _hot_map()
        _walk(m, [A, B], t=10.0)
        first = m.post_level(B[0], B[1], t=10.0)
        for i in range(3):                                   # A 格又测到更热的读数
            m.add(A[0], A[1], 60.0, tau=1.0, counts=POST_N_MAX, t=10.0)
        _walk(m, [A, B], t=10.0)
        self.assertAlmostEqual(m.post_level(B[0], B[1], t=10.0), first, places=9,
                               msg="再次进入时又注入了一次，B 的先验被抬高")

    def test_sparse_evidence_is_shrunk_toward_the_background_prior(self):
        """本底先验（k0 个等效计数）必须真的把稀疏证据往 BG 拉；k0 被调没就测不出来。"""
        m = RadMap("post", sys=0.0)
        m.add(A[0], A[1], 2.0, tau=1.0, counts=16, t=0.0)
        self.assertLess(m.post_level(A[0], A[1], t=0.0), 0.95 * 2.0,
                        "一个 16 计数的读数没有被本底先验收缩，先验权重可能丢了")

    def test_injected_prior_fades_with_time(self):
        m = _hot_map()
        _walk(m, [A, B], t=10.0)
        hot = m.post_level(B[0], B[1], t=10.0)
        later = m.post_level(B[0], B[1], t=10.0 + 30.0 * POST_T_HALF)
        self.assertLess(later, hot)
        self.assertAlmostEqual(later, POST_A0 / POST_B0, delta=0.05 * (POST_A0 / POST_B0))


class TestDefaultIsUnchanged(unittest.TestCase):
    def test_path_prior_is_off_by_default(self):
        m = _hot_map(path=False)
        _walk(m, [A, B], t=10.0)
        self.assertIsNone(m.get(B[0], B[1]), "默认（10-02 行为）不应因为走过就给出新格的值")


if __name__ == "__main__":
    unittest.main()
