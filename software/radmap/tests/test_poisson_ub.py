"""Per-cell upper bound on a Poisson rate (2026-11-20).

The old bound N + K·√N is a normal approximation; with the 1–2 counts a cell gets on a
single pass it covers the true rate far less often than its nominal 99.87 %. These tests
compute coverage exactly (sum of Poisson probabilities), so they are deterministic.
"""
import unittest, sys, os, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from poisson_ub import gamma_upper, normal_upper, coverage, Q_FOR_K

MUS = [0.5, 1, 2, 3, 5, 8, 13, 20, 30, 40, 80]


class TestGammaUpper(unittest.TestCase):
    def test_known_values_at_3_sigma(self):
        # Gamma(N+1) 99.865 % quantile (flat prior) = Garwood upper limit
        for n, want in [(0, 6.61), (1, 8.90), (10, 23.6), (13, 27.9), (100, 133.8)]:
            self.assertAlmostEqual(gamma_upper(n), want, delta=0.05 * max(1, want / 10))

    def test_zero_counts_is_not_zero(self):
        self.assertGreater(gamma_upper(0), 6.0)
        self.assertEqual(normal_upper(0), 0.0)          # the old bound's failure, pinned

    def test_monotone_in_n(self):
        prev = -1.0
        for n in range(0, 400):
            u = gamma_upper(n); self.assertGreater(u, prev); prev = u

    def test_large_n_matches_normal_within_2_percent(self):
        for n in (1000, 10000, 55000):          # near a source a cell can see tens of thousands
            self.assertAlmostEqual(gamma_upper(n) / normal_upper(n), 1.0, delta=0.02)

    def test_quantile_follows_k(self):
        self.assertAlmostEqual(Q_FOR_K(3.0), 0.99865, places=5)
        self.assertLess(gamma_upper(5, k=2.0), gamma_upper(5, k=3.0))


class TestCoverage(unittest.TestCase):
    def test_gamma_bound_meets_nominal_everywhere(self):
        for mu in MUS:
            self.assertGreaterEqual(coverage(gamma_upper, mu), Q_FOR_K(3.0) - 1e-9, f"mu={mu}")

    def test_normal_bound_under_covers_at_low_counts(self):
        # the defect this change fixes: at mu=2 the old bound covers ~86 %, not 99.87 %
        self.assertLess(coverage(normal_upper, 2.0), 0.90)
        self.assertLess(coverage(normal_upper, 1.0), 0.70)


if __name__ == "__main__":
    unittest.main()
