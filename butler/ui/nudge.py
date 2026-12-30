"""右下角跳出來的提醒，和「關掉視窗後待命」。提醒不搶走他正在打字的地方。"""
from __future__ import annotations
import datetime as dt
import os
import sys
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget
from .. import APP_NAME, remind
from ..think import nice
from . import theme

SHOW = 3                                   # 一次最多疊幾件，其他的按掉一件再出來


def said_at(r, now) -> str:
    """幾點的事；錯過的要講清楚是什麼時候。"""
    d, t = dt.date.fromisoformat(r["on"]), dt.time.fromisoformat(r["time"] or remind.NINE)
    when = remind._say(t) if r["time"] else "整天"
    if d == now.date():
        text = f"今天{when}"
    elif d == now.date() - dt.timedelta(days=1):
        text = f"昨天{when}"
    else:
        text = f"{nice(d, now.date())}{when}"
    if r["late"] and dt.datetime.combine(d, t) < now:
        return f"{'剛才' if d == now.date() else '之前'}沒說到　原本是 {text}"
    return text


class Nudge(QWidget):
    """每件一張卡：什麼事、幾點；「知道了」「10 分鐘後再說」。"""

    def __init__(self, db, changed=lambda: None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.db, self.changed, self.ids = db, changed, ()
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(12)

    def check(self, now=None):
        """到時間的有變才重畫；新的來了響一聲。"""
        now = now or dt.datetime.now()
        rows = remind.due(self.db, now)
        ids = tuple((r["id"], r["on"], r["at"]) for r in rows)
        if ids == self.ids:
            return
        new, self.ids = set(ids) - set(self.ids), ids
        while self.v.count():
            w = self.v.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        if not rows:
            self.hide()
            return
        self.setStyleSheet(theme.qss(theme.colors(), int(self.db.get("font", "15"))))
        for r in rows[:SHOW]:
            self.v.addWidget(self._card(r, now))
        if len(rows) > SHOW:
            self.v.addWidget(self._more(len(rows) - SHOW))
        self.setFixedWidth(500)
        self.adjustSize()
        g = QApplication.primaryScreen().availableGeometry()
        self.move(g.right() - self.width() - 20, g.bottom() - self.height() - 20)
        self.show()
        if new:
            QApplication.beep()

    def _more(self, n):
        f = QFrame()
        f.setObjectName("card")
        h = QHBoxLayout(f)
        h.setContentsMargins(22, 12, 22, 12)
        t = QLabel(f"還有 {n} 件，按掉上面的就會出來。")
        t.setTextFormat(Qt.PlainText)
        t.setObjectName("sub")
        h.addWidget(t)
        return f

    def _card(self, r, now):
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(22, 16, 22, 18)
        v.setSpacing(8)
        for text, name in ((said_at(r, now), "gold"), (r["title"], "h"), (r["note"], "sub")):
            if text:
                w = QLabel(text)
                w.setTextFormat(Qt.PlainText)
                w.setObjectName(name)
                w.setWordWrap(True)
                v.addWidget(w)
        h = QHBoxLayout()
        h.setSpacing(12)
        v.addSpacing(4)
        for text, main, fn in (("知道了", True, lambda: remind.seen(self.db, r["id"], r["on"])), ("10 分鐘後再說", False, lambda: remind.snooze(self.db, r["id"], 10, r["on"])), ("1 小時後", False, lambda: remind.snooze(self.db, r["id"], 60, r["on"]))):
            b = QPushButton(text)
            if main:
                b.setObjectName("main")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, fn=fn: (fn(), self.check(), self.changed()))
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        return f


def icon() -> QIcon:
    p = QPixmap(64, 64)
    p.fill(Qt.transparent)
    q = QPainter(p)
    q.setRenderHint(QPainter.Antialiasing)
    q.setBrush(QColor("#17191d"))
    q.setPen(QColor("#e3b858"))
    q.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    f = QFont("Microsoft JhengHei UI")
    f.setPixelSize(40)
    f.setBold(True)
    q.setFont(f)
    q.drawText(QRectF(0, 0, 64, 62), Qt.AlignCenter, "管")
    q.end()
    return QIcon(p)


class Tray(QSystemTrayIcon):
    def __init__(self, win):
        super().__init__(icon(), win)
        self.setToolTip(f"{APP_NAME}　待命中")
        self.menu = QMenu()
        self.menu.addAction("打開" + APP_NAME, win.wake)
        self.menu.addAction("結束（就不會提醒了）", win.quit_all)
        self.setContextMenu(self.menu)
        self.activated.connect(lambda why: win.wake() if why in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)


# ---------------------------------------------------------------- 開機自動待命（只寫他自己帳號的設定，不用管理員）
_RUN, _NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "LocalButler"


def autostart(on: bool, exe=None) -> bool:
    if os.name != "nt":
        return False
    import winreg as w
    with w.CreateKeyEx(w.HKEY_CURRENT_USER, _RUN, 0, w.KEY_SET_VALUE) as k:
        if on:
            w.SetValueEx(k, _NAME, 0, w.REG_SZ, f'"{exe or sys.executable}" --tray')
        else:
            try:
                w.DeleteValue(k, _NAME)
            except FileNotFoundError:
                pass
    return True


def starts_itself() -> str:
    """現在登記的是哪一支（換過資料夾的話，舊的會叫不到）。"""
    if os.name != "nt":
        return ""
    import winreg as w
    try:
        with w.OpenKey(w.HKEY_CURRENT_USER, _RUN) as k:
            return w.QueryValueEx(k, _NAME)[0]
    except OSError:
        return ""
