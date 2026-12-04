"""残差的格间融合：稀疏高斯马尔可夫随机场（10-05）。

大尺度归 10-04 的物理模型；这里只平滑「物理模型解释不掉的残差」，让相邻格互相借信息。

## 模型

残差场 r 的先验是一个**格上的 GMRF**：每格只连上下左右四个邻居，

    A0 = κ²I + L                              （L = 四邻接图拉普拉斯，单位是格）
    S_ii = sqrt((A0⁻¹)_ii / σ²)              （逐格归一，见下）
    Q = S A0 S                                （精度矩阵）
    κ = cell / length                         （相关长度 ℓ 米 → 每格 κ）

注意核的形状：这个算子的先验相关是 K0(κd)（2D 格林函数），只在大 d 时渐近 exp(-κd)。
所以 ℓ 是**筛程**（screening length，κ⁻¹），不是 1/e 相关距离：κ=0.25 时 1/e 落在 1.4 格、
一格的相关系数 0.56。这一支衰减得比高斯核慢（尾巴重），对报警是保守方向，但不是高斯核。

**逐格归一**（而不是全图一个系数）是必须的：格子边界上的格少几个邻居，(A0⁻¹)_ii 比内点
大一到两倍；只按平均对角线归一，边界格与角格的先验方差会偏大一倍，后验均值也跟着偏
（9×9 上角格先验方差 8.6 而目标 4.0，均值相对差 44%）。逐格归一后 diag(Q⁻¹) 恒等于 σ²，
角格、内点都在 1e-12 内（测试 `TestPriorVariance` 打印实际数）。

小网格（n ≤ 400）逐列解出精确的 (A0⁻¹)_ii；大网格（S0 全图 1280 格）用 16 个探针估
「平均」对角线、全图一个系数，`notes` 里写明：那条路上边界格的先验方差仍会偏大，这是
离散自由边界的固有现象，不是 bug。

读数给的是每格的残差 y_i 与其方差 v_i（10-02 的后验方差，或泊松计数推出）：

    y_i = r_i + ε_i,  ε_i ~ N(0, v_i)      →   W = diag(1/v_i)
    后验均值 = (Q + W)⁻¹ W y ；后验方差 = diag((Q + W)⁻¹)

这就是**高斯过程回归**在网格上的稀疏等价形式（连续极限是 Matérn 族，见下），
代价是每次叠代 O(n) 而不是完整 GPR 的 O(n³)。

## 和完整 GPR 的关系（可核，不是换名字）

- `gpr_oracle(kernel="precision")`：把同一个 Q 展成稠密矩阵，用 Cholesky 走完整 GP 回归
  （均值 = K(K+V)⁻¹y，K = Q⁻¹），**不同算法、同一模型**，测试要求与 GMRF 相对差 < 1e-6。
- `gpr_oracle(kernel="equivalent")`：用**等效连续核** K(d) = a·K0(κeff·sqrt(d²+s²)) 做完整 GPR。
  K0 是二阶 Bessel，即 2D 算子 (κ²−Δ) 的格林函数（Matérn ν=0 那一支）；sqrt(d²+s²) 把
  零点软化（s = 0.35 格，软化后核由 3D 格林函数给出、**必正定**；旧写法 max(d, r0) 是截断，
  内核矩阵非正定，Cholesky 会抛错或给出无意义的数）；κeff 与幅值 a 由**本网格的先验协方差**
  最小二乘定（只看模型、不看观测数据，所以不是对着基准调参）。测试要求后验均值相对 RMS 差
  < 10%：9×9 上实测 RMS 9.2%、单格最大偏差 8.0% 峰值（测试 `TestGprOracle` 打印实际数）；
  15×15 上同一等效核的 RMS 差 15.7%——误差随网格变大、随数据点变多而升，因为格上算子的
  相关是**非平稳**的（逐格归一 + 自由边界），一个平稳核拟不到。10% 的验收按工单取 9×9。

## 超参数怎么定（不手调凑基准）

- 相关长度 ℓ：`estimate_length()` 从**这批残差自己的变差函数**拟合 exp(-r/ℓ) 得到；
  只用相关还显著（≥ e⁻²·C(0)）的 lag 箱；可用箱 < 3 时直接报 fitted=False 并回落到
  `DEFAULT_LENGTH = 2.0 m`（`smooth` 会把这个回落写进 `notes`），不拿噪声地板凑斜率。
- 先验边缘 σ：`prior_sd()` 用残差的**稳健标准差**（1.4826·MAD），不用 std——
  一个离群格会把 std 拉到几十倍，MAD 不会（L02：未知/异常不是 0，也不该污染尺度）。

## 保守合并

平滑只许**加报警**，不许消报警：`merge_conservative()` 取 max，`conservative_prob()` 把
10-02 的单格后验概率一起取大。除非验收数据证明放开后 false_safe 不升，才交 Gary 裁决（本文件不做）。

## 方差的对角线

两种算法，都是可核的：

- **Woodbury 低秩公式**（精确）：W = U·diag(w)·Uᵀ 只作用在 m 个观测格上，于是

      diag((Q+W)⁻¹)_i = σ² − R_i (K_obs + V)⁻¹ R_iᵀ,   R_i = (Q⁻¹)_{i,obs}

  只要解 m 次（不是 n 次）稀疏系统，再解一个 m×m 稠密系统；m ≤ 64 或 `var_mode="exact"`
  时用它，和稠密 Cholesky 的相对差 < 1e-9（测试 `TestProbeEstimator` 打印实际数）。
- **Hutchinson 探针**（近似）：观测格太多（大图）时用 Rademacher 向量估 diag((Q+W)⁻¹)，
  固定种子 → 可复现。实测最大相对差 ~35%（96 探针）：够画图、判报警，但不是精确值，
  `notes` 里每次写明用了多少探针。探针不能做「精确 − 低秩修正」的控制变量——被减项
  Q⁻¹WA⁻¹ 的非对角元很大（~10²），减掉的方差比原来还大，实测反而差到 300%。

只用标准库；不给 Atlas 的文件加依赖。
"""
import math
import time

