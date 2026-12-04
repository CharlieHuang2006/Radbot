import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pca_homing as ph


class TestPulseMath(unittest.TestCase):
    """1 tick = 20000/4096 µs ≈ 4.88 µs（50 Hz）。数值和固件 mod_pca9685.h 同一公式。"""

    def test_us_to_ticks_known_values(self):
        self.assertEqual(ph.us_to_ticks(1500), 307)
        self.assertEqual(ph.us_to_ticks(1000), 205)
        self.assertEqual(ph.us_to_ticks(2000), 410)

    def test_us_ticks_roundtrip_within_one_tick(self):
        for us in (600, 1000, 1167, 1500, 2000, 2500):
            back = ph.ticks_to_us(ph.us_to_ticks(us))
            self.assertLessEqual(abs(back - us), 5, (us, back))

    def test_ticks_clamped_to_12bit(self):
        self.assertEqual(ph.us_to_ticks(99999), 4095)
        self.assertEqual(ph.us_to_ticks(0), 0)


class TestRegisters(unittest.TestCase):
    def test_channel_register_addresses(self):
        self.assertEqual(ph.channel_regs(0), {"on_l": 0x06, "on_h": 0x07, "off_l": 0x08, "off_h": 0x09})
        self.assertEqual(ph.channel_regs(9)["off_l"], 0x2C)
        self.assertEqual(ph.channel_regs(15)["off_h"], 0x45)

    def test_channel_range_rejected(self):
        for bad in (-1, 16):
            with self.assertRaises(ValueError):
                ph.channel_regs(bad)

    def test_full_off_bit(self):
        self.assertTrue(ph.is_full_off(0x1000))
        self.assertTrue(ph.is_full_off(0x1010))
        self.assertFalse(ph.is_full_off(0x0133))
        self.assertFalse(ph.is_full_off(0x0000))


class TestChannelParsing(unittest.TestCase):
    def test_header_numbering_is_one_based(self):
        # 模块排针印 1-16：10-12,14-16 → 芯片通道 9,10,11,13,14,15
        self.assertEqual(ph.parse_channels("10-12,14-16", "header"), [9, 10, 11, 13, 14, 15])

    def test_chip_numbering_has_no_16(self):
        with self.assertRaises(ValueError):
            ph.parse_channels("10-12,14-16", "chip")
        self.assertEqual(ph.parse_channels("10-12,14-15", "chip"), [10, 11, 12, 14, 15])

    def test_single_numbers_and_spaces(self):
        self.assertEqual(ph.parse_channels(" 9 , 12 ", "chip"), [9, 12])

    def test_rejects_garbage(self):
        with self.assertRaises(ValueError):
            ph.parse_channels("abc", "chip")
        with self.assertRaises(ValueError):
            ph.parse_channels("12-10", "chip")


class TestRamp(unittest.TestCase):
    def test_endpoints_exact_and_monotonic(self):
        steps = ph.ramp_steps(307, 205, seconds=2.0, interval_ms=50)
        self.assertEqual(steps[0], 307)
        self.assertEqual(steps[-1], 205)
        self.assertEqual(steps, sorted(steps, reverse=True))
        self.assertEqual(len(steps), 41)  # 2 s / 50 ms + 起始点

    def test_no_motion_when_same(self):
        self.assertEqual(ph.ramp_steps(307, 307, seconds=2.0, interval_ms=50), [307])

    def test_slow_speed_is_respected(self):
        # 500 µs 走 20 s → 50 ms 一步时每步不超过 1 tick
        steps = ph.ramp_steps(ph.us_to_ticks(1000), ph.us_to_ticks(1500), seconds=20.0, interval_ms=50)
        deltas = [abs(b - a) for a, b in zip(steps, steps[1:])]
        self.assertLessEqual(max(deltas), 1)

    def test_step_never_zero_while_moving(self):
        steps = ph.ramp_steps(10, 13, seconds=10.0, interval_ms=50)
        self.assertEqual(steps, [10, 11, 12, 13])

    def test_interval_stretches_when_travel_is_short(self):
        # 1600→1500 µs 只有 21 tick：1 tick 一步才不会抖，那就把间隔拉到 1 秒，
        # 保证"20 秒走完"这句话还是真的（而不是 1 秒就窜回去）
        self.assertEqual(ph.ramp_interval_ms(21, 20.0, 50), 1000)

    def test_interval_not_shrunk_when_travel_is_long(self):
        self.assertEqual(ph.ramp_interval_ms(400, 20.0, 50), 50)


