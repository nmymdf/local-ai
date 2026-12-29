"""壓力測試：大量檔案。"""
import os, random, sys, tempfile, time, resource
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import scan, organize, plans
from butler.db import DB
from butler.tools import Toolbox
N = int(sys.argv[1]); d = Path(tempfile.mkdtemp()); r = d / "disk"; random.seed(1)
ex = [".jpg", ".jpg", ".mp4", ".docx", ".pdf", ".mp3", ".xyz"]
for i in range(N):
    f = r / f"{random.choice(['首爾一家遊','新增資料夾','DCIM','工作','雜'])}{i//2000}" / f"{i%2000//200}"
    if i % 200 == 0: f.mkdir(parents=True, exist_ok=True); cur = f
    (cur / f"IMG_{2000+i%26}{1+i%12:02d}{1+i%28:02d}_{i}{ex[i%7]}").write_bytes(b"%d" % (i % (N // 2)))
def T(n, f):
    t = time.time(); x = f(); print(f"{n}: {time.time()-t:.2f} 秒", flush=True); return x
db = DB(d / "x.db")
print(T("第一次掃描", lambda: scan.scan(db, r))); T("第二次掃描", lambda: scan.scan(db, r)); T("找重複", lambda: scan.hash_duplicates(db))
t = Toolbox(db)
for n, a in (("overview", {}), ("search_files", {"words": ["首爾"], "year": 2015}), ("find_duplicates", {})): T(n, lambda: t.run(n, a))
db.run("UPDATE roots SET can_move=1"); res, c = T("列計畫", lambda: t.run("suggest_plan", {"what": "照片影片"}))
print(c["count"]); T("搬移", lambda: plans.execute(db, c["plan"], plans.approve(db, c["plan"]))); print(T("復原", lambda: plans.undo(db, c["plan"]))["back"])
print("記憶體 MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "資料庫 MB", os.path.getsize(d / "x.db") >> 20)
