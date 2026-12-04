#!/usr/bin/env python3
"""
pdsgo_receiver.py — 接收 ESP32 签名过的 PDS-GO 读数，把需要的积木堆起来

结构见 pdsgo/__init__.py：数据源（UDP + 验签）→ 一串积木（每块收到同一条消息）。

用法:
  python3 pdsgo_receiver.py --genkey                        # 生成密钥
  python3 pdsgo_receiver.py --send-key /dev/cu.usbmodemXXX  # 经 USB 串口线把密钥写进 ESP32
  python3 pdsgo_receiver.py --list-blocks                   # 列出所有积木
  python3 pdsgo_receiver.py --bind 192.0.2.5 --allow-ip 192.0.2.8 \\
          --block linkwatch:5 --block stdout --block web:8090 --block csv:dose.csv
不写 --block 时默认 linkwatch:5 + stdout。
旧参数仍可用：--web 端口 / --csv 文件 / --forward 地址 / --stale 秒，等于对应的积木。
"""
import argparse
import signal
import sys
import time

from pdsgo import keys
from pdsgo.blocks import REGISTRY, build
from pdsgo.blocks.base import Ctx
from pdsgo.protocol import ReplayGuard, Verifier
from pdsgo.source_udp import UdpSource


def main():
    ap = argparse.ArgumentParser(description="接收 ESP32 签名过的 PDS-GO 读数（积木式）")
    ap.add_argument("--genkey", action="store_true", help="生成密钥")
    ap.add_argument("--force", action="store_true", help="和 --genkey 一起用：覆盖已有密钥")
    ap.add_argument("--send-key", metavar="SERIAL_PORT", help="经 USB 串口线把密钥写进 ESP32")
    ap.add_argument("--fingerprint", action="store_true", help="显示本机密钥指纹")
    ap.add_argument("--list-blocks", action="store_true", help="列出所有积木")
    ap.add_argument("--bind", default="0.0.0.0", help="监听地址，建议填本机局域网 IP")
    ap.add_argument("--port", type=int, default=9870)
    ap.add_argument("--allow-ip", action="append", metavar="IP", help="只收这个 IP（或网段）的包，可以写多个")
    ap.add_argument("--max-skew", type=float, default=60.0, help="包里的时间和本机最多差多少秒")
    ap.add_argument("--allow-unsynced", action="store_true",
                    help="也收 ESP32 没对时的包（家里没外网时用；这时只防伪造，不防录下来的旧包重放）")
    ap.add_argument("--block", action="append", metavar="名字[:参数]", help="要堆上的积木，可以写多个，见 --list-blocks")
    ap.add_argument("--stale", type=float, help="（旧参数）= --block linkwatch:秒")
    ap.add_argument("--web", type=int, metavar="PORT", help="（旧参数）= --block web:端口")
    ap.add_argument("--csv", metavar="FILE", help="（旧参数）= --block csv:文件")
    ap.add_argument("--forward", metavar="HOST:PORT", help="（旧参数）= --block forward:地址")
    a = ap.parse_args()

    if a.genkey:
        return keys.genkey(a.force)
    if a.fingerprint:
        return keys.log(f"本机密钥指纹 {keys.fingerprint(keys.load_key())}")
    if a.send_key:
        return keys.send_key(a.send_key)
    if a.list_blocks:
        for cls in REGISTRY.values():
            print(f"  {cls.help}")
        return

    specs = list(a.block or [])
    if a.stale is not None:
        specs.insert(0, f"linkwatch:{a.stale:g}")
    if a.web:
        specs.append(f"web:{a.web}")
    if a.csv:
        specs.append(f"csv:{a.csv}")
    if a.forward:
        specs.append(f"forward:{a.forward}")
    if not specs:
        specs = ["linkwatch:5", "stdout"]
    if not any(s.split(":")[0] == "linkwatch" for s in specs):
        specs.insert(0, "linkwatch:5")                 # 断线检测必须有：没有数据 ≠ 没有辐射
    if not any(s.split(":")[0] == "stdout" for s in specs) and a.block is None:
        specs.append("stdout")                         # 只用旧参数时保持原来的行为：照样打印到终端

    key = keys.load_key()
    verifier = Verifier(key, ReplayGuard(), a.max_skew, a.allow_unsynced)
    source = UdpSource(a.bind, a.port, verifier, a.allow_ip)
    ctx = Ctx(source)
    try:
        blocks = [build(s, ctx) for s in specs]
    except ValueError as e:
        sys.exit(str(e))
    ctx.log(f"监听 UDP {a.bind}:{a.port}，密钥指纹 {keys.fingerprint(key)}，允许来源 {source.describe()}")
    ctx.log("积木: " + " → ".join(specs))
    if not a.allow_ip:
        ctx.log("建议加 --allow-ip <ESP32 的 IP>，并在路由器里给 ESP32 固定 IP")
    if a.allow_unsynced:
        ctx.log("注意: --allow-unsynced 打开了，没对时的包也收，录下来的旧包可能被重放")

    def dispatch(msg):
        for b in blocks:
            try:
                b.handle(msg)
            except Exception as e:                    # 一块积木出错不拖垮其他积木
                ctx.log(f"积木 {b.name} 处理消息出错: {e!r}")

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))     # 被 kill / launchd 停掉时也走 finally
    last_report = time.monotonic()
    try:
        while True:
            msg = source.receive()
            if msg is not None:
                dispatch(msg)
            now = time.monotonic()
            for b in blocks:
                for m in b.tick(now) or []:
                    dispatch(m)
            if now - last_report >= 60 and source.dropped:
                ctx.log("最近 60 秒丢弃的包: " + ", ".join(f"{k}={v}" for k, v in sorted(source.dropped.items())))
                source.dropped.clear()
                last_report = now
    except KeyboardInterrupt:
        pass
    finally:
        verifier.guard.save(force=True)
        for b in blocks:
            try:
                b.close()
            except Exception:
                pass
        if source.dropped:
            ctx.log("退出前丢弃的包: " + ", ".join(f"{k}={v}" for k, v in sorted(source.dropped.items())))


if __name__ == "__main__":
    main()
