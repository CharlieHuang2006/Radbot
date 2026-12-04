"""机器人控制和监测面板（Mac 本机，只监听 127.0.0.1）。
读数来自 pdsgo_receiver 面板（8090 的 /api/state），指令走签名 UDP（../cmd_sender.py）。
Mac 端保险：读数 ≥ STOP 或数据超过 5 秒没更新 → 拒绝前进（v>0），后退和转向照常；按住才动，松开 0.4 秒内停。
用法: python3 robot_panel.py [--robot 192.0.2.13] [--port 8095]
"""
import argparse, json, os, sys, threading, time, urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cmd_sender import CmdSender

STOP = 200.0                      # µSv/h，和 config.py / 固件一致
VMAX, WMAX = 0.5, 0.6             # 面板限速（归一化）
SRC = "http://127.0.0.1:8090/api/state"
state = {"robot": None, "robot_t": 0.0, "v": 0.0, "w": 0.0, "t": 0.0, "sent": 0, "blocked": "", "reading": None, "age": None, "ok": False}
lock = threading.Lock()
hist = deque(maxlen=1800)         # (unix 秒, µSv/h)，最近 30 分钟，每秒一点

def poll_reading():
    while True:
        try:
            d = json.load(urllib.request.urlopen(SRC, timeout=2))
            r = d.get("latest") or {}
            with lock:
                state["reading"] = r.get("dose_rate_uSv_h"); state["age"] = d.get("age"); state["ok"] = bool(r.get("ok"))
                if state["ok"] and (d.get("age") or 0) < 5 and state["reading"] is not None: hist.append((round(time.time(), 1), state["reading"]))
        except Exception:
            with lock: state["ok"] = False; state["age"] = None
        time.sleep(1)

def poll_robot(robot):
    q = CmdSender(robot)
    while True:
        try: d = q.query(1.0)
        except Exception: d = None
        with lock:
            if d: state["robot"], state["robot_t"] = d, time.time()
        time.sleep(1)

def sender_loop(robot):
    c = CmdSender(robot)
    while True:
        with lock:
            fresh = time.time() - state["t"] < 0.4
            v, w = (state["v"], state["w"]) if fresh else (0.0, 0.0)
            reading, age, ok = state["reading"], state["age"], state["ok"]
            unsafe = (not ok) or age is None or age > 5 or reading is None or reading >= STOP
            state["blocked"] = ""
            if unsafe and v > 0:
                v = 0.0; state["blocked"] = "读数超限或数据中断，已禁止前进"
        try:
            if fresh or state["sent"] % 10 == 0: c.send(v, w)   # 空闲时也每秒发一个 0，保持链路在线
        except OSError:
            pass                                              # 机器人重启或网络瞬断：丢这一包，线程别退出
        state["sent"] += 1
        time.sleep(0.1)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body, ctype="application/json"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/api/status":
            with lock:
                rob = state["robot"] if time.time() - state["robot_t"] < 4 else None      # 4 秒没回复算离线
                self._send(200, json.dumps({k: state[k] for k in ("v", "w", "reading", "age", "ok", "blocked")} | {"stop": STOP, "robot": rob}))
        elif self.path == "/api/history":
            with lock: self._send(200, json.dumps({"points": list(hist), "stop": STOP}))
        elif self.path in ("/cam", "/cam.html"):
            self._send(200, open(os.path.join(os.path.dirname(__file__), "cam.html"), "rb").read(), "text/html; charset=utf-8")
        elif self.path in ("/dose", "/dose.html"):
            self._send(200, open(os.path.join(os.path.dirname(__file__), "dose.html"), "rb").read(), "text/html; charset=utf-8")
        elif self.path in ("/", "/index.html"):
            self._send(200, open(os.path.join(os.path.dirname(__file__), "panel.html"), "rb").read(), "text/html; charset=utf-8")
        else: self._send(404, "not found")
    def do_POST(self):
        if self.path != "/api/drive": return self._send(404, "not found")
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"): return self._send(403, "bad host")
        try: d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except Exception: return self._send(400, "bad json")
        v = max(-VMAX, min(VMAX, float(d.get("v", 0)))); w = max(-WMAX, min(WMAX, float(d.get("w", 0))))
        with lock: state["v"], state["w"], state["t"] = v, w, time.time()
        self._send(200, "{}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--robot", default="192.0.2.13"); ap.add_argument("--port", type=int, default=8095)
    a = ap.parse_args()
    threading.Thread(target=poll_reading, daemon=True).start()
    threading.Thread(target=sender_loop, args=(a.robot,), daemon=True).start()
    threading.Thread(target=poll_robot, args=(a.robot,), daemon=True).start()
    print(f"面板 http://127.0.0.1:{a.port}  机器人 {a.robot}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
