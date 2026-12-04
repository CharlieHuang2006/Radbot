"""RadMap 'ub' mode uses the Gamma bound for real counts (2026-11-20); 'normal' keeps the old one for A/B."""
import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap
from poisson_ub import gamma_upper


class TestGridmapUB(unittest.TestCase):
    def test_one_count_cell_uses_gamma_factor(self):
        m = RadMap("ub", sys=0.2)
        m.add(1.0, 1.0, 0.05, counts=1)
        self.assertAlmostEqual(m.get(1.0, 1.0), 0.05 * (gamma_upper(1) / 1 + 0.2), places=6)

    def test_old_normal_bound_still_available(self):
        m = RadMap("ub", sys=0.2, ub_stat="normal")
        m.add(1.0, 1.0, 0.05, counts=1)
        self.assertAlmostEqual(m.get(1.0, 1.0), 0.05 * (1 + 3 + 0.2), places=6)

    def test_gamma_is_never_below_normal_at_low_counts(self):
        for n in (1, 2, 5, 13, 30):
            g = RadMap("ub", sys=0.2); o = RadMap("ub", sys=0.2, ub_stat="normal")
            g.add(1, 1, 0.05, counts=n); o.add(1, 1, 0.05, counts=n)
            self.assertGreaterEqual(g.get(1, 1), o.get(1, 1))

    def test_zero_counts_with_a_dose_reading_stays_conservative(self):
        m = RadMap("ub", sys=0.2)
        m.add(1.0, 1.0, 0.05, counts=0)
        self.assertGreaterEqual(m.get(1.0, 1.0), 0.05 * gamma_upper(0))

    def test_bound_narrows_with_dwell_in_the_same_cell(self):
        m = RadMap("ub", sys=0.2)
        m.add(1, 1, 0.05, counts=13); one = m.get(1, 1)
        for _ in range(9): m.add(1, 1, 0.05, counts=13)
        self.assertLess(m.get(1, 1), one)

    def test_hard_floor_still_wins(self):
        m = RadMap("ub", sys=0.2)
        m.add(1, 1, 500.0, hard=True, counts=50)
        for _ in range(20): m.add(1, 1, 0.05, counts=13)
        self.assertGreaterEqual(m.get(1, 1), 500.0)


if __name__ == "__main__":
    unittest.main()
