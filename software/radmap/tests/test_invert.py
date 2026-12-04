"""10-04 物理模型反演（行为测试）。

模型：dose(x,y) = BG + Σ k_i / (r_i² + ε)，泊松似然，源个数 0..K_max 用 BIC 选。
所有判据都跑真数据（source.Source 造的测量），不匹配源码文字（L01）。

10-01 的 bench 还没交，这里用 `source.py` 现成的 `Source` 自造测量：
姿态按 `pose` 列表给定（位置已按 LAG_COMP 绑好，反演不再管时间），
读数按 `source.PDSGO._sample` 同一套噪声模型（σ = √(y/(CPS·2τ))）造，
超过 SAT 的读数按 `source.fold` 折返并标 `hard=True`（删失：真值 ≥ SAT）。
"""
import unittest, sys, os, math, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import BG, SAT, CPS_PER_USVH
from source import Source, fold
import invert


def _poisson(rng, lam):
    """大均值用正态近似（同 source.PDSGO._sample），小均值用 Knuth。"""
    lam = max(0.0, lam)
    if lam > 50:
        return max(0.0, rng.gauss(lam, math.sqrt(lam)))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= L:
            return k - 1


def lattice(step=1.6, x0=0.8, y0=0.8, x1=19.2, y1=15.2):
    """覆盖全场的测量姿态（米）。"""
    out, y = [], y0
    while y <= y1 + 1e-9:
        x = x0
        while x <= x1 + 1e-9:
            out.append((x, y))
            x += step
        y += step
    return out


def measure(sources, poses, seed=1, tau=1.0, sat=SAT, bg=BG, c=CPS_PER_USVH):
    """造测量：[(t, x, y, val, tau, hard, counts)]。

    噪声与 `source.PDSGO._sample(noise="poisson")` 同源：σ = √(y/(CPS·2τ))，
    即等效计数 n = val·τ·2·CPS ~ Poisson(y·τ·2·CPS)。反演用的是同一套计数尺度，
    这样似然与数据的噪声一致（否则似然会自认为比实际更准，BIC 会奖励假源）。
    """
    rng = random.Random(seed)
    out = []
    for i, (x, y) in enumerate(poses):
        true = bg + sum(s.k / ((x - s.x) ** 2 + (y - s.y) ** 2 + 0.01) for s in sources)
        hard = true > sat
        shown = fold(true) if hard else true
        n = _poisson(rng, shown * tau * c * 2.0)
        val = n / (tau * c * 2.0)
        out.append((float(i), x, y, val, tau, hard, n))
    return out


def err(a, b):
    return math.hypot(a["x"] - b[0], a["y"] - b[1])


def nearest(found, truth):
    return min(found, key=lambda s: math.hypot(s["x"] - truth[0], s["y"] - truth[1]))


S0 = (11.0, 8.2, 2000.0)       # 现状：单点源无遮挡（config/source 的默认量级）
S2 = (12.0, 8.0, 1.2)          # 弱源：1 m 处 ≈ 1.2 µSv/h ≈ 6× 本底
S3_STRONG = (9.0, 7.5, 800.0)
S3_WEAK = (16.0, 12.0, 6.0)    # 弱源：远离强源，最亮的测点约 18 µSv/h
S3_HOPELESS = (9.0, 7.5, 3000.0)   # 命名历史遗留：10-12 起不再叫"反例"——10-13 实测 20/20 能把 4 m 外 6 µSv/h 的弱源
S3_HOPELESS_WEAK = (9.0, 13.0, 6.0)  # 分辨出来（误差 ≤0.79 m），强源尾巴盖不住；下面两条断言钉的就是这个可分辨性
# 10-13：强源饱和、弱源在 7 m 外（1 m 处 ~5 µSv/h，约 25× 本底），几何同 bench S3b
S3B_STRONG = (8.0, 8.0, 2000.0)
S3B_WEAK = (8.0, 15.0, 5.0)


