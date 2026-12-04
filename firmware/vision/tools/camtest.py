import cv2, time, sys
S=sys.argv[1]
for idx in range(0,4):
    cap=cv2.VideoCapture(idx, cv2.CAP_AVFOUNDATION)
    if not cap.isOpened(): print(idx,"closed"); continue
    for _ in range(10): cap.read()
    ok,f=cap.read()
    print(idx,"open",ok, None if not ok else (f.shape, float(f.mean())), "fps", cap.get(cv2.CAP_PROP_FPS))
    if ok: cv2.imwrite(f"{S}/cam{idx}.jpg", f)
    cap.release()
