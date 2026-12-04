"""数据源积木：在 UDP 上收包，先查来源 IP，再交给协议积木验签。产出消息，丢弃的包只计数"""
import ipaddress
import socket
from datetime import datetime

from .protocol import MAX_PACKET


class UdpSource:
    def __init__(self, bind, port, verifier, allow=None):
        self.verifier = verifier
        self.allow = [ipaddress.ip_network(x, strict=False) for x in (allow or [])]
        self.dropped = {}
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((bind, port))
        self.sock.settimeout(0.5)

    def describe(self):
        return ", ".join(map(str, self.allow)) if self.allow else "不限 IP（只验签名）"

    def _drop(self, why):
        self.dropped[why] = self.dropped.get(why, 0) + 1

    def receive(self):
        """最多等 0.5 秒，返回一条通过校验的消息，或 None"""
        try:
            data, (src, _) = self.sock.recvfrom(MAX_PACKET + 1)
        except socket.timeout:
            return None
        if self.allow and not any(ipaddress.ip_address(src) in n for n in self.allow):
            self._drop("ip_not_allowed")
            return None
        obj, why = self.verifier.verify(data)
        if why:
            self._drop(why)
            return None
        obj.setdefault("time", datetime.now().isoformat(timespec="milliseconds"))
        obj["src"] = src
        return obj