class TestS0SingleSource(unittest.TestCase):
    def test_position_within_one_cell(self):
        res = invert.invert(measure([Source(*S0)], lattice(), seed=3), k_max=2)
        self.assertEqual(len(res["sources"]), 1)
        s = res["sources"][0]
        self.assertLess(err(s, S0[:2]), 0.5, "位置误差应 < 1 格(0.5 m): %r" % (res["sources"],))

    def test_strength_within_20_percent(self):
        res = invert.invert(measure([Source(*S0)], lattice(), seed=3), k_max=2)
        s = res["sources"][0]
        self.assertLess(abs(s["k"] - S0[2]) / S0[2], 0.20, "k=%r" % (s["k"],))

    def test_position_uncertainty_is_reported(self):
        res = invert.invert(measure([Source(*S0)], lattice(), seed=3), k_max=2)
        s = res["sources"][0]
        self.assertIsNotNone(s["sigma_x"])
        self.assertGreater(s["sigma_x"], 0.0)

    def test_expected_field_matches_physics_near_source(self):
        ms = measure([Source(*S0)], lattice(), seed=3)
        res = invert.invert(ms, k_max=2)
        x, y = S0[0] + 1.0, S0[1]
        pred = invert.model_field(res, x, y)
        true_val = BG + S0[2] / 1.01
        self.assertLess(abs(pred - true_val) / true_val, 0.25)


class TestNoSources(unittest.TestCase):
    def test_background_only_selects_zero_sources(self):
        res = invert.invert(measure([], lattice(), seed=5), k_max=2)
        self.assertEqual(len(res["sources"]), 0)

    def test_background_only_does_not_invent_strength(self):
        res = invert.invert(measure([], lattice(), seed=5), k_max=2)
        self.assertLess(res["bg"], BG * 3)


class TestTwoSources(unittest.TestCase):
    def test_finds_both(self):
        ms = measure([Source(*S3_STRONG), Source(*S3_WEAK)], lattice(), seed=7)
        res = invert.invert(ms, k_max=3)
        self.assertEqual(len(res["sources"]), 2)
        self.assertLess(err(nearest(res["sources"], S3_STRONG[:2]), S3_STRONG[:2]), 0.75)
        self.assertLess(err(nearest(res["sources"], S3_WEAK[:2]), S3_WEAK[:2]), 0.75)

    def test_weak_source_found_rate_over_20_seeds(self):
        """验收条件：S3 弱源被找到的比例（20 种子）。几何按可测性给定，比例写进工单报告。"""
        found = 0
        for seed in range(1, 21):
            res = invert.invert(measure([Source(*S3_STRONG), Source(*S3_WEAK)],
                                        lattice(), seed=seed), k_max=2)
            if any(err(s, S3_WEAK[:2]) < 0.75 for s in res["sources"]):
                found += 1
        self.assertGreaterEqual(found, 16, "弱源发现率 %d/20 太低" % found)

    def test_strong_source_tail_bump_is_found_and_not_faked(self):
        """10-13 更正：这个「反例几何」其实可分辨——弱源把强源尾巴抬高约 9%（≈14σ/点）。

        旧断言（必须说漏，≤4/20）是搜索缺陷的假象：4 个起点全落在强源饱和簇里，弱源那片
        永远当不上起点。起点分散后 20/20 报 2 源，第二个源落在 (9,13) 1 m 内、k 2.6–6.9
        （真值 6）。真正要守的是：没有弱源时不许凭空造出第二个源（下半个断言）。
        `bench/scenarios.py` 里把这条叫「反例几何」与该文件不符，留给那个文件的主人改。
        """
        found = 0
        for seed in range(1, 21):
            res = invert.invert(measure([Source(*S3_HOPELESS), Source(*S3_HOPELESS_WEAK)],
                                        lattice(), seed=seed), k_max=2)
            s = nearest(res["sources"], S3_HOPELESS_WEAK[:2])
            if err(s, S3_HOPELESS_WEAK[:2]) < 1.0 and 1.0 < s["k"] < 15.0:
                found += 1
        self.assertGreaterEqual(found, 16, "强源尾巴上的弱源只找到 %d/20" % found)
        phantoms = 0
        for seed in range(1, 21):
            res = invert.invert(measure([Source(*S3_HOPELESS)], lattice(), seed=seed), k_max=2)
            phantoms += res["k"] > 1
        self.assertEqual(phantoms, 0, "没有弱源却造出第二个源：%d/20" % phantoms)


