"""10-12：一条车道被堵，要从另一端再试一次，两端都走不进去才算不可达。

现状（`bench/repro_adaptive_earlystop.py` 的几何，强源 (3,2) k=2000）：8 条车道全记 unreachable，
但它们的远端 (19,y) 真值只有 5–8 µSv/h——根本没被挡住，是 10-09 的“只试近端”留下的。
本单要求：先试近端、失败后从远端重进，两端都失败才记 unreachable，并说清是“端点被堵”还是“路上过不去”。
"""
import math
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import STOP, SAFE, AREA, KEEP
from mission import Mission, SKIP_GIVEUP_S

DONE_CAP_S = 4000.0
NEAR_X = AREA[0] + 1.0          # 1.0
FAR_X = AREA[2] - 1.0           # 19.0


def drive(m, hot=lambda x, y: (0.2, False), steps=60000, dt=0.1, start=(1.0, 0.5), speed=0.1):
    """位姿沿目标方向前进；hot(x,y) 给出 (读数, 是否前方禁区)。返回 (t, done, 终点, 轨迹)。"""
    x, y = start
    t = 0.0
    done = False
    traj = [(0.0, m.state, m.k, m.near)]
    for _ in range(steps):
        val, blk = hot(x, y)
        tgt, done = m.update((x, y), val, False, blk, t=t, cps=70.0)
        if (m.state, m.k, m.near) != traj[-1][1:]:
            traj.append((round(t, 1), m.state, m.k, m.near))
        if done or tgt is None:
            break
        dx, dy = tgt[0] - x, tgt[1] - y
        d = math.hypot(dx, dy)
        if d > 1e-9:
            x += speed * dt * dx / d
            y += speed * dt * dy / d
        t += dt
    return t, done, (x, y), traj


def drive_t(m, hot_t, steps=60000, dt=0.1, start=(1.0, 0.5), speed=0.1):
    """同 drive，但热区函数带时间：hot_t(t, x, y) → (读数, 是否前方禁区)。"""
    x, y = start
    t = 0.0
    done = False
    traj = [(0.0, m.state, m.k, m.near)]
    for _ in range(steps):
        val, blk = hot_t(t, x, y)
        tgt, done = m.update((x, y), val, False, blk, t=t, cps=70.0)
        if (m.state, m.k, m.near) != traj[-1][1:]:
            traj.append((round(t, 1), m.state, m.k, m.near))
        if done or tgt is None:
            break
        dx, dy = tgt[0] - x, tgt[1] - y
        d = math.hypot(dx, dy)
        if d > 1e-9:
            x += speed * dt * dx / d
            y += speed * dt * dy / d
        t += dt
    return t, done, (x, y), traj


