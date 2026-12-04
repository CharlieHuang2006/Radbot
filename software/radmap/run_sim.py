"""仿真入口：python3 run_sim.py [rtk|gps] [gauss|poisson]。对比 naive / guard / guard_ub / guard_ub_adaptive（走-停-测，dwell 跟梯度）。"""
import sys, math, random, time
from config import *
from source import PDSGO, windows, Scenario
from locator import Locator
from robot import Robot
from gridmap import RadMap, cell_for_sigma
from guard import Guard
from mission import Mission
from datalog import DataLog
from invert import invert, field_grid, merge_conservative      # 10-04（Logos）
from window_limits import window_limits                        # 10-06（Logos）
import gmrf                                                    # 10-05（Logos）：残差 GMRF（10-08 接入）

def _radmap_mode(mode):
    """run 的模式名 → RadMap 模式。guard_post / guard_post_path / guard_bayes 是 10-02/10-03 的新模式。"""
    if mode in ("guard_post", "guard_post_path", "guard_bayes"): return "post"
    if mode == "guard": return "max"
    return "ub" if mode.startswith("guard_ub") else "mean"


def _radmap_kw(mode, ub_stat, post_t_half, post_n_max, post_stale_after=None):
    """只为被选中的模式传它认识的参数，别的模式保持原样（ub_stat 的 A/B 开关不变）。"""
    kw = {}
    if ub_stat: kw["ub_stat"] = ub_stat
    if _radmap_mode(mode) == "post":
        kw["post_t_half"] = post_t_half
        kw["post_path"] = mode in ("guard_post_path", "guard_bayes")  # 10-03
        if post_n_max is not None: kw["post_n_max"] = post_n_max
        if post_stale_after is not None: kw["post_stale_after"] = post_stale_after   # 10-11
    return kw


