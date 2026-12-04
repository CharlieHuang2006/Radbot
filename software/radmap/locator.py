"""定位噪声模型：RTK σ≈2cm / 普通 GPS σ≈3m。真机时换成 UDP 收包。"""
import random
PRESETS = {"rtk": 0.02, "gps": 3.0}

class Locator:
    def __init__(s, mode="rtk", rate=5.0):
        s.sig = PRESETS[mode]; s.sigma = s.sig; s.per = 1.0 / rate; s.t_last = -1e9
    def sample(s, t, x, y):
        if t - s.t_last < s.per: return None
        s.t_last = t
        return (t, x + random.gauss(0, s.sig), y + random.gauss(0, s.sig))
