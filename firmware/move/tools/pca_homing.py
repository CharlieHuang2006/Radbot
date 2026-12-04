#!/usr/bin/env python3
"""pca_homing.py — 用 MOVE 板**现有固件指令**把 PCA9685 上的舵机慢慢收回零点。

不改固件、不重刷板子。为什么根本不用改：`quad_n8r8` 的 mod_pca9685.h 里
`servo/trim/inv/sweep/jog/limit/off` 全都写死了 `ch0-7`（腿），臂的通道在固件里是死通道；
但固件留着两条原始寄存器指令，对 16 路全有效：

    pw <reg> <val>     写一个寄存器（十进制或 0x 十六进制）
    pr <reg>           读一个寄存器（日志里打印十六进制）

本工具只用这两条 + 读板子自己打的日志，所以固件那 8 个通道的语义（trim/inv/limit/零点）
完全不受影响，腿也一动不动。

    python3 pca_homing.py --port /dev/cu.usbmodemXXXX --dry-run     # 只看，不动（默认）
    python3 pca_homing.py --port /dev/cu.usbmodemXXXX --run         # 真的动，20 秒一路

常用参数
    --channels 10-12,14-16   要动的通道（默认按模块排针上印的 1-16 数）
    --numbering header|chip  header=排针 1-16（默认，10 → 芯片 ch9）；chip=固件/芯片的 0-15
    --zero-us 1500           零点脉宽（固件里 1500 µs = 0°）；每路可以用 --zero-us 统一或按需
    --seconds 20             每一路走完全程的秒数（≈ 全程角度 / 秒数，越小越慢）
    --interval-ms 50         每一步的间隔；每步最多动 1 tick（≈4.88 µs）
    --engage-us 1500         通道本来是“全关”（舵机没电、松的）时，先用这个脉宽把它接上
    --hold-s 0.5             到位后停多久再动下一路
    --allow-legs             允许 ch0-7（腿）——默认禁止

PCA9685 现在的样子（2026-11-25 实测，固件开机自检失败）：MODE1=0x11（SLEEP）、
PRESCALE=30（≈200 Hz）、16 路 OFF_H 全是 0x10（全关）→ 舵机全松。所以本工具先按固件
原来的参数把芯片拉回 50 Hz 并唤醒（PRESCALE=121、清 SLEEP、RESTART、MODE2=OUTDRV）。
"""
import argparse
import re
import sys
import time

PERIOD_US = 20000.0          # 50 Hz
N_TICKS = 4096
PRESCALE_50HZ = 121          # round(25e6 / (4096 * 50)) - 1
REG_MODE1, REG_MODE2, REG_PRESCALE = 0x00, 0x01, 0xFE


def us_to_ticks(us):
    """脉宽 µs → 12 位刻度（和固件 mod_pca9685.h 的公式一致）。"""
    return max(0, min(N_TICKS - 1, int(round(us * N_TICKS / PERIOD_US))))


def ticks_to_us(t):
    return t * PERIOD_US / N_TICKS


def channel_regs(ch):
    """一个通道 4 个寄存器的地址（LEDn_ON_L / ON_H / OFF_L / OFF_H）。"""
    if not 0 <= ch <= 15:
        raise ValueError("PCA9685 只有 ch0-15，给的是 %r" % (ch,))
    base = 0x06 + 4 * ch
    return {"on_l": base, "on_h": base + 1, "off_l": base + 2, "off_h": base + 3}


def is_full_off(word):
    """OFF_H bit4（全关位）。传 off_h，或 off_l | off_h<<8 拼起来的字都行。"""
    return bool(word & 0x1000)


def parse_channels(text, numbering="header"):
    """'10-12,14-16' → [9, 10, 11, 13, 14, 15]（header 编号）；chip 编号则原样 0-15。"""
    if numbering not in ("header", "chip"):
        raise ValueError("numbering 只能是 header 或 chip")
    lo_ok, hi_ok = (1, 16) if numbering == "header" else (0, 15)
    out = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise ValueError("通道写法看不懂：%r（要 10 或 10-12，逗号分隔）" % part)
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if a > b:
            raise ValueError("范围反了：%r" % part)
        for v in range(a, b + 1):
            if not lo_ok <= v <= hi_ok:
                raise ValueError("通道 %d 超出范围 %d-%d（numbering=%s）"
                                 % (v, lo_ok, hi_ok, numbering))
            out.append(v - 1 if numbering == "header" else v)
    if not out:
        raise ValueError("没给通道")
    return sorted(set(out))


