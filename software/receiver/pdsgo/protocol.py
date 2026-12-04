"""
协议积木：校验 ESP32 签名包，防重放。不碰网络、不碰输出，只做"字节 → 消息 或 丢弃原因"。

包格式（固件 1.2 起）:  PDSGO1 <boot> <seq> <epoch> <sig>\\n<JSON 行>
    sig = HMAC-SHA256(key, "<boot>.<seq>.<epoch>." + JSON 行)，epoch 是 ESP32 用 NTP 对过的 Unix 秒
"""
import hashlib
import hmac
import json
import os
import re
import time

from .keys import CONF_DIR

STATE_FILE = os.path.join(CONF_DIR, "receiver_state.json")
MAX_PACKET = 2048
HEADER_RE = re.compile(rb"^PDSGO1 ([0-9a-f]{8}) ([0-9]{1,10}) ([0-9]{1,10}) ([0-9a-f]{64})\n")


class ReplayGuard:
    """记住当前 boot 的最大 seq，以及以前用过的 boot（存到文件，重启接收程序也不会被重放骗过）"""

    def __init__(self, path=STATE_FILE):
        self.path = path
        self.current = {}
        self.retired = set()
        try:
            st = json.load(open(path))
            self.current = {k: int(v) for k, v in st.get("current", {}).items()}
            self.retired = set(st.get("retired", []))
        except (OSError, ValueError):
            pass
        self._saved_at = 0.0

    def check(self, boot, seq):
        if boot in self.retired:
            return "replay_old_boot"
        last = self.current.get(boot)
        if last is not None and seq <= last:
            return "replay_seq"
        if last is None and self.current:              # 换了新 boot（ESP32 重启了）：旧的全部作废
            self.retired.update(self.current)
            self.current = {}
            if len(self.retired) > 5000:
                self.retired = set(sorted(self.retired)[-5000:])
        self.current[boot] = seq
        return None

    def save(self, force=False):
        now = time.time()
        if not force and now - self._saved_at < 5:
            return
        self._saved_at = now
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"current": self.current, "retired": sorted(self.retired)}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


class Verifier:
    def __init__(self, key, guard, max_skew=60.0, allow_unsynced=False):
        self.key = key
        self.guard = guard
        self.max_skew = max_skew
        self.allow_unsynced = allow_unsynced

    def verify(self, data):
        """返回 (消息 dict, None) 或 (None, 丢弃原因)"""
        if len(data) > MAX_PACKET:
            return None, "too_big"
        m = HEADER_RE.match(data)
        if not m:
            return None, "bad_format"
        boot, seq, epoch, sig = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
        body = data[m.end():]
        signed = boot + b"." + str(seq).encode() + b"." + str(epoch).encode() + b"." + body
        want = hmac.new(self.key, signed, hashlib.sha256).hexdigest().encode()
        if not hmac.compare_digest(want, sig):
            return None, "bad_signature"
        if epoch == 0:
            if not self.allow_unsynced:
                return None, "esp32_clock_not_synced"
        elif abs(time.time() - epoch) > self.max_skew:
            return None, "stale_or_clock_skew"
        why = self.guard.check(boot.decode(), seq)     # 签名和时间都对了才动防重放状态
        if why:
            return None, why
        try:
            obj = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, "bad_json"
        if not isinstance(obj, dict):
            return None, "bad_json"
        self.guard.save()
        return obj, None
