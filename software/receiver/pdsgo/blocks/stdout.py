"""stdout 积木：每条消息打印成一行 JSON。参数 readings = 只打印读数（不打印 info/usbdiag/log）"""
import json

from .base import Block


class Stdout(Block):
    name = "stdout"
    help = "stdout[:readings]  每条消息打印一行 JSON；readings = 只打印读数"

    def handle(self, msg):
        if self.arg == "readings" and "ok" not in msg:
            return
        print(json.dumps(msg, ensure_ascii=False), flush=True)