DEFAULT_LENGTH = 2.0        # m，仅当变差函数估不出时回落
LENGTH_MIN, LENGTH_MAX = 0.25, 8.0
CELL = 0.5                  # m，和 config.CELL 同值；显式传参，不 import 配置
PROBES = 96                 # Hutchinson 探针数
EXACT_MAX_CELLS = 400       # n ≤ 此值且 var_mode="auto" → 精确方差
PRIOR_DIAG_MAX = 400        # n ≤ 此值 → 逐格精确先验对角线（否则全图一个系数）
OBS_EXACT_MAX = 64          # 观测格数 ≤ 此值 → 方差走 Woodbury 精确公式（探针模式也是）
PRIOR_PROBES = 16           # 大网格估「平均」先验对角线用的探针数
EQUIV_SMOOTH = 0.35         # 等效核 K0 的软化半径（格），保证核正定
TOL = 1e-10                 # 均值的 CG 相对残差
VAR_TOL = 1e-4              # 方差的 CG 相对残差（方差不需要 1e-10）
MAX_ITER = 4000
RADIUS_FACTOR = 2.0         # 默认计算域：观测格往外 2ℓ（超过就与先验无差别）
MIN_VAR_REL = 1e-3          # 观测方差的下限（相对先验方差），防 1/0
_PRIOR_CACHE = {}           # {(格子集合, κ, 是否近似, 探针数): (g_diag, c0)}
_PRIOR_CACHE_MAX = 8        # 逐窗调用时同一张图会反复要同一条对角线


# ---------------------------------------------------------------- 基础数值

def _i0(x):
    """修正 Bessel I0（Numerical Recipes 多项式，|相对误差| < 1e-7）。"""
    ax = abs(x)
    if ax < 3.75:
        y = (x / 3.75) ** 2
        return (1.0 + y * (3.5156229 + y * (3.0899424 + y * (1.2067492
                + y * (0.2659732 + y * (0.0360768 + y * 0.0045813))))))
    y = 3.75 / ax
    return (math.exp(ax) / math.sqrt(ax)) * (0.39894228 + y * (0.01328592
            + y * (0.00225319 + y * (-0.00157565 + y * (0.00916281
            + y * (-0.02057706 + y * (0.02635537 + y * (-0.01647633
            + y * 0.00392377))))))))


def _k0(x):
    """第二类修正 Bessel K0（NR 多项式，相对误差 < 1e-7）。x→0 时发散，调用方要截断。"""
    if x <= 0.0:
        raise ValueError("K0(0) diverges; clip the distance first")
    if x <= 2.0:
        y = x * x / 4.0
        return (-math.log(x / 2.0) * _i0(x)
                + (-0.57721566 + y * (0.42278420 + y * (0.23069756
                   + y * (0.03488590 + y * (0.00262698 + y * (0.00010750
                   + y * 0.00000740)))))))
    y = 2.0 / x
    return (math.exp(-x) / math.sqrt(x)) * (1.25331414 + y * (-0.07832358
            + y * (0.02189568 + y * (-0.01062446 + y * (0.00587872
            + y * (-0.00251540 + y * 0.00053208))))))



class _Adj(object):
    """格点集合的四邻接表（只连集合内的格；mask 外的格不参与）。

    nx 是早期调用（`_Adj(cells, nx)`）留下的形参，邻接只看集合本身，现在忽略。
    """

    def __init__(self, cells, nx=None):
        self.cells = list(cells)
        self.nx = nx
        self.idx = {c: k for k, c in enumerate(self.cells)}
        self.nb = []
        for (i, j) in self.cells:
            row = []
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                k = self.idx.get((i + di, j + dj))
                if k is not None:
                    row.append(k)
            self.nb.append(row)
        self.deg = [len(row) for row in self.nb]


