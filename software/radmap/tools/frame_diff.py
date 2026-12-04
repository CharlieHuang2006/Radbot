"""比较两张图在机器人区域内的变化：输出变化面积、变化中心、外框（JSON）。用 faceid 环境的 python 运行。
用法: frame_diff.py a.jpg b.jpg [x0 y0 x1 y1]   默认区域 = 画面中间偏上的机器人所在位置"""
import cv2, json, sys
a, b = cv2.imread(sys.argv[1], 0), cv2.imread(sys.argv[2], 0)
x0, y0, x1, y1 = (int(v) for v in sys.argv[3:7]) if len(sys.argv) >= 7 else (430, 150, 930, 460)
d = cv2.absdiff(cv2.GaussianBlur(a[y0:y1, x0:x1], (5, 5), 0), cv2.GaussianBlur(b[y0:y1, x0:x1], (5, 5), 0))
m = (d > 35).astype("uint8"); n = int(m.sum())
if n < 30: print(json.dumps({"area": n, "cx": None, "cy": None, "bbox": None})); sys.exit()
ys, xs = m.nonzero()
print(json.dumps({"area": n, "cx": int(xs.mean()) + x0, "cy": int(ys.mean()) + y0, "bbox": [int(xs.min()) + x0, int(ys.min()) + y0, int(xs.max()) + x0, int(ys.max()) + y0]}))
