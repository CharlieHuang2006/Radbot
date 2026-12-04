"""10-05 残差 GMRF 平滑的测试（TDD 先写）。

验收条件对照（03-工单/10-05.md）：
- 小网格（≤15×15）GMRF vs 完整 GPR 后验均值相对差 < 10%（实际数见 tick 末尾输出）
- 孤立高残差格 → 邻格方差下降、均值上升
- 无数据区域方差回到先验
- 运行时间：S0 全图 + 格数翻倍（近线性）
- 变异：去掉邻接项 → 邻格借信息的测试变红
"""
import math
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gmrf


def grid(nx, ny):
    return [(i, j) for j in range(ny) for i in range(nx)]


class TestBesselK0(unittest.TestCase):
    def test_known_values(self):
        # Abramowitz & Stegun 9.8.1 表 / scipy.special.k0
        for x, want in ((0.1, 2.4270690247020163), (1.0, 0.42102443824070834),
                        (2.0, 0.11389387274953344), (5.0, 0.0036910983340425947)):
            got = gmrf._k0(x)
            self.assertLess(abs(got - want) / want, 1e-6, (x, got, want))

    def test_large_argument(self):
        self.assertLess(gmrf._k0(8.0), gmrf._k0(4.0))
        self.assertGreater(gmrf._k0(8.0), 0.0)


class TestLinearAlgebra(unittest.TestCase):
    def test_cg_matches_dense_solve(self):
        # 5 点差分 + 对角项（和 Q 同结构）的随机 SPD 系统
        nx = ny = 7
        rng = _lcg(11)
        n = nx * ny
        diag = [9.0 + 2.0 * rng() for _ in range(n)]   # 9 > deg(≤4)：夹具必须真 SPD
        off = [-1.0] * n
        adj = gmrf._Adj(grid(nx, ny), nx)

        def matvec(x):
            out = [diag[k] * x[k] for k in range(n)]
            for k, nbs in enumerate(adj.nb):
                for m in nbs:
                    out[k] += off[k] * x[m]
            return out

        b = [rng() - 0.5 for _ in range(n)]
        A = [[0.0] * n for _ in range(n)]
        for i in range(n):
            A[i][i] = diag[i]
            for m in adj.nb[i]:
                A[i][m] = -1.0
        want = gmrf._dense_solve(A, b)
        got, iters = gmrf._cg(matvec, diag, b, tol=1e-12, max_iter=500)
        self.assertLess(iters, 500)
        for i in range(n):
            self.assertLess(abs(got[i] - want[i]), 1e-8)

    def test_cholesky_matches_dense_solve(self):
        A = [[4.0, 1.0, 0.0], [1.0, 5.0, 2.0], [0.0, 2.0, 6.0]]
        b = [1.0, -2.0, 3.0]
        want = gmrf._dense_solve(A, b)
        got = gmrf._chol_solve(A, b)
        for i in range(3):
            self.assertLess(abs(got[i] - want[i]), 1e-10)

    def test_cholesky_rejects_non_spd(self):
        A = [[1.0, 2.0], [2.0, 1.0]]
        with self.assertRaises(ValueError):
            gmrf._chol_solve(A, [1.0, 1.0])


def _lcg(seed):
    """确定性伪随机（测试里不用 random，避免版本差异）。"""
    state = [seed & 0xFFFFFFFF]

    def nxt():
        state[0] = (1103515245 * state[0] + 12345) & 0x7FFFFFFF
        return state[0] / float(0x7FFFFFFF)
    return nxt


