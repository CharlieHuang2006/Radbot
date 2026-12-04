"""五个能窗各自的读数（10-06）。

限值口径（Gary 追加 2）：**只用手册原文页**。查过的地方（仪器协议笔记、
仪器方法笔记的能窗一节、
PDS-GO 校准证书转录；三者均未公开）都只有计数率字段和
**按同位素的剂量率响应**，没有逐窗能量边界、也没有逐窗限值。所以：

- 每窗限值 `l_c` / `l_d` 一律返回字符串 `"未知"`，判定 `exceeds = None`，来源写
  `"等手册：证书无逐窗限值"`。未知不是 0（L02）：给 0 会让任何读数都报超限，给一个
  编出来的数更糟。
- Currie 判定限 L_C / 探测限 L_D 只作**独立对照函数** `currie_limits()` 保留（从同机实测
  本底推导，α=β=0.05），**不接进判定**，也不写进 windows 的限值字段。
- 只输出计数率（cps），不做 cps → µSv/h 换算（约束③：cps 不换算剂量率）。

Currie 算术（对照用，净计数率 s = n/t − n_b/t_b，k 由 α、β 各自的单侧分位给出）：

    σ0²  = b·t·(1 + t/t_b)                     H0 下净计数的方差（b = n_b/t_b）
    L_C  = k_α·σ0 / t                           判定限（净计数率，cps）
    L_D  = [ (2L_C + k_β²c) + √((2L_C + k_β²c)² − 4(L_C² − k_β²cN0)) ] / 2 / t
           c = 1 + t/t_b, N0 = b·t（解 u = L_C + k_β·√(c(N0+u))，探测限）
"""
import math

WINDOWS = 5
DEFAULT_ALPHA = DEFAULT_BETA = 0.05

# 没有手册限值时每窗的来源字段（Gary 追加 2 的原话）
SOURCE_UNKNOWN = "等手册：证书无逐窗限值（限值未知，不是 0；Currie 对照不接判定）"


def _z(p):
    """标准正态 p 分位（单侧），用二分反解 erf，精度 1e-12。"""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if 0.5 * (1.0 + math.erf(mid / math.sqrt(2.0))) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def currie_limits(bg_rate, t, t_b, alpha=DEFAULT_ALPHA, beta=DEFAULT_BETA):
    """净计数率的判定限 L_C 与探测限 L_D（cps）。**仅对照**，不进判定。

    本底为 0、或时间非正 → (None, None)：Currie 的公式在这里没有定义，不返回 0。
    """
    if not (t > 0) or not (t_b > 0) or not (bg_rate > 0):
        return None, None
    k_a, k_b = _z(1.0 - alpha), _z(1.0 - beta)
    c = 1.0 + t / t_b
    n0 = bg_rate * t
    sig0 = math.sqrt(n0 * c)                     # H0 下净计数的 σ
    l_c_counts = k_a * sig0
    a = 2.0 * l_c_counts + k_b * k_b * c
    disc = a * a - 4.0 * (l_c_counts ** 2 - k_b * k_b * c * n0)
    l_d_counts = 0.5 * (a + math.sqrt(max(disc, 0.0)))
    return l_c_counts / t, l_d_counts / t


def _window(i, counts, exposure, bg_counts, bg_exposure):
    w = {"window": i + 1, "unit": "cps", "cps": None, "net_cps": None,
         "l_c": "未知", "l_d": "未知", "exceeds": None, "source": SOURCE_UNKNOWN}
    if counts is None or not (exposure > 0):
        w["source"] = ("未知：本窗计数或曝光时间缺失（读数算不出；"
                       "限值仍等手册：证书无逐窗限值）")
        return w
    w["cps"] = counts / exposure
    if bg_counts is not None and bg_exposure > 0:
        w["net_cps"] = w["cps"] - bg_counts / bg_exposure
    return w


def window_limits(counts, exposure, bg_counts=None, bg_exposure=None):
    """五窗读数 + 各自限值 + 是否超限（限值一律"未知"，等手册）。

    counts / bg_counts: 长度 5 的计数列表（逐窗），单窗可给 None 表示这次没读到；
    bg_counts 整体给 None 表示没有本底测量。exposure / bg_exposure: 秒。

    有了本底就报净计数率 `net_cps`（这是读数，不是限值）；限值与判定仍等手册。
    """
    if len(counts) != WINDOWS:
        raise ValueError("counts must have %d windows, got %r" % (WINDOWS, counts))
    if bg_counts is not None and len(bg_counts) != WINDOWS:
        raise ValueError("bg_counts must have %d windows, got %r" % (WINDOWS, bg_counts))
    windows = []
    for i in range(WINDOWS):
        bc = None if bg_counts is None else bg_counts[i]
        windows.append(_window(i, counts[i], exposure, bc, bg_exposure))
    return {"unit": "cps", "exposure": exposure if exposure else None,
            "bg_exposure": bg_exposure if bg_exposure else None,
            "limits": "未知（等手册：证书无逐窗限值）",
            "windows": windows}

