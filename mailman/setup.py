"""「連接信箱」的小視窗。屬於收信員，不屬於小管家：密碼在這裡輸入，加密後也只留在收信員這邊。"""
from __future__ import annotations
import sys
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget
from butler import AUTHOR, VERSION
from butler.ui import theme
from . import onlyhost
from .box import Box, BoxError
from .keep import Keep

HOW = {
    "Gmail": ("https://myaccount.google.com/apppasswords",
              "1. 按「打開 Google 的頁面」，登入你的 Google 帳號。\n2. 名稱隨便填，例如「小管家」，按「建立」。\n3. 把畫面上那 16 個英文字母貼到下面。\n"
              "如果頁面說不能用，要先在 Google 帳號的「安全性」打開「兩步驟驗證」。"),
    "Yahoo": ("https://tw.help.yahoo.com/kb/SLN15241.html",
              "1. 按「打開 Yahoo 的頁面」，點裡面的「帳號安全性頁面」並登入。\n2. 在「外部連線」底下按「建立應用程式密碼」，名稱填「小管家」，按「產生密碼」。\n3. 把畫面上那 16 個英文字母貼到下面。\n"
              "Yahoo 說要用你平常登入 Yahoo 的那個瀏覽器，不要用無痕視窗。"),
}


def lab(t="", name="", wrap=False):
    w = QLabel(t)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def btn(t, fn, main=False):
    b = QPushButton(t)
    if main:
        b.setObjectName("main")
    b.clicked.connect(lambda *_: fn())
    b.setCursor(Qt.PointingHandCursor)
    return b


class Try(QThread):
    done = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.fn()
            self.done.emit("")
        except (BoxError, ValueError) as e:
            self.done.emit(str(e))
        except Exception as e:
            self.done.emit(f"連不上（{type(e).__name__}）")