class TestS3bStrongNextToWeak(unittest.TestCase):
    """10-13：强源饱和区旁边 7 m 的弱源必须能找出来。

    修前只报 1 源：`_rank` 把 4 个折返读数排最前，4 个起点全在强源饱和簇里（彼此 <2.3 m），
    弱源那片从来没当上起点——尽管换成真值起点，对数似然能好 295（每点约 17σ）。
    改成「起点按 3 m 间隔分散 + 只调新源粗筛」后 20/20 种子选出 2 源、弱源误差 <1 m。
    """

    def test_weak_source_beside_saturated_strong_is_found(self):
        hits = 0
        for seed in range(1, 21):
            res = invert.invert(measure([Source(*S3B_STRONG), Source(*S3B_WEAK)],
                                        lattice(), seed=seed), k_max=3)
            if (res["k"] == 2
                    and err(nearest(res["sources"], S3B_STRONG[:2]), S3B_STRONG[:2]) < 0.75
                    and err(nearest(res["sources"], S3B_WEAK[:2]), S3B_WEAK[:2]) < 1.5):
                hits += 1
        self.assertGreaterEqual(hits, 18, "S3b 弱源只找到 %d/20" % hits)


class TestCensoredReadings(unittest.TestCase):
    """饱和/折返读数只能当「≥SAT」的下界，绝不当真实值。"""

    def _ms(self, seed=11):
        # 全场栅格：近处折返（hard=True）、远处正常读数都在，删失似然要靠远处读数定形
        return measure([Source(11.0, 8.2, 20000.0)], lattice(step=2.4), seed=seed)

    def test_censored_readings_do_not_lower_the_intensity(self):
        ms = self._ms()
        self.assertTrue(any(m[5] for m in ms), "这组测量里必须有折返读数")
        keep = invert.invert(ms, k_max=1)["sources"][0]["k"]
        drop = invert.invert([m for m in ms if not m[5]], k_max=1)["sources"][0]["k"]
        self.assertGreaterEqual(keep, drop * 0.999, "含折返读数的反演强度不得低于不含时")

    def test_fold_readings_do_not_produce_no_source(self):
        res = invert.invert(self._ms(), k_max=1)
        self.assertEqual(len(res["sources"]), 1)
        self.assertGreater(res["sources"][0]["k"], 2000.0)

    def test_fold_readings_are_flagged_censored(self):
        res = invert.invert(self._ms(), k_max=1)
        self.assertGreater(res["hard_count"], 0)
        censored = [r for r in res["residuals"] if r["censored"]]
        self.assertTrue(censored)
        for r in censored:
            self.assertIsNone(r["z"], "删失点没有可用的残差，不能编一个出来（L02）")

    def test_only_fold_readings_still_report_a_source(self):
        """整片都是折返读数（真值全 > SAT）时：不许报无源。

        注意：这时只能确定「这附近有 ≥SAT 的源」，位置/强度不可辨识（似然在 SAT 以上是平台），
        sigma 给 None 而不是编一个数。
        """
        ms = measure([Source(11.0, 8.2, 20000.0)], lattice(1.6, 8.0, 5.5, 14.0, 11.0), seed=11)
        self.assertTrue(all(m[5] for m in ms))
        res = invert.invert(ms, k_max=1)
        self.assertEqual(len(res["sources"]), 1, "全是折返读数也不许报无源")
        self.assertGreater(res["sources"][0]["k"], 2000.0)

    def test_treating_censored_readings_as_real_lowers_intensity(self):
        # 变异锚：普通似然（hard_is_real）把折返读数当真实值，强度会被压低
        ms = self._ms()
        honest = invert.invert(ms, k_max=1)["sources"][0]["k"]
        naive_res = invert.invert(ms, k_max=1, hard_is_real=True)
        naive = max([s["k"] for s in naive_res["sources"]] + [0.0])
        self.assertLess(naive, honest,
                        "把折返读数当真实值应当把强度压低或干脆报无源（k=%r vs %r）" % (naive, honest))


