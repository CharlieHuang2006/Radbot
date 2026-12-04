"""栅格地图：max=只保留历史最大；mean=对照；ub=按格累计(Σ值,停留时间)，取泊松置信上界，硬写入(饱和)作下限；
post=每格 Gamma–泊松共轭后验（10-02）：值取「超限概率 = POST_P_RISK」的剂量水平，读数随时间降权。

post 模式的三个约定（每条对应一个测试）：

1. 判定量是概率：P(真实剂量率 > 限值 | 数据) = 1 − GammaCDF(限值; α, α/水平)。
   地图值 = 让这个概率等于 POST_P_RISK 的剂量水平，所以 keepout 拿它和 KEEP 比照旧可用；
   UB_K 不再参与，只在 ub 模式留作 A/B。
2. 单位：状态**不在 cps 域**。把限值（µSv/h）换成 cps 要乘一个固定系数，而本底谱
   349 cps/(µSv/h) 与 Cs-137 规格 110 差 3.2 倍（硬边界③），固定系数必然错。
   所以计数只提供**无量纲的等效样本数** N_eff（相对精度 1/√N），水平（µSv/h）由本格读数自己的指数加权均值给。
3. 时效：N_eff、Σv·τ、Στ 一起按 2^(−Δt/T_half) 降权，水平按权重向本底先验收缩；
   没有新读数时 N_eff→0，水平→BG、宽度→先验宽度，超限概率回到先验。
   降权是**解析式、惰性**的（存 t_last，用时折算），不在每个时间步遍历所有格。
"""
import math
from config import (AREA, CELL, CPS_PER_USVH, UB_K, UB_SYS, UB_STAT, SAFE,
                    POST_A0, POST_B0, POST_N_MAX, POST_P_RISK, POST_T_HALF,
                    POST_STALE_AFTER,
                    POST_PATH_SCALE, POST_PATH_N_MAX, INV_MODEL_TTL)
from poisson_ub import gamma_upper, normal_upper, gamma_cdf, gamma_quantile

def cell_for_sigma(sigma, base=CELL):
    """定位退化时格子变粗：格边 ≥ 2σ，否则地图在发明它没有的细节。"""
    return max(base, 2.0 * sigma)

