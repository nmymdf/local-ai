"""真的引擎＋真的模型量一次：python tests/real_speed.py 基底資料夾 模型.gguf [最小合理字數]"""
import sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import netguard, stay
from speedtest import finder, measure as M
sys.stdout.reconfigure(encoding="utf-8")
netguard.install(); base, model = Path(sys.argv[1]), Path(sys.argv[2])
if model.name == finder.MODEL.file: assert not finder.wrong(model), finder.wrong(model)
def read(n=400 << 20):
    t = time.perf_counter()
    with open(model, "rb") as f:
        while n > 0 and (b := f.read(8 << 20)): n -= len(b)
    return round(time.perf_counter() - t, 2)
read(); warm = read(); M.forget(model); print("讀 400MB：有快取", warm, "秒；請 Windows 忘掉之後", read(), "秒")
t, out, seen = M.Test(base, model), set(), []
def watch():
    while not t.halt: out.update(stay.leaks() or []); time.sleep(1)
threading.Thread(target=watch, daemon=True).start()
r = t.run(lambda n, v: (seen.append(n), print("第", n + 1, "步", M.STEPS[n], v, flush=True)), lambda x: seen.append(x) if len(seen) < 3 else None)
print(M.report(r, model)); print([x for x in t.engine.log if "buffer size" in x or "offloaded" in x][-12:])
assert r.chars > 100 and r.rate > 0 and r.tokens > 0 and r.load > 0 and r.first_long > r.first_short and 1200 < r.long_tokens < 5000, r
assert t.engine.proc is None; assert not out, out
print("停止測試"); s = M.Test(base, model); threading.Timer(3, s.stop).start(); a = time.time()
try: s.run(); raise SystemExit("沒有停")
except M.Stopped: print("停下來花了", round(time.time() - a, 1), "秒")