class TestGprOracle(unittest.TestCase):
    """GMRF 的后验均值必须和「完整 GPR」对得上（工单验收第 1 条）。"""

    def _obs(self):
        resid = {(2, 2): 4.0, (6, 3): -2.5, (4, 6): 7.0}
        var = {(2, 2): 0.5, (6, 3): 0.8, (4, 6): 0.3}
        return resid, var

    def test_matches_dense_solution_of_same_precision(self):
        # Oracle A：同一精度矩阵的稠密解（不同算法，同一模型）→ 必须几乎相同
        resid, var = self._obs()
        out = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=2.0,
                          mask=grid(9, 9), var_mode="exact")
        dense = gmrf.gpr_oracle(resid, var, cell=0.5, length=1.5, prior_sd=2.0,
                                mask=grid(9, 9), kernel="precision")
        worst = 0.0
        for c in out["mean"]:
            a, b = out["mean"][c], dense["mean"][c]
            worst = max(worst, abs(a - b) / max(abs(b), 1e-6))
        self.assertLess(worst, 1e-6, worst)

    def test_close_to_gpr_with_equivalent_kernel(self):
        # Oracle B：完整 GPR + 等效核（K0/Matérn 型）→ 相对差 < 10%
        resid, var = self._obs()
        out = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=2.0,
                          mask=grid(9, 9), var_mode="exact")
        gpr = gmrf.gpr_oracle(resid, var, cell=0.5, length=1.5, prior_sd=2.0,
                              mask=grid(9, 9), kernel="equivalent")
        num = den = 0.0
        for c in out["mean"]:
            a, b = out["mean"][c], gpr["mean"][c]
            num += (a - b) ** 2
            den += b ** 2
        worst = 0.0
        peak = max(abs(v) for v in gpr["mean"].values())
        for c in out["mean"]:
            worst = max(worst, abs(out["mean"][c] - gpr["mean"][c]) / peak)
        rel_rms = math.sqrt(num / den)
        self.assertLess(rel_rms, 0.10, rel_rms)
        # 单格最大误差按**峰值**归一：除以每格自己的 b 会在正负抵消处除以近零，没有意义
        self.assertLess(worst, 0.25, worst)
        print("\n[oracle] RMS 相对差 %.4f，单格最大/峰值 %.4f（κeff=%.4f，核拟合 rms=%.4f）"
              % (rel_rms, worst, gpr["kappa_eff"], gpr["fit_rms"]))

    def test_gpr_oracle_variance_is_sane(self):
        resid, var = self._obs()
        gpr = gmrf.gpr_oracle(resid, var, cell=0.5, length=1.5, prior_sd=2.0,
                              mask=grid(7, 7), kernel="equivalent")
        for c, v in gpr["var"].items():
            self.assertGreater(v, 0.0, c)
            self.assertLessEqual(v, gpr["prior_var"] * 1.001, c)


class TestBorrowing(unittest.TestCase):
    """孤立一格高残差 → 邻格要借到信息（变异 B1 的靶子）。

    这条模型的先验核是 (κ²−Δ) 的格林函数（2D K0），不是高斯核：ℓ = 2 m = 4 格时，
    2.5ℓ 外的后验均值仍有峰值的 17%，角上（3.5ℓ）11%。所以「远处必须 <0.05」不是 GMRF 的
    误差，而是模型本身——下面用同一 Q 的稠密解（precision oracle）钉住：**每一个格**的后验
    均值都和完整 GPR 一致到 1e-10，借信息的形状是模型给的，不是近似误差。
    """

    @classmethod
    def setUpClass(cls):
        obs = ({(5, 5): 10.0}, {(5, 5): 0.25})
        cls.out = gmrf.smooth(obs[0], obs[1], cell=0.5, length=2.0, prior_sd=2.0,
                              mask=grid(11, 11), var_mode="exact")
        cls.oracle = gmrf.gpr_oracle(obs[0], obs[1], cell=0.5, length=2.0,
                                     prior_sd=2.0, mask=grid(11, 11),
                                     kernel="precision")

    def test_matches_dense_gp_everywhere(self):
        worst = 0.0
        for c in self.out["mean"]:
            worst = max(worst, abs(self.out["mean"][c] - self.oracle["mean"][c])
                        / max(abs(self.oracle["mean"][c]), 1e-6))
        self.assertLess(worst, 1e-6, worst)

    def test_neighbour_mean_rises_and_decays(self):
        mean = self.out["mean"]
        peak = mean[(5, 5)]
        near, mid, far = mean[(6, 5)], mean[(7, 5)], mean[(10, 5)]
        self.assertGreater(near, 0.5)
        self.assertGreater(near, mid)
        self.assertGreater(mid, far)
        self.assertGreater(peak, near)
        self.assertLess(far / peak, 0.20, (far, peak))       # 2.5ℓ 外
        self.assertLess(mean[(0, 0)] / peak, 0.15, mean[(0, 0)])   # 角上 3.5ℓ

    def test_neighbour_variance_drops(self):
        var, prior = self.out["var"], self.out["prior_var"]
        self.assertLess(var[(6, 5)], prior)         # 借到信息 → 方差低于先验
        self.assertLess(var[(5, 5)], var[(6, 5)])   # 信息越近越多
        # 越远方差越大，但永远不超过先验
        self.assertGreater(var[(7, 5)], var[(6, 5)])
        self.assertGreater(var[(10, 5)], var[(7, 5)])
        self.assertLess(var[(10, 5)], prior)

    def test_far_cell_variance_is_prior(self):
        var, prior = self.out["var"], self.out["prior_var"]
        self.assertAlmostEqual(var[(0, 0)], prior, delta=0.02 * prior)
        self.assertAlmostEqual(var[(10, 10)], prior, delta=0.02 * prior)


