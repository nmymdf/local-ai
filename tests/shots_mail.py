"""信件頁和「連接信箱」：用假信箱真的操作一遍並截圖。用法同 shots.py"""
import os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton
from butler import netguard, post
from butler.db import DB
from butler.ui import mail as M, theme
from butler.ui.app import Card, Main
from fake_imap import FakeBox
from fake_man import man, plain
from mailman.box import Box
from mailman.setup import Setup
from test_mail import CASES, mk
out = Path(sys.argv[1]); dark = sys.argv[2] != "light"; W, H = map(int, (sys.argv[3] if len(sys.argv) > 3 else "1360x860").split("x")); out.mkdir(parents=True, exist_ok=True); netguard.install()
app = QApplication([]); app.setStyle("Fusion"); asked = []
yes = [QMessageBox.Yes]; QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[2]), yes[0])[1])
bad = []; import traceback; sys.excepthook = lambda *a: (bad.append(a), traceback.print_exception(*a))
def pump(cond=lambda: False, sec=15):
    t = time.time()
    while time.time() - t < sec and not cond(): app.processEvents(); time.sleep(.01)
    for _ in range(20): app.processEvents()
def shot(n, x=None): pump(sec=.3); (x or w).grab().save(str(out / f"{n}_{'dark' if dark else 'light'}_{W}.png"))
def click(t, root=None):
    pump(sec=.1)
    b = [b for b in (root or w).findChildren(QPushButton) if b.text().startswith(t) and b.isVisible()]; assert b, f"沒有「{t}」按鈕"; b[0].click(); pump(sec=.1)
d = Path(tempfile.mkdtemp()); db = DB(d / "x.db"); db.set("name", "Archie"); srv = FakeBox(password="abcdefghijklmnop")
for i, (_, raw) in enumerate(CASES): srv.add(raw.replace(b"<1@x>", f"<{i}@x>".encode()))
w = Main(db, d); w.apply_theme(dark); w.resize(W, H); w.show(); p = w.mail; p._man = lambda: man(srv, d)
w.go(5); shot("20_信件_還沒連")
# ---- 收信員的視窗
opened = []; s = Setup(d, lambda h, u, pw: Box(h, u, pw, plain(srv)), opened.append); s.setStyleSheet(theme.qss(theme.colors(dark))); s.show(); shot("21_連接信箱", s)
s.user.setText("a@gmail.com"); s.pw.setText("MyBirthday1950"); click("連接", s); assert "16 個英文字母" in s.msg.text() and not s.keep.names(); shot("22_連接信箱_密碼不對", s)
s.pw.setText("aaaa bbbb cccc dddd"); click("連接", s); pump(lambda: "登入沒有成功" in s.msg.text()); assert not s.keep.names(), "登不進去就不可以留下"
click("打開 Google", s); assert opened == ["https://myaccount.google.com/apppasswords"]; s.kinds["Yahoo"].click(); shot("23_連接信箱_Yahoo", s); s.kinds["Gmail"].click()
s.pw.setText("abcd efgh ijkl mnop"); click("連接", s); pump(lambda: s.keep.names()); pump(sec=.2); assert "接好了" in s.msg.text() and s.pw.text() == ""; shot("24_連接信箱_好了", s); s.close()
# ---- 收信
p.get(); pump(lambda: p.going is None); assert f"收到 {len(CASES)} 封" in p.msg.text(), p.msg.text(); assert not srv.seen, "不可以變成已讀"; shot("25_信件_要處理")
row = p.shown()[0]; QTest.mouseClick(row, Qt.LeftButton, Qt.NoModifier, QPoint(300, 20)); pump(sec=.1); assert row.body; shot("26_信件_打開"); QTest.mouseClick(row, Qt.LeftButton, Qt.NoModifier, QPoint(300, 20)); pump(sec=.1); assert not row.body
click("帳單和期限 "); r = [x for x in p.shown() if x.r["due"]][0]; p.toggle(r); click("把 "); assert db.one("SELECT day FROM events")["day"] == r.r["due"]; click("把 "); assert db.one("SELECT COUNT(*) n FROM events")["n"] == 1; shot("27_信件_帳單")
click("可疑 "); p.toggle(p.shown()[0]); assert any("不要點連結" in x.text() for x in p.shown()[0].findChildren(QLabel)); shot("28_信件_可疑"); n = len(p.shown())
click("丟到垃圾桶"); assert "先勾選" in p.msg.text() and not asked
click("全部勾選"); assert len(p.picked) == n; yes[0] = QMessageBox.No; click("丟到垃圾桶"); assert len(asked) == 1 and len(srv.box["INBOX"]) == len(CASES), "按「否」就不可以動"
yes[0] = QMessageBox.Yes; click("丟到垃圾桶"); pump(lambda: p.going is None); assert f"丟了 {n} 封" in p.msg.text() and len(srv.box["INBOX"]) == len(CASES) - n; shot("29_信件_丟了")
click("垃圾桶 "); shot("30_信件_垃圾桶"); p.shown()[0].box.click(); click("搬回信箱"); pump(lambda: p.going is None); assert "搬回 1 封" in p.msg.text(), p.msg.text(); p.get(); pump(lambda: p.going is None); assert len(p.rows("可疑")) == 1
click("其他 "); r = p.shown()[0]; who = r.r["addr"]; p.toggle(r); click("要處理", r); pump(sec=.1); assert who in post.known(db)
for i in range(130): srv.add(mk(f"店家{i} <s{i}@shop{i}.com.tw>", f"限時優惠第 {i} 檔", "折扣 特價 免運", mid=f"<ad{i}@x>", List_Unsubscribe="<https://a.b/u>"))
p.get(); pump(lambda: p.going is None, 60); click("廣告 "); assert len(p.shown()) == M.STEP; click("再看"); assert len(p.shown()) == M.STEP * 2; shot("31_信件_很多廣告")
# ---- 對齊：清單、上面的按鈕、左邊標題要在同一條線
ex = lambda x: (x.mapTo(w, QPoint(0, 0)).x(), x.mapTo(w, QPoint(x.width(), 0)).x()); L, R = ex(p.shown()[0]); tl = ex(p.tabs.itemAt(0).widget())[0]; br = ex(p.b_get)[1]
assert abs(L - tl) <= 1 and abs(R - br) <= 1, f"沒有對齊 清單 {L}-{R} 分類 {tl} 按鈕 {br}"
# ---- 聊天裡的信件卡片
from butler.tools import Toolbox
w.new_chat(); w._add(w.card(Toolbox(db).run("mail_list", {"group": "帳單和期限"})[1])); shot("34_聊天_信件卡片"); click("到信件頁看"); assert w.stack.currentIndex() == 5
# ---- 斷線、中斷連接
srv.close(); p.get(); pump(lambda: p.going is None, 30); assert "連不上" in p.msg.text() or "沒有回應" in p.msg.text(), p.msg.text(); shot("32_信件_連不上")
s = Setup(d); s.show(); click("中斷連接", s); assert not s.keep.names(); s.close(); p.get(); pump(lambda: p.going is None); assert not db.q("SELECT 1 FROM mails") and [c for c in w.findChildren(Card) if c.isVisible()]
w.close(); assert not bad, "畫面有錯誤"; print("信件畫面測試全部通過")
