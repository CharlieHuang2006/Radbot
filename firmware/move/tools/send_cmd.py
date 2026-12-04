#!/usr/bin/env python3
"""向 MOVE 板串口发一条固件命令，读回响应（打开串口会让板子重启，先等 4 秒）。

用法:
  /usr/bin/python3 send_cmd.py <port> <命令...>
  例: /usr/bin/python3 send_cmd.py /dev/cu.usbmodemXXXX bootlock 0
"""
import glob
import sys
import time

import serial


def main(argv):
    port = argv[1] if len(argv) > 1 else None
    cmd = " ".join(argv[2:]) if len(argv) > 2 else ""
    if not port:
        ports = sorted(glob.glob("/dev/cu.usbmodem*"))
        if len(ports) == 1:
            port = ports[0]
    if not port or not cmd:
        print("用法: send_cmd.py <port> <命令...>", file=sys.stderr)
        return 2

    print("# 串口 %s @115200（打开会让板子重启，先等 4 秒）" % port)
    ser = serial.Serial(port, 115200, timeout=1.0)
    time.sleep(4.0)
    ser.reset_input_buffer()
    print("# 发送: %s" % cmd)
    ser.write((cmd + "\r\n").encode())

    out = b""
    deadline = time.time() + 2.5
    while time.time() < deadline:
        n = ser.in_waiting
        if n:
            chunk = ser.read(n)
            out += chunk
            print(chunk.decode("utf-8", "replace"), end="", flush=True)
        else:
            time.sleep(0.05)
    ser.close()
    print("")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