class TestWeights(unittest.TestCase):
    def test_big_variance_almost_ignored(self):
        out = gmrf.smooth({(5, 5): 10.0}, {(5, 5): 1e6}, cell=0.5, length=2.0,
                          prior_sd=2.0, mask=grid(11, 11), var_mode="exact")
        self.assertLess(abs(out["mean"][(5, 5)]), 0.5)

    def test_small_variance_pulls_neighbours_harder(self):
        lo = gmrf.smooth({(5, 5): 10.0}, {(5, 5): 0.05}, cell=0.5, length=2.0,
                         prior_sd=2.0, mask=grid(11, 11), var_mode="exact")
        hi = gmrf.smooth({(5, 5): 10.0}, {(5, 5): 2.0}, cell=0.5, length=2.0,
                         prior_sd=2.0, mask=grid(11, 11), var_mode="exact")
        self.assertGreater(lo["mean"][(5, 6)], hi["mean"][(5, 6)])
        self.assertGreater(lo["mean"][(5, 5)], hi["mean"][(5, 5)])

    def test_zero_variance_is_floored_not_infinite(self):
        out = gmrf.smooth({(3, 3): 5.0}, {(3, 3): 0.0}, cell=0.5, length=2.0,
                          prior_sd=1.0, mask=grid(7, 7), var_mode="exact")
        self.assertTrue(math.isfinite(out["mean"][(3, 3)]))
        self.assertGreaterEqual(out["mean"][(3, 3)], 0.0)
        self.assertTrue(out["notes"], out["notes"])

    def test_negative_variance_raises(self):
        with self.assertRaises(ValueError):
            gmrf.smooth({(3, 3): 5.0}, {(3, 3): -1.0}, cell=0.5, length=2.0,
                        prior_sd=1.0, mask=grid(7, 7))


