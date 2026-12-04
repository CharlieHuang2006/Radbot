"""量脚底最低点：在给定区域里找深色像素，输出最低点 y、深色面积、重心 x（JSON）。用 faceid 环境的 python 运行。
用法: foot_y.py img.jpg x0 y0 x1 y1"""
import cv2, json, sys
im = cv2.imread(sys.argv[1], 0); x0, y0, x1, y1 = (int(v) for v in sys.argv[2:6])
m = (im[y0:y1, x0:x1] < 70).astype("uint8"); rows = m.sum(axis=1); ys = [i for i, r in enumerate(rows) if r >= 3]
xs = m.nonzero()[1]
print(json.dumps({"bottom_y": (max(ys) + y0) if ys else None, "area": int(m.sum()), "cx": int(xs.mean()) + x0 if len(xs) else None}))