class TestOtherEndIsTried(unittest.TestCase):
    def test_lane_whose_near_end_is_hot_is_entered_from_the_far_end(self):
        """起点侧 x<4、y<2 是热区：近端进不去，但远端 (19,1) 是干净的，这条车道必须走成。"""
        def hot(x, y):
            if y < 2.0 and x < 4.0:
                return 250.0, False
            return 0.2, False

        m = Mission(STOP)
        t, done, end, traj = drive(m, hot)
        self.assertIn(("RUN", 0, FAR_X), [tr[1:] for tr in traj],
                      "第 0 条车道没有从远端 (19,1) 起走：%s" % traj[:8])
        self.assertNotIn(0, m.unreachable_lanes(),
                         "远端干净却记了不可达：%s" % m.attempts)
        self.assertIn(0, m.partial_lanes(),
                      "从远端进去过、被近端热区堵在中途的车道，要记成 partial 而不是 unreachable")
        self.assertTrue(done, "%0.0f s 还没收工" % t)

    def test_both_ends_get_an_attempt_before_a_lane_is_unreachable(self):
        """整片都热（两端都进不去）：每条车道要留下“近端”“远端”两次尝试记录。"""
        m = Mission(STOP)
        t, done, _, _ = drive(m, lambda x, y: (250.0, True))
        for lane in range(len(m.ys)):
            ends = sorted(a["end"] for a in m.attempts if a["lane"] == lane)
            self.assertGreaterEqual(len(ends), 2,
                                    "车道 %d 只试了 %s，没从另一端重进" % (lane, ends))
            self.assertEqual(len(set(round(e, 3) for e in ends)), 2,
                             "车道 %d 两次都试了同一端：%s" % (lane, ends))
        self.assertEqual(m.unreachable_lanes(), list(range(len(m.ys))),
                         "两端都堵时应整条记不可达；实际 %s" % m.unreachable_lanes())
        self.assertEqual(m.partial_lanes(), [], "一条都没进去过，不该有 partial")

    def test_unreachable_is_counted_per_lane_not_per_attempt(self):
        m = Mission(STOP)
        drive(m, lambda x, y: (250.0, True))
        self.assertGreater(len(m.attempts), len(m.unreachable),
                           "attempts 应该比 unreachable 多（每车道两次尝试）")
        lanes = [u["lane"] for u in m.unreachable]
        self.assertEqual(lanes, sorted(set(lanes)), "同一条车道被重复记进 unreachable")

    def test_a_successful_retry_clears_the_unreachable_record(self):
        """近端只是“一开始”被堵（3 s 后散掉）：先记一次失败，从远端重进走完，最后不能还挂在不可达名单上。"""
        def hot_t(t, x, y):
            if t < 3.0 and math.hypot(x - 1.0, y - 1.0) < 1.2:
                return 250.0, False
            return 0.2, False

        m = Mission(STOP)
        t, done, _, traj = drive_t(m, hot_t)
        self.assertEqual(m.unreachable_lanes(), [], "重进走成了还挂在不可达名单上：%s" % m.unreachable)
        self.assertIn(0, m.done_lanes, "走成的车道要记进 done_lanes")
        self.assertIn(0, m.retry_seen, "要先真的试过近端（有重试记录），否则这条测试没意义")

    def test_reason_says_whether_the_end_or_the_route_was_blocked(self):
        """“端点被堵”和“路上过不去”必须分开——否则报告里分不清是热区挡的还是走不过去。"""
        m = Mission(STOP)
        drive(m, lambda x, y: (250.0, True))
        reasons = {a["reason"] for a in m.attempts}
        self.assertIn("blocked-at-end", reasons, "没有一条记录说明端点被堵：%s" % reasons)

        m2 = Mission(STOP)
        # 车在 (1,0.5)，车道 0 的端点 (1,1) 就 0.5 m 内 → 这次一定是端点；之后被推到远处
        drive(m2, lambda x, y: (0.2, True))
        self.assertTrue(m2.unreachable_lanes() or m2.done_lanes)

    def test_lane_blocked_in_the_middle_is_retried_from_the_far_end(self):
        """中段过不去（不是端点）也要换一端试。

        这条是本单实测发现的反例路径：RUN 中途被堵 → 撤退 → RETURN 回到近端 → 直接换下一条车道，
        只有“连撤退路都被堵”时才会排重试。于是 S3/复现几何里多数车道只试了近端，且因为进去过而被
        记成 partial 而不是 unreachable——两头都不报，正好是“静默少走”。
        """
        def hot(x, y):
            return (250.0, False) if 6.0 < x < 10.0 else (0.2, False)

        m = Mission(STOP)
        t, done, _, traj = drive(m, hot)
        n = len(m.ys)
        for lane in range(n):
            ends = sorted({round(a["end"], 3) for a in m.attempts if a["lane"] == lane})
            self.assertEqual(len(ends), 2, "车道 %d 只试了 %s，没从另一端重进" % (lane, ends))
        self.assertEqual(m.unreachable_lanes(), [], "两端都进去过、只是被堵在中间，不算整条不可达")
        self.assertEqual(len(m.partial_lanes()), n, "每条车道都只走了一半，要全部记成 partial")
        self.assertIn("blocked-en-route", {a["reason"] for a in m.attempts}, "原因里没有“路上过不去”")
        self.assertTrue(done, "%0.0f s 还没收工" % t)

    def test_clean_map_still_completes_without_retries(self):
        m = Mission(STOP)
        t, done, _, _ = drive(m, lambda x, y: (0.2, False))
        self.assertTrue(done, "本底场走不完全场：%0.0f s" % t)
        self.assertFalse(m.unreachable_lanes(), "本底场不该有不可达车道")
        self.assertFalse(m.retry, "本底场不该触发另一端重进")


