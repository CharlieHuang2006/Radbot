"""
linkwatch 积木：超过 N 秒（参数，默认 5）没有有效读数，每 3 秒广播一条
{"ok": false, "error": "link_lost: …"}。没有数据 ≠ 没有辐射，断线必须说出来。
"""
import time
from datetime import datetime

from .base import Block


class LinkWatch(Block):
    name = "linkwatch"
    help = "linkwatch[:秒]  超过这么多秒没有有效读数就广播 link_lost（默认 5）"

    def __init__(self, arg, ctx):
        super().__init__(arg, ctx)
        self.stale = float(arg) if arg else 5.0
        self.last_ok = time.monotonic()
        self.last_alarm = 0.0

    def handle(self, msg):
        if msg.get("ok") is True:
            self.last_ok = time.monotonic()

    def tick(self, now):
        t = time.monotonic()
        if t - self.last_ok > self.stale and t - self.last_alarm >= 3:
            self.last_alarm = t
            return [{"time": datetime.now().isoformat(timespec="milliseconds"), "ok": False,
                     "error": f"link_lost: {self.stale:g} 秒没收到 ESP32 的有效读数"}]
        return []
