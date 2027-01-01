"""真的引擎＋真的模型量：python tests/real_speed.py 基底資料夾 模型.gguf [模型2.gguf…]　最後一個會再試「停止」"""
import sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import netguard, stay
from speedtest import finder, measure as M
sys.stdout.reconfigure(encoding="utf-8")
netguard.install(); base, files = Path(sys.argv[1]), [Path(x) for x in sys.argv[2:]]
sizes = {m.file: m.size for m in finder.MODELS}
for f in files: assert f.name not in sizes or not finder.wrong(f, sizes[f.name]), f
out, done, end = set(), [], threading.Event()
def watch():
    while not end.wait(1): out.update(stay.leaks() or [])
threading.Thread(target=watch, daemon=True).start()
for f in files:
    t = M.Test(base, f)
    r = t.run(lambda n, v: print(f.name, "第", n + 1, "步", M.STEPS[n], v, flush=True))
    done.append((f.stem, f, r)); print("寫的內容：", r.text, flush=True)
    print([x for x in t.engine.log if "offloaded" in x or "buffer size" in x][-14:])
    assert r.chars > 100 and r.rate > 0 and r.tokens > 0 and r.load > 0 and r.first_long > r.first_short and 1200 < r.long_tokens < 5000, r
    assert t.engine.proc is None and "<" not in r.text and "thought" not in r.text, r.text
print(M.report(done))
s = M.Test(base, files[-1]); threading.Timer(3, s.stop).start(); a = time.time()
try: s.run(); raise SystemExit("沒有停")
except M.Stopped: print("停下來花了", round(time.time() - a, 1), "秒")
end.set(); assert not out, out
