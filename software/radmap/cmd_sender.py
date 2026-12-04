"""向 N8R8 发签名运动指令（协议见 esp32/quad_n8r8/mod_cmd_udp.h）。
用法: python3 cmd_sender.py keygen            # 生成 64 位十六进制密钥，存 ~/.radmap_cmdkey
      python3 cmd_sender.py <ip> <v> <w> [秒]   # 以 10Hz 持续发 v,w（-1..1），默认 2 秒，结束后自动发 0 0
库用法: CmdSender(ip).send(v, w)；CmdSender(ip).intent("arm", "stow") —— 命名意图（crab/arm/tool），不传关节角。
"""
import hashlib, hmac, os, secrets, socket, sys, time
KEYFILE = os.path.expanduser("~/.radmap_cmdkey")
ARM_POSES = ("stow", "look", "reach", "press")      # 臂只认命名姿态（RADBOT_V5 §4.4）
TOOL_ACTS = ("grip", "release", "mark")
CRAB_DIRS = ("left", "right")
INTENTS = {"crab": CRAB_DIRS, "arm": ARM_POSES, "tool": TOOL_ACTS}

class CmdSender:
    def __init__(s, ip, port=9100):
        s.addr = (ip, port); s.id = secrets.token_hex(4); s.seq = 0
        s.key = bytes.fromhex(open(KEYFILE).read().strip())
        s.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    def _send_body(s, body):
        s.seq += 1; epoch = int(time.time())
        sig = hmac.new(s.key, f"{s.id}.{s.seq}.{epoch}.{body}".encode(), hashlib.sha256).hexdigest()
        s.sock.sendto(f"RGCMD1 {s.id} {s.seq} {epoch} {sig}\n{body}".encode(), s.addr)
    def send(s, v, w):
        s._send_body(f"{v:.3f} {w:.3f}")
    def intent(s, name, arg):
        """发命名意图；非法组合抛 ValueError 且不发包。返回已发送的 body。"""
        if name not in INTENTS or arg not in INTENTS[name]:
            raise ValueError(f"非法意图 {name!r} {arg!r}；可用 {INTENTS}")
        body = f"{name} {arg}"; s._send_body(body); return body.encode()
    def query(s, timeout=1.0):
        """问机器人状态（签名请求，签名回复）。成功返回 dict，失败返回 None。回复必须验签且 epoch 在 10 秒内。"""
        import json
        s.sock.settimeout(timeout)
        try:
            s._send_body("status")
            while True:
                data, _ = s.sock.recvfrom(1500)
                head, _, js = data.partition(b"\n")
                parts = head.split()
                if len(parts) != 2 or parts[0] != b"RGTLM1": continue
                want = hmac.new(s.key, b"tlm." + js, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(want, parts[1].decode()): continue
                d = json.loads(js)
                if abs(time.time() - d.get("epoch", 0)) > 10: continue
                return d
        except (socket.timeout, OSError, ValueError):
            return None

if __name__ == "__main__":
    if sys.argv[1] == "keygen":
        if os.path.exists(KEYFILE): sys.exit(f"{KEYFILE} 已存在，不覆盖")
        k = secrets.token_hex(32); open(KEYFILE, "w").write(k + "\n"); os.chmod(KEYFILE, 0o600)
        print(f"密钥已存 {KEYFILE}（权限 600）。在 N8R8 串口执行: cmdkey {k}")
    else:
        c = CmdSender(sys.argv[1]); v, w = float(sys.argv[2]), float(sys.argv[3])
        end = time.time() + (float(sys.argv[4]) if len(sys.argv) > 4 else 2.0)
        while time.time() < end: c.send(v, w); time.sleep(0.1)
        c.send(0, 0)
