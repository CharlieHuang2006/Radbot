"""从本机 pdsgo 接收器的网页接口轮询读数写成 jsonl（不改接收器配置）。
python3 collect_web.py out.jsonl [秒数=600]；输出行 calibrate.py 可直接读。"""
import sys, json, time, urllib.request
out, dur = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 600
last = None; n = 0; t0 = time.time()
with open(out, "a") as f:
    while time.time() - t0 < dur:
        try:
            r = json.load(urllib.request.urlopen("http://127.0.0.1:8090/api/state", timeout=3)).get("latest")
        except Exception: r = None
        if r and r.get("time") != last:
            last = r["time"]; f.write(json.dumps(r) + "\n"); f.flush(); n += 1
        time.sleep(0.4)
print("写入", n, "条 →", out)