def ramp_steps(start_ticks, end_ticks, seconds, interval_ms):
    """从 start 到 end 的刻度序列（含两端）。步长 ≤ 1 tick，走完约需 seconds 秒。"""
    if start_ticks == end_ticks:
        return [start_ticks]
    steps = max(1, int(round(seconds * 1000.0)) // max(1, interval_ms))
    delta = end_ticks - start_ticks
    if abs(delta) < steps:
        steps = abs(delta)                    # 距离不够分：改成 1 tick 一步（更慢）
    step = delta / float(steps)
    out = [start_ticks]
    for i in range(1, steps + 1):
        v = int(round(start_ticks + step * i))
        if v != out[-1]:
            out.append(v)
    if out[-1] != end_ticks:
        out.append(end_ticks)
    return out


def sweep_path(zero_ticks, amp_ticks, cycles, seconds_per_leg, interval_ms=50):
    """绕零点来回的刻度序列（含两端）：zero → +amp → -amp → zero 算一个周期。

    永远 1 tick 一步（写得很慢、很细），速度恒定；每步间隔见 sweep_gap_s()。
    参数 interval_ms 只用来保证步间隔不小于它（太快就退化成按 interval 走）。
    """
    if amp_ticks <= 0:
        raise ValueError("幅度必须大于 0 tick")
    if cycles < 1:
        raise ValueError("周数至少 1")
    sweep_gap_s(amp_ticks, seconds_per_leg, interval_ms)   # 参数不合法就在这里炸
    path = [zero_ticks]
    for _ in range(cycles):
        for target in (zero_ticks + amp_ticks, zero_ticks - amp_ticks, zero_ticks):
            step = 1 if target > path[-1] else -1
            v = path[-1]
            while v != target:
                v += step
                path.append(v)
    return path


def sweep_gap_s(amp_ticks, seconds_per_leg, interval_ms=50):
    """来回模式每一步之间的真实间隔（秒）：1 tick 一步，速度恒定。"""
    if amp_ticks <= 0:
        raise ValueError("幅度必须大于 0 tick")
    return max(max(1, int(interval_ms)) / 1000.0,
               seconds_per_leg / float(amp_ticks))


def parse_read_reply(line):
    m = re.search(r"读 reg 0x([0-9A-Fa-f]{1,2}) = 0x([0-9A-Fa-f]{1,2})", line)
    return (int(m.group(1), 16), int(m.group(2), 16)) if m else None


def parse_write_ack(line):
    m = re.search(r"写 reg 0x[0-9A-Fa-f]{1,2} = 0x[0-9A-Fa-f]{1,2}.*返回码\s+(-?\d+)", line)
    return None if not m else int(m.group(1)) == 0


def ramp_interval_ms(n_steps, seconds, interval_ms):
    """实际步间隔：行程太短（1 tick 一步）时把间隔拉长，保证真的走满 seconds 秒。"""
    if n_steps <= 1:
        return interval_ms
    want = int(round(1000.0 * seconds / (n_steps - 1)))
    return max(interval_ms, want)


def write_pulse(link, regs, ticks):
    """就是把 OFF_L/OFF_H 写成 ticks（同时清掉全关位）。ON_L/ON_H 保持 0。"""
    link.write_reg(regs["off_l"], ticks & 0xFF)
    link.write_reg(regs["off_h"], (ticks >> 8) & 0x0F)


def init_pca(link, log=print):
    """复刻固件开机那套初始化。返回 True=真的动了寄存器，False=本来就是好的。"""
    mode1 = link.read_reg(REG_MODE1)
    prescale = link.read_reg(REG_PRESCALE)
    if mode1 is None or prescale is None:
        raise IOError("读不到 MODE1/PRESCALE：PCA9685 真的没接上（查 SDA/SCL/VCC/GND）")
    if not (mode1 & 0x10) and prescale == PRESCALE_50HZ:
        log("# PCA9685 已经是 50 Hz 且醒着（MODE1=0x%02X PRESCALE=%d），不用重新初始化"
            % (mode1, prescale))
        return False
    log("# PCA9685 现状 MODE1=0x%02X（SLEEP=%d）PRESCALE=%d → 拉回 50 Hz 并唤醒"
        % (mode1, (mode1 >> 4) & 1, prescale))
    link.write_reg(REG_MODE1, (mode1 | 0x10) & 0xFF)   # SLEEP=1，改预分频必须在这之后
    link.write_reg(REG_PRESCALE, PRESCALE_50HZ)
    link.write_reg(REG_MODE1, 0x00)                    # 醒
    link.write_reg(REG_MODE1, 0x80)                    # RESTART
    link.write_reg(REG_MODE2, 0x04)                    # OUTDRV：推挽
    mode1_after = link.read_reg(REG_MODE1)
    prescale_after = link.read_reg(REG_PRESCALE)
    if mode1_after & 0x10:
        raise IOError("写完还在 SLEEP（MODE1=0x%02X）" % mode1_after)
    if prescale_after != PRESCALE_50HZ:
        raise IOError("预分频没写进去（PRESCALE=%d）" % prescale_after)
    log("# PCA9685 就绪：MODE1=0x%02X PRESCALE=%d（50 Hz）" % (mode1_after, prescale_after))
    return True


def release_channel(link, ch):
    """该通道全关（OFF_H=0x10）：舵机不再保持，可以用手转。"""
    regs = channel_regs(ch)
    link.write_reg(regs["on_l"], 0x00)
    link.write_reg(regs["on_h"], 0x00)
    link.write_reg(regs["off_l"], 0x00)
    link.write_reg(regs["off_h"], 0x10)


def read_channel(link, ch):
    """返回 (刻度, 是否全关)。"""
    regs = channel_regs(ch)
    lo = link.read_reg(regs["off_l"])
    hi = link.read_reg(regs["off_h"])
    word = lo | (hi << 8)
    return (word & 0x0FFF), is_full_off(word)


def home(link, channels, zero_us=1500, seconds=20.0, interval_ms=50,
         engage_us=1500, hold_s=0.5, log=print, sleep=time.sleep,
         allow_legs=False, verify=True, pre_us=None):
    """依次把每个通道从"现在的位置"慢慢走到零点。一次只动一路。

    pre_us：通道本来是"全关"（舵机松的、没有任何 PWM）时，先接到这个脉宽再慢慢回零点，
            这样才有东西可以"慢"。不填就直接接在零点上（一次跳变，没有可慢的行程）。
    """
    if any(ch < 8 for ch in channels) and not allow_legs:
        raise ValueError("ch0-7 是腿，默认不动；真要动加 --allow-legs")
    zero = us_to_ticks(zero_us)
    for i, ch in enumerate(channels, 1):
        regs = channel_regs(ch)
        cur, dark = read_channel(link, ch)
        if dark:
            start = us_to_ticks(pre_us if pre_us else engage_us)
        else:
            start = cur
        log("# [%d/%d] ch%-2d 现在 %s → 零点 %d µs（%d tick），%.1f 秒走完"
            % (i, len(channels), ch,
               "全关（松的，先接到 %d µs）" % (pre_us or engage_us) if dark
               else "%d µs" % round(ticks_to_us(cur)),
               zero_us, zero, seconds))
        link.write_reg(regs["on_l"], 0x00)
        link.write_reg(regs["on_h"], 0x00)
        write_pulse(link, regs, start)
        steps = ramp_steps(start, zero, seconds, interval_ms)
        gap = ramp_interval_ms(len(steps), seconds, interval_ms) / 1000.0
        log("#     起点 %d tick（%d µs），%d 步，每步 %.2f 秒"
            % (start, round(ticks_to_us(start)), len(steps) - 1, gap))
        try:
            for v in steps[1:]:
                write_pulse(link, regs, v)
                sleep(gap)
        except KeyboardInterrupt:
            release_channel(link, ch)
            log("# 被打断：ch%d 已松开（OFF_H=0x10）" % ch)
            raise
        sleep(max(hold_s, 0.2))            # 就算一步没走，也给它时间到位
        if verify:
            got, got_dark = read_channel(link, ch)
            if got_dark or got != zero:
                raise IOError("ch%d 没收在零点：读出 %d tick%s"
                              % (ch, got, "（全关）" if got_dark else ""))
            log("#     ch%-2d 已到 %d µs（读回 %d tick）" % (ch, zero_us, got))


def sweep(link, ch, zero_us=1500, amp_us=60, cycles=3, seconds=8.0, interval_ms=50,
          hold_s=0.5, log=print, sleep=time.sleep, verify=True):
    """单个通道绕零点小幅度来回转（用来确认"这一路是不是我以为的那个关节"）。

    seconds：每段（零点→+幅值）耗的时间，一个来回 = 3 段。
    """
    zero = us_to_ticks(zero_us)
    amp = us_to_ticks(zero_us + amp_us) - zero
    if amp <= 0:
        raise ValueError("幅度太小（%.0f µs 折不出 1 tick）" % amp_us)
    gap = sweep_gap_s(amp, seconds, interval_ms)
    path = sweep_path(zero, amp, cycles, seconds, interval_ms)
    regs = channel_regs(ch)
    cur, dark = read_channel(link, ch)
    log("# ch%-2d 绕 %d µs 来回：±%d µs（±%d tick），%d 个来回，每步 %.0f ms，共 %.0f 秒"
        % (ch, zero_us, amp_us, amp, cycles, gap * 1000.0, gap * (len(path) - 1)))
    try:
        if dark:
            log("#     现在是全关（松的），先接到零点 %d µs" % zero_us)
            link.write_reg(regs["on_l"], 0x00)
            link.write_reg(regs["on_h"], 0x00)
            write_pulse(link, regs, zero)
            sleep(max(hold_s, 0.2))
        elif cur != zero:
            log("#     现在 %d µs，先慢慢回零点" % round(ticks_to_us(cur)))
            steps = ramp_steps(cur, zero, seconds, interval_ms)
            back_gap = ramp_interval_ms(len(steps), seconds, interval_ms) / 1000.0
            for v in steps[1:]:
                write_pulse(link, regs, v)
                sleep(back_gap)
        for v in path[1:]:
            write_pulse(link, regs, v)
            sleep(gap)
    except KeyboardInterrupt:
        release_channel(link, ch)
        log("# 被打断：ch%d 已松开（OFF_H=0x10）" % ch)
        raise
    sleep(max(hold_s, 0.2))
    if verify:
        got, got_dark = read_channel(link, ch)
        if got_dark or got != zero:
            raise IOError("ch%d 没回到零点：读出 %d tick%s"
                          % (ch, got, "（全关）" if got_dark else ""))
        log("#     ch%-2d 来回转完，停在 %d µs（读回 %d tick）" % (ch, zero_us, got))


def park(link, ch, values_us, seconds=8.0, log=print, sleep=time.sleep):
    """停到几个位置、每个位置静置 seconds 秒，期间一个寄存器都不写。

    用来分离“舵机自己抖”和“被命令激起来的抖”：静置时抖 → 舵机内部/供电。
    """
    if not values_us:
        raise ValueError("没给停位")
    regs = channel_regs(ch)
    log("# ch%-2d 停位观察：%s，每个位置 %.0f 秒内不写任何寄存器"
        % (ch, " / ".join(("%d µs" % v) if v > 0 else "松开" for v in values_us), seconds))
    try:
        link.write_reg(regs["on_l"], 0x00)
        link.write_reg(regs["on_h"], 0x00)
        for us in values_us:
            stamp = time.strftime("%H:%M:%S")
            if us <= 0:
                release_channel(link, ch)
                log("# [%s] → 松开（OFF_H=0x10，舵机不通电）… 静置到 %s"
                    % (stamp, time.strftime("%H:%M:%S", time.localtime(time.time() + seconds))))
                sleep(seconds)
                continue
            ticks = us_to_ticks(us)
            write_pulse(link, regs, ticks)
            got, dark = read_channel(link, ch)
            log("# [%s] → %d µs（写 %d tick，读回 %s）… 静置到 %s"
                % (stamp, us, ticks, "全关" if dark else "%d tick" % got,
                   time.strftime("%H:%M:%S", time.localtime(time.time() + seconds))))
            sleep(seconds)
    except KeyboardInterrupt:
        release_channel(link, ch)
        log("# 被打断：ch%d 已松开（OFF_H=0x10）" % ch)
        raise


def park_each(link, channels, value_us=1500, seconds=8.0, release_s=0.5,
              log=print, sleep=time.sleep):
    """一次只给一个通道通电（其余全松），每个通道保持 seconds 秒后松开。

    用来把“抖”归到具体哪一路：同一时刻只有一只舵机在带电保持。
    """
    if not channels:
        raise ValueError("没给通道")
    for i, ch in enumerate(channels, 1):
        log("# [%d/%d] 只给 排针 #%d（芯片 ch%d）通电：%d µs 保持 %.0f 秒，其余全松"
            % (i, len(channels), ch + 1, ch, value_us, seconds))
        park(link, ch, [value_us], seconds=seconds, log=log, sleep=sleep)
        release_channel(link, ch)
        log("#     松开 排针 #%d（芯片 ch%d）" % (ch + 1, ch))
        sleep(release_s)


class SerialLink(object):
    """MOVE 板串口：只发 pr / pw，靠板子打印的日志当回复。"""

    def __init__(self, port, baud=115200, timeout=1.5, settle_s=4.0):
        import serial
        self.s = serial.Serial()
        self.s.port = port
        self.s.baudrate = baud
        self.s.timeout = 0.1
        self.s.dtr = False          # 别主动拉 DTR/RTS（注意：macOS 打开 cu.* 仍会让板子复位）
        self.s.rts = False
        self.s.open()
        self.timeout = timeout
        self.buf = b""
        self.log = []
        self.boot = []
        if settle_s > 0:
            # 打开串口会让 MOVE 板重启，等它把开机日志打完再发指令，否则第一条会丢
            deadline = time.time() + settle_s
            while time.time() < deadline:
                line = self._readline(deadline)
                if line:
                    self.boot.append(line)
            self.buf = b""

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass

    def _readline(self, deadline):
        while True:
            i = self.buf.find(b"\n")
            if i >= 0:
                line, self.buf = self.buf[:i], self.buf[i + 1:]
                return line.decode("utf-8", "replace").rstrip("\r")
            if time.time() > deadline:
                return None
            chunk = self.s.read(512)
            if chunk:
                self.buf += chunk

    def _collect(self, predicate, what):
        deadline = time.time() + self.timeout
        while True:
            line = self._readline(deadline)
            if line is None:
                raise TimeoutError("板子没回：%s（端口/波特率不对，或者板子正在重启）" % what)
            self.log.append(line)
            r = predicate(line)
            if r is not None:
                return r

    def _retry(self, fn, what, tries=3):
        err = None
        for _ in range(tries):
            try:
                return fn()
            except TimeoutError as e:
                err = e
                time.sleep(0.2)
                self.buf = b""      # 丢掉残渣，重新对齐
        raise err

    def read_reg(self, reg):
        def once():
            self.s.write(b"pr 0x%02X\n" % reg)
            return self._collect(lambda l: (lambda r: r[1] if r and r[0] == reg else None)
                                 (parse_read_reply(l)), "pr 0x%02X" % reg)
        return self._retry(once, "pr 0x%02X" % reg)

    def write_reg(self, reg, val):
        def once():
            self.s.write(b"pw 0x%02X 0x%02X\n" % (reg, val & 0xFF))
            return self._collect(parse_write_ack, "pw 0x%02X" % reg)
        if not self._retry(once, "pw 0x%02X" % reg):
            raise IOError("PCA9685 没 ACK：pw 0x%02X = 0x%02X" % (reg, val))
        return True


def find_port():
    from serial.tools import list_ports
    hits = [p.device for p in list_ports.comports()
            if "usbmodem" in p.device or (p.vid, p.pid) in ((0x303A, 0x1001),)]
    hits.sort(key=lambda d: (not d.endswith("5C630023141"), d))
    return hits[0] if hits else None


def show(link, channels, log=print):
    log("# MODE1=0x%02X MODE2=0x%02X PRESCALE=%d（121=50Hz）"
        % (link.read_reg(REG_MODE1), link.read_reg(REG_MODE2), link.read_reg(REG_PRESCALE)))
    for ch in channels:
        cur, dark = read_channel(link, ch)
        log("# ch%-2d OFF=%s %s" % (ch, "全关（松）" if dark else "%4d tick ≈ %4.0f µs"
                                    % (cur, ticks_to_us(cur)), ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description="用 pw/pr 把 PCA9685 上的舵机慢慢收回零点（不改固件）")
    ap.add_argument("--port")
    ap.add_argument("--channels", default="10-12,14-16")
    ap.add_argument("--numbering", default="header", choices=("header", "chip"))
    ap.add_argument("--zero-us", type=int, default=1500)
    ap.add_argument("--engage-us", type=int, default=1500)
    ap.add_argument("--pre-us", type=int, default=0,
                    help="通道全关（舵机松的）时先接到这个脉宽再慢回零点，例 1600；0=直接接零点")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--interval-ms", type=int, default=50)
    ap.add_argument("--hold-s", type=float, default=0.5)
    ap.add_argument("--settle-s", type=float, default=4.0, help="开串口后等板子重启完的秒数")
    ap.add_argument("--allow-legs", action="store_true")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--sweep-us", type=int, default=0,
                    help="绕零点来回转的幅度（µs，例 60）；>0 进入来回模式，只许单通道")
    ap.add_argument("--cycles", type=int, default=3, help="来回几个周期（1 周期=＋幅值→－幅值→回中）")
    ap.add_argument("--then", help="来回转完再把这些通道慢慢收回零点（同一个连接，例 10-12,14-16）")
    ap.add_argument("--park-us", help="停位观察：逗号分隔的脉宽（例 1440,1500,1560），每处静置不写寄存器")
    ap.add_argument("--park-s", type=float, default=8.0, help="每个停位静置几秒（默认 8）")
    ap.add_argument("--park-each", action="store_true",
                    help="逐个通道单独通电保持（其余全松），把抖归到具体某一路")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="只看现状，不动（默认）")
    g.add_argument("--run", action="store_true", help="真的动")
    a = ap.parse_args(argv)

    try:
        channels = parse_channels(a.channels, a.numbering)
    except ValueError as e:
        print("通道参数有问题：%s" % e, file=sys.stderr)
        return 2
    if any(ch < 8 for ch in channels) and not a.allow_legs:
        print("拒绝：%s 里有 ch0-7（腿）。腿不许碰，真要动加 --allow-legs"
              % channels, file=sys.stderr)
        return 2

    print("# 通道解析：%s（numbering=%s）→ 芯片 ch%s" % (a.channels, a.numbering, channels))
    if a.numbering == "header":
        print("#   按排针 1-16 数（排针 N = 芯片 ch(N-1)）；反过来：芯片 ch%d = 排针 #%s"
              % (channels[0], ",".join(str(c + 1) for c in channels)))
    print("# 零点 %d µs = %d tick；每路 %.1f 秒；步间隔 %d ms；%s"
          % (a.zero_us, us_to_ticks(a.zero_us), a.seconds, a.interval_ms,
             "只读，不动" if not a.run else "会真的动"))

    port = a.port or find_port()
    if not port:
        print("没找到板子，用 --port 指定（ls /dev/cu.usbmodem*）", file=sys.stderr)
        return 2
    print("# 串口 %s @115200（打开会让 MOVE 板重启，先等 %.1f 秒）" % (port, a.settle_s))
    link = SerialLink(port, settle_s=a.settle_s)
    try:
        if a.dry_run or not a.run:
            show(link, channels)
            print("# 上面就是现在的位置。确认后加 --run 才会动。")
            return 0
        init_pca(link)
        if a.park_each:
            park_each(link, channels, value_us=a.zero_us, seconds=a.park_s)
            return 0
        if a.park_us:
            if len(channels) != 1:
                print("停位观察一次只测一路（--channels 只给一个）", file=sys.stderr)
                return 2
            try:
                vals = [int(v) for v in a.park_us.split(",") if v.strip()]
            except ValueError:
                print("--park-us 要是逗号分隔的整数，例 1440,1500,1560", file=sys.stderr)
                return 2
            park(link, channels[0], vals, seconds=a.park_s)
            return 0
        if a.sweep_us > 0:
            if len(channels) != 1:
                print("来回模式一次只测一路（--channels 只给一个）", file=sys.stderr)
                return 2
            sweep(link, channels[0], zero_us=a.zero_us, amp_us=a.sweep_us,
                  cycles=a.cycles, seconds=a.seconds, interval_ms=a.interval_ms,
                  hold_s=a.hold_s, verify=not a.no_verify)
            if a.then:
                later = parse_channels(a.then, a.numbering)
                if any(ch < 8 for ch in later) and not a.allow_legs:
                    print("拒绝：--then %s 里有 ch0-7（腿）" % later, file=sys.stderr)
                    return 2
                home(link, later, zero_us=a.zero_us, seconds=max(a.seconds, 20.0),
                     interval_ms=a.interval_ms, engage_us=a.engage_us, hold_s=a.hold_s,
                     allow_legs=a.allow_legs, verify=not a.no_verify,
                     pre_us=a.pre_us or None)
                show(link, later)
            return 0
        home(link, channels, zero_us=a.zero_us, seconds=a.seconds,
             interval_ms=a.interval_ms, engage_us=a.engage_us, hold_s=a.hold_s,
             allow_legs=a.allow_legs, verify=not a.no_verify, pre_us=a.pre_us or None)
        print("# %d 路都回到零点，保持锁定。要松开：pw 0x%02X 0x10（该通道 OFF_H 写 0x10）"
              % (len(channels), 0x09 + 4 * channels[0]))
        show(link, channels)
        return 0
    except (TimeoutError, IOError, ValueError) as e:
        print("失败：%s" % e, file=sys.stderr)
        return 1
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
