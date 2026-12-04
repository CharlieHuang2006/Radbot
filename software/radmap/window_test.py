"""能量窗检验：先采本底，再放上待测物（如氯化钾），比较 5 个窗的计数率变化。
python3 window_test.py [本底秒数=300] [样品秒数=300]   （读数来自本机接收器网页接口）
python3 window_test.py --files bg.jsonl sample.jsonl   （离线比较已有日志）
判据：各窗 z = (样品cps − 本底cps)/σ，σ 由泊松计数合成；|z|>3 视为显著。"""
import sys, json, time, math, urllib.request

def collect(sec):
    out, last, t0 = [], None, time.time()
    while time.time() - t0 < sec:
        try: r = json.load(urllib.request.urlopen("http://127.0.0.1:8090/api/state", timeout=3)).get("latest")
        except Exception: r = None
        if r and r.get("ok") and r.get("time") != last and r.get("window_cps"):
            last = r["time"]; out.append(r["window_cps"])
        time.sleep(0.4)
    return out

def load(path):
    return [r["window_cps"] for r in map(json.loads, open(path)) if r.get("ok") and r.get("window_cps")]

def compare(bg, sm):
    n1, n2 = len(bg), len(sm)
    print("本底 %d 条 / 样品 %d 条（约 1 s 一条）" % (n1, n2))
    print("%-4s %9s %9s %8s %7s" % ("窗", "本底cps", "样品cps", "差", "z"))
    for i in range(5):
        a = sum(r[i] for r in bg) / n1; b = sum(r[i] for r in sm) / n2
        sig = math.sqrt(a / n1 + b / n2) or 1e-9          # 平均 cps 的泊松误差合成
        print("W%d   %9.2f %9.2f %+8.2f %+7.1f %s" % (i + 1, a, b, b - a, (b - a) / sig, "*" if abs((b - a) / sig) > 3 else ""))

if __name__ == "__main__":
    if sys.argv[1:2] == ["--files"]:
        compare(load(sys.argv[2]), load(sys.argv[3]))
    else:
        bs = float(sys.argv[1]) if len(sys.argv) > 1 else 300; ss = float(sys.argv[2]) if len(sys.argv) > 2 else 300
        print("采本底 %ds，请不要放任何东西……" % bs); bg = collect(bs)
        input("本底完成。把样品贴紧探测器，按回车开始采样……"); sm = collect(ss)
        compare(bg, sm)
