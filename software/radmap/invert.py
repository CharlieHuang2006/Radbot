"""物理模型反演：本底 + 若干平方反比点源（10-04）。

    模型：dose(x, y) = BG + Σ_j k_j / ((x−x_j)² + (y−y_j)² + ε)

- 似然：泊松。测量里的 `val`（µSv/h）换成等效计数 `n = val·τ·2·CPS_PER_USVH`，
  模型期望计数 `m = dose·τ·2·CPS_PER_USVH`。系数 2 来自仪器的指数平均（`source.PDSGO._sample`
  的 σ = √(y/(CPS·2τ))），所以 `n` 的泊松方差正好等于仪器噪声方差。这个系数只当**噪声尺度**，
  不做 cps→µSv/h 的反向换算、也不假设能谱（约束③）。
- 删失：`hard=True`（饱和/折返）的读数只能说明**真值 ≥ SAT**，绝不当真实值。它的似然是
  泊松上尾 `P(Pois(m) ≥ N_sat)`——比 SAT 小时重罚、比 SAT 大时趋于 1（不拉低强度）。
  `hard_is_real=True` 是留给测试/变异的**反例开关**（把折返读数当真实值），生产不用。
- 源个数：0..k_max，用 **BIC** 选（`BIC = −2logL + p·ln N`，p = 1 + 3K）。选 BIC 不选 AIC：
  多一个源就多 3 个参数，AIC 在 N=100 上下会奖励掉不掉的假源，假源会使地图在错误位置加报警；
  BIC 的 ln N 惩罚与「同一批测量里别乱加源」的目标一致。两者的值都写进结果，便于复核。
- 遮挡不在模型里（S1 会有误差）。结果里给出残差最大的测点（`max_residual`）——那正是
  遮挡/弱源的线索，交给 10-05 和地图保守合并。
- 只用标准库（本机无 numpy/scipy，Gary 16:47 裁决）。

输入：测量列表 `[(t, x, y, val, tau, hard, counts?)]`，位置已按 LAG_COMP 绑定；
`val=None` 表示这次没读到（跳过，不当 0，L02）。
"""
import math

EPS = 0.01                     # 与 source.Source.dose 的分母常数一致（1 格正则化，防奇点）
DEFAULT_K_MAX = 3
CPS = 110.0                    # config.CPS_PER_USVH；只作噪声尺度
SAT = 500.0                    # config.SAT
BG0 = 0.2                      # config.BG，只作初值
AREA = (0.0, 0.0, 20.0, 16.0)
_BOUNDS_STEP = None


# ---------------------------------------------------------------- 数据准备
def _prep(measurements):
    xs, ys, vals, taus, ns, hards, ts = [], [], [], [], [], [], []
    for m in measurements:
        t, x, y, val, tau, hard = m[0], m[1], m[2], m[3], m[4], m[5]
        if val is None:
            continue                                # 没读到：跳过，不写 0（L02）
        tau = 1.0 if not tau or tau <= 0 else float(tau)
        n = max(0.0, float(val)) * tau * 2.0 * CPS
        xs.append(float(x)); ys.append(float(y)); vals.append(float(val))
        taus.append(tau); ns.append(n); hards.append(bool(hard)); ts.append(float(t))
    if not xs:
        raise ValueError("no valid measurements")
    return {"x": xs, "y": ys, "val": vals, "tau": taus, "n": ns, "hard": hards, "t": ts}


def _dose(bg, srcs, x, y):
    d = bg
    for sx, sy, k in srcs:
        d += k / ((x - sx) ** 2 + (y - sy) ** 2 + EPS)
    return d


# ---------------------------------------------------------------- 泊松尾部
def _log_pois_tail(n_ge, lam):
    """log P(X ≥ n_ge | Pois(lam))。计数小用精确求和（对数空间），大用正态近似。"""
    if lam <= 0.0:
        return 0.0 if n_ge <= 0 else -200.0
    if n_ge <= 0:
        return 0.0
    if lam < 200.0 and n_ge < 200.0:
        ll = math.log(lam)
        s = 0.0
        for j in range(int(math.ceil(n_ge))):
            s += math.exp(j * ll - lam - math.lgamma(j + 1))
        return math.log(max(1e-300, 1.0 - s))
    z = (lam - n_ge + 0.5) / math.sqrt(lam)            # 连续性修正的正态近似
    return math.log(max(1e-300, 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))))


# ---------------------------------------------------------------- 似然
def _unpack(theta, k):
    bg = math.exp(theta[0])
    srcs = [(theta[1 + 3 * j], theta[2 + 3 * j], math.exp(theta[3 + 3 * j])) for j in range(k)]
    return bg, srcs