class TestPriorAndLength(unittest.TestCase):
    def test_prior_sd_uses_mad_not_std(self):
        vals = {(i, 0): 1.0 for i in range(20)}
        vals[(20, 0)] = 500.0                      # 一个离群点
        sd = gmrf.prior_sd(vals)
        self.assertLess(sd, 0.1)                   # MAD 不受离群点影响；std 会到 100+
        self.assertGreater(sd, 0.0)
        self.assertAlmostEqual(1.4826,          # MAD=1 → σ̂ = 1.4826·MAD
                               gmrf.prior_sd({(0, 0): 0.0, (1, 0): 2.0}), delta=1e-4)

    def test_prior_sd_floor(self):
        self.assertGreater(gmrf.prior_sd({(0, 0): 0.0, (1, 0): 0.0}), 0.0)

    def test_single_cell_analytic(self):
        out = gmrf.smooth({(0, 0): 3.0}, {(0, 0): 0.5}, cell=0.5, length=2.0,
                          prior_sd=2.0, mask=[(0, 0)], var_mode="exact")
        # 单格没有邻居：后验均值 = W·y/(q+W)，W = 1/0.5 = 2
        q = 1.0 / out["prior_var"]
        self.assertAlmostEqual(out["mean"][(0, 0)], (3.0 / 0.5) / (q + 2.0), delta=1e-6)
        self.assertAlmostEqual(out["var"][(0, 0)], 1.0 / (q + 2.0), delta=1e-9)

    def test_no_data_returns_prior_everywhere(self):
        out = gmrf.smooth({}, {}, cell=0.5, length=2.0, prior_sd=1.5,
                          mask=grid(6, 6), var_mode="exact")
        self.assertAlmostEqual(out["prior_var"], 1.5 ** 2, delta=0.02 * 2.25)
        for c, v in out["var"].items():
            self.assertAlmostEqual(v, out["prior_var"], delta=0.01 * out["prior_var"])
            self.assertAlmostEqual(out["mean"][c], 0.0, delta=1e-12)

    def test_estimate_length_recovers_synthetic(self):
        """各向同性指数相关场（ℓ = 3 格 = 1.5 m）→ 估计值在 ±30% 内。

        场由**环面谱合成**：协方差严格等于 exp(−环面距离/ℓ)（格上各向同性指数相关），
        且 (k,l)=(0,0) 模态置零 → 样本均值恰好为 0。旧夹具是
        `base[j]·exp(−i/3) + 噪声`：方差随 i 指数掉到 e⁻¹³（39 格处），场根本不平稳，
        「相关长度」对它没有定义，估出来的数与夹具无关。
        """
        N, ell, kmax = 32, 3.0, 12

        def kernel(dx, dy):
            dx, dy = min(dx, N - dx), min(dy, N - dy)
            return math.exp(-math.hypot(dx, dy) / ell)

        spectrum = {}
        for k in range(-kmax, kmax + 1):
            for l in range(-kmax, kmax + 1):
                spectrum[(k % N, l % N)] = sum(
                    kernel(dx, dy) * math.cos(2 * math.pi * (k * dx + l * dy) / N)
                    for dx in range(N) for dy in range(N))
        rng = _lcg(7)
        vals = {(i, j): 0.0 for j in range(N) for i in range(N)}
        for (k, l), s in spectrum.items():
            if k == 0 and l == 0:
                continue                       # 留 k=0 模态会把远档相关系统性压低
            a = math.sqrt(max(s, 0.0)) / N
            ph = rng() * 2 * math.pi
            for j in range(N):
                for i in range(N):
                    vals[(i, j)] += a * math.cos(2 * math.pi * (k * i + l * j) / N + ph)
        est = gmrf.estimate_length(vals, cell=0.5)
        self.assertTrue(est["fitted"], est)
        self.assertLess(abs(est["length"] - 1.5) / 1.5, 0.30, est)
        self.assertGreater(est["pairs"], 100)
        self.assertGreater(est.get("r2", 0.0), 0.9, est)
        print("\n[length] 合成场 ℓ=3 格 → %.2f 格（r2=%.3f）"
              % (est["length_cells"], est.get("r2", -1)))


