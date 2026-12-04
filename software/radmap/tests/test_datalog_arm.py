import unittest, sys, os, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datalog import DataLog, replay
from config import CELL, AREA

class TestDatalogArm(unittest.TestCase):
    def _log(s, with_arm=True, dwell=None):
        p = os.path.join(tempfile.mkdtemp(), "l.jsonl"); dl = DataLog(p)
        dl.pose(0.0, 3.0, 3.0); dl.pose(4.0, 3.0, 3.0)
        dl.read(4.0, 0.05, False, False, cps=19, dwell=dwell) if dwell else dl.read(4.0, 0.05, False, False, cps=19)
        if with_arm: dl.arm(4.5, "press", "swab")
        dl.close(); return p
    def test_arm_record_written_and_replayed(self):
        p = self._log()
        lines = [json.loads(l) for l in open(p)]
        self.assertEqual(lines[-1], {"k": "arm", "t": 4.5, "pose": "press", "tool": "swab"})
        m = replay(p); k = m.key(3.0, 3.0)
        self.assertEqual(m.arm_cells[k], [("press", "swab")])
    def test_legacy_log_replays(self):
        m = replay(self._log(with_arm=False))
        self.assertEqual(m.arm_cells, {})
    def test_dwell_used_as_tau(self):
        m = replay(self._log(with_arm=False, dwell=5.5))
        self.assertAlmostEqual(m.tau[m.key(3.0, 3.0)], 5.5)
    def test_dwell_scales_counts(self):
        # #5: cps 是每秒计数，tau=5.5 s 的一帧应累计 5.5*cps 个计数，否则上界按 1 s 的统计算，偏宽
        m = replay(self._log(with_arm=False, dwell=5.5))
        self.assertAlmostEqual(m.cnt[m.key(3.0, 3.0)], 19 * 5.5)
    def test_dwell_record_written(self):
        p = os.path.join(tempfile.mkdtemp(), "l.jsonl"); dl = DataLog(p); dl.dwell(9.0, 3.2, (12.25, 7.25)); dl.close()
        self.assertEqual(json.loads(open(p).read()), {"k": "dwell", "t": 9.0, "s": 3.2, "x": 12.25, "y": 7.25})
if __name__ == "__main__": unittest.main()