def _negloglik(theta, d, k, hard_is_real=False, sat=SAT):
    bg, srcs = _unpack(theta, k)
    if not (bg > 0.0):
        return 1e9
    n_sat = sat * 2.0 * CPS
    ll = 0.0
    xs, ys, taus, ns, hards = d["x"], d["y"], d["tau"], d["n"], d["hard"]
    for i in range(len(xs)):
        m = _dose(bg, srcs, xs[i], ys[i]) * taus[i] * 2.0 * CPS
        if not (m > 0.0):
            return 1e9
        if hards[i] and not hard_is_real:
            ll += _log_pois_tail(n_sat * taus[i], m)    # 只知道「≥SAT」，不碰折返后的数值
        else:
            ll += ns[i] * math.log(m) - m               # 丢掉的 −lnΓ(n+1) 与参数无关
    return -ll


# ---------------------------------------------------------------- 选种子 + 拟合
def _flat(srcs):
    out = []
    for x, y, k in srcs:
        out += [x, y, math.log(k)]
    return out


def _bounds(k):
    return ([(math.log(1e-4), math.log(1e4))]
            + [(AREA[0] - 2.0, AREA[2] + 2.0), (AREA[1] - 2.0, AREA[3] + 2.0),
               (math.log(1e-4), math.log(5e6))] * k)


def _rank(d, bg, srcs):
    """把测点按「模型解释不掉的正残差」排序；折返读数单独排在最前（源就在附近）。"""
    hot, ordinary = [], []
    for i in range(len(d["x"])):
        m = _dose(bg, srcs, d["x"][i], d["y"][i]) * d["tau"][i] * 2.0 * CPS
        if d["hard"][i]:
            hot.append((1e6 - i, i))
        else:
            z = (d["n"][i] - m) / math.sqrt(max(m, 1e-9))
            ordinary.append((z, i))
    ordinary.sort(reverse=True)
    return [i for _, i in hot] + [i for _, i in ordinary]


_K_LADDER = (1.0, 30.0, 500.0, 8000.0, 1e5)


def _seeds(d, bg, srcs, n=4, sep=3.0):
    """候选新源的起点：按残差排序，但彼此至少隔 sep 米。

    10-13：`_rank` 把折返读数排最前，而饱和区是一片点；不隔开的话 4 个起点全落在
    同一个饱和簇里，像 S3b 那样离强源 7 m 的弱源峰永远轮不到当起点（真值起点能让
    对数似然好 294，搜索却只找到 Δ=2.8 的假源）。隔 3 m 后起点分布到不同区域。
    """
    out = []
    for i in _rank(d, bg, srcs):
        x, y = d["x"][i], d["y"][i]
        if all(math.hypot(x - d["x"][j], y - d["y"][j]) >= sep for j in out):
            out.append(i)
            if len(out) >= n:
                break
    return out



def _fit(d, k, hard_is_real, bg0=BG0, first_srcs=()):
    """拟合 k 个源（bg 一起拟合）。k 个源里前 len(first_srcs) 个作为起点保留。"""
    bounds = _bounds(k)
    bg = bg0
    srcs = list(first_srcs)
    if k == 0:
        theta, val = _nelder_mead(lambda t: _negloglik(t, d, 0, hard_is_real),
                                  [math.log(bg)], [0.3], bounds, iters=200)
        return _unpack(theta, 0)[0], [], val
    # 1) 用现有模型挑种子点，2) 每个种子在 k 阶梯上选一个起点，3) 每个起点都做一轮联合单纯形
    ranked = _seeds(d, bg, srcs)
    fixed = [math.log(bg)] + _flat(srcs)
    # 10-14：似然在走廊/单侧覆盖时多峰（实测真值位置的对数似然好 3505），单纯形从测点出发
    # 会落进错的极小，而 σ 再怎么算也救不回一个错位置的拟合。k=1 时先在整片区域上用准似然
    # 粗扫一遍（`_profile_scan`，仪器噪声 + 删失软约束），把这个全局极小也当起点。
    cands = [(d["x"][i], d["y"][i], None) for i in ranked]
    if k == 1:
        pb = _profile_scan(d)[0]
        cands.append((pb[1], pb[2], pb[4]))
    best_theta, best_val = None, None
    for sx, sy, k_start in cands:
        best = None
        for k0 in ((k_start,) if k_start else _K_LADDER):
            theta = fixed + [sx, sy, math.log(k0)]
            v = _negloglik(theta, d, k, hard_is_real)
            if best is None or v < best[0]:
                best = (v, theta)
        t, v = _nelder_mead(lambda tt: _negloglik(tt, d, k, hard_is_real), best[1],
                            [0.2] + [1.0, 1.0, 2.0] * k, bounds, iters=250)
        if best_val is None or v < best_val:
            best_theta, best_val = t, v
    t, v = _nelder_mead(lambda tt: _negloglik(tt, d, k, hard_is_real), best_theta,
                        [0.05] + [0.2, 0.2, 0.5] * k, bounds, iters=400)
    if v <= best_val:
        best_theta, best_val = t, v
    out_bg, out_srcs = _unpack(best_theta, k)
    return out_bg, out_srcs, best_val