class TestRelease(unittest.TestCase):
    def test_release_channel_sets_full_off(self):
        link = FakeLink()
        ph.release_channel(link, 9)
        regs = ph.channel_regs(9)
        self.assertEqual(link.regs[regs["off_l"]], 0x00)
        self.assertEqual(link.regs[regs["off_h"]], 0x10)
        self.assertEqual(link.regs[regs["on_l"]], 0x00)
        self.assertEqual(link.regs[regs["on_h"]], 0x00)


class FakeLink(object):
    """不用串口：记下写，按预设回答读。"""

    def __init__(self, regs=None):
        self.writes = []
        self.regs = dict(regs or {})
        self.mode1 = 0x11
        self.prescale = 30

    def read_reg(self, reg):
        if reg == 0x00:
            return self.mode1
        if reg == 0xFE:
            return self.prescale
        return self.regs.get(reg, 0x00)

    def write_reg(self, reg, val):
        self.writes.append((reg, val))
        if reg == 0x00:
            self.mode1 = val
        elif reg == 0xFE:
            self.prescale = val
        else:
            self.regs[reg] = val
        return True


class TestInit(unittest.TestCase):
    def test_init_from_sleep_sets_50hz_and_wakes(self):
        link = FakeLink()
        did = ph.init_pca(link, log=lambda *_: None)
        self.assertTrue(did)
        self.assertEqual(link.prescale, 121)
        self.assertEqual(link.mode1 & 0x10, 0)  # SLEEP 清掉
        seq = [r for r, _ in link.writes]
        self.assertEqual(seq[0], 0x00)          # 先睡（改预分频必须在 SLEEP 下）
        self.assertIn(0xFE, seq)
        self.assertEqual(seq[-1], 0x01)         # 最后写 MODE2
        self.assertEqual(seq.count(0x00), 3)     # 睡 / 醒 / RESTART

    def test_init_skipped_when_already_50hz_awake(self):
        link = FakeLink()
        link.mode1, link.prescale = 0x00, 121
        self.assertFalse(ph.init_pca(link, log=lambda *_: None))
        self.assertEqual(link.writes, [])