class TestProbAndMerge(unittest.TestCase):
    def test_exceed_prob_normal_quantiles(self):
        self.assertAlmostEqual(gmrf.exceed_prob(10.0, 0.0, 1.0, 10.0), 0.5, delta=1e-9)
        self.assertAlmostEqual(gmrf.exceed_prob(10.0, 0.0, 1.0, 11.64485362695147),
                               0.05, delta=1e-6)
        self.assertAlmostEqual(gmrf.exceed_prob(10.0, 0.0, 4.0, 13.28970725390294),
                               0.05, delta=1e-6)

    def test_exceed_prob_monotone_and_bounded(self):
        lo = gmrf.exceed_prob(0.0, 0.0, 1.0, 5.0)
        hi = gmrf.exceed_prob(0.0, 2.0, 1.0, 5.0)
        self.assertGreater(hi, lo)
        for p in (gmrf.exceed_prob(0.0, 0.0, 1.0, -99.0),
                  gmrf.exceed_prob(0.0, 0.0, 1.0, 99.0)):
            self.assertGreaterEqual(p, 0.0)
            self.assertLessEqual(p, 1.0)

    def test_exceed_prob_zero_variance(self):
        self.assertAlmostEqual(gmrf.exceed_prob(10.0, 5.0, 0.0, 12.0), 1.0, delta=1e-12)
        self.assertAlmostEqual(gmrf.exceed_prob(10.0, 5.0, 0.0, 18.0), 0.0, delta=1e-12)

    def test_merge_conservative_never_lowers(self):
        rng = _lcg(5)
        for _ in range(100):
            a, b = rng(), rng()
            out = gmrf.merge_conservative(a, b)
            self.assertGreaterEqual(out, a - 1e-12)
            self.assertGreaterEqual(out, b - 1e-12)
            self.assertLessEqual(out, 1.0)

    def test_merge_conservative_keeps_cell_alarm(self):
        self.assertAlmostEqual(gmrf.merge_conservative(0.99, 0.0), 0.99, delta=1e-12)
        self.assertAlmostEqual(gmrf.merge_conservative(0.0, 0.7), 0.7, delta=1e-12)

    def test_merge_conservative_accepts_none(self):
        self.assertIsNone(gmrf.merge_conservative(None, None))
        self.assertAlmostEqual(gmrf.merge_conservative(None, 0.3), 0.3, delta=1e-12)


class TestDomain(unittest.TestCase):
    def test_mask_restricts_output(self):
        mask = [(2, 2), (2, 3), (3, 2), (3, 3)]
        out = gmrf.smooth({(2, 2): 1.0}, {(2, 2): 0.5}, mask=mask, cell=0.5,
                          length=1.0, prior_sd=1.0, var_mode="exact")
        self.assertEqual(sorted(out["mean"]), sorted(mask))
        self.assertEqual(sorted(out["var"]), sorted(mask))

    def test_default_domain_covers_neighbourhood(self):
        out = gmrf.smooth({(10, 10): 2.0}, {(10, 10): 0.2}, cell=0.5, length=2.0,
                          prior_sd=1.0, var_mode="exact")
        cells = set(out["mean"])
        self.assertIn((10, 10), cells)
        # 半径 2ℓ/cell = 8 格：至少要覆盖 4 格外的邻域
        self.assertIn((14, 10), cells)
        self.assertNotIn((18, 10), cells)

    def test_observation_outside_mask_raises(self):
        with self.assertRaises(ValueError):
            gmrf.smooth({(9, 9): 1.0}, {(9, 9): 1.0}, mask=[(0, 0), (1, 0)],
                        cell=0.5, length=1.0, prior_sd=1.0)


class TestProbeEstimator(unittest.TestCase):
    def test_probe_variance_matches_exact(self):
        rng = _lcg(3)
        cells = grid(15, 15)
        resid, var = {}, {}
        for c in cells:
            if rng() < 0.25:
                resid[c] = rng() * 4 - 2
                var[c] = 0.2 + rng()
        exact = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.5,
                            mask=cells, var_mode="exact")
        probe = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.5,
                            mask=cells, var_mode="probe", probes=96)
        worst = 0.0
        for c in cells:
            worst = max(worst, abs(probe["var"][c] - exact["var"][c]) / exact["var"][c])
        print("\n[probe] 96 探针 vs 精确：最大相对差 %.4f" % worst)
        self.assertLess(worst, 0.15, worst)
        # 均值不受探针影响（同一 CG 解）
        for c in cells:
            self.assertAlmostEqual(probe["mean"][c], exact["mean"][c], delta=1e-6)

    def test_probe_is_deterministic(self):
        resid = {(i, i): float(i) for i in range(6)}
        var = {(i, i): 0.5 for i in range(6)}
        a = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.0,
                        var_mode="probe", probes=32)
        b = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.0,
                        var_mode="probe", probes=32)
        for c in a["var"]:
            self.assertEqual(a["var"][c], b["var"][c])