# ---------------------------------------------------------------- 不确定度
def _inv(mat):
    n = len(mat)
    a = [list(row) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-12:
            return None
        a[col], a[piv] = a[piv], a[col]
        d = a[col][col]
        a[col] = [v / d for v in a[col]]
        for r in range(n):
            if r != col and a[r][col] != 0.0:
                f = a[r][col]
                a[r] = [vr - f * vc for vr, vc in zip(a[r], a[col])]
    return [row[n:] for row in a]


def _hessian(f, theta, h=1e-3):
    n = len(theta)
    H = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i, n):
            ei = [0.0] * n; ei[i] = h
            ej = [0.0] * n; ej[j] = h
            if i == j:
                v = (f([t + e for t, e in zip(theta, ei)]) - 2.0 * f(theta)
                     + f([t - e for t, e in zip(theta, ei)])) / (h * h)
            else:
                v = (f([t + a + b for t, a, b in zip(theta, ei, ej)])
                     - f([t + a - b for t, a, b in zip(theta, ei, ej)])
                     - f([t - a + b for t, a, b in zip(theta, ei, ej)])
                     + f([t - a - b for t, a, b in zip(theta, ei, ej)])) / (4.0 * h * h)
            H[i][j] = H[j][i] = v
    return H

def _clip(p, bounds):
    return [min(max(v, lo), hi) for v, (lo, hi) in zip(p, bounds)]


def _nelder_mead(f, x0, steps, bounds, iters=600, ftol=1e-8):
    n = len(x0)
    pts = [_clip(list(x0), bounds)]
    for i in range(n):
        p = list(x0)
        p[i] += steps[i]
        pts.append(_clip(p, bounds))
    vals = [f(p) for p in pts]
    for _ in range(iters):
        order = sorted(range(n + 1), key=lambda i: vals[i])
        pts = [pts[i] for i in order]
        vals = [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) <= ftol * (1.0 + abs(vals[0])):
            break
        cen = [sum(p[i] for p in pts[:-1]) / n for i in range(n)]
        xr = _clip([cen[i] + (cen[i] - pts[-1][i]) for i in range(n)], bounds)
        fr = f(xr)
        if fr < vals[0]:
            xe = _clip([cen[i] + 2.0 * (cen[i] - pts[-1][i]) for i in range(n)], bounds)
            fe = f(xe)
            if fe < fr:
                pts[-1], vals[-1] = xe, fe
            else:
                pts[-1], vals[-1] = xr, fr
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = _clip([cen[i] + 0.5 * (pts[-1][i] - cen[i]) for i in range(n)], bounds)
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    pts[i] = _clip([pts[0][j] + 0.5 * (pts[i][j] - pts[0][j]) for j in range(n)], bounds)
                    vals[i] = f(pts[i])
    best = min(range(n + 1), key=lambda i: vals[i])
    return pts[best], vals[best]

# ---------------------------------------------------------------- 对外接口
def _dispersion(d, bg, srcs, k):
    """Pearson χ²/dof（只用非删失点）：模型残差比泊松大多少倍。

    φ 是**数据+模型**的性质（位置滞后、指数平均、格距离散），不是某个场景的常数；
    逐源显著性用它折算噪声（见 _source_snr），否则 120 条相关残差会把假源撑成「显著」。
    dof≤0（点太少 / 全是折返）时返回 1.0：不夸大也不缩小证据。
    """
    chi = 0.0
    m_used = 0
    for i in range(len(d["x"])):
        if d["hard"][i]:
            continue
        pred = _dose(bg, srcs, d["x"][i], d["y"][i])
        mc = pred * d["tau"][i] * 2.0 * CPS
        chi += (d["n"][i] - mc) ** 2 / max(mc, 1e-9)
        m_used += 1
    dof = m_used - (1 + 3 * k)
    return max(1.0, chi / dof) if dof > 0 else 1.0


