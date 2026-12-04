"""
积木登记表。加一块积木：在本目录新建文件，写一个继承 Block 的类，再在下面加一行。
启动时用 --block 名字[:参数] 把需要的积木堆起来，顺序就是消息分发的顺序。
"""
from .csvlog import CsvLog
from .forward import Forward
from .linkwatch import LinkWatch
from .stdout import Stdout
from .web import Web

REGISTRY = {
    "stdout": Stdout,          # 打印到终端
    "linkwatch": LinkWatch,    # 断线检测，广播 link_lost
    "csv": CsvLog,             # 写 CSV
    "forward": Forward,        # 转发给本机程序
    "web": Web,                # 网页界面
}


def build(spec, ctx):
    """'web:8090' -> Web('8090', ctx)"""
    name, _, arg = spec.partition(":")
    if name not in REGISTRY:
        raise ValueError(f"没有叫 {name!r} 的积木，可用: {', '.join(REGISTRY)}")
    return REGISTRY[name](arg or None, ctx)