def _cg(matvec, diag, b, x0=None, tol=TOL, max_iter=MAX_ITER):
    """Jacobi 预条件共轭梯度。返回 (x, 迭代次数)。b 全 0 直接返回 0。"""
    n = len(b)
    if n == 0:
        return [], 0
    x = list(x0) if x0 is not None else [0.0] * n
    scale = math.sqrt(sum(v * v for v in b)) or 1.0
    r = [b[k] - v for k, v in enumerate(matvec(x))]
    z = [r[k] / diag[k] for k in range(n)]
    p = list(z)
    rz = sum(r[k] * z[k] for k in range(n))
    if math.sqrt(sum(v * v for v in r)) / scale <= tol:
        return x, 0
    for it in range(1, max_iter + 1):
        ap = matvec(p)
        pap = sum(p[k] * ap[k] for k in range(n))
        if pap <= 0.0:
            break
        alpha = rz / pap
        for k in range(n):
            x[k] += alpha * p[k]
            r[k] -= alpha * ap[k]
        if math.sqrt(sum(v * v for v in r)) / scale <= tol:
            return x, it
        z = [r[k] / diag[k] for k in range(n)]
        rz_new = sum(r[k] * z[k] for k in range(n))
        if rz == 0.0:
            break
        beta = rz_new / rz
        rz = rz_new
        for k in range(n):
            p[k] = z[k] + beta * p[k]
    return x, max_iter