def _source_snr(d, fit, k):
    """每个源「最像真源」的那一点的显著性：贡献 / (√φ × 泊松σ)。

    加进来的源必须在**某个测点上**比模型自身的系统误差（φ）还明显，否则它只是
    给另一个源的尾巴做修正（10-10：走廊窗口第二源的 dom≈0.1–0.3、snr≈2–7）。
    返回每个源的最大 snr；σ 取该点实测计数的泊松 σ（µSv/h）。
    """
    phi = _dispersion(d, fit["bg"], fit["srcs"], k)
    out = []
    for sx, sy, sk in fit["srcs"]:
        best = 0.0
        for i in range(len(d["x"])):
            if d["hard"][i]:
                continue
            c = sk / ((d["x"][i] - sx) ** 2 + (d["y"][i] - sy) ** 2 + EPS)
            sig = math.sqrt(max(d["n"][i], 1.0)) / (2.0 * CPS)
            snr = c / (math.sqrt(phi) * sig)
            if snr > best:
                best = snr
        out.append(best)
    return out


# 额外源的逐源显著性门槛（见 _source_snr）。S3 真弱源实测 27–32；走廊假源 1.8–7.5。
SOURCE_SNR_MIN = 8.0
# 额外源的覆盖门槛：源的峰要真的被测到（最近测点 ≤1.5 m = 3 个 CELL）。
# 10-10：两源把单个远源拆到走廊两侧，最近测点 2.24–3.6 m，全是外推；
# S3 真弱源最近测点 0.78 m。第一个源不受这条限制（远处单个源的尾巴仍能定位它）。
SOURCE_SUPPORT_R = 1.5


def _source_coverage(d, fit, k, radius=SOURCE_SUPPORT_R):
    """每个源 1.5 m 内的测点数（源峰是否被采到）。"""
    out = []
    for sx, sy, sk in fit["srcs"]:
        out.append(sum(1 for i in range(len(d["x"]))
                       if math.hypot(d["x"][i] - sx, d["y"][i] - sy) <= radius))
    return out


def invert(measurements, k_max=DEFAULT_K_MAX, hard_is_real=False, bg0=BG0, sat=SAT):
    """反演源个数/位置/强度。返回 dict（见模块文档）。"""
    import time
    t0 = time.time()
    d = _prep(measurements)
    n_meas = len(d["x"])
    fits = {}
    bg, srcs, val = _fit(d, 0, hard_is_real, bg0)
    fits[0] = {"bg": bg, "srcs": srcs, "negll": val}
    prev = fits[0]
    for k in range(1, k_max + 1):
        bg, srcs, val = _fit(d, k, hard_is_real, prev["bg"], prev["srcs"])
        fits[k] = {"bg": bg, "srcs": srcs, "negll": val}
        prev = fits[k]
    ln_n = math.log(max(n_meas, 2))
    bic = {k: 2.0 * fits[k]["negll"] + (1 + 3 * k) * ln_n for k in fits}
    aic = {k: 2.0 * fits[k]["negll"] + 2 * (1 + 3 * k) for k in fits}
    # 模型选择 = BIC 在「可信」的模型里取最小。k≥2 时每多一个源都要过两道闸门，
    # 两道都是**数据性质**、不看场景，也不针对 S0 写死：
    #   (1) 逐源显著性（_source_snr，噪声按 √φ 放大）：假源只给主源尾巴做修正，撑不到 8σ；
    #   (2) 峰被采到（_source_coverage）：假源落在没测过的缝里，纯属外推。
    # 10-10 之前只靠 BIC：120 条走廊测量 20/20 个种子都选 3 个源（真值 1）。
    # 第一个源不受这两条限制：远处单个源即使附近没测点，尾巴仍能把它定位到位。
    usable = {0}
    if k_max >= 1:
        usable.add(1)                       # 第一个源由 BIC 自己决定要不要（k=0 是合法的）
    for k in range(2, k_max + 1):
        if (k - 1) not in usable:
            continue
        if min(_source_snr(d, fits[k], k)) < SOURCE_SNR_MIN:
            continue
        if min(_source_coverage(d, fits[k], k)) == 0:
            continue
        usable.add(k)
    chosen = min(usable, key=lambda k: bic[k])
    best = fits[chosen]
    loglik = -best["negll"]
    sig = _sigmas(d, best, chosen, hard_is_real, sat)
    sources = []
    for j, (x, y, k) in enumerate(best["srcs"]):
        sources.append({"x": x, "y": y, "k": k,
                        "sigma_x": sig[j][0], "sigma_y": sig[j][1], "sigma_k": sig[j][2],
                        "cov": sig[j][3] if len(sig[j]) > 3 else None})
    res = {"sources": sources, "bg": best["bg"], "bg_sigma": sig[-1][0] if sig else None,
           "k": chosen, "loglik": loglik, "criterion": "BIC", "bic": bic[chosen],
           "bic_by_k": bic, "aic": aic[chosen], "aic_by_k": aic,
           "n_meas": n_meas, "hard_count": sum(1 for h in d["hard"] if h),
           "runtime_s": round(time.time() - t0, 3)}
    res["residuals"] = _residuals(d, best)
    res["max_residual"] = max(res["residuals"], key=lambda r: r["abs_z"]) if res["residuals"] else None
    return res


