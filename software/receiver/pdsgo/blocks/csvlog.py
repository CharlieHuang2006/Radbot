"""csv 积木：读数（包括 ok=false）追加写入 CSV。参数是文件路径"""
import csv
import os

from .base import Block

COLS = ["time", "ok", "dose_rate_uSv_h", "dose_rate_uR_h", "background_uSv_h", "cps",
        "w1", "w2", "w3", "w4", "w5", "dose_uSv", "status", "alarms", "faults",
        "over_threshold", "error", "uptime_ms", "src"]


class CsvLog(Block):
    name = "csv"
    help = "csv:文件路径  读数追加写入 CSV"

    def __init__(self, arg, ctx):
        super().__init__(arg, ctx)
        if not arg:
            raise ValueError("csv 积木要写文件路径，比如 --block csv:dose.csv")
        new = not (os.path.exists(arg) and os.path.getsize(arg) > 0)
        self.f = open(arg, "a", newline="", encoding="utf-8")
        self.w = csv.DictWriter(self.f, fieldnames=COLS, extrasaction="ignore")
        if new:
            self.w.writeheader()

    def handle(self, msg):
        if "ok" not in msg:                            # 只记读数，不记 info / usbdiag / log
            return
        row = dict(msg)
        for i, v in enumerate(msg.get("window_cps") or []):
            row[f"w{i + 1}"] = v
        row["alarms"] = "|".join(map(str, msg.get("alarms", [])))
        row["faults"] = "|".join(map(str, msg.get("faults", [])))
        self.w.writerow(row)
        self.f.flush()

    def close(self):
        self.f.close()
