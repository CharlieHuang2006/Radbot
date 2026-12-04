"""forward 积木：把每条消息转发到本机的 UDP 端口（给机器人程序用）。只允许本机地址，不往局域网里发"""
import ipaddress
import json
import socket

from .base import Block


class Forward(Block):
    name = "forward"
    help = "forward:[127.0.0.1:]端口  每条消息转发到本机 UDP（只允许本机）"

    def __init__(self, arg, ctx):
        super().__init__(arg, ctx)
        if not arg:
            raise ValueError("forward 积木要写端口，比如 --block forward:9871")
        host, _, port = arg.rpartition(":")
        host = host or "127.0.0.1"
        if not ipaddress.ip_address(socket.gethostbyname(host)).is_loopback:
            raise ValueError("forward 只允许转发到本机（127.0.0.1）")
        self.addr = (host, int(port))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def handle(self, msg):
        self.sock.sendto(json.dumps(msg, ensure_ascii=False).encode("utf-8"), self.addr)

    def close(self):
        self.sock.close()
