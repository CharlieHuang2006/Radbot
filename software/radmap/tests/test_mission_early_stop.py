"""10-09：起点附近有热源时 mission 不许“秒完成”（最严重的假安全形态）。

现状（复现脚本 bench/repro_adaptive_earlystop.py）：START 态被热源触发 → skip → 撤完直接
_lane_done(swap=False) → 下一条车道起点还是同一个热端 → 再触发 → 8 条车道 0.8 s 跳完，
任务报 done，只测 2 格。

修好以后三条行为：
1. 起点被堵的车道记进 mis.unreachable（k 每次换道 +1，故每车道一条），不静默完成；
2. 机器人要真的先退开（离触发点 ≥2 m 才判这条车道结束），所以不会几秒内跑完；
3. 退不开（方向被边界夹住、读数一直高）时有时限：每条车道最多纠缠 SKIP_GIVEUP_S 秒就放弃
   并记 unreachable——否则会 livelock（10-09 实测种子 0/1 跑 20000 s 都不收工）。
"""
import math
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import STOP, SAFE, AREA
from mission import Mission, SKIP_GIVEUP_S

DONE_CAP_S = 2000.0     # 8 条车道 × 每条最多 SKIP_GIVEUP_S(120 s) + 路上时间，留足余量


def drive(m, steps=25000, dt=0.1, val=230.0, start=(1.0, 0.5), speed=0.1):
    """手写一个小循环：位姿沿目标方向前进，读数恒为热值。返回 (t, done, 终点)。"""
    x, y = start
    t = 0.0
    done = False
    for _ in range(steps):
        tgt, done = m.update((x, y), val, False, False, t=t, cps=1000.0)
        if done: break
        if tgt is None: break
        dx, dy = tgt[0] - x, tgt[1] - y
        d = math.hypot(dx, dy)
        if d > 1e-9:
            x += speed * dt * dx / d; y += speed * dt * dy / d
        t += dt
    return t, done, (x, y)


class TestHotLaneStart(unittest.TestCase):
    def test_mission_does_not_finish_within_seconds(self):
        m = Mission(STOP)
        t, done, _ = drive(m, steps=3000)          # 300 s 的仿真
        if done:
            self.assertGreater(t, 60.0, "起点有强源时 %0.1f s 就判完成（假完成）" % t)
        self.assertTrue(getattr(m, "unreachable", None),
                        "起点被堵的车道没有被记录，任务会静默完成")

    def test_blocked_lane_starts_are_recorded_as_unreachable(self):
        m = Mission(STOP)
        drive(m, steps=3000)
        self.assertTrue(getattr(m, "unreachable", None), "起点不可达的车道没有被记录，任务会静默完成")
        lanes = [u["lane"] for u in m.unreachable]
        self.assertIn(0, lanes, "第一条车道就没记下来")
        self.assertEqual(len(lanes), len(set(lanes)), "同一车道被重复记录，结果表会虚高")

    def test_it_retreats_away_from_the_hot_start(self):
        m = Mission(STOP)
        start = (1.0, 0.5)
        t, done, end = drive(m, steps=3000, start=start)
        self.assertGreater(math.hypot(end[0] - start[0], end[1] - start[1]), 1.0,
                           "机器人没退开，只在原地打转")

    def test_gives_up_each_lane_and_mission_terminates(self):
        """读数一直高、退不开时，每条车道都得有时限地放弃——否则永不收工（livelock）。"""
        m = Mission(STOP)
        t, done, _ = drive(m)
        self.assertTrue(done, "%0.0f s 还没收工（每条车道限 %.0f s 也退不开 → livelock）"
                        % (t, SKIP_GIVEUP_S))
        self.assertLess(t, DONE_CAP_S, "收工太慢：%0.0f s" % t)
        lanes = {u["lane"] for u in m.unreachable}
        self.assertEqual(lanes, set(range(len(m.ys))),
                         "读数一直高时每条车道都走不成，应全部记 unreachable；实际 %s" % sorted(lanes))


class TestNormalLaneStillWorks(unittest.TestCase):
    def test_mid_lane_retreat_keeps_its_original_semantics(self):
        """RUN 态触发撤退是原有设计（沿来路退、回车道起点、不跳过本条），不能被本单改掉。

        10-12 改了报告口径：中途撤退现在也进 `attempts`/`unreachable` 明细（否则"进去过但走一半"
        的车道既不报不可达也没有任何 attempt，等于静默少走），但**不算整条不可达**——
        `unreachable_lanes()` 会把进去过的车道扣掉，`skip` 仍为 False。
        """
        m = Mission(STOP)
        m.state = "RUN"; m.near, m.far = 1.0, 19.0
        m.crumbs = [(3.0, 1.0), (4.0, 1.0), (5.0, 1.0)]
        tgt, done = m.update((6.0, 1.0), 250.0, False, False, t=0.0, cps=1000.0)
        self.assertEqual(m.state, "RETREAT")
        self.assertFalse(m.skip, "RUN 态不该跳过整条车道（原行为：退回去再走）")
        self.assertEqual(m.unreachable_lanes(), [], "中途撤退不该记成整条车道不可达")
        self.assertEqual([a["reason"] for a in m.attempts], ["blocked-en-route"],
                         "中途撤退的明细要写清是路上过不去，不是端点被堵")

    def test_clean_traversal_completes(self):
        m = Mission(STOP)
        x, y, t = 1.0, 0.5, 0.0
        done = False
        for _ in range(20000):
            tgt, done = m.update((x, y), 0.2, False, False, t=t, cps=70.0)
            if done: break
            dx, dy = tgt[0] - x, tgt[1] - y
            d = math.hypot(dx, dy)
            if d > 1e-9:
                x += 0.1 * 0.1 * dx / d; y += 0.1 * 0.1 * dy / d
            t += 0.1
        self.assertTrue(done, "本底场走完全场应该能收工")
        self.assertFalse(m.unreachable, "本底场不该有不可达车道")


class TestReproGeometryEndToEnd(unittest.TestCase):
    """验收条件（10-09）：强源 (3,2) k=2000（离起点 ~2.5 m）时，真仿真里不许 5 s 收工。"""

    def test_adaptive_mode_does_not_claim_done_in_seconds(self):
        from source import Scenario
        from run_sim import run
        scn = Scenario("repro", [(3.0, 2.0, 2000.0, None, None)])
        r, m, _ = run("guard_ub_adaptive", "rtk", seed=0, scenario=scn, tmax=6000)
        self.assertGreater(r["t"], 60.0, "收工 t=%d s，还是早停" % r["t"])
        # 10-12 改判：被堵的车道现在分两类报——两端都没进去过（unreachable）/ 进去过但被堵在中途（partial）。
        # 从另一端重进以后，复现几何的车道大多能进去走一段，所以"有记录"要用两类之和判，不能只看 unreachable。
        self.assertGreater(r["unreachable"] + r.get("partial", 0), 0,
                           "被堵的车道没进结果（unreachable 和 partial 都是 0）")
        self.assertTrue(r["unreachable_detail"], "被堵明细（位置/读数/原因）没进结果")


if __name__ == "__main__":
    unittest.main()
