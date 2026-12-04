import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from run_sim import run

class TestAdaptive(unittest.TestCase):
    def test_adaptive_has_no_false_safe_and_covers_faster(self):
        for noise in ("gauss", "poisson"):
            for seed in (1, 2, 3):
                with self.subTest(noise=noise, seed=seed):
                    a, _, _ = run("guard_ub_adaptive", "rtk", seed=seed, noise=noise)
                    b, _, _ = run("guard_ub", "rtk", seed=seed, noise=noise)
                    self.assertEqual(a["false_safe"], 0)
                    self.assertLessEqual(a["sat_s"], b["sat_s"] * 1.05)   # 不增，5% 噪声容差（RADBOT_V5 §4.3）
                    self.assertGreater(a["cells_per_min"], 0)
    def test_gps_mode_coarsens_cell(self):
        a, m, _ = run("guard_ub_adaptive", "gps", seed=1)
        self.assertEqual(m.cell, 6.0); self.assertEqual(a["false_safe"], 0)
if __name__ == "__main__": unittest.main()
