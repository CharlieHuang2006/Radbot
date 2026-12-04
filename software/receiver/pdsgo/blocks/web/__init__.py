"""
web 积木：本机网页界面（只用标准库）。参数是端口，比如 --block web:8090

只监听 127.0.0.1，并且检查 Host 头（防 DNS 重绑定），局域网里别的设备看不到。
  GET /            界面（dashboard.html）
  GET /api/state   最新读数、最近 10 分钟历史、设备信息、USB 诊断、事件
页面每秒拉一次 /api/state，不加载任何外部资源。
"""
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..base import Block

HTML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
HISTORY_SECONDS = 600
INFO_FILE = os.path.expanduser("~/.config/pdsgo/last_info.json")   # 探测仪信息只在接上时发，存一份，重启界面后还能显示


class WebState:
    def __init__(self, stale):
        self.lock = threading.Lock()
        self.stale = stale
        self.latest = None            # 最近一条有效读数（ok=true）
        self.latest_any = None        # 最近一条读数（包括 ok=false）
        self.last_ok_wall = None
        self.history = deque()        # (epoch 秒, 剂量率, 本底, cps)
        self.info = None
        self.usbdiag = None
        self.events = deque(maxlen=40)
        self.recent = deque(maxlen=20)
        self.dropped_source = None    # 数据源（读它的丢包统计）
        self.started = time.time()
        try:
            self.info = json.load(open(INFO_FILE, encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def update(self, obj):
        now = time.time()
        with self.lock:
            if "info" in obj:
                self.info = obj["info"]
                self.info["_time"] = obj.get("time")
                try:
                    tmp = INFO_FILE + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(self.info, f, ensure_ascii=False)
                    os.chmod(tmp, 0o600)
                    os.replace(tmp, INFO_FILE)
                except OSError:
                    pass
            elif "usbdiag" in obj:
                self.usbdiag = obj["usbdiag"]
                self.usbdiag["_time"] = obj.get("time")
            elif "log" in obj:
                self.events.appendleft({"time": obj.get("time"), "kind": "log", "text": obj["log"]})
            elif "ok" in obj:
                self.latest_any = obj
                if obj.get("ok"):
                    self.latest = obj
                    self.last_ok_wall = now
                    self.history.append((now, obj.get("dose_rate_uSv_h"), obj.get("background_uSv_h"), obj.get("cps")))
                    self.recent.appendleft(obj)
                else:
                    err = obj.get("error", "")
                    if not self.events or self.events[0].get("text") != err:
                        self.events.appendleft({"time": obj.get("time"), "kind": "error", "text": err})
            while self.history and now - self.history[0][0] > HISTORY_SECONDS:
                self.history.popleft()

    def snapshot(self):
        now = time.time()
        with self.lock:
            age = None if self.last_ok_wall is None else round(now - self.last_ok_wall, 1)
            return {
                "now": now,
                "stale_after": self.stale,
                "age": age,
                "latest": self.latest,
                "latest_any": self.latest_any,
                "history": [[round(t, 2), d, b, c] for t, d, b, c in self.history],
                "info": self.info,
                "usbdiag": self.usbdiag,
                "events": list(self.events),
                "recent": list(self.recent),
                "dropped": dict(self.dropped_source.dropped) if self.dropped_source else {},
            }


def serve(state, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    html = open(HTML_FILE, "rb").read()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, ctype, body):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
                             "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, "text/plain; charset=utf-8", b"forbidden")
                return
            if self.path in ("/", "/index.html"):
                self._send(200, "text/html; charset=utf-8", html)
            elif self.path == "/api/state":
                body = json.dumps(state.snapshot(), ensure_ascii=False).encode("utf-8")
                self._send(200, "application/json; charset=utf-8", body)
            else:
                self._send(404, "text/plain; charset=utf-8", b"not found")

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Web(Block):
    name = "web"
    help = "web[:端口]  本机网页界面 http://127.0.0.1:端口（默认 8090，只对本机开放）"

    def __init__(self, arg, ctx):
        super().__init__(arg, ctx)
        self.port = int(arg) if arg else 8090
        self.state = WebState(stale=5.0)
        self.state.dropped_source = ctx.source
        self.httpd = serve(self.state, self.port)
        ctx.log(f"网页界面: http://127.0.0.1:{self.port}")

    def handle(self, msg):
        self.state.update(msg)

    def close(self):
        self.httpd.shutdown()
