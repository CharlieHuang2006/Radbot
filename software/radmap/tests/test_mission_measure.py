import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mission import Mission

class TestMeasure(unittest.TestCase):
    def setUp(self):
        self.m = Mission(step_measure=True); self.m.state = "RUN"; self.m.k = 0
    def test_first_target_is_cell_centre(self):
        # 车道起点 (1.0,1.0) 是格边界；RTK ±2 cm 会跨两格。目标必须是格中心 (1.25,1.25)
        tgt, _ = self.m.update((1.0, 1.0), 0.05, False, False, t=0.0, cps=19)
        self.assertAlmostEqual(tgt[0], 1.25, places=6); self.assertAlmostEqual(tgt[1], 1.25, places=6)
    def test_past_centre_targets_next_cell(self):
        tgt, _ = self.m.update((1.3, 1.25), 0.05, False, False, t=0.0, cps=19)
        self.assertAlmostEqual(tgt[0], 1.75, places=6)
    def test_lane_ends_when_next_centre_beyond_far(self):
        self.m.update((18.5, 1.25), 0.05, False, False, t=0.0, cps=19)        # 目标 18.75
        self.m.update((18.75, 1.25), 0.05, False, False, t=2.3, cps=19)
        self.m.update((18.75, 1.25), 0.05, False, False, t=3.9, cps=19)
        self.m.update((18.75, 1.25), 0.05, False, False, t=5.5, cps=19)       # go → 19.25 > far 19.0
        self.assertEqual(self.m.k, 1); self.assertEqual(self.m.state, "START")
    def test_arrival_enters_measure_and_holds(self):
        self.m.update((1.0, 1.0), 0.05, False, False, t=0.0, cps=19)
        tgt, _ = self.m.update((1.25, 1.25), 0.05, False, False, t=2.3, cps=19)
        self.assertTrue(self.m.measuring); self.assertEqual(tgt, (1.25, 1.25))
    def test_flat_cell_releases_after_two_frames(self):
        self.m.update((1.0, 1.0), 0.05, False, False, t=0.0, cps=19)
        self.m.update((1.25, 1.25), 0.05, False, False, t=2.3, cps=19)
        tgt, _ = self.m.update((1.25, 1.25), 0.05, False, False, t=3.9, cps=19)
        self.assertTrue(self.m.measuring)                      # 只有 1 帧静止观测
        tgt, _ = self.m.update((1.25, 1.25), 0.05, False, False, t=5.5, cps=19)
        self.assertFalse(self.m.measuring); self.assertAlmostEqual(tgt[0], 1.75, places=6)
        self.assertEqual(len(self.m.dwells), 1)
    def test_retreat_preempts_measure(self):
        self.m.update((1.0, 1.0), 0.05, False, False, t=0.0, cps=19)
        self.m.update((1.25, 1.25), 0.05, False, False, t=2.3, cps=19)
        self.m.update((1.25, 1.25), 250.0, False, False, t=3.9, cps=27500)   # dwell 未满也要立刻退
        self.assertEqual(self.m.retreats, 1); self.assertFalse(self.m.measuring)
        self.assertIn(self.m.state, ("RETREAT", "RETURN"))
    def test_next_lane_after_retreat_starts_on_same_side(self):
        # 车道 1 (near=19→far=1) 撤退后 RETURN 回到 x=19，下一车道必须也从 x=19 起步，
        # 否则 START 会斜穿整片未测区去 x=1（撤退不在 START 态触发 → fold-back 低读数直接入图）
        m = Mission(step_measure=True); m.k = 1; m.near, m.far = 19.0, 1.0; m.state = "RUN"
        for x in (19.0, 18.5, 18.0, 17.5): m.update((x, 3.25), 0.05, False, False, t=x, cps=19)
        m.update((17.0, 3.25), 250.0, False, False, t=30.0, cps=27500)        # 触发撤退
        for _ in range(40):
            tgt, _ = m.update((19.0, 3.25), 0.05, False, False, t=40.0, cps=19)
            if m.k == 2: break
        self.assertEqual(m.k, 2); self.assertEqual(m.state, "START")
        tgt, _ = m.update((19.0, 3.25), 0.05, False, False, t=41.0, cps=19)   # 新车道的 START 目标
        self.assertEqual(tgt[0], 19.0)
    def test_retreat_stops_at_first_safe_crumb(self):
        # 撤退沿面包屑退到读数 < SAFE 且离触发点 ≥ 2 m 即转 RETURN，不是退完整条轨迹回原点
        m = Mission(step_measure=False); m.k = 1; m.near, m.far = 19.0, 1.0; m.state = "RUN"
        x = 19.0
        while x >= 12.0: m.update((x, 3.25), 30.0, False, False); x -= 0.5
        m.update((12.0, 3.25), 250.0, False, False)
        self.assertEqual(m.state, "RETREAT")
        m.update((13.0, 3.25), 120.0, False, False); self.assertEqual(m.state, "RETREAT")   # 还热
        m.update((13.5, 3.25), 30.0, False, False); self.assertEqual(m.state, "RETREAT")    # 安全但仍在 2 m 触发圈内
        tgt, _ = m.update((14.0, 3.25), 30.0, False, False)
        self.assertEqual(m.state, "RETURN"); self.assertEqual(tgt, (19.0, 3.0))   # 连续模式车道 y 不取格中心
        self.assertGreater(len(m.crumbs), 5)                                              # 面包屑没有被清空
    def test_start_transit_is_armed_and_skips_lane(self):
        # 换道 2 m 段（START）读数超 STOP 也要撤退；撤退完直接跳过这条车道，不再 RETURN 回同一个热点
        m = Mission(step_measure=True); m.k = 1; m.near, m.far = 19.0, 1.0; m.state = "START"
        for x in (19.0, 18.5): m.update((x, 1.25), 30.0, False, False, t=x, cps=19)
        m.update((19.0, 2.0), 250.0, False, False, t=20.0, cps=27500)
        self.assertEqual(m.retreats, 1)                        # 屑都在触发圈内 → 同一调用内撤完
        for i in range(10): m.update((19.0, 1.25 - 0.3 * i), 30.0, False, False, t=30.0 + i, cps=19)
        self.assertEqual(m.k, 2); self.assertEqual(m.state, "START"); self.assertEqual(m.near, 19.0)
    def test_step_measure_requires_t(self):
        with self.assertRaises(ValueError): Mission(step_measure=True).update((1.0, 1.0), 0.05, False, False)
    def test_measured_cells_are_distinct(self):
        # #7: 同一格测两次只算一个格
        self.m.update((1.0, 1.0), 0.05, False, False, t=0.0, cps=19)
        for t in (2.3, 3.9, 5.5): self.m.update((1.25, 1.25), 0.05, False, False, t=t, cps=19)
        self.assertEqual(len(self.m.dwells), 1); self.assertEqual(self.m.measured, {(1.25, 1.25)})
    def test_legacy_mode_unchanged(self):
        m = Mission(step_measure=False); m.state = "RUN"
        tgt, _ = m.update((1.0, 1.0), 0.05, False, False)
        self.assertEqual(tgt, (m.far, m.ys[0]))
if __name__ == "__main__": unittest.main()