class Setup(QWidget):
    def __init__(self, home, open_box=Box, open_url=lambda u: QDesktopServices.openUrl(QUrl(u))):
        super().__init__()
        self.keep, self.open_box, self.open_url, self.kind, self.t = Keep(home), open_box, open_url, "Gmail", None
        self.setObjectName("root")
        self.setWindowTitle(f"收信員　連接信箱  v{VERSION}")
        self.setMinimumSize(760, 560)
        self.resize(860, 820)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inside = QWidget()
        inside.setObjectName("page")
        area.setWidget(inside)
        outer.addWidget(area)
        v = QVBoxLayout(inside)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)
        h = QHBoxLayout()
        h.addWidget(lab("連接信箱", "title"))
        h.addStretch(1)
        h.addWidget(lab(AUTHOR, "author"))
        h.addWidget(lab("v" + VERSION, "ver"))
        v.addLayout(h)
        v.addWidget(lab("這是收信員，和小管家是兩支程式。你在這裡輸入的密碼會加密，只留在收信員這邊，小管家和 AI 都看不到。", "sub", True))
        self.have = QVBoxLayout()
        self.have.setSpacing(8)
        v.addLayout(self.have)
        c = QFrame()
        c.setObjectName("card")
        g = QVBoxLayout(c)
        g.setContentsMargins(20, 16, 20, 18)
        g.setSpacing(12)
        k = QHBoxLayout()
        k.setSpacing(8)
        self.kinds = {}
        for name in HOW:
            b = QPushButton(name)
            b.setObjectName("tab")
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, n=name: self.pick(n))
            k.addWidget(b)
            self.kinds[name] = b
        k.addStretch(1)
        g.addLayout(k)
        self.how = lab("", "", True)
        g.addWidget(self.how)
        self.b_web = btn("", lambda: self.open_url(HOW[self.kind][0]))
        o = QHBoxLayout()
        o.addWidget(self.b_web)
        o.addStretch(1)
        g.addLayout(o)
        f = QGridLayout()
        f.setHorizontalSpacing(14)
        f.setVerticalSpacing(12)
        self.user, self.pw = QLineEdit(), QLineEdit()
        for i, (t, e) in enumerate((("信箱地址", self.user), ("應用程式密碼", self.pw))):
            e.setObjectName("in")
            e.setAccessibleName(t)
            f.addWidget(lab(t), i, 0)
            f.addWidget(e, i, 1)
        self.pw.setPlaceholderText("16 個英文字母，不是平常登入的密碼")
        self.pw.setEchoMode(QLineEdit.Password)
        self.user.returnPressed.connect(self.pw.setFocus)
        self.pw.returnPressed.connect(self.connect_)
        f.setColumnStretch(1, 1)
        g.addLayout(f)
        self.msg = lab("", "sub", True)
        g.addWidget(self.msg)
        b = QHBoxLayout()
        b.setSpacing(12)
        self.b_go = btn("連接", self.connect_, True)
        b.addWidget(self.b_go)
        self.b_see = btn("看一下密碼", self.see)
        b.addWidget(self.b_see)
        b.addStretch(1)
        b.addWidget(btn("好了，關閉", self.close))
        g.addLayout(b)
        v.addWidget(c)
        v.addStretch(1)
        self.pick("Gmail")
        self.load()
        self.setStyleSheet(theme.qss(theme.colors()))

    def pick(self, n):
        self.kind = n
        for k, b in self.kinds.items():
            b.setChecked(k == n)
        self.how.setText(HOW[n][1])
        self.b_web.setText(f"打開 {'Google' if n == 'Gmail' else n} 的頁面")
        self.user.setPlaceholderText("例如 name@" + ("gmail.com" if n == "Gmail" else "yahoo.com.tw"))
        self.say("")

    def say(self, t, bad=False):
        self.msg.setObjectName("bad" if bad else "ok")
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        self.msg.setText(t)

    def see(self):
        hid = self.pw.echoMode() == QLineEdit.Password
        self.pw.setEchoMode(QLineEdit.Normal if hid else QLineEdit.Password)
        self.b_see.setText("藏起密碼" if hid else "看一下密碼")

    def load(self):
        while self.have.count():
            w = self.have.takeAt(0).widget()
            w.hide()
            w.setParent(None)
            w.deleteLater()
        try:
            names = self.keep.names()
        except ValueError as e:
            return self.say(str(e), True)
        for n in names:
            f = QFrame()
            f.setObjectName("card")
            h = QHBoxLayout(f)
            h.setContentsMargins(20, 10, 12, 10)
            h.addWidget(lab(f"已連接　{n['user']}（{n['kind']}）", "ok"), 1)
            h.addWidget(btn("中斷連接", lambda u=n["user"]: self.drop(u)))
            self.have.addWidget(f)

    def drop(self, u):
        if QMessageBox.question(self, "中斷連接", f"要中斷 {theme.plain(u)} 嗎？\n\n收信員會忘掉密碼，小管家也會拿掉存在這台電腦的信。\n信箱裡的信不受影響。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            try:
                self.keep.drop(u)
            except (OSError, ValueError) as e:
                return self.say(f"沒有成功：{e}", True)
            self.load()
            self.say(f"已經中斷 {u}。如果不再使用，記得也到信箱網站刪掉那組應用程式密碼。")

    def connect_(self):
        """先存（會檢查格式）再真的登入一次；登不進去就不留。"""
        if self.t and self.t.isRunning():
            return
        user, kind, old = self.user.text().strip().lower(), self.kind, set()
        try:
            old = {n["user"] for n in self.keep.names()}
        except ValueError:                         # 設定檔壞了也要能重新連接
            pass
        try:
            host, pw = self.keep.check(kind, user, self.pw.text())
        except ValueError as e:
            return self.say(str(e), True)
        self.b_go.setEnabled(False)
        self.say("正在登入試試看…")

        def work():
            onlyhost.allow(host)
            b = self.open_box(host, user, pw)
            try:
                b.trash_name()                 # 順便確認垃圾桶找得到
            finally:
                b.close()
            self.keep.put(kind, user, pw)

        def done(e):
            self.b_go.setEnabled(True)
            if e:
                return self.say(e, True)
            self.pw.clear()
            self.user.clear()
            self.load()
            self.say(f"{user} 接好了{'，密碼已經換新的' if user in old else ''}。可以再接一個，或按「好了，關閉」。")
        self.t = Try(work)
        self.t.done.connect(done)
        self.t.start()

    def closeEvent(self, e):
        if self.t and self.t.isRunning():
            self.t.wait(5000)
        e.accept()


def run(home) -> int:
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    w = Setup(home)
    w.show()
    return app.exec()