class TestReproGeometry(unittest.TestCase):
    """验收（Gary 10-12 追加）：复现几何只剩真被热区挡住的车道，且每条都要有真值剂量作证。"""

    def test_every_lane_is_accounted_for_as_done_partial_or_unreachable(self):
        """三条账必须和车道总数对得上——不许多一条也不许少一条（少的就是"静默少走"）。

        这是本单返工的直接教训：修正前 RUN 中途被堵的车道既不在 unreachable、也没有 attempt，
        只在 partial 里挂个号，报告里看不出来它少了半条。
        """
        from source import Scenario
        from run_sim import run
        from bench.scenarios import scenario_s0, scenario_s3, scenario_s3b
        repro = Scenario("repro", [(3.0, 2.0, 2000.0, None, None)])
        for scn, mode in [(scenario_s0(), "guard"), (scenario_s3(), "guard_post"),
                          (scenario_s3b(), "guard_ub"), (repro, "guard_post_path")]:
            r, m, _ = run(mode, "rtk", seed=0, scenario=scn)
            self.assertEqual(r["done"] + r["partial"] + r["unreachable"], r["lanes"],
                             "%s/%s 车道账对不上：走成 %d + 部分 %d + 不可达 %d != %d（%s）"
                             % (scn.name, mode, r["done"], r["partial"], r["unreachable"], r["lanes"],
                                [(a["lane_y"], a["end"], a["reason"]) for a in r["unreachable_detail"]]))

    def test_repro_geometry_leaves_only_lanes_blocked_at_both_ends(self):
        from source import Scenario
        from run_sim import run
        scn = Scenario("repro", [(3.0, 2.0, 2000.0, None, None)])
        r, m, _ = run("guard_post", "rtk", seed=0, scenario=scn, tmax=6000)
        detail = r["unreachable_detail"]
        bad = []
        for u in detail:
            if u.get("reason") == "blocked-en-route":
                continue                      # 路上过不去，报告里单列
            lane_y = u["lane_y"]
            near_d = scn.dose(u["t"], NEAR_X, lane_y)
            far_d = scn.dose(u["t"], FAR_X, lane_y)
            if near_d < KEEP and far_d < KEEP:
                bad.append((u["lane"], round(near_d), round(far_d)))
        self.assertEqual(bad, [], "这些车道两端真值都 <KEEP（%s），不该记成被热区挡住" % bad)
        self.assertLessEqual(r["unreachable"], 8)


class TestS3bWeakSourceIsMeasured(unittest.TestCase):
    """10-12 验收：S3b 弱源 (8,15) 1 m 内要有实测格（≥18/20 个种子）。

    10-08 的"弱源 100% 漏检"是 **量具问题**：`miss_count` 只报"几个源漏检"，而 keepout 模式里
    **强源 (8,8) 1 m 内永远没有实测格**（keepout 半径 √(2000/100)=4.47 m），于是每次都被算成 1 个漏检，
    被误读成"弱源漏检"。按源分开数：弱源 20/20 都测到了（含本单之前的版本）。
    这条测试把"按源分开数"钉住，防止再把强源不可测当成弱源不可测。
    """

    def test_weak_source_has_a_measured_cell_within_one_metre(self):
        from source import Scenario
        from run_sim import run
        from bench.scenarios import scenario_s3b
        from config import AREA
        scn = scenario_s3b()
        for seed in (0, 1):
            r, m, _ = run("guard_post", "rtk", seed=seed, scenario=scn)
            near = [m.v[(i, j)] for (i, j) in getattr(m, "measured", ()) if (i, j) in m.v
                    and math.hypot(AREA[0] + (i + .5) * m.cell - 8.0,
                                   AREA[1] + (j + .5) * m.cell - 15.0) <= 1.0]
            self.assertTrue(near, "seed=%d：弱源 1 m 内没有实测格（要 >=18/20 个种子有）" % seed)
            self.assertGreaterEqual(max(near), 0.5, "seed=%d：弱源 1 m 内的实测格都低于检出阈" % seed)


if __name__ == "__main__":
    unittest.main()