def _support_cells(meas, cell=CELL, r=INV_SUPPORT_R):
    """模型场只在测量覆盖的邻域里可信：返回离任一次测量 ≤ r 的格集合。"""
    out = set()
    rad = int(math.ceil(r / cell))
    for m in meas:
        i0, j0 = int((m[1] - AREA[0]) // cell), int((m[2] - AREA[1]) // cell)
        for di in range(-rad, rad + 1):
            for dj in range(-rad, rad + 1):
                if di * di + dj * dj <= rad * rad:
                    out.add((i0 + di, j0 + dj))
    return out


def _merge_model(m, res, meas=(), cell=CELL, sys=UB_SYS, sigma_max=INV_MERGE_SIGMA, corr=None, veto=None,
                 clear=False, t=None):
    """10-08：把反演模型场并进地图，只许往高走（与 SAT 硬下界取大，加同样的系统项）。

    四道限制，都来自实测：
    - 采信门槛：只并 `max(σx,σy) ≤ sigma_max` 且强度显著（k ≥ 2σ_k）的源（10-14 的位置 σ + 10-08 的强度）。
      σ / σ_k 未知 = 不采信，不当 0（L02）。
    - 封顶 SAT：读数以 SAT 为量程上限，模型给出更高只说明模型不可信。
    - 只在测量覆盖邻域采信（INV_SUPPORT_R）：模型在没测过的地方是外推，整片并进会把假热从 0 推到 51。
    - 逐源实测相符（_source_agrees）：位置 σ 合格不代表位置/强度对。
    corr：{(i,j): 抬升因子}（10-05 GMRF 残差修正，≥1），没有的格补 1。
    veto：{格}——残差说模型在这一带高估 >INV_MERGE_VETO 倍，这些格**不并**（不是压下去，是不采信）。
    另外**本格有直接实测的格不并**：实测是证据，模型是补零。实测与模型冲突时按实测，不按模型。
    clear=True：先清空上一轮的模型场再写（只在测试里用；正常循环不清，靠 refresh 的 INV_MODEL_TTL 撤格——
    逐窗拟合时好时坏，每轮全清会把上一个好窗口的结果也丢掉，10-08 实测 S1 种子0 收工时模型格=0）。
    每次写入记 t（缺省取 m.now）；refresh 按 INV_MODEL_TTL 撤掉没被重新支撑的格：模型是预测、不是证据，
    不能像实测那样永久累积（10-11 的"陈旧证据"教训——上一轮说这里热，这一轮源已经搬走了）。
    合并范围只到可信源的 keepout 圈内（√(k/KEEP)）：模型唯一能补的是**实测进不去的核心**，
    圈外要么已测、要么走得到；在圈外铺场只会把 k 的高估摊成假热。
    """
    support = _support_cells(meas, cell)
    if clear:
        m.extra.clear()
        m.extra_t.clear()
    tw = getattr(m, "now", 0.0) if t is None else t
    corr = corr or {}
    veto = veto or set()
    src = [s for s in (res.get("sources") or [])
           if _source_trusted(s, sigma_max) and _source_agrees(res, s, meas)]
    src = _coalesce(src)
    trusted = {"bg": res.get("bg", BG), "sources": src}
    measured = getattr(m, "measured", ())
    cores = []
    for s in src:
        cx, cy = s["x"], s["y"]
        cores.append((cx, cy, math.sqrt(max(s["k"], 0.0) / KEEP)))
    for c, v in field_grid(trusted, cell=cell).items():
        if support and c not in support: continue
        if c in veto or c in measured: continue
        ccx, ccy = AREA[0] + (c[0] + 0.5) * cell, AREA[1] + (c[1] + 0.5) * cell
        if not any(math.hypot(ccx - cx, ccy - cy) <= rad for cx, cy, rad in cores): continue
        v = min(v * max(1.0, corr.get(c, 1.0)), SAT)
        v = merge_conservative(v * (1.0 + sys), m.floor.get(c))
        # 时间戳跟着「这一轮又被支撑」走，不是跟着「值又涨了」走：值只许涨，所以后面几轮多半不涨；
        # 如果只在涨的时候盖戳，一格会在最后一次上涨后的 TTL 就过期，即使模型一直支持它（10-08 实测 S3）。
        m.extra_t[c] = tw
        if v > m.extra.get(c, 0.0): m.extra[c] = v


def _source_trusted(s, sigma_max=INV_MERGE_SIGMA, min_snr=INV_MERGE_MIN_SNR, min_k=INV_MERGE_MIN_K):
    """该源可信到能拿去挡路/判热吗？四条都要过：

    - 位置 σ 合格（σ 缺一个就不可信，未知 ≠ 0，L02）；
    - 强度显著：k ≥ min_snr·σ_k。σ 只量「位置定得准不准」，不量「这里到底有没有源」——
      S2 种子0 的空场拟合给出 k=0、σ=0.75 m，只按 σ 采信就会把它当强源（10-08 实测）；
    - 强度够大：k ≥ min_k。模型只能补「实测进不去的 keepout 核心」，k<KEEP 的源不构成热点核心，
      并它只赚假热（S3 种子0-2：k=77/33，假热 0→3~5，漏检不降）；
    - σ_k 缺失 = 无法判显著 = 不采信。
    """
    if sigma_max is None: return True
    sx, sy = s.get("sigma_x"), s.get("sigma_y")
    if sx is None or sy is None: return False
    if max(float(sx), float(sy)) > float(sigma_max): return False
    k, sk = s.get("k"), s.get("sigma_k")
    if k is None or sk is None: return False
    return float(k) >= max(float(min_k), float(min_snr) * float(sk))


def _median(xs):
    xs = sorted(xs)
    if not xs: return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def _coalesce(src, r=INV_MERGE_COALESCE_R):
    """相距 < r 的可信源按同一个源处理：位置取先出现的（强源在 fits 里排前面），k 相加。

    为什么：反演会把一个真源拆成两个相邻的（S3 种子0：(17.2,2.8,k=77) + (15.8,3.8,k=33)）。
    两张场分开铺，中间区域被算两遍：实测 47 的地方模型给 600（假热 7 格）。
    合并后按力的线性叠加是同一个总量，只是不再重复算同一段距离。真实双源几何（S3b 两源相距 8 m）不受影响。
    """
    out = []
    for s in src:
        for t in out:
            if math.hypot(s["x"] - t["x"], s["y"] - t["y"]) < r:
                t["k"] = t["k"] + s["k"]
                break
        else:
            out.append({"x": s["x"], "y": s["y"], "k": s["k"]})
    return out


def _source_agrees(res, s, meas, tol=INV_MERGE_AGREE, r=INV_MERGE_AGREE_R, min_n=3):
    """模型在这一源附近被实测否掉了吗？返回 False = 不许用这个源。

    位置 σ 合格只保证「拟合自己认为定得准」，不保证位置对：S3 种子0 有一个 σ=0.86 m 的源，
    偏 1.7 m、k 偏 1.6 倍，按它铺场会把实测 12.5 的格推到 157（假热）。所以再查一次**支撑它的实测**：
    源 3 m 内、非删失读数的中位 log(实测/模型) 若 < −log(tol)，说明这个源在实测面前高估 >tol 倍。
    """
    from invert import model_field
    one = {"bg": res.get("bg", BG), "sources": [s]}
    rel = []
    for row in meas or ():
        if len(row) > 5 and row[5]: continue
        x, y, obs = float(row[1]), float(row[2]), float(row[3])
        if obs <= 0.0: continue
        if math.hypot(x - s["x"], y - s["y"]) > r: continue
        mod = model_field(one, x, y)
        if mod <= 0.0: continue
        rel.append(math.log(obs / mod))
    if len(rel) < min_n: return True          # 没证据就不否决（不许拿「没测到」当「测到低」）
    return _median(rel) >= -math.log(max(tol, 1.0))


def _residual_corr(res, meas, cell=CELL, r=INV_SUPPORT_R, max_factor=INV_MERGE_MAX_FACTOR,
                   veto_factor=INV_MERGE_VETO):
    """10-05：把残差的空间相关修进模型场，只用于抬高（返回 {(i,j): 因子 ≥1}, 耗时 s）。

    残差取对数比 log(实测/模型)：模型低估为正。每格方差 = 相对统计噪声²（泊松 ⊕ 5% 仪器噪声，
    与 10-14 同一口径），同格多条读数按 1/n 平均；删失读数（≥SAT）不带位置信息，先剔掉。
    GMRF 给每格 mean/var，因子 = exp(mean + 2·sd)，夹在 [1, max_factor]；mean ≤ 0 的格（模型没低估）
    因子取 1——平滑会把正值扩散到邻域，负值也扩散，但压低模型不属于本工单的权限。
    只在实测支撑域（INV_SUPPORT_R）里返回，外推区不碰。
    """
    from invert import model_field, model_sigma
    acc = {}
    for row in meas or ():
        if len(row) > 5 and row[5]: continue
        obs = float(row[3]); x, y = float(row[1]), float(row[2])
        tau = float(row[4]) if len(row) > 4 else 1.0
        if obs <= 0.0: continue
        mod = model_field(res, x, y)
        if mod <= 0.0: continue
        k = (int((x - AREA[0]) // cell), int((y - AREA[1]) // cell))
        rel = max(model_sigma(res, x, y, tau) / mod, 0.05)      # 5% 仪器噪声是地板
        a = acc.setdefault(k, [0.0, 0.0, 0])
        a[0] += math.log(obs / mod); a[1] += rel * rel; a[2] += 1
    if len(acc) < 4: return {}, set(), 0.0
    resid = {k: v[0] / v[2] for k, v in acc.items()}
    var = {k: v[1] / v[2] / v[2] for k, v in acc.items()}
    # 平滑域只放实测格的 1 m 邻域：支撑域（3 m）在 120 条测量上会铺到上万格，单次 smooth 2.9 s（实测 33 次 = 94 s/跑）。
    # 修正只可能来自有残差的格，把 1 m 外的格放进域只是花时间，结果在那些格本来就是 1。
    support = _support_cells(meas, cell, 1.0)
    # 先验不许比一次读数更硬：残差若是常数偏移，MAD=0，默认先验 sd 会被压到 1e-3，
    # 平滑就把整片残差缩回 0（实测 factor 1.0029，等于没接）。下限取同格噪声的中位数（≥5%）。
    sd = 1.4826 * _median([abs(v - _median(list(resid.values()))) for v in resid.values()])
    sd = max(sd, _median([math.sqrt(v) for v in var.values()]), 0.05)
    t0 = time.time()
    sm = gmrf.smooth(resid, var, cell=cell, mask=set(resid) | support, prior_sd=sd)
    out = {}; veto = set()
    cap = math.log(max(max_factor, 1.0))
    floor = math.log(max(veto_factor, 1.0))
    for k in support:
        mean = sm["mean"].get(k)
        if mean is None: continue
        if mean <= -floor: veto.add(k); continue      # 模型在这一带被实测否掉：不并（不压已有的值）
        if mean <= 0.0: continue
        sd = math.sqrt(max(sm["var"].get(k) or 0.0, 0.0))
        out[k] = max(1.0, math.exp(min(mean + 2.0 * sd, cap)))
    return out, veto, time.time() - t0




def run(mode, loc, seed=1, tmax=6000, noise="gauss", log=None, real=False, bias=1.0, k=2000.0, ub_stat=None, scenario=None,
        post_t_half=POST_T_HALF, post_n_max=None, post_stale_after=POST_STALE_AFTER):
    random.seed(seed)
    if scenario is None:
        scenario = Scenario("default", [(11.0, 8.2, k, None, None)])   # 原单源默认（向后兼容）
    dev = PDSGO(noise=noise, real=real, bias=bias); lo = Locator(loc); r = Robot(1.0, 0.5)
    guard_on = mode.startswith("guard"); adaptive = mode == "guard_ub_adaptive"
    if adaptive: dev = PDSGO(noise=noise, real=True, bias=bias)        # 1.6 s 刷新 + 保持值，判稳要靠真实帧
    cell = cell_for_sigma(lo.sigma) if adaptive else CELL
    m = RadMap(_radmap_mode(mode), cell=cell, **_radmap_kw(mode, ub_stat, post_t_half, post_n_max, post_stale_after)); dl = DataLog(log) if log else None; g = Guard(guard_on)
    mis = Mission(STOP if guard_on else 1200.0, cell=cell, step_measure=adaptive)
    est = (r.x, r.y); t = 0.0; peak = 0.0; entered = 0.0; val = BG; sus = False; nexts = 0.0; cps = None; t_read = None
    # 10-08：组合模式状态
    inv_on = mode == "guard_bayes"
    meas = []; next_inv = 0.0; inv_ok = inv_fail = 0; inv_s = 0.0; inv_res = None
    inv_hist = []; gmrf_ok = 0; gmrf_s = 0.0; merged = 0; vetoed = 0      # 10-08：逐次反演记录 / GMRF / 并入次数
    model_peak = 0                     # 10-08：模型场同时影响的最大格数（收工时常常已过期撤掉，峰值才说明影响面）
    while t < tmax:
        td = scenario.dose(t, r.x, r.y); peak = max(peak, td)
        if td > SAT: entered += DT
        dev.step(td, DT)
        p = lo.sample(t, r.x, r.y)
        if p:
            est = (p[1], p[2]); m.add_pose(t, *est)
            if dl: dl.pose(t, *est)
        if t >= nexts:
            nexts += 1.0; val, over = dev.sample()
            sus = g.check(val, over, *est)
            cps, win = windows(td, val)
            if dl: dl.read(t, val, over, sus, cps, win, dwell=(t - t_read) if t_read is not None else None)
            t_read = t
            if m.hist:
                px, py = m.pose_at(t - (LAG_COMP if guard_on else 0))
                m.add(px, py, SAT if sus else val, hard=sus, counts=cps, t=t)
                if inv_on and val is not None:
                    meas.append((t, px, py, SAT if sus else val, 1.0, bool(sus)))
                    if t >= next_inv and len(meas) >= INV_MIN_MEAS:
                        next_inv = t + INV_EVERY
                        t_inv = time.time()
                        try:
                            inv_res = invert(meas[-INV_WINDOW:])
                            inv_ok += 1
                        except Exception:
                            inv_fail += 1
                            inv_res = None
                        inv_s += time.time() - t_inv
                        if inv_res is not None:
                            inv_hist.append({"t": round(t, 1), "bg": inv_res.get("bg"),
                                             "sources": [dict(s) for s in (inv_res.get("sources") or [])]})
                            if INV_MERGE:
                                corr, veto, dt_gm = ({}, set(), 0.0)
                                if GM_USE_GMRF:
                                    corr, veto, dt_gm = _residual_corr(inv_res, meas[-INV_WINDOW:], cell)
                                    gmrf_s += dt_gm
                                    if corr or veto: gmrf_ok += 1
                                    vetoed += len(veto)
                                _merge_model(m, inv_res, meas[-INV_WINDOW:], cell,
                                             sigma_max=INV_MERGE_SIGMA, corr=corr, veto=veto, t=t)
                                merged += 1
                                model_peak = max(model_peak, len(m.extra))
                if dl and inv_on:
                    dl.window(t, window_limits(win, 1.0, None, None)["windows"])   # 限值未知（10-06 口径）
        blocked = guard_on and m.keepout(est[0] + 0.5 * math.cos(r.th), est[1] + 0.5 * math.sin(r.th), KEEP,
                                         inflate=2 if cell > CELL else 1, t=t)
        nd = len(mis.dwells)
        tgt, done = mis.update(est, val, sus, blocked, t=t, cps=cps, frame=dev.frame if adaptive else None)
        if dl and len(mis.dwells) > nd: dl.dwell(t, mis.dwells[-1], mis.last_cell)
        if done: break
        if mis.measuring: r.step(0.0, 0.0, DT); t += DT; continue
        dx, dy = tgt[0] - est[0], tgt[1] - est[1]
        err = (math.atan2(dy, dx) - r.th + math.pi) % (2 * math.pi) - math.pi
        v = VMAX * max(0.3, 1 - max(0.0, val - SAFE) / (STOP - SAFE)) if abs(err) < 0.5 else 0.0
        r.step(v, max(-WMAX, min(WMAX, 2 * err)), DT); t += DT
    fs = fh = 0
    if dl: dl.close()
    m.refresh(t)                      # 惰性降权收尾：把每格的值更新到收工时刻（其它模式是空操作）
    for (i, j), v in m.v.items():
        cx, cy = AREA[0] + (i + .5) * m.cell, AREA[1] + (j + .5) * m.cell
        d = scenario.dose(t, cx, cy)
        if d >= KEEP and v < SAFE: fs += 1
        if d < SAFE and v >= KEEP: fh += 1
    dw = sorted(mis.dwells)
    return dict(mode=mode, loc=loc, t=int(t), peak=round(peak), sat_s=round(entered, 1),
                retreats=mis.retreats,
                unreachable=len(mis.unreachable_lanes()),      # 10-12：按车道数，按次数会重复（每条车道可能试两端）
                partial=len(mis.partial_lanes()),               # 10-12：进去过、被堵在中途的车道（不算整条不可达）
                done=len(mis.done_lanes), lanes=len(mis.ys),    # 10-12：走成的车道数 / 车道总数（三条账要和总数对得上）
                unreachable_lanes=sorted(mis.unreachable_lanes()),   # 10-12：哪几条车道两端都过不去（报告里要逐条给真值剂量）
                lane_ys=[round(y, 2) for y in mis.ys],           # 10-12：车道 y 坐标，报告用真值剂量佐证"两端都被挡"
                unreachable_detail=[dict(u) for u in mis.attempts],   # 每次失败的位置/读数/原因（端点被堵 or 路上过不去）
                cells=len(m.v), stale_cells=len(m.stale_cells(t)),   # 10-11：多少格是"未知"而不是"安全"
                false_safe=fs, false_hot=fh,
                inv_calls=inv_ok, inv_fail=inv_fail, inv_s=round(inv_s, 2),
                inv_k=(inv_res["k"] if inv_res else None),
                inv_merged=merged, inv_hist=inv_hist, model_peak=model_peak,   # 10-08：并入次数 / 逐次源估计（按源算检出）/ 模型场最大格数
                gmrf_calls=gmrf_ok, gmrf_s=round(gmrf_s, 2), gmrf_vetoed=vetoed,          # 10-08：GMRF 残差修正调用次数与耗时
                inv_merge=bool(INV_MERGE), inv_sigma_max=INV_MERGE_SIGMA,
                dwell_mean=round(sum(dw) / len(dw), 1) if dw else 0.0,
                dwell_p95=round(dw[int(0.95 * (len(dw) - 1))], 1) if dw else 0.0,
                cells_per_min=round(len(mis.measured) / (t / 60.0), 1) if t > 0 else 0.0), m, scenario

def show(m, scenario):
    c = m.cell; nx, ny = int((AREA[2] - AREA[0]) / c), int((AREA[3] - AREA[1]) / c)
    srcs = set(scenario.source_positions())
    for j in range(ny - 1, -1, -1):
        row = ""
        for i in range(nx):
            v = m.v.get((i, j))
            cx, cy = AREA[0] + (i + .5) * c, AREA[1] + (j + .5) * c
            if any(abs(cx - sx) < c / 2 and abs(cy - sy) < c / 2 for sx, sy in srcs): row += "*"
            elif v is None: row += " "
            else: row += "." if v < SAFE else ":" if v < KEEP else "+" if v < 300 else "#"
        print(row)

if __name__ == "__main__":
    loc = sys.argv[1] if len(sys.argv) > 1 else "rtk"
    noise = sys.argv[2] if len(sys.argv) > 2 else "gauss"
    for mode in ("naive", "guard", "guard_ub", "guard_ub_adaptive"):
        res, m, scn = run(mode, loc, noise=noise); print(res); show(m, scn)
