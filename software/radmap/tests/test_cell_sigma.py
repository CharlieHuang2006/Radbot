import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gridmap import RadMap, cell_for_sigma
from locator import Locator

class TestCellSigma(unittest.TestCase):
    def test_rtk_keeps_base_cell(self): self.assertEqual(cell_for_sigma(0.02), 0.5)
    def test_gps_coarsens(self): self.assertEqual(cell_for_sigma(3.0), 6.0)
    def test_radmap_cell_param(self): self.assertEqual(RadMap(cell=6.0).key(7.0, 1.0), (1, 0))
    def test_locator_sigma(self): self.assertEqual(Locator("gps").sigma, 3.0)
if __name__ == "__main__": unittest.main()