# ---------------------------------------------------------------- 不确定度（10-14）
# 10-10 的 σ 用纯泊松 Hessian，把 5–9 m 的位置误差报成 0.0–0.2 m。三处根因，逐个治：
#  (1) 噪声尺度错：似然按「等效计数」泊松（τ=1 时相对噪声 0.3%），而 PDS-GO 读数的
#      实际噪声是 5% 相对（`source.PDSGO._sample` 的 `y*gauss(1, 0.05)`）再叠 4 s 指数
#      平均带来的相关；用泊松曲率算 σ 等于宣称十几倍的信息量。
#  (2) 删失读数的泊松上尾在 1e5 量级的计数上极陡：模型比 SAT 低一点就是 1e5 的惩罚。
#      这些点只说明「≥SAT」，不携带位置度量信息；放进 Hessian 会得到假锐利曲率。
#      所以 σ 只在非删失点上算，删失点在轮廓里当单边软约束（≥SAT）。
#  (3) 似然多峰：走廊/单侧覆盖时拟合会落进错的局部极小（实测真值位置的对数似然好 3505）。
#      局部曲率永远看不见多峰，所以 σ 还取准似然轮廓区：在整片区域扫位置，把
#      2·Δq ≤ 4φ（位置 2 个自由度、χ²₂ 的 95%）的区域全算进 2σ 框。
REL_NOISE = 0.05          # PDS-GO 读数相对噪声（`source.PDSGO._sample`，也是 10-08 的实测口径）
CENSOR_SOFT_W = 4.0       # 删失点「≥SAT」软约束权重（相对 5% 噪声，不是 1e5 的陡壁）
PROFILE_STEP = 1.5        # 轮廓扫位置的格步（m）
SIGMA_FLOOR = PROFILE_STEP / 2.0   # 轮廓区在 1.5 m 格上测量，σ 分辨不到半格以下
CHI2_2DOF_95 = 5.99      # χ²₂ 的 95% 分位（2Δq ≤ 5.99φ 即位置 2 维 95% 区；4.0 是错的）
K_DEGEN = math.sqrt(2.0) - 1.0  # k 偏 2× ⇒ 径向 r 偏 √2 ⇒ 位置可滑 (√2−1)·r
PHI_REJECT = 9.0          # φ ≥ 9（残差是仪器噪声 3 倍以上）⇒ 静态源模型被数据拒绝
AREA_SCALE = math.hypot(AREA[2] - AREA[0], AREA[3] - AREA[1]) / 2.0   # 整片区域半对角线


def _sd_point(dose, tau):
    """单次读数在 µSv/h 上的 1σ：计数泊松 ⊕ 仪器相对噪声（5%）。"""
    t = tau if tau and tau > 0 else 1.0
    var = max(dose, 0.0) / (t * 2.0 * CPS) + (REL_NOISE * max(dose, 0.0)) ** 2
    return math.sqrt(max(var, 1e-18))


def _point_weights(d):
    """每次读数的固定权重 1/σ²：噪声按**实测值**取（计数泊松 ⊕ 5% 相对）。

    权重不随试探位置变，这点很要紧：`q(px, py)` 因此对位置光滑，轮廓区才连成一片。
    早先按试探位置的模型算权重（IRLS），而 (bg, k) 的加权最小二乘在权重随模型变时
    是非凸的，相邻格点会收敛到不同解，q 在 0.4 m 内跳 60，置信区被切碎（实测）。
    """
    w = []
    for i in range(len(d["x"])):
        if d["hard"][i]:
            w.append(CENSOR_SOFT_W / (REL_NOISE * SAT) ** 2)
        else:
            w.append(1.0 / _sd_point(d["val"][i], d["tau"][i]) ** 2)
    return w


