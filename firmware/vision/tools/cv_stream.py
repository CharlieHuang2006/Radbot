"""Read the S3 MJPEG stream with OpenCV. usage: python cv_stream.py [url] [out.jpg]"""
import sys, time, cv2
url = sys.argv[1] if len(sys.argv) > 1 else "http://192.0.2.19/stream"
out = sys.argv[2] if len(sys.argv) > 2 else "frame.jpg"
cap = cv2.VideoCapture(url)
if not cap.isOpened():
    sys.exit("cannot open " + url)
face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
n, t0, faces, last = 0, time.time(), 0, None
while n < 100 and time.time() - t0 < 15:
    ok, f = cap.read()
    if not ok:
        break
    n += 1; last = f
    if n % 10 == 0:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        faces += len(face.detectMultiScale(g, 1.2, 5))
dt = time.time() - t0
print(f"frames={n} fps={n/dt:.1f} size={None if last is None else last.shape[:2]} mean_brightness={None if last is None else round(float(last.mean()),1)} faces_seen={faces}")
if last is not None:
    cv2.imwrite(out, last)
