"""真的打開畫面、操作一遍、每頁截圖。"""
import os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from make_mess import build
from PySide6.QtWidgets import QApplication, QMessageBox
from butler import netguard
from butler.db import DB
from butler.ui.app import Main
out = Path(sys.argv[1]); dark = sys.argv[2] != "light"; W, H = map(int, (sys.argv[3] if len(sys.argv) > 3 else "1360x860").split("x"))
out.mkdir(parents=True, exist_ok=True); netguard.install()
app = QApplication([]); app.setStyle("Fusion")
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
def pump(cond=lambda: False, sec=10):
    t = time.time()
    while time.time() - t < sec and not cond(): app.processEvents(); time.sleep(.01)
    for _ in range(20): app.processEvents()
d = Path(tempfile.mkdtemp()); root = build(d / "備用硬碟"); w = Main(DB(d / "x.db"), d); w.apply_theme(dark); w.resize(W, H); w.show()
def shot(n): pump(sec=.3); w.grab().save(str(out / f"{n}_{'dark' if dark else 'light'}_{W}.png"))
shot("0_歡迎"); w.go(1); w.do_scan(str(root)); pump(lambda: not w.scanning); w.toggle_move(str(root), 0); shot("1_硬碟")
w.go(0)
for t in ("電腦裡有什麼？", "找首爾的照片", "整理照片", "明天早上九點看牙醫"):
    w.say(t); pump(lambda: not w.busy); shot("2_聊天_" + t[:4])
n0 = sorted(p.read_bytes() for p in root.rglob("*") if p.is_file())
w.go(2); shot("3_計畫"); w.run_plan(); pump(lambda: not w.jobs); shot("4_搬好")
assert (root / "整理好的資料").exists()
w.undo_plan(); pump(lambda: not w.jobs); shot("5_復原"); assert not (root / "整理好的資料").exists()
assert n0 == sorted(p.read_bytes() for p in root.rglob("*") if p.is_file())
w.go(3); e = w.ev; r = len(e.rows)
e.commit_text(r, 1, "13/45"); pump(sec=.1); assert (r, 1) in e.errors; shot("6_行事曆錯誤")
e.commit_text(r, 1, "1/5"); pump(sec=.1); e.commit_text(r, 3, "930"); pump(sec=.1); e.commit_text(r, 4, "繳水費"); pump(sec=.1); assert len(e.rows) == r + 1; shot("7_行事曆")
w.db.run("INSERT INTO memory(text,created) VALUES('太太不喜歡搭夜車','')"); w.go(4); w.test_net(); pump(lambda: not w.jobs); assert all(x[1] for x in w.test_result); shot("8_安全")
w.close(); print("畫面測試全部通過")
