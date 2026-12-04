"""密钥积木：生成、读取、指纹，以及经 USB 串口线写进 ESP32。密钥存在 ~/.config/pdsgo/udp.key（权限 600）"""
import hashlib
import os
import re
import stat
import sys
import time

CONF_DIR = os.path.expanduser("~/.config/pdsgo")
KEY_FILE = os.path.join(CONF_DIR, "udp.key")


def log(msg):
    print(f"# {msg}", file=sys.stderr, flush=True)


def fingerprint(key):
    return hashlib.sha256(key).hexdigest()[:8]     # 和固件 status 里显示的一样


def load_key():
    try:
        st = os.stat(KEY_FILE)
    except FileNotFoundError:
        sys.exit(f"没有密钥 {KEY_FILE}，先运行: python3 pdsgo_receiver.py --genkey")
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        sys.exit(f"{KEY_FILE} 别的用户也能读，先运行: chmod 600 {KEY_FILE}")
    key = bytes.fromhex(open(KEY_FILE).read().strip())
    if len(key) != 32:
        sys.exit(f"{KEY_FILE} 格式不对（应该是 64 位十六进制）")
    return key


def genkey(force):
    if os.path.exists(KEY_FILE) and not force:
        log(f"密钥已经存在，指纹 {fingerprint(load_key())}。要换新密钥加 --force（换了以后 ESP32 也要重新 --send-key）")
        return
    os.makedirs(CONF_DIR, mode=0o700, exist_ok=True)
    key = os.urandom(32)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key.hex() + "\n")
    os.chmod(KEY_FILE, 0o600)
    log(f"已生成 {KEY_FILE}，指纹 {fingerprint(key)}")


def send_key(port):
    """经 USB 串口线把密钥写进 ESP32。密钥只在这根线上传，不显示、不走网络"""
    try:
        import serial
    except ImportError:
        sys.exit("缺少 pyserial: pip install pyserial")
    key = load_key()
    s = serial.Serial()
    s.port = port
    s.baudrate = 115200
    s.timeout = 0.2
    s.dtr = False
    s.rts = False
    s.open()
    time.sleep(2.0)                    # macOS 打开 CH343 口时板子可能会复位，等它启动完
    s.reset_input_buffer()
    s.write(b"key " + key.hex().encode() + b"\n")
    deadline = time.time() + 5
    buf = b""
    try:
        while time.time() < deadline:
            buf += s.read(512)
            text = buf.decode("utf-8", "replace")
            if "签名密钥已保存" in text:
                fp = re.search(r"签名密钥已保存，指纹 ([0-9a-f]{8})", text)
                got = fp.group(1) if fp else "?"
                if got == fingerprint(key):
                    log(f"ESP32 已保存密钥，指纹 {got}，和本机一致")
                    return
                sys.exit(f"ESP32 报告的指纹 {got} 和本机 {fingerprint(key)} 不一致")
            if "不认识的指令" in text:
                sys.exit("ESP32 不认识 key 指令：固件太旧，先烧 pdsgo_esp32 1.2 以上")
    finally:
        s.close()
    sys.exit("5 秒内没收到 ESP32 的确认。检查串口号、波特率 115200，以及没有别的程序占着这个口")