class TestHome(unittest.TestCase):
    def _dark(self, link, ch):
        regs = ph.channel_regs(ch)
        link.regs[regs["off_l"]] = 0x00
        link.regs[regs["off_h"]] = 0x10   # 全关
        return regs

    def test_channels_are_homed_one_at_a_time(self):
        link = FakeLink()
        self._dark(link, 9)
        self._dark(link, 10)
        ph.home(link, channels=[9, 10], zero_us=1500, seconds=0.4, interval_ms=50,
                engage_us=1500, hold_s=0.0, log=lambda *_: None, sleep=lambda s: None)
        owner, order = [], []
        for reg, _ in link.writes:
            if reg in (0x00, 0x01, 0xFE):
                continue
            ch = (reg - 0x06) // 4
            if not owner or owner[-1] != ch:
                owner.append(ch)
                order.append(ch)
        self.assertEqual(order, [9, 10])   # 依次，不交替

    def test_dark_channel_lands_on_zero_pulse(self):
        link = FakeLink()
        regs = self._dark(link, 9)
        ph.home(link, channels=[9], zero_us=1500, seconds=0.2, interval_ms=50,
                engage_us=1500, hold_s=0.0, log=lambda *_: None, sleep=lambda s: None)
        self.assertEqual(link.regs[regs["off_l"]], 307 & 0xFF)
        self.assertEqual(link.regs[regs["off_h"]], 307 >> 8)

    def test_legs_refused_without_flag(self):
        link = FakeLink()
        with self.assertRaises(ValueError):
            ph.home(link, channels=[3], zero_us=1500, seconds=0.1, interval_ms=50,
                    engage_us=1500, hold_s=0.0, log=lambda *_: None, sleep=lambda s: None)
        self.assertEqual(link.writes, [])

    def test_legs_allowed_with_flag(self):
        link = FakeLink()
        ph.home(link, channels=[3], zero_us=1500, seconds=0.2, interval_ms=50,
                engage_us=1500, hold_s=0.0, log=lambda *_: None, sleep=lambda s: None,
                allow_legs=True)
        self.assertTrue(link.writes)

    def test_live_channel_ramps_from_current_pulse(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        start = ph.us_to_ticks(1200)
        link.regs[regs["off_l"]] = start & 0xFF
        link.regs[regs["off_h"]] = start >> 8
        ph.home(link, channels=[10], zero_us=1500, seconds=0.4, interval_ms=50,
                engage_us=1500, hold_s=0.0, log=lambda *_: None, sleep=lambda s: None)
        l_values = [v for r, v in link.writes if r == regs["off_l"]]
        self.assertEqual(l_values[0], start & 0xFF)      # 从当前位置起步，不跳变
        self.assertGreater(len(l_values), 3)             # 真的一步一步走
        self.assertEqual(link.regs[regs["off_l"]], 307 & 0xFF)


    def test_pre_us_engages_away_then_creeps_home(self):
        link = FakeLink()
        regs = self._dark(link, 11)
        ph.home(link, channels=[11], zero_us=1500, seconds=0.4, interval_ms=50,
                engage_us=1500, pre_us=1600, hold_s=0.0, log=lambda *_: None,
                sleep=lambda s: None)
        l_values = [v for r, v in link.writes if r == regs["off_l"]]
        self.assertEqual(l_values[0], ph.us_to_ticks(1600) & 0xFF)   # 先接到 1600 µs
        self.assertGreater(len(l_values), 3)                        # 再一步一小步回零
        self.assertEqual(link.regs[regs["off_l"]], 307 & 0xFF)


    def test_interrupt_releases_current_channel(self):
        link = FakeLink()
        regs9 = self._dark(link, 9)
        regs10 = self._dark(link, 10)
        calls = {"n": 0}

        def boom(_s):
            calls["n"] += 1
            if calls["n"] >= 3:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            ph.home(link, channels=[9, 10], zero_us=1500, seconds=0.4, interval_ms=50,
                    engage_us=1500, pre_us=1600, hold_s=0.0, log=lambda *_: None, sleep=boom)
        self.assertEqual(link.regs[regs9["off_h"]], 0x10)    # 被打断的那路松开了
        self.assertEqual(link.regs[regs10["off_h"]], 0x10)   # 第二路还没动，仍是全关
        self.assertEqual(link.regs[regs10["off_l"]], 0x00)


class TestSweep(unittest.TestCase):
    def test_path_starts_and_ends_at_zero(self):
        p = ph.sweep_path(307, 12, 2, 0.6, 50)
        self.assertEqual(p[0], 307)
        self.assertEqual(p[-1], 307)
        self.assertEqual(max(p), 319)
        self.assertEqual(min(p), 295)

    def test_one_tick_at_a_time(self):
        p = ph.sweep_path(307, 12, 2, 0.6, 50)
        self.assertEqual({abs(b - a) for a, b in zip(p, p[1:])}, {1})

    def test_cycles_multiply_motion(self):
        one = ph.sweep_path(307, 12, 1, 0.6, 50)
        two = ph.sweep_path(307, 12, 2, 0.6, 50)
        self.assertEqual(len(two), 2 * len(one) - 1)

    def test_zero_amplitude_rejected(self):
        with self.assertRaises(ValueError):
            ph.sweep_path(307, 0, 1, 0.6, 50)

    def test_sweep_only_touches_that_channel(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        link.regs[regs["off_l"]] = 307 & 0xFF
        link.regs[regs["off_h"]] = 307 >> 8
        ph.sweep(link, 10, zero_us=1500, amp_us=60, cycles=1, seconds=0.6,
                 interval_ms=50, log=lambda *_: None, sleep=lambda s: None)
        self.assertEqual({(r - 0x06) // 4 for r, _ in link.writes}, {10})
        self.assertEqual(link.regs[regs["off_l"]], 307 & 0xFF)
        self.assertEqual(link.regs[regs["off_h"]], 307 >> 8)

    def test_sweep_from_dark_engages_at_zero_first(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        link.regs[regs["off_l"]] = 0x00
        link.regs[regs["off_h"]] = 0x10
        ph.sweep(link, 10, zero_us=1500, amp_us=60, cycles=1, seconds=0.6,
                 interval_ms=50, log=lambda *_: None, sleep=lambda s: None)
        self.assertEqual(link.regs[regs["off_l"]], 307 & 0xFF)   # 先落在零点
        self.assertEqual(link.regs[regs["off_h"]], 307 >> 8)     # 307 tick 的高字节是 1
        self.assertNotEqual(link.regs[regs["off_h"]], 0x10)      # 不是全关

    def test_sweep_interrupt_releases_channel(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        link.regs[regs["off_l"]] = 307 & 0xFF
        link.regs[regs["off_h"]] = 307 >> 8
        calls = {"n": 0}

        def boom(_s):
            calls["n"] += 1
            if calls["n"] >= 3:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            ph.sweep(link, 10, zero_us=1500, amp_us=60, cycles=2, seconds=0.6,
                     interval_ms=50, log=lambda *_: None, sleep=boom)
        self.assertEqual(link.regs[regs["off_h"]], 0x10)


class TestPark(unittest.TestCase):
    def test_zero_means_release(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        link.regs[regs["off_h"]] = 0x01
        ph.park(link, 10, [1500, 0, 1500], seconds=1.0,
                log=lambda *_: None, sleep=lambda s: None)
        # 第二段是松开的写法，最后又回到 1500
        his = [v for r, v in link.writes if r == regs["off_h"]]
        self.assertIn(0x10, his)
        self.assertEqual(link.regs[regs["off_l"]], ph.us_to_ticks(1500) & 0xFF)

    def test_hits_each_position_in_order(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        ph.park(link, 10, [1440, 1500, 1560], seconds=1.0,
                log=lambda *_: None, sleep=lambda s: None)
        lows = [v for r, v in link.writes if r == regs["off_l"]]
        self.assertEqual(lows, [ph.us_to_ticks(1440) & 0xFF,
                                ph.us_to_ticks(1500) & 0xFF,
                                ph.us_to_ticks(1560) & 0xFF])
        self.assertEqual(link.regs[regs["off_h"]], ph.us_to_ticks(1560) >> 8)

    def test_does_not_write_while_waiting(self):
        link = FakeLink()
        seen = []
        ph.park(link, 10, [1500, 1520], seconds=1.0, log=lambda *_: None,
                sleep=lambda s: seen.append(len(link.writes)))
        # on_l/on_h 各一次 + 每个位置 off_l/off_h 各一次；等待期间 0 写入
        self.assertEqual(seen, [4, 6])

    def test_interrupt_releases_channel(self):
        link = FakeLink()
        regs = ph.channel_regs(10)
        n = {"v": 0}

        def boom(_s):
            n["v"] += 1
            if n["v"] >= 2:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            ph.park(link, 10, [1500, 1520], seconds=1.0,
                    log=lambda *_: None, sleep=boom)
        self.assertEqual(link.regs[regs["off_h"]], 0x10)

    def test_rejects_empty_list(self):
        with self.assertRaises(ValueError):
            ph.park(FakeLink(), 10, [], log=lambda *_: None, sleep=lambda s: None)


class TestParkEach(unittest.TestCase):
    def test_only_one_channel_powered_at_a_time(self):
        link = FakeLink()
        powered = []

        def spy_sleep(s):
            for ch in (9, 10, 11, 13, 14, 15):
                regs = ph.channel_regs(ch)
                on = link.regs.get(regs["off_h"], 0x10) != 0x10
                if on:
                    powered.append(ch)

        ph.park_each(link, [9, 10, 11], value_us=1500, seconds=1.0,
                     log=lambda *_: None, sleep=spy_sleep)
        # 每次静置时最多只有 1 路带电；3 个通道各出现且只出现一次
        self.assertEqual(sorted(powered), [9, 10, 11])

    def test_ends_with_everything_released(self):
        link = FakeLink()
        ph.park_each(link, [9, 10], value_us=1500, seconds=1.0,
                     log=lambda *_: None, sleep=lambda s: None)
        for ch in (9, 10):
            self.assertEqual(link.regs[ph.channel_regs(ch)["off_h"]], 0x10)

    def test_interrupt_propagates(self):
        link = FakeLink()
        with self.assertRaises(KeyboardInterrupt):
            ph.park_each(link, [9, 10], value_us=1500, seconds=1.0,
                         log=lambda *_: None,
                         sleep=lambda s: (_ for _ in ()).throw(KeyboardInterrupt))
        self.assertEqual(link.regs[ph.channel_regs(9)["off_h"]], 0x10)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            ph.park_each(FakeLink(), [], log=lambda *_: None, sleep=lambda s: None)


class TestReplyParsing(unittest.TestCase):
    def test_read_reply(self):
        self.assertEqual(ph.parse_read_reply("# 读 reg 0x00 = 0x11"), (0x00, 0x11))
        self.assertIsNone(ph.parse_read_reply("# 读 reg 0xFE = 121"))   # 固件只打十六进制
        self.assertIsNone(ph.parse_read_reply("# 不认识的指令"))

    def test_write_ack(self):
        self.assertTrue(ph.parse_write_ack("# 写 reg 0x00 = 0x10，返回码 0（0=ACK）"))
        self.assertFalse(ph.parse_write_ack("# 写 reg 0x00 = 0x10，返回码 2（0=ACK）"))
        self.assertIsNone(ph.parse_write_ack("# 写失败"))


if __name__ == "__main__":
    unittest.main()

