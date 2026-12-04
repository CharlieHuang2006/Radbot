"""Upper bound on a Poisson count's true mean, for the per-cell map value (2026-11-20).

Why not N + K·√N: that treats the Poisson as a symmetric normal. With the 1–2 counts a
cell collects on one pass, the Poisson's upper tail is long and the normal cuts it off:
at a true mean of 2 counts the old bound covers ~86 % instead of 99.87 % (one false-safe
cell in seven). See tests/test_poisson_ub.py and docs/q1_upper_bound.html.

gamma_upper(n) is the q-quantile of Gamma(n+1, 1): the posterior of the rate under a flat
prior, which equals the classical Garwood upper limit, so its coverage is ≥ q for every
true mean. q comes from UB_K the same way 3σ means 99.865 % one-sided.

The prior (flat vs Jeffreys vs background-informed) is an open choice; flat is the
conservative one and is what is used until a reviewer says otherwise.
"""
import math

def Q_FOR_K(k):
    """One-sided normal tail: K=3 → 0.99865."""
    return 0.5 * (1.0 + math.erf(k / math.sqrt(2.0)))

def _pois_cdf(n, lam):
    """P(X ≤ n | λ), summed in log space so large λ does not underflow."""
    if lam <= 0.0: return 1.0
    ll = math.log(lam); s = 0.0
    for j in range(n + 1):
        s += math.exp(j * ll - lam - math.lgamma(j + 1))
    return min(1.0, s)

_EXACT_MAX = 150          # exact bisection up to here; Wilson–Hilferty above (error < 0.1 % there)
_cache = {}

def gamma_upper(n, k=3.0):
    """Upper bound on the true mean count after observing n counts (n ≥ 0, integer-ish)."""
    n = max(0, int(round(n)))
    key = (n, k)
    if key in _cache: return _cache[key]
    q = Q_FOR_K(k)
    if n <= _EXACT_MAX:
        lo, hi = float(n), n + 10.0 + 4.0 * k * math.sqrt(n + 1.0)
        for _ in range(80):                      # P(X ≤ n | λ) = 1 − q  ⇔  λ = Gamma(n+1) q-quantile
            m = 0.5 * (lo + hi)
            if _pois_cdf(n, m) > 1.0 - q: lo = m
            else: hi = m
        u = 0.5 * (lo + hi)
    else:                                        # Wilson–Hilferty cube-root normal approximation
        a = n + 1.0
        u = a * (1.0 - 1.0 / (9.0 * a) + k / (3.0 * math.sqrt(a))) ** 3
    if len(_cache) < 200000: _cache[key] = u
    return u

def normal_upper(n, k=3.0):
    """The old bound, kept for comparison and tests."""
    return n + k * math.sqrt(max(n, 0))

# ---------------------------------------------------------------------------
# Gamma 分布（10-02 起，每格的共轭后验用它）
#
# 地图的判定量是 P(true rate > limit | data)。后验若在 cps 域，把 limit（µSv/h）
# 换成 cps 就得乘一个固定系数；config 里本底谱 RATIO_BG=349 与 Cs-137 规格
# CPS_PER_USVH=110 差 3.2 倍，固定系数必然错（硬边界③）。所以状态放在 µSv/h 域，
# 这里只提供 Gamma(shape a, rate b) 的 CDF 与分位，不做任何单位换算。
# ---------------------------------------------------------------------------

def _gammp(a, x):
    """正则化下不完全 Gamma P(a, x)，series（x < a+1）与 Lentz 连分式（否则）。"""
    if not (x > 0.0) or not (a > 0.0):
        return 0.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a; s = 1.0 / a; dl = s
        for _ in range(1000):
            ap += 1.0; dl *= x / ap; s += dl
            if abs(dl) < abs(s) * 1e-15: break
        return max(0.0, min(1.0, s * math.exp(-x + a * math.log(x) - gln)))
    tiny = 1e-300
    b = x + 1.0 - a; c = 1.0 / tiny; d = 1.0 / b; h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny: d = tiny
        c = b + an / c
        if abs(c) < tiny: c = tiny
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-15: break
    q = math.exp(-x + a * math.log(x) - gln) * h
    return max(0.0, min(1.0, 1.0 - q))


def gamma_cdf(x, a, b=1.0):
    """Gamma(shape a, rate b) 的 CDF：P(X ≤ x)。x ≤ 0 → 0。"""
    if not (x > 0.0):
        return 0.0
    return _gammp(a, b * x)


_z_cache = {}

def z_for_p(p):
    """标准正态单侧 p 分位（与 window_limits._z 同法：二分反解 erf）。"""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    key = round(p, 12)
    if key in _z_cache: return _z_cache[key]
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if 0.5 * (1.0 + math.erf(mid / math.sqrt(2.0))) < p: lo = mid
        else: hi = mid
    z = 0.5 * (lo + hi); _z_cache[key] = z
    return z


def gamma_quantile(p, a, b=1.0):
    """Gamma(shape a, rate b) 的 p 分位。

    a ≥ 1 用 Wilson–Hilferty 立方根近似（a=4 时误差 <0.5%，与 _EXACT_MAX 以上的
    gamma_upper 同一手法）；a < 1 时二分 gamma_cdf（形状小时近似会偏，宁可慢一点）。
    每格每次更新都要算一次，O(1) 是基准跑得动的前提。
    """
    if not 0.0 < p < 1.0: raise ValueError("p must be in (0, 1)")
    if not (b > 0.0): raise ValueError("rate must be > 0")
    if a >= 1.0:
        z = z_for_p(p)
        k = a * (1.0 - 1.0 / (9.0 * a) + z / (3.0 * math.sqrt(a))) ** 3
        return max(k, 0.0) / b
    lo, hi = 0.0, 1.0
    while gamma_cdf(hi, a, b) < p: hi *= 2.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if gamma_cdf(mid, a, b) < p: lo = mid
        else: hi = mid
    return 0.5 * (lo + hi)


def coverage(bound, mu, k=3.0):
    """Exact probability that bound(N) ≥ mu when N ~ Poisson(mu)."""
    top = int(mu + 12.0 * math.sqrt(mu) + 30)
    lm = math.log(mu); c = 0.0
    for n in range(top + 1):
        if bound(n, k) >= mu:
            c += math.exp(n * lm - mu - math.lgamma(n + 1))
    return c
