"""四足粗略运动学：独立运动学（单点），步态由 N8R8 固件实现。"""
import math
class Robot:
    def __init__(s, x, y): s.x, s.y, s.th = x, y, 0.0
    def step(s, v, w, dt):
        s.th += w * dt
        s.x += v * math.cos(s.th) * dt
        s.y += v * math.sin(s.th) * dt
