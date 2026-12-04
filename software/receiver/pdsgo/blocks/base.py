"""积木的基类和共享上下文。所有积木只通过消息和 ctx 打交道，互相不直接调用"""
import sys


class Ctx:
    """共享上下文：只放大家都可能要读的东西"""

    def __init__(self, source=None):
        self.source = source           # 数据源（积木可以读 source.dropped 看丢包统计）

    @staticmethod
    def log(msg):
        print(f"# {msg}", file=sys.stderr, flush=True)


class Block:
    name = "block"
    help = ""

    def __init__(self, arg, ctx):
        self.arg = arg
        self.ctx = ctx

    def handle(self, msg):
        pass

    def tick(self, now):
        return []

    def close(self):
        pass
