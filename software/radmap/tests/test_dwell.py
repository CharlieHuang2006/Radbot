import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dwell import Dwell

class TestDwell(unittest.TestCase):
    def test_needs_two_frames(self):
        d = Dwell(); d.start(0.0)
        self.assertEqual(d.feed(0.0, 0.05, 19), "hold")
    def test_flat_background_goes_after_two_frames(self):
        d = Dwell(); d.start(0.0); d.feed(0.0, 0.050, 19)          # 到格时的保持值，不计
        self.assertEqual(d.feed(1.6, 0.052, 19), "hold")             # 第 1 帧
        self.assertEqual(d.feed(3.2, 0.051, 19), "go")               # 第 2 帧：3.2 s 静止观测（spec §4.3）
    def test_arrival_held_value_is_not_a_frame(self):
        d = Dwell(); d.start(2.0); d.feed(2.0, 20.0, 2200)
        self.assertEqual(d.feed(3.6, 20.0, 2200), "hold"); self.assertEqual(len(d.frames), 1)
    def test_same_device_frame_not_agreement(self):
        d = Dwell(); d.start(0.0)
        d.feed(1.6, 20.0, 2200, frame=7)
        self.assertEqual(d.feed(3.2, 20.0, 2200, frame=7), "hold"); self.assertEqual(len(d.frames), 1)
        self.assertEqual(d.feed(4.8, 20.1, 2200, frame=8), "go")
    def test_rising_edge_holds(self):
        d = Dwell(); d.start(0.0); d.feed(1.6, 0.05, 19)
        self.assertEqual(d.feed(3.2, 20.0, 2200), "hold")
    def test_falling_edge_holds(self):
        d = Dwell(); d.start(0.0); d.feed(1.6, 80.0, 8800)
        self.assertEqual(d.feed(3.2, 40.0, 4400), "hold")
    def test_duplicate_frame_not_counted(self):
        d = Dwell(); d.start(0.0); d.feed(1.6, 0.05, 19)
        self.assertEqual(d.feed(2.1, 0.05, 19), "hold")
        self.assertEqual(len(d.frames), 1)
    def test_zero_counts_uses_qstep_floor(self):
        d = Dwell(); d.start(0.0); d.feed(1.6, 0.00, 0)
        self.assertEqual(d.feed(3.2, 0.03, None), "hold")   # 0.03 > 2*0.0105
        d2 = Dwell(); d2.start(0.0); d2.feed(1.6, 0.00, 0)
        self.assertEqual(d2.feed(3.2, 0.01, None), "go")
    def test_three_tau_forces_go(self):
        d = Dwell(); d.start(0.0); d.feed(1.6, 0.05, 19); d.feed(3.2, 20.0, 2200)
        self.assertEqual(d.feed(12.0, 40.0, 4400), "go")
if __name__ == "__main__": unittest.main()
