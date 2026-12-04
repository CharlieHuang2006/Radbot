"""
pdsgo — 电脑端接收 ESP32 读数的积木包

整体是一条流水线：

    数据源（source_udp）──消息──> 积木 1 ──> 积木 2 ──> …（每块都收到同一条消息）

消息（所有积木之间唯一的约定，都是 dict）:
    读数        {"ok": true, "dose_rate_uSv_h": …, …}   字段同 pdsgo.py read；ok=false 时带 "error"
    设备信息    {"info": {…}}
    USB 诊断    {"usbdiag": {…}}
    日志        {"log": "…"}
    数据源会补上 "time"（ISO 时间）和 "src"（发送方 IP）。积木自己生成的消息（比如 linkwatch 的
    link_lost）也是同样的格式，会再分发给所有积木。

积木接口（blocks/base.py 的 Block）:
    __init__(arg, ctx)   arg 是 --block 名字:参数 里冒号后面的部分（可以没有）；ctx 是共享上下文
    handle(msg)          收到一条消息
    tick(now) -> list    每 0.5 秒调用一次，可以返回要广播的新消息
    close()              退出时调用

加一块积木 = 在 blocks/ 里新建一个文件，再在 blocks/__init__.py 的 REGISTRY 里登记一行。
拆掉一块 = 启动时不写它的 --block。
"""