def _profile_fixed(d, px, py, w, other_srcs=()):
    """位置钉在 (px, py) 时对 (bg, k) 的闭式加权最小二乘；返回 (q, bg, k, phi)。

    准似然 = 非删失点的加权平方（噪声按 `_point_weights`）+ 删失点单边软约束
    `CENSOR_SOFT_W·((SAT−model)/(5%·SAT))²`（model < SAT 时）。方向与泊松上尾一致
    （模型低于 SAT 就被罚），但没有 1e5 量级的陡壁，用来扫位置和估 φ。

    删失点**不进** (bg, k) 的拟合，只进罚项：把它们当等式设在 SAT 上会把拟合拖垮
    （实测 lattice：bg 0.27→17、k 1997→710，χ² 4.3→5368）。它们只说明「这里至少
    有 SAT」，是个单边约束，不提供 (bg, k) 的曲率。
    """
    n = len(d["x"])
    xs, ys, vals, hards = d["x"], d["y"], d["val"], d["hard"]
    wc = [1.0 / ((xs[i] - px) ** 2 + (ys[i] - py) ** 2 + EPS) for i in range(n)]
    base = [0.0] * n
    for sx, sy, sk in other_srcs:
        for i in range(n):
            base[i] += sk / ((xs[i] - sx) ** 2 + (ys[i] - sy) ** 2 + EPS)
    a00 = a01 = a11 = b0 = b1 = 0.0
    for i in range(n):
        if hards[i]:
            continue
        wi = w[i]
        tv = vals[i] - base[i]
        a00 += wi
        a01 += wi * wc[i]
        a11 += wi * wc[i] * wc[i]
        b0 += wi * tv
        b1 += wi * tv * wc[i]
    det = a00 * a11 - a01 * a01
    if abs(det) < 1e-30:
        bg, k = BG0, 1.0
    else:
        bg = max((b0 * a11 - b1 * a01) / det, 1e-4)
        k = max((b1 * a00 - b0 * a01) / det, 1e-4)
    q = chi = 0.0
    used = 0
    for i in range(n):
        m = bg + base[i] + k * wc[i]
        if hards[i]:
            if m < SAT:
                q += 0.5 * w[i] * (SAT - m) ** 2
        else:
            r = (vals[i] - m)
            q += 0.5 * w[i] * r * r
            chi += w[i] * r * r
            used += 1
    dof = used - (1 + 3 * (len(other_srcs) + 1))
    phi = max(1.0, chi / dof) if dof > 0 else 1.0
    return q, bg, k, phi


def _profile_scan(d, w=None, other_srcs=()):
    """整片 AREA 上扫位置，返回 (best, rows)；rows = [(q, x, y, phi, k)]。"""
    if w is None:
        w = _point_weights(d)
    rows = []
    step = PROFILE_STEP
    nx = int(round((AREA[2] - AREA[0]) / step))
    ny = int(round((AREA[3] - AREA[1]) / step))
    for i in range(nx):
        px = AREA[0] + (i + 0.5) * step
        for j in range(ny):
            py = AREA[1] + (j + 0.5) * step
            q, bg, k, phi = _profile_fixed(d, px, py, w, other_srcs)
            rows.append((q, px, py, phi, k))
    best = min(rows, key=lambda r: r[0])
    return best, rows


def _local_position_cov(d, bg, srcs):
    """仪器噪声下的 Gauss–Newton 位置协方差（删失点不参与：它们只给不等式）。

    整个参数集的 Fisher 信息取逆，返回 (C, np_)；C 的 1+3j 起是 (x, y, log k)。
    """
    n = len(d["x"])
    np_ = 1 + 3 * len(srcs)
    J = [[0.0] * n for _ in range(np_)]
    W = [0.0] * n
    for i in range(n):
        if d["hard"][i]:
            continue
        x, y = d["x"][i], d["y"][i]
        sd = _sd_point(_dose(bg, srcs, x, y), d["tau"][i])
        W[i] = 1.0 / max(sd * sd, 1e-18)
        J[0][i] = 1.0
        for j, (sx, sy, sk) in enumerate(srcs):
            r2 = (x - sx) ** 2 + (y - sy) ** 2 + EPS
            J[1 + 3 * j][i] = -sk * 2.0 * (x - sx) / (r2 * r2)
            J[2 + 3 * j][i] = -sk * 2.0 * (y - sy) / (r2 * r2)
            J[3 + 3 * j][i] = sk / r2
    I = [[sum(J[a][i] * W[i] * J[b][i] for i in range(n)) for b in range(np_)] for a in range(np_)]
    return _inv(I)


