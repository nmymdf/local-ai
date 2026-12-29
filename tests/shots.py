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
bad = []; import traceback; sys.excepthook = lambda *a: (bad.append(a), traceback.print_exception(*a))      # 畫面裡任何錯誤都算失敗
def pump(cond=lambda: False, sec=10):
    t = time.time()
    while time.time() - t < sec and not cond(): app.processEvents(); time.sleep(.01)
    for _ in range(20): app.processEvents()
d = Path(tempfile.mkdtemp()); root = build(d / "備用硬碟"); db = DB(d / "x.db"); w = Main(db, d); w.apply_theme(dark); w.resize(W, H); w.show()
def shot(n): pump(sec=.3); w.grab().save(str(out / f"{n}_{'dark' if dark else 'light'}_{W}.png"))
shot("00_第一次"); w.say("叫我 Archie 就好"); pump(sec=.2); assert db.get("name") == "Archie" and not db.q("SELECT 1 FROM convs"), "名字不該變成一個對話"
shot("0_歡迎"); w.go(1); w.do_scan(str(root)); pump(lambda: not w.scanning); w.toggle_move(str(root), 0); shot("1_硬碟")
w.go(0)
for t in ("電腦裡有什麼？", "找首爾的照片", "整理照片", "明天早上九點看牙醫"):
    w.say(t); pump(lambda: not w.busy); shot("2_聊天_" + t[:4])
w.say("我不喜歡搭夜車"); pump(lambda: not w.busy); shot("2_聊天_學習")
from PySide6.QtWidgets import QPushButton
[b for b in w.findChildren(QPushButton) if b.text() == "好，記下來"][-1].click(); pump(sec=.2); assert db.one("SELECT text FROM memory")["text"] == "我不喜歡搭夜車"
first = w.agent.conv; w.new_chat(); w.say("有沒有重複的檔案？"); pump(lambda: not w.busy); assert w.agent.conv != first and w.convs.count() == 2
w.open_chat(first); pump(sec=.2); assert len(w.agent.history) == 10; shot("2_聊天_回到舊對話")
n0 = sorted(p.read_bytes() for p in root.rglob("*") if p.is_file())
w.go(2); shot("3_計畫"); w.run_plan(); pump(lambda: not w.jobs); shot("4_搬好")
assert (root / "整理好的資料").exists()
w.undo_plan(); pump(lambda: not w.jobs); shot("5_復原"); assert not (root / "整理好的資料").exists()
assert n0 == sorted(p.read_bytes() for p in root.rglob("*") if p.is_file())
w.go(3); e = w.ev; r = len(e.rows)
e.commit_text(r, 1, "13/45"); pump(sec=.1); assert (r, 1) in e.errors; shot("6_行事曆錯誤")
e.commit_text(r, 1, "1/5"); pump(sec=.1); e.commit_text(r, 3, "930"); pump(sec=.1); e.commit_text(r, 4, "繳水費"); pump(sec=.1); assert len(e.rows) == r + 1; shot("7_行事曆")
w.go(4); w.mem.commit_text(1, 1, "密碼是 abc123"); pump(sec=.1); assert (1, 1) in w.mem.errors; w.mem.commit_text(1, 1, "喜歡走路去河邊"); pump(sec=.1); assert len(w.mem.rows) == 2; w.test_net(); pump(lambda: not w.jobs); assert all(x[1] for x in w.test_result); shot("8_安全")
import shutil
copy = d / "備份"; shutil.copytree(root, copy); (copy / "報價單.txt").unlink(); w.go(1); w.do_scan(str(copy)); pump(lambda: not w.scanning)
w.do_compare(str(root), str(copy)); pump(lambda: not w.scanning); assert "少了 1 個" in w.scan_msg.text(), w.scan_msg.text(); shot("9_核對備份")
shutil.copy(root / "報價單.txt", copy); w.do_compare(str(root), str(copy)); pump(lambda: not w.scanning); assert "備份完整" in w.scan_msg.text(), w.scan_msg.text()
w.agent.drop(first); w.new_chat(); assert w.convs.count() == 1
w.practice_menu(); shot("10_練英文")
w.start_practice("coffee"); pump(sec=.2); shot("11_練英文對話")
w.new_chat(); w.toggle_voice(); shot("12_裝聲音")
w._strip("在聽：我想找去年的照片", True); shot("13_在聽"); from PySide6.QtCore import QPoint
from butler.ui.app import Card
edge = lambda x: (x.mapTo(w, QPoint(0, 0)).x(), x.mapTo(w, QPoint(x.width(), 0)).x())
card, bar_ = edge([c for c in w.findChildren(Card) if c.isVisible()][-1]), (edge(w.ask)[0], edge(w.send)[1])
assert max(abs(card[0] - bar_[0]), abs(card[1] - bar_[1]), abs(edge(w.strip)[0] - bar_[0]), abs(edge(w.strip)[1] - bar_[1])) <= 1, f"左右沒有對齊 {card} {bar_} {edge(w.strip)}"
w._strip("說話中。點一下畫面，我就停下來聽你說。"); shot("14_說話中"); w.strip.hide()
w.close(); assert not bad, "畫面有錯誤"; print("畫面測試全部通過")
