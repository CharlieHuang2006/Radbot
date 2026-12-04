"""饱和/疑似饱和检测。输出 suspect=True 时，地图格子按 SAT 上限写入。"""
import math
from config import SAT

class Guard:
    def __init__(s, enabled=True):
        s.on = enabled; s.prev = []   # (val,x,y)
    def check(s, val, over, x, y):
        if not s.on: return False
        sus = bool(over)                                      # 设备状态位（硬禁区）
        for pv, px, py in s.prev[-5:]:                        # 物理规则
            if pv > 300 and val < 0.5 * pv and math.hypot(x - px, y - py) < 0.5:
                sus = True
        if val > 0.8 * SAT: sus = True
        s.prev.append((val, x, y)); s.prev = s.prev[-8:]
        return sus