class TestInputHandling(unittest.TestCase):
    def test_invalid_readings_are_skipped_not_zeroed(self):
        ms = measure([Source(*S0)], lattice(step=3.2), seed=2)
        gap = (9.0, 1.0, 1.0, None, 1.0, False, None)      # 没读到：val=None
        res = invert.invert(ms + [gap], k_max=1)
        base = invert.invert(ms, k_max=1)                  # 判据：有无这条坏读数，结果必须一样
        self.assertEqual(len(res["sources"]), 1)
        self.assertLess(err(res["sources"][0], S0[:2]), 0.5)
        self.assertEqual(res["n_meas"], len(ms), "坏读数不许被当成一条 0 读数")
        self.assertFalse(any(r["x"] == 1.0 and r["y"] == 1.0 for r in res["residuals"]))
        self.assertAlmostEqual(res["sources"][0]["x"], base["sources"][0]["x"], places=6)
        self.assertAlmostEqual(res["sources"][0]["k"], base["sources"][0]["k"], places=6)
        self.assertAlmostEqual(res["bg"], base["bg"], places=6)
        self.assertGreater(res["bg"], BG / 3.0)

    def test_empty_measurements_raise(self):
        with self.assertRaises(ValueError):
            invert.invert([], k_max=1)

    def test_k_max_is_respected(self):
        ms = measure([Source(*S3_STRONG), Source(*S3_WEAK)], lattice(), seed=7)
        res = invert.invert(ms, k_max=1)
        self.assertLessEqual(len(res["sources"]), 1)


def measure_shielded(sources, poses, seed=1, mu_l=0.5, wall_x=11.0, tau=1.0, sat=SAT,
                     bg=BG, c=CPS_PER_USVH):
    """带遮挡的测量：x > wall_x 的一侧按 exp(-μL) 衰减（模型里不建遮挡，这就是 S1 的误差来源）。"""
    rng = random.Random(seed)
    out = []
    for i, (x, y) in enumerate(poses):
        true = bg + sum(s.k / ((x - s.x) ** 2 + (y - s.y) ** 2 + 0.01) for s in sources)
        if x > wall_x:
            true = bg + (true - bg) * math.exp(-mu_l)
        hard = true > sat
        shown = fold(true) if hard else true
        n = _poisson(rng, shown * tau * c * 2.0)
        out.append((float(i), x, y, n / (tau * c * 2.0), tau, hard, n))
    return out


class TestOcclusionShowsUpAsResidual(unittest.TestCase):
    """模型不建遮挡，但必须把「解释不掉」的地方报出来（这是遮挡/弱源的线索）。"""

    def test_max_residual_points_behind_the_shield(self):
        ms = measure_shielded([Source(5.0, 8.0, 2000.0)], lattice(step=2.4), mu_l=0.5)
        res = invert.invert(ms, k_max=1)
        mx = res["max_residual"]
        self.assertIsNotNone(mx)
        self.assertGreater(mx["x"], 11.0, "残差最大的区域应落在被遮挡的一侧: %r" % (mx,))
        self.assertLess(mx["z"], 0.0, "模型在遮挡后侧会高估，残差应为负")
        shielded = [r for r in res["residuals"] if r["x"] > 11.0 and r["z"] is not None]
        self.assertTrue(shielded)
        self.assertTrue(all(abs(r["z"]) > 3.0 for r in shielded),
                        "被遮挡的点应当全部是离群残差")

    def test_no_occlusion_means_no_huge_residual(self):
        res = invert.invert(measure([Source(5.0, 8.0, 2000.0)], lattice(step=2.4), seed=1), k_max=1)
        self.assertLess(res["max_residual"]["abs_z"], 5.0)