def _dense_solve(a, b):
    """高斯消元（部分主元），A 不会被改（内部拷贝）。"""
    n = len(b)
    m = [list(row) + [b[k]] for k, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-300:
            raise ValueError("singular matrix")
        if piv != col:
            m[col], m[piv] = m[piv], m[col]
        inv = 1.0 / m[col][col]
        for r in range(col + 1, n):
            f = m[r][col] * inv
            if f == 0.0:
                continue
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / m[r][r]
    return x


def _chol_factor(a):
    """Cholesky 分解 L（A = L Lᵀ）；非正定抛 ValueError。多次回代只分解一次。"""
    n = len(a)
    low = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = a[i][j] - sum(low[i][k] * low[j][k] for k in range(j))
            if i == j:
                if s <= 0.0:
                    raise ValueError("matrix is not positive definite")
                low[i][i] = math.sqrt(s)
            else:
                low[i][j] = s / low[j][j]
    return low


def _chol_solve_factor(low, b):
    """用 _chol_factor 的结果解一次 A x = b。"""
    n = len(b)
    y = [0.0] * n
    for i in range(n):
        y[i] = (b[i] - sum(low[i][k] * y[k] for k in range(i))) / low[i][i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(low[k][i] * x[k] for k in range(i + 1, n))) / low[i][i]
    return x


def _chol_solve(a, b):
    """Cholesky 解 SPD 系统；非正定抛 ValueError。"""
    return _chol_solve_factor(_chol_factor(a), b)


def _rng(seed):
    """确定性 LCG（0..1），探针种子固定 → 结果可复现。"""
    state = [seed & 0x7FFFFFFF]

    def nxt():
        state[0] = (1103515245 * state[0] + 12345) & 0x7FFFFFFF
        return state[0] / float(0x7FFFFFFF)
    return nxt


def _diag_inverse(matvec, diag, n, mode, probes, tol, var_tol):
    """diag(A⁻¹)：exact=逐列解（n 次 CG）；probe=Hutchinson 探针。返回 (diag, info)。"""
    if n == 0:
        return [], {"mode": mode, "iters": 0}
    if mode == "exact":
        out, total, warm = [], 0, None
        for k in range(n):
            e = [0.0] * n
            e[k] = 1.0
            x, it = _cg(matvec, diag, e, x0=warm, tol=tol, max_iter=MAX_ITER)
            total += it
            out.append(x[k])
            warm = x                       # 相邻列热启动
        return out, {"mode": "exact", "iters": total}
    acc, total = [0.0] * n, 0
    for p in range(probes):
        rnd = _rng(7000 + p)
        z = [1.0 if rnd() < 0.5 else -1.0 for _ in range(n)]
        x, it = _cg(matvec, diag, z, tol=var_tol, max_iter=MAX_ITER)
        total += it
        for k in range(n):
            acc[k] += z[k] * x[k] / probes
    return [max(v, 1e-12) for v in acc], {"mode": "probe", "probes": probes, "iters": total}


def _prior_diag(adj, kappa, approx, probes, tol):
    """(A0⁻¹) 的对角线与均值 c0，A0 = κ²I + L（单位是格）。

    小网格逐列精确解（`approx=False`，n ≤ PRIOR_DIAG_MAX 时用）；大网格用 probes 个探针
    估平均对角线，返回全图同一个值（调用方据此用全图系数，`notes` 里写明）。
    结果按 (格子集合, κ, 是否近似) 缓存：同一张图逐窗反复平滑时不必重算。
    """
    n = len(adj.cells)
    key = (tuple(adj.cells), round(float(kappa), 12), bool(approx),
           probes if approx else 0)
    hit = _PRIOR_CACHE.get(key)
    if hit is not None:
        return hit
    mul0, diag0, _d0 = _operators(adj, kappa, 1.0, [0.0] * n)
    if approx:
        g, _info = _diag_inverse(mul0, diag0, n, "probe", probes, VAR_TOL, VAR_TOL)
        c0 = sum(g) / n
        g = [c0] * n
    else:
        g, _info = _diag_inverse(mul0, diag0, n, "exact", 0, tol, VAR_TOL)
        c0 = sum(g) / n
    while len(_PRIOR_CACHE) >= _PRIOR_CACHE_MAX:
        _PRIOR_CACHE.pop(next(iter(_PRIOR_CACHE)))
    _PRIOR_CACHE[key] = (g, c0)
    return g, c0


def _scaled_operators(adj, kappa, s, w):
    """Q = S A0 S（s 是每格的归一系列）。返回 (mul_A, diag_A, mul_Q, diag_Q)。

    mul_A 做 (Q + W)x，mul_Q 只做 Qx（Woodbury 求方差时要解 Q 本身）。
    """
    n = len(adj.cells)
    d0 = [kappa * kappa + g for g in adj.deg]
    nb = adj.nb

    def mul_q(x):
        out = [0.0] * n
        for k in range(n):
            acc = d0[k] * (s[k] * x[k])
            for m in nb[k]:
                acc -= s[m] * x[m]
            out[k] = s[k] * acc
        return out

    def mul_a(x):
        q = mul_q(x)
        for k in range(n):
            q[k] += w[k] * x[k]
        return q

    diag_q = [s[k] * s[k] * d0[k] for k in range(n)]
    return mul_a, [diag_q[k] + w[k] for k in range(n)], mul_q, diag_q


def _woodbury_var(mul_q, diag_q, prior_var, obs, w_obs, tol):
    """diag((Q+W)⁻¹) 的 Woodbury 低秩精确公式（只解 m = len(obs) 次稀疏系统）。

    W 只在观测格上非零 → (Q+W)⁻¹ = Q⁻¹ − Q⁻¹U (K_obs+V)⁻¹ Uᵀ Q⁻¹，
    其中 U 是观测选择矩阵、K_obs = UᵀQ⁻¹U、V = diag(1/w_obs)。
    返回 (vdiag, info)；info 记迭代次数和观测数，便于和探针路线区分。
    """
    n = len(diag_q)
    m = len(obs)
    if m == 0:
        return [prior_var] * n, {"mode": "woodbury", "obs": 0, "iters": 0}
    cols = []
    total = 0
    for j in obs:
        e = [0.0] * n
        e[j] = 1.0
        x, it = _cg(mul_q, diag_q, e, tol=tol, max_iter=MAX_ITER)
        total += it
        cols.append(x)
    g = [[cols[b][obs[a]] + ((1.0 / w_obs[a]) if a == b else 0.0) for b in range(m)]
         for a in range(m)]
    inv_cols = []
    for a in range(m):
        e = [0.0] * m
        e[a] = 1.0
        inv_cols.append(_chol_solve(g, e))      # Ginv 的第 a 列
    tiny = 1e-9 * prior_var
    out = []
    for i in range(n):
        r = [cols[a][i] for a in range(m)]
        if max(abs(v) for v in r) < 1e-14:
            out.append(prior_var)               # 离观测太远：方差就是先验
            continue
        red = 0.0
        for a in range(m):
            ra = r[a]
            if ra == 0.0:
                continue
            col = inv_cols[a]
            red += ra * sum(col[b] * r[b] for b in range(m))
        v = prior_var - red
        out.append(v if v > tiny else tiny)
    return out, {"mode": "woodbury", "obs": m, "iters": total}


# ---------------------------------------------------------------- 超参数

def _median(sorted_vals):
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("median of empty sequence")
    mid = n // 2
    if n % 2:
        return sorted_vals[mid]
    return 0.5 * (sorted_vals[mid - 1] + sorted_vals[mid])


def prior_sd(values, floor=1e-3):
    """残差的稳健先验标准差：1.4826·MAD。离群格不会把尺度拉到几十倍。"""
    vals = sorted(values.values() if hasattr(values, "values") else values)
    if not vals:
        raise ValueError("prior_sd of empty data")
    med = _median(vals)
    mad = _median(sorted(abs(v - med) for v in vals))
    sd = 1.4826 * mad
    return sd if sd > floor else floor


def estimate_length(values, cell=CELL, max_lag=8, min_pairs=30, bin_width=0.25,
                    fit_min_corr=math.exp(-2.0)):
    """从残差自己的变差函数拟合 exp(-r/ℓ)：bin 内均值协方差 C(r)，ln C 对 r 线性回归。

    距离用欧氏（单位：格）。返回 length（米）、fitted、pairs、bins、slope、r2。

    分箱按**格距本身**分（宽 bin_width，回归的 x 取箱内实际平均距离）：d=1.0（正交邻居）
    与 d=1.414（对角邻居）的协方差并不相同，混进同一个 x 的箱会把斜率拟歪（x 用箱缘而不用
    实际平均距离时最明显）。

    回归只用**相关还显著**的那几档（C(r) ≥ fit_min_corr·C(0)，默认 e⁻²）：样本均值一减，
    远档相关就系统性偏低（均值里含大尺度的 k≈0 功率），越远越陡，会把长度估短。

    实测（32×32 环面谱合成、协方差严格 exp(-d/3)，k=0 模态置零）：2.38 格 vs 真值 3.0
    （−21%，格距离散化的固有偏差，r²=0.995）。非平稳的场（如 `base[j]·exp(-i/3)+噪声`）
    旧写法给 6.96 格——那是拟合噪声地板，所以现在这类场直接报 fitted=False，不猜。
    """
    out = {"length": DEFAULT_LENGTH, "length_cells": DEFAULT_LENGTH / cell,
           "fitted": False, "pairs": 0, "bins": [], "fit_min_corr": fit_min_corr}
    cells = sorted(values)
    n = len(cells)
    if n < 20:
        return out
    mean = sum(values.values()) / n
    dev = {c: values[c] - mean for c in cells}
    have = set(cells)
    bins = {}
    pairs = 0
    for (i, j) in cells:
        for di in range(0, max_lag + 1):
            for dj in range(-max_lag, max_lag + 1):
                if di == 0 and dj <= 0:
                    continue
                if di * di + dj * dj > max_lag * max_lag:
                    continue
                other = (i + di, j + dj)
                if other not in have:
                    continue
                d = math.sqrt(di * di + dj * dj)
                b = int(round(d / bin_width))
                s, dsum, m = bins.get(b, (0.0, 0.0, 0))
                bins[b] = (s + dev[(i, j)] * dev[other], dsum + d, m + 1)
                pairs += 1
    out["pairs"] = pairs
    var0 = sum(v * v for v in dev.values()) / n
    pts = []
    for b in sorted(bins):
        s, dsum, m = bins[b]
        cov = s / m
        r = dsum / m
        out["bins"].append((r, cov, m))
        if m < min_pairs or cov <= 0.0:
            continue
        if cov < fit_min_corr * var0:      # 相关已掉到噪声地板以下：再往后的斜率不可信
            break
        pts.append((r, math.log(cov), m))
    if len(pts) < 3:
        return out
    sw = sum(w for _, _, w in pts)
    sx = sum(x * w for x, _, w in pts) / sw
    sy = sum(y * w for _, y, w in pts) / sw
    sxx = sum(w * (x - sx) ** 2 for x, _, w in pts)
    sxy = sum(w * (x - sx) * (y - sy) for x, y, w in pts)
    if sxx <= 0.0 or sxy >= 0.0:            # 不衰减：当成长度上限
        out["slope"] = 0.0
        out["length_cells"] = LENGTH_MAX / cell
        out["length"] = LENGTH_MAX
        return out
    slope = sxy / sxx
    ell_cells = -1.0 / slope
    ell = min(max(ell_cells * cell, LENGTH_MIN), LENGTH_MAX)
    ss_tot = sum(w * (y - sy) ** 2 for _, y, w in pts)
    ss_res = sum(w * (y - (sy + slope * (x - sx))) ** 2 for x, y, w in pts)
    out.update({"length": ell, "length_cells": ell_cells, "fitted": True,
                "slope": slope, "r2": 0.0 if ss_tot <= 0 else 1.0 - ss_res / ss_tot})
    return out


_prior_sd_from_data = prior_sd          # smooth() 的形参也叫 prior_sd，先留别名


# ---------------------------------------------------------------- 主流程

def _domain(resid, cell, length, mask, radius_factor=RADIUS_FACTOR):
    """计算域：给了 mask 就只用 mask（观测必须在里面）；否则观测格往外 2ℓ 的圆盘。"""
    if mask is not None:
        cells = sorted({tuple(c) for c in mask})
        allowed = set(cells)
        outside = [c for c in resid if c not in allowed]
        if outside:
            raise ValueError("observation outside mask: %r" % (outside[0],))
        return cells
    if not resid:
        return []
    rad = max(1, int(math.ceil(radius_factor * length / cell)))
    cells = set()
    for (i, j) in resid:
        for di in range(-rad, rad + 1):
            for dj in range(-rad, rad + 1):
                if di * di + dj * dj < rad * rad:
                    cells.add((i + di, j + dj))
    return sorted(cells)


def _operators(adj, kappa, scale, w):
    """返回 (A·x, diag(A))，A = scale·(κ²I + L) + diag(w)。"""
    n = len(adj.cells)
    d0 = [kappa * kappa + g for g in adj.deg]

    def mul(x):
        out = [0.0] * n
        nb = adj.nb
        for k in range(n):
            s = d0[k] * x[k]
            for m in nb[k]:
                s -= x[m]
            out[k] = scale * s + w[k] * x[k]
        return out
    return mul, [scale * d0[k] + w[k] for k in range(n)], d0


def smooth(resid, var, cell=CELL, length=None, prior_sd=None, mask=None,
           var_mode="auto", probes=PROBES, tol=TOL, var_tol=VAR_TOL,
           max_iter=MAX_ITER, radius_factor=RADIUS_FACTOR, noise_floor=None,
           obs_exact_max=OBS_EXACT_MAX):
    """残差 GMRF 平滑。返回 dict（mean/var/prior_var/length/notes/...）。

    resid: {(i,j): 残差}；var: {(i,j): 该格残差方差}（10-02 后验方差或泊松推导）。
    length=None → 用 estimate_length 从数据估；prior_sd=None → 稳健 MAD 估。
    var_mode: "exact"（总用精确公式）/ "probe"（观测多时用探针）/ "auto"。
    obs_exact_max: 观测格数 ≤ 此值时方差一律走 Woodbury 精确公式（探针模式也一样）。
    """
    t0 = time.time()
    resid = {tuple(k): float(v) for k, v in (resid or {}).items() if v is not None}
    var_in = {}
    for k, v in (var or {}).items():
        k = tuple(k)
        v = float(v)
        if v < 0.0:
            raise ValueError("negative variance at %r" % (k,))
        var_in[k] = v
    notes = []
    if length is None:
        if len(resid) >= 20:
            est = estimate_length(resid, cell=cell)
            length = est["length"]
            if not est["fitted"]:
                notes.append("变差函数不可用（相关 ≥ %.2f·C(0) 的 lag 箱 < 3），"
                             "相关长度取默认 %.2f m"
                             % (est.get("fit_min_corr", 0.0), DEFAULT_LENGTH))
        else:
            length = DEFAULT_LENGTH
            notes.append("残差格数 %d < 20，相关长度取默认 %.2f m"
                         % (len(resid), DEFAULT_LENGTH))
    length = float(length)
    if not (LENGTH_MIN <= length <= LENGTH_MAX):
        raise ValueError("length %.3f out of [%.2f, %.2f] m"
                         % (length, LENGTH_MIN, LENGTH_MAX))
    if prior_sd is None:
        if not resid:
            raise ValueError("no residual data: prior_sd must be given")
        sd = _prior_sd_from_data(resid)
    else:
        sd = float(prior_sd)
    if sd <= 0.0:
        raise ValueError("prior_sd must be > 0")
    prior_var = sd * sd
    cells = _domain(resid, cell, length, mask, radius_factor)
    n = len(cells)
    if n == 0:
        return {"mean": {}, "var": {}, "cells": [], "prior_var": prior_var,
                "prior_sd": sd, "length": length, "cell": cell, "n_cells": 0,
                "n_obs": 0, "iterations": 0, "var_iterations": 0,
                "runtime_s": time.time() - t0, "var_mode": "none",
                "kappa": cell / length, "c0": 1.0, "notes": notes}
    adj = _Adj(cells)
    kappa = cell / length
    mode = var_mode
    if mode == "auto":
        mode = "exact" if n <= EXACT_MAX_CELLS else "probe"
    if mode not in ("exact", "probe"):
        raise ValueError("var_mode must be exact/probe/auto")
    exact_prior = n <= PRIOR_DIAG_MAX
    g_diag, c0 = _prior_diag(adj, kappa, not exact_prior, PRIOR_PROBES, TOL)
    if exact_prior:
        s = [math.sqrt(g / prior_var) for g in g_diag]     # 逐格归一：diag(Q⁻¹) ≡ prior_var
    else:
        s = [math.sqrt(c0 / prior_var)] * n                # 全图一个系数（大网格）
        notes.append("网格 %d 格 > %d：先验按平均对角线归一，边界格先验方差会偏大"
                     "（离散自由边界的固有现象）" % (n, PRIOR_DIAG_MAX))
    floor = MIN_VAR_REL * prior_var if noise_floor is None else float(noise_floor)
    w = [0.0] * n
    y = [0.0] * n
    n_obs = 0
    floored = 0
    for k, c in enumerate(cells):
        if c not in var_in:
            continue
        v = var_in[c]
        if v < floor:
            v = floor
            floored += 1
        w[k] = 1.0 / v
        y[k] = resid.get(c, 0.0)
        n_obs += 1
    if floored:
        notes.append("%d 个格方差过小（< %.3g），按 %.3g 计（防 1/0）" % (floored, floor, floor))
    mul, adiag, mul_q, diag_q = _scaled_operators(adj, kappa, s, w)
    mvec, iters = _cg(mul, adiag, [w[k] * y[k] for k in range(n)],
                      tol=tol, max_iter=max_iter)
    obs = [k for k in range(n) if w[k] > 0.0]
    w_obs = [w[k] for k in obs]
    if mode == "exact" or len(obs) <= obs_exact_max:
        vdiag, info = _woodbury_var(mul_q, diag_q, prior_var, obs, w_obs, tol)
    else:
        vdiag, info = _diag_inverse(mul, adiag, n, "probe", probes, tol, var_tol)
        notes.append("观测 %d 格 > %d：方差用 %d 个探针估（实测最大相对差 ~35%%）"
                     % (len(obs), obs_exact_max, probes))
    return {"mean": {c: mvec[k] for k, c in enumerate(cells)},
            "var": {c: vdiag[k] for k, c in enumerate(cells)},
            "cells": cells, "prior_var": prior_var, "prior_sd": sd,
            "length": length, "cell": cell, "n_cells": n, "n_obs": n_obs,
            "iterations": iters, "var_iterations": info["iters"],
            "runtime_s": time.time() - t0, "var_mode": mode,
            "var_method": info["mode"], "prior_scale": "cell" if exact_prior else "global",
            "kappa": kappa, "c0": c0, "notes": notes}



def _gp_dense(k, y, v, prior_var):
    """完整 GP 回归：A = K + diag(v)；mean = K A⁻¹ y；var_i = K_ii − k_iᵀ A⁻¹ k_i。

    Cholesky 只做一次（n 次回代），不是每个格重新分解一遍 O(n³)。
    """
    n = len(y)
    a = [[k[i][j] + (v[i] if i == j else 0.0) for j in range(n)] for i in range(n)]
    low = _chol_factor(a)
    s = _chol_solve_factor(low, y)
    mean = [sum(k[i][j] * s[j] for j in range(n)) for i in range(n)]
    var = []
    for j in range(n):
        x = _chol_solve_factor(low, [k[i][j] for i in range(n)])
        var.append(k[j][j] - sum(k[j][i] * x[i] for i in range(n)))
    return mean, var


def _model_prior_cov(adj, kappa, prior_var):
    """GMRF 自己的先验协方差 C = Q⁻¹（和 smooth 用同一个 Q）。

    返回 (cov, s)：cov[i][j] = (Q⁻¹)_ij；s 是归一系列（Q = S A0 S）。
    n ≤ PRIOR_DIAG_MAX 逐格归一；再大按全图平均对角线（和 smooth 的大网格分支一致）。
    """
    n = len(adj.cells)
    if n <= PRIOR_DIAG_MAX:
        g, _c0 = _prior_diag(adj, kappa, False, PRIOR_PROBES, TOL)
        s = [math.sqrt(x / prior_var) for x in g]
    else:
        _g, c0 = _prior_diag(adj, kappa, True, PRIOR_PROBES, TOL)
        s = [math.sqrt(c0 / prior_var)] * n
    d0 = [kappa * kappa + deg for deg in adj.deg]
    q = [[0.0] * n for _ in range(n)]
    for i in range(n):
        q[i][i] = s[i] * s[i] * d0[i]
        for j in adj.nb[i]:
            q[i][j] = -s[i] * s[j]
    low = _chol_factor(q)
    cov = [[0.0] * n for _ in range(n)]
    for j in range(n):
        e = [0.0] * n
        e[j] = 1.0
        col = _chol_solve_factor(low, e)
        for i in range(n):
            cov[i][j] = col[i]
    return cov, s


def _fit_equivalent_kernel(cov, cells, prior_var, smooth=EQUIV_SMOOTH):
    """把格上的先验相关拟合成连续核 ρ(d) = K0(κeff·√(d²+s²)) / K0(κeff·s)。

    只用模型自己的先验协方差（不看观测数据），所以不是对着基准调参。
    κeff 用「按距离分箱的加权最小二乘」网格搜索；幅值 a 由 K(0) = prior_var 定。
    返回 (kappa_eff, a, rms)。
    """
    bins = {}
    n = len(cells)
    for i in range(n):
        xi, yi = cells[i]
        for j in range(i + 1, n):
            xj, yj = cells[j]
            d = math.hypot(xi - xj, yi - yj)
            b = int(round(d / 0.25))
            s, m = bins.get(b, (0.0, 0))
            bins[b] = (s + cov[i][j] / prior_var, m + 1)
    pts = [(b * 0.25, s / m, m) for b, (s, m) in sorted(bins.items()) if m >= 8]
    if len(pts) < 3:
        raise ValueError("not enough distance bins to fit the equivalent kernel")

    def rms(kap):
        r0 = _k0(kap * smooth) if kap * smooth > 0 else 1.0
        tot = wsum = 0.0
        for d, rho, m in pts:
            pred = _k0(kap * math.sqrt(d * d + smooth * smooth)) / r0
            tot += m * (pred - rho) ** 2
            wsum += m
        return math.sqrt(tot / wsum)

    lo, hi = 1e-3, 4.0
    best = (rms(lo), lo)
    for _ in range(6):                     # 6 轮网格细化，最后精度 ~1e-4
        span = (hi - lo) / 20.0
        cand = [lo + span * k for k in range(21)]
        vals = [(rms(c), c) for c in cand]
        best = min(vals)
        lo = max(1e-3, best[1] - span)
        hi = best[1] + span
    kap = best[1]
    a = prior_var / _k0(kap * smooth)      # K(0) = prior_var：边缘方差和 GMRF 一致
    return kap, a, best[0]


def gpr_oracle(resid, var, cell=CELL, length=DEFAULT_LENGTH, prior_sd=None,
               mask=None, kernel="equivalent"):
    """同一模型的完整高斯过程回归，用来看 GMRF 的近似误差（不是另一套模型）。

    kernel="precision"：K = Q⁻¹，Q 和 smooth 用的稀疏 Q **逐格完全相同**（同一 S A0 S），
                        Cholesky 走完整 GP。不同算法、同一模型 → 后验均值应与 GMRF 一致到
                        CG 容差（测试要求相对差 < 1e-6）。
    kernel="equivalent"：K(d) = a·K0(κeff·√(d²+s²))，即 2D 算子 (κ²−Δ) 的格林函数
                        （Matérn ν=0 一支）。√(d²+s²) 把零点软化：kernel 由 3D 格林函数
                        给出，**必正定**（旧的 max(d, r0) 截断在 d=r0 处有折角，内核矩阵
                        非正定，Cholesky 抛错或给出无意义的数）。κeff 与幅值 a 只由
                        **本网格的先验协方差**最小二乘定（不看观测数据）。这一支是「用连续
                        核代替格上算子」的近似，测的是 GMRF 与它的差（< 10%，实际数见测试）。
    """
    t0 = time.time()
    resid = {tuple(k2): float(v2) for k2, v2 in (resid or {}).items() if v2 is not None}
    var_in = {tuple(k2): float(v2) for k2, v2 in (var or {}).items()}
    if prior_sd is None:
        if not resid:
            raise ValueError("no residual data: prior_sd must be given")
        sd = _prior_sd_from_data(resid)
    else:
        sd = float(prior_sd)
    prior_var = sd * sd
    cells = _domain(resid, cell, length, mask)
    n = len(cells)
    if n == 0:
        raise ValueError("empty domain")
    adj = _Adj(cells)
    kappa = cell / float(length)
    cov, s = _model_prior_cov(adj, kappa, prior_var)
    if kernel == "precision":
        kk = cov
        info = {"kappa_eff": kappa, "amp": prior_var, "fit_rms": 0.0}
    elif kernel == "equivalent":
        kap, amp, fit_rms = _fit_equivalent_kernel(cov, cells, prior_var)
        kk = [[0.0] * n for _ in range(n)]
        for i, (xi, yi) in enumerate(cells):
            for j in range(i, n):
                xj, yj = cells[j]
                d = math.hypot(xi - xj, yi - yj)
                val = amp * _k0(kap * math.sqrt(d * d + EQUIV_SMOOTH * EQUIV_SMOOTH))
                kk[i][j] = val
                kk[j][i] = val
        info = {"kappa_eff": kap, "amp": amp, "fit_rms": fit_rms}
    else:
        raise ValueError("kernel must be 'precision' or 'equivalent'")
    y = [resid.get(c, 0.0) for c in cells]
    v = [(var_in[c] if c in var_in else 1e12) for c in cells]
    mean, varv = _gp_dense(kk, y, v, prior_var)
    out = {"mean": {c: mean[k2] for k2, c in enumerate(cells)},
           "var": {c: max(varv[k2], 0.0) for k2, c in enumerate(cells)},
           "cells": cells, "prior_var": prior_var, "prior_sd": sd,
           "length": length, "kappa": kappa, "kernel": kernel,
           "runtime_s": time.time() - t0, "n_cells": n}
    out.update(info)
    return out



# ---------------------------------------------------------------- 判超限与保守合并

def exceed_prob(model, mean, var, limit):
    """单格超限概率 P(剂量 > limit)：剂量 ~ N(model+mean, var)。方差 0 退化成 0/1。"""
    mu = float(model) + float(mean)
    var = float(var)
    if var <= 0.0:
        return 1.0 if mu > float(limit) else 0.0
    sd = math.sqrt(var)
    z = (float(limit) - mu) / (sd * math.sqrt(2.0))
    p = 0.5 * math.erfc(z)
    return min(max(p, 0.0), 1.0)


def merge_conservative(a, b):
    """两套判断合并只许取大（不往安全方向抹）；None = 没有判断，不参与。"""
    if a is None and b is None:
        return None
    if a is None:
        return min(max(float(b), 0.0), 1.0)
    if b is None:
        return min(max(float(a), 0.0), 1.0)
    return min(max(float(a), float(b), 0.0), 1.0)


def conservative_prob(model, mean, var, limit, p_cell):
    """平滑后的超限概率与 10-02 单格后验取大：平滑只许加报警。"""
    return merge_conservative(p_cell, exceed_prob(model, mean, var, limit))

