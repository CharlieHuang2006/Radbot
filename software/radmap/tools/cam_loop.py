"""Mac 摄像头 → 最新一帧存成 shots/latest.jpg（每 0.5 秒覆盖一次，原子替换）。
必须在"终端"（Terminal / iTerm）里运行：第一次运行 macOS 会弹窗问你是否允许终端使用摄像头，点允许。
用法: python3 tools/cam_loop.py [摄像头编号，默认 0] [间隔秒，默认 0.5]      停止: Ctrl+C
只在本机写文件，不联网。"""
import cv2, os, sys, time
idx = int(sys.argv[1]) if len(sys.argv) > 1 else 0
every = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shots")
os.makedirs(out, exist_ok=True)
cap = cv2.VideoCapture(idx)
if not cap.isOpened():
    sys.exit("打不开摄像头：到 系统设置 → 隐私与安全性 → 摄像头 里给“终端”打开开关，然后重新运行")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
print("摄像头已打开，正在写入 shots/latest.jpg（Ctrl+C 停止）", flush=True)
n = 0
try:
    while True:
        ok, f = cap.read()
        if ok:
            tmp = os.path.join(out, "latest.tmp.jpg"); cv2.imwrite(tmp, f, [cv2.IMWRITE_JPEG_QUALITY, 85]); os.replace(tmp, os.path.join(out, "latest.jpg"))
            n += 1
            if n % 20 == 0: print(f"{time.strftime('%H:%M:%S')} 已写 {n} 帧", flush=True)
        time.sleep(every)
except KeyboardInterrupt:
    pass
cap.release(); print("已停止")