class TestExpectedField(unittest.TestCase):
    def test_field_grid_covers_the_area_and_peaks_near_the_source(self):
        res = invert.invert(measure([Source(*S0)], lattice(step=2.4), seed=3), k_max=1)
        g = invert.field_grid(res, cell=0.5)
        self.assertEqual(len(g), 40 * 32)
        top = max(g.items(), key=lambda kv: kv[1])
        cx, cy = (top[0][0] + 0.5) * 0.5, (top[0][1] + 0.5) * 0.5
        self.assertLess(math.hypot(cx - S0[0], cy - S0[1]), 0.75)
        self.assertGreater(top[1], 50 * BG)

    def test_model_sigma_grows_like_one_over_sqrt_counts(self):
        res = invert.invert(measure([Source(*S0)], lattice(step=2.4), seed=3), k_max=1)
        near = invert.model_sigma(res, S0[0] + 1.0, S0[1], 1.0)
        far = invert.model_sigma(res, S0[0] + 5.0, S0[1], 1.0)
        # 泊松：场越强，绝对噪声越大（相对噪声反而更小）——地图合并必须按绝对 σ 加
        self.assertGreater(near, far)
        self.assertGreater(far / invert.model_field(res, S0[0] + 5.0, S0[1]),
                           near / invert.model_field(res, S0[0] + 1.0, S0[1]))
        self.assertAlmostEqual(near * near * 2 * CPS_PER_USVH,
                              invert.model_field(res, S0[0] + 1.0, S0[1]), places=6)

    def test_sat_floor_never_lowers_a_cell(self):
        ms = measure([Source(11.0, 8.2, 20000.0)], lattice(step=2.4), seed=11)
        res = invert.invert(ms, k_max=1)
        floor = invert.sat_floor(ms, cell=0.5)
        self.assertTrue(floor)
        for key, fv in floor.items():
            mv = invert.model_field(res, (key[0] + 0.5) * 0.5, (key[1] + 0.5) * 0.5)
            self.assertGreaterEqual(invert.merge_conservative(mv, fv), max(mv, SAT))
        self.assertEqual(invert.merge_conservative(BG, None), BG)


class TestModelSelectionIsRecorded(unittest.TestCase):
    def test_bic_per_k_reported_and_chosen(self):
        res = invert.invert(measure([Source(*S0)], lattice(step=2.4), seed=3), k_max=2)
        self.assertIn(0, res["bic_by_k"])
        self.assertIn(len(res["sources"]), res["bic_by_k"])
        self.assertEqual(res["criterion"], "BIC")
        self.assertAlmostEqual(res["bic"], res["bic_by_k"][len(res["sources"])], places=6)


class TestClosedLoopDoesNotOverfit(unittest.TestCase):
    """10-10：走廊闭环数据覆盖不足时不许加源（10-08 实测 BIC 在 120 条上选 3，真值 1）。

    用 `run_sim` 产出真实闭环窗口：`guard_bayes` 每 60 s 调一次 `invert(meas[-120:])`。
    只在测试里 monkeypatch `run_sim.invert` 记录每次选出的源数，不改 config.py。
    """

    def _closed_loop_ks(self, seed, tmax=900):
        import run_sim
        from bench.scenarios import scenario_s0
        ks = []
        real = invert.invert

        def spy(meas, **kw):
            res = real(meas, **kw)
            ks.append(res["k"])
            return res

        run_sim.invert = spy
        try:
            run_sim.run("guard_bayes", "rtk", seed=seed, scenario=scenario_s0(), tmax=tmax)
        finally:
            run_sim.invert = real
        return ks

    def test_s0_closed_loop_selects_one_source_over_20_seeds(self):
        worst = {}
        for seed in range(20):
            ks = self._closed_loop_ks(seed)
            self.assertTrue(ks, "seed %d 没产生反演窗口" % seed)
            worst[seed] = max(ks)          # 任一窗口多报源都算这个种子失败
        ones = sum(1 for v in worst.values() if v == 1)
        self.assertGreaterEqual(ones, 19,
                                "S0 闭环只选 1 源的种子 %d/20：%r" % (ones, worst))

    def test_single_source_corridor_is_not_split(self):
        """走廊沿 y=8.2 穿过源：几何可辨识，不许拆成多源（闸门不能误伤真源）。"""
        poses = [(0.5 + 0.4 * i, 8.2) for i in range(40)]
        for seed in (1, 2, 3):
            res = invert.invert(measure([Source(*S0)], poses, seed=seed))
            self.assertEqual(res["k"], 1, res["sources"])


