"""真畫面＋真 AI：python tests/e2e.py 基底資料夾 輸出資料夾"""
import os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from make_mess import build
from PySide6.QtWidgets import QApplication, QMessageBox
from butler import netguard
from butler.db import DB
from butler.ui.app import Main
netguard.install(); app = QApplication([]); app.setStyle("Fusion"); QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
def pump(c, sec=300):
    t = time.time()
    while time.time() - t < sec and not c(): app.processEvents(); time.sleep(.01)
    assert c(), "等太久"
    for _ in range(30): app.processEvents(); time.sleep(.01)
d = Path(tempfile.mkdtemp()); root = build(d / "備用硬碟"); out = Path(sys.argv[2])
db = DB(d / "x.db"); db.set("name", "Archie"); w = Main(db, d, Path(sys.argv[1])); w.apply_theme(True); w.resize(1360, 860); w.show(); t = time.time()
pump(lambda: w.engine or w.engine_error); assert w.engine, (w.engine_error, w.hw)
print("開機到 AI 準備好", round(time.time() - t), "秒", w.state.text(), w.hw.mode)
w.do_scan(str(root)); pump(lambda: not w.scanning); w.toggle_move(str(root), 0)
for i, s in enumerate(["幫我找首爾的照片", "很好，那把照片都整理一下"]):
    t = time.time(); w.say(s); pump(lambda: not w.busy); w.grab().save(str(out / f"真AI_{i}.png")); print(round(time.time() - t), "秒")
w.go(4); pump(lambda: True); w.grab().save(str(out / "真AI_安全.png"))
p = w.engine.proc; w.close(); time.sleep(1); assert p.poll() is not None, "關閉後 AI 引擎還在跑"; print("關閉乾淨")
