"""log_counts.py — poll the receiver dashboard once per second, print raw counts, append them to a CSV.

The receiver itself keeps no readings file (stdout goes to /dev/null), so this is the logging file.
Usage: /usr/bin/python3 esp32/mac/log_counts.py   (Ctrl-C to stop)
File:  usb-guard/logs/counts_YYYYMMDD_HHMMSS.csv
"""
import csv, datetime, json, os, time, urllib.request

URL = "http://127.0.0.1:8090/api/state"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "..", "..", "logs")
os.makedirs(OUT_DIR, exist_ok=True)
path = os.path.abspath(os.path.join(OUT_DIR, datetime.datetime.now().strftime("counts_%Y%m%d_%H%M%S.csv")))

print(f"logging to {path}")
print(f"{'time':23} {'cps':>5} {'uSv/h':>7} {'bg':>7}  window_cps        ok  src")
last = None
with open(path, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["time", "cps", "dose_rate_uSv_h", "background_uSv_h", "w0", "w1", "w2", "w3", "w4", "status", "ok", "alarm", "src"])
    while True:
        try:
            d = json.load(urllib.request.urlopen(URL, timeout=2))
            r = d.get("latest") or {}
            if r and r.get("time") != last:
                last = r["time"]
                win = (r.get("window_cps") or []) + [""] * 5
                w.writerow([r["time"], r.get("cps"), r.get("dose_rate_uSv_h"), r.get("background_uSv_h"), *win[:5],
                            r.get("status"), r.get("ok"), r.get("alarm"), r.get("src")])
                f.flush()
                stale = "  STALE" if (d.get("age") or 0) > d.get("stale_after", 5) else ""
                print(f"{r['time']:23} {r.get('cps'):>5} {r.get('dose_rate_uSv_h'):>7} {r.get('background_uSv_h'):>7}  "
                      f"{str(r.get('window_cps')):17} {str(r.get('ok')):5} {r.get('src')}{stale}", flush=True)
        except Exception as e:
            print(f"{datetime.datetime.now():%H:%M:%S} receiver unreachable: {e}", flush=True)
        time.sleep(1)