class TestPositionSigmaIsHonest(unittest.TestCase):
    """10-14：`sources[*].sigma_*` 必须说真话（10-10 实测 7 个窗口误差 > 2 m 却只报 0.0–0.2 m）。

    σ 不可信有三处根因，见 `invert.py` 顶部「不确定度（10-14）」注释：噪声尺度按纯泊松
    （0.3%）算而不是仪器的 5% 相对噪声；删失读数的泊松上尾在 1e5 量级计数上是 1e5 的陡壁，
    给出假锐利曲率；走廊/单侧覆盖时似然多峰，局部曲率看不见别的极小。

    判据只跑真数据：S0 闭环（`guard_bayes` 每 60 s 反演最近 120 条）20 个种子、全部窗口，
    真值位置必须落在报出的 2σ 框里（≥90%）；误差 > 2 m 的窗口不许只报 σ ≤ 1 m。
    """

    def _windows(self, seed, tmax=900):
        import run_sim
        from bench.scenarios import scenario_s0
        out = []
        real = invert.invert

        def spy(meas, **kw):
            res = real(meas, **kw)
            out.append((list(meas), res))
            return res

        run_sim.invert = spy
        try:
            run_sim.run("guard_bayes", "rtk", seed=seed, scenario=scenario_s0(), tmax=tmax)
        finally:
            run_sim.invert = real
        return out

    def test_s0_closed_loop_sigma_covers_truth_in_2sigma(self):
        covered = total = 0
        bad, missed = [], []
        for seed in range(20):
            for meas, res in self._windows(seed):
                if res["k"] < 1 or not res["sources"]:
                    continue
                s = min(res["sources"], key=lambda z: math.hypot(z["x"] - S0[0], z["y"] - S0[1]))
                dx, dy = s["x"] - S0[0], s["y"] - S0[1]
                e = math.hypot(dx, dy)
                total += 1
                sx, sy = s["sigma_x"], s["sigma_y"]
                if sx is not None and sy is not None and abs(dx) <= 2 * sx and abs(dy) <= 2 * sy:
                    covered += 1
                else:
                    missed.append((seed, round(e, 2), sx, sy))
                if e > 2.0 and max([v for v in (sx, sy) if v is not None] or [0.0]) <= 1.0:
                    bad.append((seed, round(e, 2), sx, sy))
        frac = covered / float(total)
        print("\n10-14 校准：真值在 2σ 内 %d/%d = %.3f；err>2 m 却报 σ≤1 m 的窗口 %d 个"
              % (covered, total, frac, len(bad)))
        print("    未覆盖（种子, 误差 m, σx, σy）：%r" % (missed[:12],))
        print("    误差>2 m 的窗口（种子, 误差 m, σx, σy）：%r" % (bad[:16],))
        self.assertGreaterEqual(frac, 0.90, "2σ 覆盖率 %.3f < 90%%：%r" % (frac, missed[:20]))
        self.assertFalse(bad, "误差 > 2 m 却报 σ ≤ 1 m：%r" % (bad,))

    def test_degenerate_corridor_sigma_grows_and_covers_truth(self):
        """单车道只测到源的尾巴：垂直方向退化，σ 必须变大且覆盖真值（不许报 0.1 m）。"""
        line = [(0.5 + 0.4 * i, 1.0) for i in range(48)]      # y≈1，源在 (11, 8.2) 上方 7.2 m
        corridor = invert.invert(measure([Source(*S0)], line, seed=4), k_max=1)["sources"][0]
        full = invert.invert(measure([Source(*S0)], lattice(), seed=4), k_max=1)["sources"][0]
        self.assertLessEqual(abs(corridor["x"] - S0[0]), 2 * corridor["sigma_x"],
                             "退化几何下 x 的 2σ 没盖住真值：%r" % (corridor,))
        self.assertLessEqual(abs(corridor["y"] - S0[1]), 2 * corridor["sigma_y"],
                             "退化几何下 y 的 2σ 没盖住真值：%r" % (corridor,))
        self.assertGreater(corridor["sigma_y"], full["sigma_y"],
                           "单侧车道的垂直方向不该比全场栅格更确定：%r vs %r" % (corridor, full))

    def test_sigma_is_reported_with_covariance(self):
        """σ 之外给协方差（x,y 相关）——地图采信要看方向，不能只看两个轴。"""
        s = invert.invert(measure([Source(*S0)], lattice(), seed=3), k_max=1)["sources"][0]
        self.assertIn("cov", s)
        self.assertAlmostEqual(s["cov"][0][0], s["sigma_x"] ** 2, places=9)
        self.assertAlmostEqual(s["cov"][1][1], s["sigma_y"] ** 2, places=9)


if __name__ == "__main__":
    unittest.main()