def _corr_factor(d):
    """读数相关性因子 f = τ / Δt（指数平均 4 s、每秒一个读数 ⇒ 独立样本只有 1/4）。

    读数不是独立的：仪器内部是 4 s 指数平均（LAG_TAU），而窗口里每秒一条，相邻样本
    共享 3/4 的旧值。按独立样本算 χ² 会把有效信息量高估 τ/Δt 倍——实测：S0 闭环 300 个
    窗口里 2σ 只覆盖 88%，乘上 f=4 后 97%。所以 q 的尺度乘 f、局部方差乘 f。
    纯合成的独立测量（Δt ≥ τ）时 f=1。
    """
    ts = d.get("t") or []
    taus = d["tau"]
    if len(ts) < 3 or not taus:
        return 1.0
    gaps = sorted(ts[i + 1] - ts[i] for i in range(len(ts) - 1) if ts[i + 1] > ts[i])
    if not gaps:
        return 1.0
    dt = gaps[len(gaps) // 2]
    tau = sorted(taus)[len(taus) // 2]
    if dt <= 0.0:
        return 1.0
    return min(8.0, max(1.0, tau / dt))


def _position_sigma(d, bg, srcs):
    """每个源的 (σx, σy, cov2x2)：σ = max(√(局部统计项² + 轮廓区半宽²), k–r 系统项, 半格)。

    三项各有来源，都是实测出来的：
    (1) 局部项：仪器噪声（计数泊松 ⊕ 5% 相对）下的 Gauss–Newton Fisher，乘 √φ（模型
        解释不掉的残差）和 √f（读数相关）；
    (2) 轮廓项：准似然（`_profile_scan`）在整片 AREA 上的 95% 区，从**报出的位置**量到
        区域最远处再除 2——拟合落进错的极小/多峰时 σ 会被撑大，而不是报 0.1 m；
    (3) k–r 系统项：(√2−1)·「源到最近读数」——k 与 r 只以 k/r² 进数据，k 偏 2× 就等价
        位置滑 (√2−1)r；这个滑动在同一个极小里，前两项都看不见（S0 闭环实测主导项）。

    模型被拒（φ ≥ PHI_REJECT：残差是仪器噪声的 3 倍以上，静态源模型说不通——例如仪器
    开机指数爬升的那几秒）时位置根本没被限定住，σ 取整片区域的半对角线（均匀先验尺度），
    而不是硬编一个小数。

    σ 另不低于 SIGMA_FLOOR（半格）：轮廓区是在 1.5 m 格上量的，比半格更细的模糊度这套
    数据分辨不出来，再报小就只是拟合器的自我感觉。
    """
    w = _point_weights(d)
    C = _local_position_cov(d, bg, srcs)
    f = _corr_factor(d)
    out = []
    for j, (sx, sy, sk) in enumerate(srcs):
        others = srcs[:j] + srcs[j + 1:]
        best, rows = _profile_scan(d, w, others)
        q0, phi0 = best[0], best[3]
        qf, qb, qk, phif = _profile_fixed(d, sx, sy, w, others)
        phi = max(phi0, phif)
        if phi >= PHI_REJECT:
            sx2 = sy2 = AREA_SCALE
            out.append((sx2, sy2, [[sx2 * sx2, 0.0], [0.0, sy2 * sy2]]))
            continue
        # 区域以**报出的位置**为参照（它才是我们给出的答案），网格极小只当参考：
        # 用网格极小当参照时，只要准最小二乘的极小与泊松 MLE 差几单位，区域就整体漂走，
        # 量出来的「离报出位置多远」全部归零（实测 300 窗口里 37 个因此报 0.75 m）。
        q_ref = min(qf, q0)
        lim = CHI2_2DOF_95 * phi * f          # 读数相关：有效样本只有 1/f，区域放大 f 倍
        ex = ey = 0.0
        for r in rows:
            if 2.0 * (r[0] - q_ref) <= lim:   # 2Δq ≤ 5.99φf：位置 2 维 95% 区
                ex = max(ex, abs(r[1] - sx))
                ey = max(ey, abs(r[2] - sy))
        lx = ly = rho = 0.0
        if C is not None:
            b = 1 + 3 * j
            cx, cy, cxy = C[b][b], C[b + 1][b + 1], C[b][b + 1]
            if cx > 0 and cy > 0:
                lx, ly = math.sqrt(cx * phi * f), math.sqrt(cy * phi * f)
                rho = cxy / math.sqrt(cx * cy)
        # k–r 退化：k 与距离 r 只以 k/r² 的形式进数据。k 若偏 2×（S0 闭环实测有窗口报到
        # k=1009 而真值 2000），r 就偏 √2，位置沿径向往读数一侧滑 (√2−1)·r。这个滑动在
        # 准似然里是同一个极小（重拟合 k 会吃掉它），局部曲率和轮廓区都看不见，只能按
        # 实测的 k 偏差单独记成系统项。r 用「源到最近读数」的距离代替。
        near = min([math.hypot(d["x"][i] - sx, d["y"][i] - sy)
                    for i in range(len(d["x"])) if not d["hard"][i]] or [0.0])
        sys_sd = K_DEGEN * near
        sigx = max(math.hypot(lx, ex / 2.0), sys_sd, SIGMA_FLOOR)
        sigy = max(math.hypot(ly, ey / 2.0), sys_sd, SIGMA_FLOOR)
        if sigx <= 0.0 or sigy <= 0.0:
            out.append(None)
            continue
        out.append((sigx, sigy, [[sigx * sigx, rho * sigx * sigy],
                                 [rho * sigx * sigy, sigy * sigy]]))
    return out


def _sigmas(d, best, k, hard_is_real, sat):
    """(x, y, k) 的 1σ 不确定度（10-14 重写）。

    位置：`_position_sigma`（仪器噪声 Gauss–Newton × √φ ⊕ 准似然轮廓区半宽）；
    强度：仍在泊松 Hessian 上取，返回 None 表示不可辨识（未知不是 0）。
    """
    if k == 0:
        H = _hessian(lambda t: _negloglik(t, d, 0, hard_is_real, sat), [math.log(best["bg"])])
        C = _inv(H)
        return [(math.sqrt(max(C[0][0], 0.0)), None, None)] if C else [None]
    pos = _position_sigma(d, best["bg"], best["srcs"])
    theta = [math.log(best["bg"])] + _flat(best["srcs"])
    C = _inv(_hessian(lambda t: _negloglik(t, d, k, hard_is_real, sat), theta))
    out = []
    for j in range(k):
        b = 1 + 3 * j
        kk = best["srcs"][j][2]
        sk = None
        if C is not None and C[b + 2][b + 2] > 0:
            sk = kk * math.sqrt(C[b + 2][b + 2])
        if pos[j] is None:
            out.append([None, None, sk, None])
        else:
            out.append([pos[j][0], pos[j][1], sk, pos[j][2]])
    if C is not None and C[0][0] > 0:
        out.append([math.sqrt(C[0][0])])
    else:
        out.append([None])
    return out


def _residuals(d, best):
    out = []
    for i in range(len(d["x"])):
        m = _dose(best["bg"], best["srcs"], d["x"][i], d["y"][i])
        mc = m * d["tau"][i] * 2.0 * CPS
        z = None if d["hard"][i] else (d["n"][i] - mc) / math.sqrt(max(mc, 1e-9))
        out.append({"i": i, "x": d["x"][i], "y": d["y"][i], "obs": d["val"][i],
                    "model": m, "z": z, "abs_z": abs(z) if z is not None else 0.0,
                    "censored": d["hard"][i]})
    return out


def model_field(res, x, y):
    """模型期望剂量（µSv/h），供 10-05 求残差、供地图保守合并。"""
    return _dose(res["bg"], [(s["x"], s["y"], s["k"]) for s in res["sources"]], x, y)


def model_sigma(res, x, y, tau=1.0):
    """模型给的单次读数统计 1σ（泊松，含仪器平均系数 2τ）。"""
    t = max(tau, 1e-9)
    m = model_field(res, x, y) * t * 2.0 * CPS
    return math.sqrt(max(m, 0.0)) / (t * 2.0 * CPS)


def field_grid(res, x0=AREA[0], y0=AREA[1], x1=AREA[2], y1=AREA[3], cell=0.5):
    """{(i, j): 模型期望剂量}，格心与 gridmap.RadMap.key 同一套坐标。"""
    out = {}
    nx = int(round((x1 - x0) / cell))
    ny = int(round((y1 - y0) / cell))
    for i in range(nx):
        for j in range(ny):
            out[(i, j)] = model_field(res, x0 + (i + 0.5) * cell, y0 + (j + 0.5) * cell)
    return out


def sat_floor(measurements, x0=AREA[0], y0=AREA[1], cell=0.5):
    """折返读数所在的格 → SAT 硬下界（模型再低也不许低于它）。"""
    out = {}
    for m in measurements:
        if m[5]:
            out[(int((m[1] - x0) // cell), int((m[2] - y0) // cell))] = SAT
    return out


def merge_conservative(model_value, floor_value=None, posterior_sigma=None):
    """地图合并只许保守：与 SAT 下界取大；给了 σ 就再加上 1σ（不往安全方向抹）。"""
    v = model_value
    if floor_value is not None:
        v = max(v, floor_value)
    if posterior_sigma:
        v = v + posterior_sigma
    return v