class TestScaleAndDeterminism(unittest.TestCase):
    def test_s0_size_solve_and_near_linear_scaling(self):
        # S0 全图：AREA 20×16 m、CELL 0.5 → 40×32 = 1280 格；翻倍到 2560 格
        rng = _lcg(17)
        t = {}
        for nx, ny in ((40, 32), (80, 32)):
            cells = grid(nx, ny)
            resid, var = {}, {}
            for c in cells:
                if rng() < 0.2:
                    resid[c] = rng() * 6 - 3
                    var[c] = 0.2 + rng()
            t0 = time.time()
            out = gmrf.smooth(resid, var, cell=0.5, length=2.0, prior_sd=1.5,
                              mask=cells, var_mode="probe", probes=32)
            t[(nx, ny)] = (time.time() - t0, len(cells), out["iterations"])
            self.assertEqual(len(out["mean"]), len(cells))
        (t1, n1, it1), (t2, n2, it2) = t[(40, 32)], t[(80, 32)]
        print("\n[scale] %d 格 %.2fs（%d 次 CG）；%d 格 %.2fs（%d 次 CG）；"
              "每格耗时比 %.2f，格数比 %.2f"
              % (n1, t1, it1, n2, t2, it2, (t2 / n2) / (t1 / n1), n2 / n1))
        self.assertLess(t1, 10.0)
        self.assertLess((t2 / n2) / (t1 / n1), 2.0)   # 近线性：每格耗时不该翻倍

    def test_two_runs_bit_identical(self):
        rng = _lcg(29)
        cells = grid(12, 12)
        resid, var = {}, {}
        for c in cells:
            if rng() < 0.3:
                resid[c] = rng() * 4 - 2
                var[c] = 0.1 + rng()
        a = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.0, mask=cells)
        b = gmrf.smooth(resid, var, cell=0.5, length=1.5, prior_sd=1.0, mask=cells)
        for c in cells:
            self.assertEqual(a["mean"][c], b["mean"][c])
            self.assertEqual(a["var"][c], b["var"][c])
        self.assertEqual(a["prior_var"], b["prior_var"])

    def test_large_residual_stays_finite(self):
        out = gmrf.smooth({(4, 4): 1e4}, {(4, 4): 1e-4}, cell=0.5, length=2.0,
                          prior_sd=50.0, mask=grid(9, 9), var_mode="exact")
        for c, v in out["mean"].items():
            self.assertTrue(math.isfinite(v), c)
        for c, v in out["var"].items():
            self.assertTrue(math.isfinite(v) and v > 0.0, c)

    def test_length_out_of_range_raises(self):
        with self.assertRaises(ValueError):
            gmrf.smooth({(1, 1): 1.0}, {(1, 1): 1.0}, cell=0.5, length=0.0,
                        prior_sd=1.0, mask=grid(5, 5))
        with self.assertRaises(ValueError):
            gmrf.smooth({(1, 1): 1.0}, {(1, 1): 1.0}, cell=0.5, length=-1.0,
                        prior_sd=1.0, mask=grid(5, 5))


class TestIntegrationWithInvert(unittest.TestCase):
    """工单链路：10-04 的模型期望 − 实测 = 残差 → 本模块平滑。"""

    def test_residual_map_from_invert_output_shape(self):
        import invert
        cells = grid(9, 9)
        meas = [(0.0, 1.0 + 0.5 * c[0], 1.0 + 0.5 * c[1],
                 1.0 + (4.0 if c == (5, 4) else 0.0), 1.0, False) for c in cells]
        out = invert.invert(meas, k_max=1)
        self.assertGreaterEqual(out["k"], 1)
        resid, var = {}, {}
        for c in cells:
            x, y = 1.0 + 0.5 * c[0], 1.0 + 0.5 * c[1]
            pred = invert.model_field(out, x, y)
            resid[c] = meas[c[0] + 9 * c[1]][3] - pred
            var[c] = 0.05
        sm = gmrf.smooth(resid, var, cell=0.5, length=1.0, prior_sd=1.0,
                         mask=cells, var_mode="exact")
        self.assertEqual(len(sm["mean"]), len(cells))
        # 造的高点残差为正，平滑后该格仍为正
        self.assertGreater(sm["mean"][(5, 4)], 0.0)   # 造的高点残差为正，平滑后该格仍为正