class RadMap:
    def __init__(s, mode="max", sys=UB_SYS, cell=CELL, ub_stat=UB_STAT,
                 post_prior=None, post_risk=POST_P_RISK, post_t_half=POST_T_HALF,
                 post_n_max=POST_N_MAX, post_path=False,
                 post_path_scale=POST_PATH_SCALE, post_path_n_max=POST_PATH_N_MAX,
                 post_stale_after=POST_STALE_AFTER):
        s.sys = sys; s.cell = cell; s.ub_stat = ub_stat   # "gamma"（默认，2026-11-20）| "normal"（旧，A/B 用）
        s.mode = mode; s.v = {}; s.n = {}; s.hist = []; s.sum = {}; s.tau = {}; s.floor = {}; s.cnt = {}
        # post：α = k0 + N_eff；本底先验 Gamma(k0, k0/BG)，均值 BG、相对不确定度 1/√k0
        s.k0, s.prior_rate = post_prior or (POST_A0, POST_B0)
        s.prisk = post_risk; s.thalf = float(post_t_half); s.nmax = float(post_n_max)
        s.stale_after = float(post_stale_after)          # 10-11：本格证据的时效（s）
        s.ne = {}; s.tl = {}; s.now = 0.0
        # 10-03 路径先验：进入新格时把上一格的证据按 w(d)=exp(−d/尺度) 折扣注入一次
        s.post_path = bool(post_path); s.pscale = float(post_path_scale); s.pnmax = float(post_path_n_max)
        s.pinj = {}; s.cell_now = None
        s.measured = set(); s.injected = set()   # 有自己读数的格 / 只有注入先验的格（基准分得清）
        s.extra = {}                             # 外部保守下限（10-08：物理反演给的下界），取大不取小
        s.extra_t = {}                           # 10-08：每格模型值的写入时刻，refresh 按 INV_MODEL_TTL 撤格
        s.model_cells = set()                    # 10-08：只靠模型场（没有本格证据）撑起来的格，refresh 时维护
    def key(s, x, y): return (int((x - AREA[0]) // s.cell), int((y - AREA[1]) // s.cell))
    def centre(s, k): return (AREA[0] + (k[0] + 0.5) * s.cell, AREA[1] + (k[1] + 0.5) * s.cell)
    def add_pose(s, t, x, y):
        s.hist.append((t, x, y)); s.now = t
        if len(s.hist) > 600: s.hist.pop(0)
        if s.mode == "post" and s.post_path: s._enter(s.key(x, y), t)
    def pose_at(s, t):
        best = min(s.hist, key=lambda p: abs(p[0] - t)); return best[1], best[2]
    def add(s, x, y, val, tau=1.0, hard=False, counts=None, t=None):
        k = s.key(x, y)
        if t is not None: s.now = t
        if s.mode == "post":
            return s._add_post(k, val, tau, hard, counts, s.now)
        s.measured.add(k)
        if s.mode == "ub":
            s.sum[k] = s.sum.get(k, 0.0) + val * tau; s.tau[k] = s.tau.get(k, 0.0) + tau
            if hard: s.floor[k] = max(s.floor.get(k, 0.0), val)
            mean = s.sum[k] / s.tau[k]
            if counts is not None:                       # 真实计数：µSv/h 乘泊松相对上界 1+K/√N，与谱无关、无需换算系数
                s.cnt[k] = s.cnt.get(k, 0.0) + counts
                n = s.cnt[k]
                if s.ub_stat == "normal":                # 旧：正态近似 1+K/√N，计数少时覆盖率远低于名义值（μ=2 时 86%）
                    rel = 1.0 + UB_K / math.sqrt(max(n, 1.0))
                else:                                    # Gamma(N+1) 分位 / N：精确泊松上界，覆盖率 ≥ 名义值；N=0 按 N=1 分母（保守）
                    rel = gamma_upper(n, UB_K) / max(n, 1.0)
                ub = mean * (rel + s.sys)                # + 系统项(手册：能量响应±20%)，线性相加（合并方式待评审）
            else:
                ub = mean + UB_K * math.sqrt(max(mean, 0.05) / (CPS_PER_USVH * s.tau[k]))
            s.v[k] = max(s.floor.get(k, 0.0), ub)
        elif s.mode == "max": s.v[k] = max(s.v.get(k, 0.0), val)
        else:
            n = s.n.get(k, 0); s.v[k] = (s.v.get(k, 0.0) * n + val) / (n + 1); s.n[k] = n + 1
    # ---------------- post 模式（10-02） ----------------
    def _decay(s, k, t):
        """本格证据从 t_last 到 t 的权重因子 2^(−Δt/T_half)。"""
        if k not in s.tl: return 1.0
        dt = t - s.tl[k]
        return 1.0 if dt <= 0.0 else 0.5 ** (dt / s.thalf)

    def _shrunk_level(s, k, t):
        """(水平 µSv/h, 形状 α)；三部分加权：本底先验 k0、本格读数 N_eff、路径注入 N_inj。

        本格读数老了、注入也老了 → 只剩本底先验：水平回 BG、宽度回先验宽度。
        """
        mean_bg = s.k0 / s.prior_rate
        num, den = s.k0 * mean_bg, s.k0
        tau = s.tau.get(k, 0.0)
        if tau > 0.0:
            ne = s.ne.get(k, 0.0) * s._decay(k, t)
            num += ne * (s.sum[k] / tau); den += ne
        ne_inj, lvl_inj = s.pinj.get(k, (0.0, mean_bg))
        if ne_inj > 0.0:
            ne_inj *= s._decay(k, t)
            num += ne_inj * lvl_inj; den += ne_inj
        return num / den, den

    def _value(s, k, t, with_extra=True):
        """该格在 t 时刻的地图值：超限概率 = POST_P_RISK 对应的剂量水平（含系统项）。

        with_extra=False：不算外部模型场（10-08）。模型是全局预测、不是本格证据，
        拿它挡路会把整片区域判成禁区（实测 20 s 内 8 条车道全跳过），所以只进地图与判定。
        """
        lvl, alpha = s._shrunk_level(k, t)
        # 相对分位：Gamma(α, α) 的 1−risk 分位，无量纲——不用任何 cps↔µSv/h 系数
        v = lvl * gamma_quantile(1.0 - s.prisk, alpha, alpha) + s.sys * lvl
        if k in s.measured and s._is_stale(k, t):
            # 10-11：本格证据超过时效 → 该格现在是"未知"，不是"本底"（L02）。
            # 衰减会把老读数一路拉到先验（≈0.1 µSv/h）→ 低于 SAFE → 报"安全"；S4 实测 43 格这样报安全、
            # 真值 102。未知只抬到 SAFE（取大，不覆盖比 SAFE 更高的后验），所以既挡不了路（keepout 比 KEEP）
            # 也不造假热，也不会把一条已经测到的高读数因为"老了"抹平。
            v = max(v, SAFE)
        if k not in s.measured:      # 没有本格读数的格
            mean_bg = s.k0 / s.prior_rate
            # 1) 不低于本底先验的保守界（10-03：先验不能把格子洗得比本底还安全）
            v = max(v, mean_bg * gamma_quantile(1.0 - s.prisk, s.k0, s.k0) + s.sys * mean_bg)
            # 2) 也不宣称"安全"：值低于 SAFE 就是"这片是安全的"，而没测过的格没有这个证据。
            #    只抬到 SAFE（不是 KEEP），所以不会凭空造出假热；实测它把注入格的假安全清零。
            if k in s.injected: v = max(v, SAFE)
        if not with_extra: return max(s.floor.get(k, 0.0), v)
        return max(s.floor.get(k, 0.0), v, s.extra.get(k, 0.0))

    def _enter(s, k, t):
        """10-03：进入新格时注入一次上一格的先验。

        证据量 = 上一格 (α−k0)，按 w(d)=exp(−d/尺度) 折扣并封顶 POST_PATH_N_MAX；
        水平同样按 w 向本底收：level_inj = BG + w·(lvl_prev − BG)。
        两处都要折扣——只折扣样本数时，强源总被上限截到同一档，距离就完全不起作用（实测过）。
        已有读数的格不覆盖；同一格只注入一次；注入随 T_half 一起淡出。
        """
        prev, s.cell_now = s.cell_now, k
        if prev is None or prev == k: return
        if k in s.measured or k in s.pinj or k in s.floor: return
        lvl_prev, alpha_prev = s._shrunk_level(prev, t)
        evidence = alpha_prev - s.k0
        if not (evidence > 0.0): return
        px, py = s.centre(prev); cx, cy = s.centre(k)
        w = math.exp(-math.hypot(cx - px, cy - py) / s.pscale) if s.pscale > 0.0 else 1.0
        ne = min(w * evidence, s.pnmax)
        mean_bg = s.k0 / s.prior_rate
        if not (ne > 0.0): return
        s.pinj[k] = (ne, mean_bg + w * (lvl_prev - mean_bg))
        s.tl[k] = t
        s.injected.add(k)
        s.v[k] = s._value(k, t)

    def _add_post(s, k, val, tau, hard, counts, t):
        s.measured.add(k)
        d = s._decay(k, t)
        s.ne[k] = s.ne.get(k, 0.0) * d
        s.sum[k] = s.sum.get(k, 0.0) * d
        s.tau[k] = s.tau.get(k, 0.0) * d
        if hard:                                  # 饱和/折返：只当下限，不进均值也不进 N（10-02 第 4 条）
            if val is not None: s.floor[k] = max(s.floor.get(k, 0.0), float(val))
        else:
            w = tau if (tau is not None and tau > 0.0) else 1.0
            if val is not None and val > 0.0:      # 缺失/0 读数不进均值（L02：缺失不是 0）
                s.sum[k] += val * w; s.tau[k] += w
                n = None if counts is None else float(counts)
                if n is not None:                  # 计数缺失 → 只更新水平，不假装后验变窄
                    s.ne[k] += min(max(n, 1.0), s.nmax)
        s.tl[k] = t
        s.v[k] = s._value(k, t)                    # 快照：旧的打分路径（m.v.items）照旧可用

    def _is_stale(s, k, t):
        """10-11：本格最后一次证据（读数或删失读数）离 t 已超过时效；没有本格证据的格不算（另按注入规则处理）。"""
        if s.mode != "post" or k not in s.tl: return False
        return (t - s.tl[k]) > s.stale_after

    def stale(s, x, y, t=None):
        """(x,y) 所在格是否已过时效（地图上它是"未知"，不再是本格读数）。"""
        return s._is_stale(s.key(x, y), s.now if t is None else t)

    def stale_cells(s, t=None):
        """已过时效的格集合：让"零假安全"不能靠一堆未知格撑住（基准要能看见）。"""
        t = s.now if t is None else t
        return set(k for k in s.tl if s._is_stale(k, t))

    def mean(s, x, y, t=None):
        """后验水平（µSv/h），含饱和下限。post/ub 有定义；mean/max 模式回落地图值。"""
        k = s.key(x, y); t = s.now if t is None else t
        if k in s.floor and s.floor[k] > 0.0: floor = s.floor[k]
        else: floor = 0.0
        if s.mode == "post":
            lvl, _ = s._shrunk_level(k, t); return max(floor, lvl)
        if s.mode == "ub":
            tau = s.tau.get(k, 0.0)
            return max(floor, s.sum[k] / tau) if tau > 0.0 else (floor if floor > 0.0 else None)
        return s.v.get(k)

    def post_level(s, x, y, t=None):
        """后验水平（µSv/h），不含饱和下限——用来检查删失读数有没有污染 (均值, N_eff)。"""
        if s.mode != "post": return None
        return s._shrunk_level(s.key(x, y), s.now if t is None else t)[0]

    def p_exceed(s, x, y, limit, t=None):
        """P(真实剂量率 > limit | 数据)。只有 post 模式有这个判定量，其它模式返回 None（不编数）。"""
        if s.mode != "post": return None
        k = s.key(x, y)
        if s.floor.get(k, 0.0) >= limit: return 1.0        # 删失读数：只知道 ≥ 下限
        t = s.now if t is None else t
        lvl, alpha = s._shrunk_level(k, t)
        p = 1.0 - gamma_cdf(limit, alpha, alpha / lvl)
        # 10-11：过期格的地图值是 SAFE 起步，概率接口不能低于同一个风险口径（两个接口不许自相矛盾）
        return max(p, s.prisk) if s._is_stale(k, t) else p

    def refresh(s, t=None):
        """把已测格的地图值更新到 t 时刻（惰性降权的收尾动作，O(已测格数)）。"""
        if s.mode != "post": return
        t = s.now if t is None else t
        for k in list(s.tl): s.v[k] = s._value(k, t)
        # 10-08：模型场（extra）填的格也要出现在地图值里，否则「地图上画着反演热点」在基准里
        # 完全看不见——假热数不到它、漏检也数不到它（实测：不写时 guard_bayes 的逐种子数字与
        # guard_post_path 完全相同，INV_MERGE 等于没开）。
        # 模型场是预测不是证据：超过 INV_MODEL_TTL 没被重新支撑就撤格（撤掉 = 回到「没证据」，
        # 不是回到「安全」；10-11 的陈旧推断教训）。
        for k, tw in list(s.extra_t.items()):
            if t - tw > INV_MODEL_TTL:
                s.extra.pop(k, None); s.extra_t.pop(k, None)
        for k in list(s.model_cells):
            if k in s.tl:
                s.model_cells.discard(k)          # 本格后来自己测到了：以后按本格后验算
            elif k not in s.extra:
                s.v.pop(k, None); s.model_cells.discard(k)
        for k in s.extra:
            if k in s.tl: continue
            v = s._value(k, t)
            # 只靠模型撑起来的格没有本格证据：可以报「热」（模型说高），但不许报「安全」（L02/10-11）。
            # 否则模型低估时地图会在真热点上写 0.15 µSv/h，凭空造出假安全——那是把预测当证据。
            if v is not None: s.v[k] = max(v, SAFE); s.model_cells.add(k)

    def get(s, x, y, t=None):
        k = s.key(x, y)
        if s.mode == "post":
            return s._value(k, s.now if t is None else t) if (k in s.tl or k in s.floor) else None
        return s.v.get(k)

    def keepout(s, x, y, level, inflate=1, t=None):
        i, j = s.key(x, y)
        for di in range(-inflate, inflate + 1):
            for dj in range(-inflate, inflate + 1):
                k = (i + di, j + dj)
                v = s._value(k, s.now if t is None else t, with_extra=False) if s.mode == "post" else s.v.get(k, 0.0)
                if (v if v is not None else 0.0) >= level: return True
        return False

