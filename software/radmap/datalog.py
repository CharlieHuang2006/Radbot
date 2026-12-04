"""原始数据日志（jsonl）：pose / read / arm 三类记录，可离线回放重建地图。真机同格式。
read 可带 dwell（距上一帧 s），回放时作 tau 并按 cps·tau 累计计数；dwell 记录 = 走-停-测一格停留结束；arm 记臂的命名姿态与工具，回放归到当时所在格。"""
import json
from gridmap import RadMap
from config import LAG_COMP

class DataLog:
    def __init__(s, path): s.f = open(path, "w")
    def pose(s, t, x, y): s.f.write(json.dumps({"k": "pose", "t": round(t, 2), "x": round(x, 3), "y": round(y, 3)}) + "\n")
    def read(s, t, val, over, sus, cps=None, win=None, dwell=None):
        r = {"k": "read", "t": round(t, 2), "usvh": round(val, 3), "over": bool(over), "sus": bool(sus)}
        if dwell is not None: r["dwell"] = round(dwell, 2)
        if cps is not None: r["cps"] = round(cps, 2)
        if win is not None: r["win"] = [round(w, 2) for w in win]   # PDS-GO 5 个能量窗 cps，低→高
        s.f.write(json.dumps(r) + "\n")
    def arm(s, t, pose, tool=None):
        s.f.write(json.dumps({"k": "arm", "t": round(t, 2), "pose": pose, "tool": tool}) + "\n")
    def dwell(s, t, secs, cell):
        s.f.write(json.dumps({"k": "dwell", "t": round(t, 2), "s": round(secs, 2), "x": cell[0], "y": cell[1]}) + "\n")
    def window(s, t, per_window):
        """五窗判定（10-08）：[cps, l_c, exceeds]×5。l_c/exceeds 为 null = 限值未知（10-06 口径），不是 0。"""
        rows = []
        for w in per_window:
            lc = w["l_c"] if isinstance(w["l_c"], float) else None
            c = w["cps"] if isinstance(w["cps"], float) else None
            rows.append([None if c is None else round(c, 1), None if lc is None else round(lc, 2), w["exceeds"]])
        s.f.write(json.dumps({"k": "win", "t": round(t, 2), "w": rows}) + "\n")

    def close(s): s.f.close()

def replay(path, mode="ub", lag_comp=LAG_COMP):
    from config import SAT
    m = RadMap(mode); m.spec = {}   # spec[cell] = [5 个窗累计计数, 总停留 s]
    m.arm_cells = {}                 # arm_cells[cell] = [(pose, tool), ...]
    m.dwells = []                    # 走-停-测每格实际停留 s（dwell 记录）
    for line in open(path):
        r = json.loads(line)
        if r["k"] == "pose": m.add_pose(r["t"], r["x"], r["y"])
        elif r["k"] == "arm":
            if m.hist:
                px, py = m.pose_at(r["t"])
                m.arm_cells.setdefault(m.key(px, py), []).append((r["pose"], r.get("tool")))
        elif r["k"] == "dwell": m.dwells.append(r["s"])
        elif m.hist:
            px, py = m.pose_at(r["t"] - lag_comp); tau = r.get("dwell", 1.0); cps = r.get("cps")
            m.add(px, py, SAT if r["sus"] else r["usvh"], tau=tau, hard=r["sus"], counts=None if cps is None else cps * tau)
            if r.get("win") and not r["over"]:
                a = m.spec.setdefault(m.key(px, py), [[0.0] * 5, 0.0])
                a[0] = [u + v for u, v in zip(a[0], r["win"])]; a[1] += 1.0
    return m

def hardness(win):
    """谱硬度 = 高能两窗 / 总计数（0~1）。越高=能量越硬；各窗边界以手册为准，此处按序号粗分。"""
    t = sum(win); return (win[3] + win[4]) / t if t > 0 else None
