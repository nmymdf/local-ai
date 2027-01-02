"""主畫面。左邊六頁：聊天、信件（mail.py）、我的硬碟、整理計畫、行事曆、記憶與安全。"""
from __future__ import annotations
import datetime as dt
import gc
import os
import json
import re
import subprocess
import sys
from pathlib import Path
from PySide6.QtCore import QEvent, QLibraryInfo, QLockFile, QObject, QStandardPaths, Qt, QThread, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QTextCursor
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QListWidget, QListWidgetItem, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)
from .. import hands, stay, APP_NAME, AUTHOR, VERSION, firewall, hardware, learn, models, netguard, inside, plans, practice, remind, scan, tube, vault, voice
from ..agent import Agent, parse_name
from ..organize import BASE
from ..llm import Engine, LLMError
from ..sensitive import scrub
from ..think import span
from ..tools import human
from . import theme
from .mail import MailPage
from .talk import Talk
from .nudge import Nudge, Tray, autostart, icon, starts_itself
from .table import Col, ExcelTable


def lab(text="", name="", wrap=False, align=None):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)        # 檔名可能藏標籤，一律當純文字
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    if align:
        w.setAlignment(align)
    return w


def btn(text, fn, main=False):
    b = QPushButton(text)
    if main:
        b.setObjectName("main")
    b.clicked.connect(lambda *_: fn())
    b.setCursor(Qt.PointingHandCursor)
    return b


class Card(QFrame):
    def __init__(self, title=""):
        super().__init__()
        self.setObjectName("card")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(20, 16, 20, 16)
        self.v.setSpacing(10)
        if title:
            self.v.addWidget(lab(title, "h", True))

    def row(self, a, b):
        h = QHBoxLayout()
        x = lab(a, wrap=True)
        h.addWidget(x, 1)
        h.addWidget(lab(b, align=Qt.AlignRight | Qt.AlignVCenter))
        self.v.addLayout(h)

    def buttons(self, *bs):
        h = QHBoxLayout()
        h.setSpacing(12)
        for b in bs:
            h.addWidget(b)
        h.addStretch(1)
        self.v.addLayout(h)


class Job(QThread):
    """在背景做事，畫面不會卡住。"""
    progress = Signal(object)
    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.halt = fn, False

    def run(self):
        try:
            self.ok.emit(self.fn(self))
        except scan.Stopped:
            self.failed.emit("已停止，做到一半的進度有保留。")
        except Exception as e:
            self.failed.emit(str(e) or type(e).__name__)


class Bridge(QObject):
    text = Signal(str)
    card = Signal(object)
    step = Signal(str)


def page(title, sub):
    w = QWidget()
    w.setObjectName("page")
    v = QVBoxLayout(w)
    v.setContentsMargins(28, 22, 28, 22)
    v.setSpacing(14)
    v.addWidget(lab(title, "title"))
    v.addWidget(lab(sub, "sub", True))
    return w, v


def scroller():
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w = QWidget()
    w.setObjectName("page")
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 4, 14, 4)
    v.setSpacing(16)
    a.setWidget(w)
    return a, v


def quiet_bar(area):
    """不用捲的時候看不到捲軸，但位置照樣留著，左右才不會跳動。"""
    bar = area.verticalScrollBar()
    area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)

    def show(a, b):
        bar.setEnabled(b > a)
        bar.setStyleSheet("" if b > a else "QScrollBar::handle:vertical { background:transparent; }")
    bar.rangeChanged.connect(show)
    show(0, 0)


def empty(v):
    while v.count():
        it = v.takeAt(0)
        if w := it.widget():
            w.hide()                        # 先藏起來，新舊畫面才不會疊在一起
            w.setParent(None)
            w.deleteLater()
        elif it.layout():
            empty(it.layout())


def show_in_folder(path):
    if os.name == "nt":
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        except OSError:
            pass                            # 檔案在別台電腦上：不連過去


def open_it(o) -> str:
    """真的去打開。只開文件、照片、影音和幾個 Windows 內建程式；最後再檢查一次。回傳空字串代表成功。"""
    try:
        if os.name != "nt":
            return ""
        if "app" in o:
            if o["app"] not in hands.APPS.values():
                return "這個程式我不能開。"
            os.startfile(o["app"])
        elif "folder" in o:
            os.startfile(str(Path.home() / o["folder"]) if o["folder"] in hands.PLACES.values() else "")
        elif o.get("dir"):
            if not os.path.isdir(o["path"]):
                return "這個資料夾已經不在原來的地方了。"
            os.startfile(o["path"], "explore")
        elif not hands.can_open(o["path"], o.get("root")):
            return "檔案已經不在原來的地方，或不能這樣打開。"
        else:
            os.startfile(o["path"])
        return ""
    except OSError:
        return "打不開。可能沒有安裝可以開它的程式。"


class Ask(QPlainTextEdit):
    send = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("ask")
        self.setPlaceholderText("想聊什麼，或要我幫什麼忙？（Enter 送出，Shift+Enter 換行）")
        self.setFixedHeight(74)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.send.emit()
        else:
            super().keyPressEvent(e)


class PlanTable(ExcelTable):
    def __init__(self, db):
        self.db, self.rows, self.plan, self.locked = db, [], None, False
        super().__init__([Col("on", "搬", "check", 50), Col("name", "檔案", "label", 220), Col("src", "現在的位置", "label", 160),
                          Col("dst", "要搬到", "label", 300, stretch=True), Col("reason", "原因", "label", 230)])
        self.setTextElideMode(Qt.ElideMiddle)      # 太長時留頭留尾，看得到最後一層資料夾

    def load(self, plan):
        self.plan = plan
        self.rows = self.db.q("SELECT * FROM moves WHERE plan=? ORDER BY id LIMIT 2000", (plan,)) if plan else []
        r = self.db.one("SELECT status FROM plans WHERE id=?", (plan,)) if plan else None
        self.locked = not r or r["status"] != "waiting"
        self.roots = [x["path"] for x in self.db.q("SELECT path FROM roots")]
        self.refresh()

    def row_count(self):
        return len(self.rows)

    def _short(self, p):
        for r in sorted(self.roots, key=len, reverse=True):
            if p.startswith(r):
                return os.path.relpath(os.path.dirname(p), r)
        return os.path.dirname(p)

    def cell_text(self, r, k):
        x = self.rows[r]
        if k == "name":
            return os.path.basename(x["src"])
        if k in ("src", "dst"):
            s = self._short(x[k])
            if s.startswith(BASE + os.sep):
                s = os.sep.join(s.split(os.sep)[-2:])      # 只留最後兩層，完整位置在提示裡
            return "最外層" if s == "." else s
        return x["note"] or x["reason"]

    def cell_check(self, r, k):
        return None if self.locked else bool(self.rows[r]["chosen"])

    def set_check(self, r, k, v):
        self.db.run("UPDATE moves SET chosen=? WHERE id=?", (int(v), self.rows[r]["id"]))
        self.rows[r] = self.db.one("SELECT * FROM moves WHERE id=?", (self.rows[r]["id"],))

    def decorate(self, r, items):
        for k, it in items.items():
            it.setToolTip(theme.plain(self.rows[r]["src"] if k in ("name", "src") else self.rows[r]["dst"] if k == "dst" else ""))


class EventTable(ExcelTable):
    KEYS = ("day", "time", "title", "note")
    REMIND = ["不提醒", *remind.AHEAD]
    EVERY = ["不重複", *remind.EVERY.values()]

    def __init__(self, db):
        self.db, self.rows, self.draft, self.picked = db, [], {}, set()
        super().__init__([Col("on", "", "check", 50), Col("day", "日期", "text", 210), Col("time", "時間", "text", 95), Col("title", "什麼事", "text", 300, stretch=True),
                          Col("remind", "提醒", "combo", 135, self.REMIND), Col("every", "重複", "combo", 145, self.EVERY), Col("note", "備註", "text", 150)], blank_row=True, row_height=50)
        self.load()

    def load(self):
        self.rows = sorted(({**dict(r), "next": remind.shown(r)} for r in self.db.q("SELECT * FROM events")), key=lambda r: (r["next"], r["time"] or "", r["id"]))
        self.picked &= {r["id"] for r in self.rows}
        self.refresh()
        for i, k in enumerate(c.key for c in self.cols):
            if self.draft.get(k):
                self._loading = True
                self.item(len(self.rows), i).setText(self.draft[k])
                self._loading = False

    def row_count(self):
        return len(self.rows)

    def cell_text(self, r, k):
        if k == "day":                                 # 會重複的顯示下一次
            d = self.rows[r]["next"]
            return f"{d}（{'一二三四五六日'[dt.date.fromisoformat(d).weekday()]}）"
        if k == "remind":
            return self.rows[r]["remind"] or "不提醒"
        if k == "every":
            return remind.every_name(self.rows[r]["every"]) or "不重複"
        return self.rows[r][k] or ""

    def resizeEvent(self, e):
        """視窗小的時候，其他欄收窄，「什麼事」一定要看得到。"""
        super().resizeEvent(e)
        wide = self.viewport().width() > 1000
        for i, w in ((1, 210 if wide else 206), (2, 95 if wide else 84), (4, 135 if wide else 118), (5, 145 if wide else 122), (6, 150 if wide else 92)):
            if self.columnWidth(i) != w:
                self.setColumnWidth(i, w)

    def decorate(self, r, items):
        for k in ("remind", "every"):
            if not self.rows[r][k]:
                items[k].setForeground(QBrush(QColor(140, 144, 152)))

    def cell_check(self, r, k):
        return self.rows[r]["id"] in self.picked

    def set_check(self, r, k, v):
        (self.picked.add if v else self.picked.discard)(self.rows[r]["id"])

    @staticmethod
    def parse(k, t):
        """回傳整理過的值；None 代表錯誤。"""
        t = t.strip()
        if k == "day":
            m = re.fullmatch(r"(?:(\d{4})[-/.年])?(\d{1,2})[-/.月](\d{1,2})日?(?:（.）)?", t)
            if not m:                                  # 「明天」「下週三」也可以
                s = span(t) if len(t) <= 6 else None
                return s[0].isoformat() if s and s[0] == s[1] else None
            try:
                today = dt.date.today()
                d = dt.date(int(m[1] or today.year), int(m[2]), int(m[3]))
                if not m[1] and d < today - dt.timedelta(days=30):     # 沒打年份又過很久了，就是明年
                    d = d.replace(year=d.year + 1)
                return d.isoformat()
            except ValueError:
                return None
        if k == "time" and t:
            m = re.fullmatch(r"(\d{1,2})[:：]?(\d{2})", t)
            if m:
                return f"{int(m[1]):02d}:{m[2]}" if int(m[1]) < 24 and int(m[2]) < 60 else None
            c = remind.clock(t) if len(t) <= 8 else None        # 「下午三點半」也可以
            return f"{c[0]:02d}:{c[1]:02d}" if c and c[2].strip() == t else None
        return scrub(t)[0]

    def set_value(self, r, k, text):
        if r < len(self.rows) and k in ("remind", "every"):
            v = {"不提醒": "", "不重複": ""}.get(text, text if k == "remind" else next((a for a, b in remind.EVERY.items() if b == text), self.rows[r][k] if text == remind.every_name(self.rows[r][k]) else ""))
            if v != self.rows[r][k]:
                self.db.run(f"UPDATE events SET {k}=? WHERE id=?", (v, self.rows[r]["id"]))
                remind.fresh(self.db, self.rows[r]["id"])
            return True
        if r < len(self.rows) and text == self.cell_text(r, k):
            return True                                # 沒改就不動：每月 31 號顯示成 2 月 28 號，不可以被存成 28 號
        v = self.parse(k, text)
        if r < len(self.rows):
            if v is None or (k == "title" and not v):
                return False
            self.db.run(f"UPDATE events SET {k}=? WHERE id=?", (v, self.rows[r]["id"]))
            if k in ("day", "time"):
                remind.fresh(self.db, self.rows[r]["id"])
        else:
            if not text.strip():
                self.draft.pop(k, None)
                return True
            if v is None:
                return False
            self.draft[k] = v
            if self.draft.get("day") and self.draft.get("title"):       # 填完就自動存
                self.db.run("INSERT INTO events(day,time,title,note,made) VALUES(?,?,?,?,?)", (*(self.draft.get(x, "") for x in self.KEYS), dt.datetime.now().strftime(remind.F)))
                self.draft = {}
                self.errors = {}
        return True

    def _after_commit(self):
        self.load()
        self.changed.emit()


class MemoryTable(ExcelTable):
    """記得的事：直接在格子裡改，最下面空白列可以自己加。"""

    def __init__(self, db):
        self.db, self.rows, self.picked = db, [], set()
        super().__init__([Col("on", "", "check", 50), Col("text", "記得的事", "text", 500, stretch=True), Col("how", "怎麼來的", "label", 190)], blank_row=True, row_height=48)
        self.load()

    def load(self):
        self.rows = [dict(r) for r in self.db.q("SELECT * FROM memory ORDER BY id")]
        self.picked &= {r["id"] for r in self.rows}
        self.refresh()
        self.setFixedHeight(self.horizontalHeader().sizeHint().height() + 48 * (len(self.rows) + 1) + 22)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def row_count(self):
        return len(self.rows)

    def cell_text(self, r, k):
        x = self.rows[r]
        return x["text"] if k == "text" else ("觀察後你同意的" if x["key"] else "你告訴我的")

    def cell_check(self, r, k):
        return self.rows[r]["id"] in self.picked

    def set_check(self, r, k, v):
        (self.picked.add if v else self.picked.discard)(self.rows[r]["id"])

    def set_value(self, r, k, text):
        t, hidden = scrub(text.strip())
        if r >= len(self.rows) and not t:
            return True
        if not t or hidden or len(t) > 200:          # 空白、有卡號密碼、太長都不存
            return False
        if r < len(self.rows):
            self.db.run("UPDATE memory SET text=? WHERE id=?", (t, self.rows[r]["id"]))
        else:
            self.db.run("INSERT INTO memory(text,created) VALUES(?,?)", (t, dt.datetime.now().isoformat(" ", "seconds")))
        return True

    def _after_commit(self):
        self.load()
        self.changed.emit()


class Main(QMainWindow):
    def __init__(self, db, data_dir, base=None, asleep=False):
        super().__init__()
        self.db, self.data_dir, self.base, self.engine_exe, self.hw = db, str(data_dir), base, None, None
        self.agent = Agent(db)
        self.engine = None
        self.engine_error = ""
        self.asleep, self.quitting, self.tray, self.nudge = asleep, False, None, None
        self.jobs: list[Job] = []
        self.busy = None
        self.setMinimumSize(1100, 700)
        self.setWindowTitle(f"{APP_NAME}  v{VERSION}")
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._top())
        h = QHBoxLayout()
        h.setSpacing(0)
        v.addLayout(h, 1)
        self.stack = QStackedWidget()
        h.addWidget(self._side())
        h.addWidget(self.stack, 1)
        for f in (self._chat, self._disks, self._plans, self._calendar, self._safety, lambda: MailPage(self)):
            self.stack.addWidget(f())
        self.mail = self.stack.widget(5)
        self.apply_theme()
        QApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.talk_ = None                    # 語音，第一次用到才載入
        self.asking = not self.db.get("name")
        self.new_chat()
        QApplication.instance().installEventFilter(self)
        if not asleep:                       # 待命的時候不載入 AI，不占記憶體
            QTimer.singleShot(50, self.start_engine)

    def apply_theme(self, dark=None):
        self.setStyleSheet(theme.qss(theme.colors(dark), int(self.db.get("font", "15"))))

    # ---------- 外框
    def _top(self):
        f = QFrame()
        f.setObjectName("top")
        h = QHBoxLayout(f)
        h.setContentsMargins(24, 12, 24, 12)
        h.setSpacing(18)
        h.addWidget(lab(APP_NAME, "title"))
        self.state = lab("", "sub")
        h.addWidget(self.state)
        h.addStretch(1)
        h.addWidget(lab(AUTHOR, "author"))
        h.addWidget(lab("v" + VERSION, "ver"))
        return f

    def _side(self):
        f = QFrame()
        f.setObjectName("side")
        f.setFixedWidth(256)
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 16, 12, 16)
        v.setSpacing(4)
        v.addWidget(btn("＋ 新對話", self.new_chat, True))
        v.addSpacing(8)
        self.convs = QListWidget()
        self.convs.setObjectName("convs")
        self.convs.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.convs.setTextElideMode(Qt.ElideRight)
        self.convs.itemClicked.connect(lambda it: self.open_chat(it.data(Qt.UserRole)))
        self.convs.itemActivated.connect(lambda it: self.open_chat(it.data(Qt.UserRole)))
        v.addWidget(self.convs, 1)
        line = QFrame()
        line.setObjectName("line")
        line.setFixedHeight(1)
        v.addSpacing(6)
        v.addWidget(line)
        v.addSpacing(6)
        self.nav = {}
        for i, t in ((5, "信件"), (1, "我的硬碟"), (2, "整理計畫"), (3, "行事曆"), (4, "記憶與安全")):
            b = QPushButton(t)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, i=i: self.go(i))
            v.addWidget(b)
            self.nav[i] = b
        v.addSpacing(8)
        self.light = lab("離線・資料只在這台電腦", "ok", False, Qt.AlignCenter)
        v.addWidget(self.light)
        return f

    def go(self, i):
        self.stack.setCurrentIndex(i)
        for j, b in self.nav.items():
            b.setChecked(i == j)
        if i:
            self.convs.clearSelection()
        else:
            self.load_convs()
        {1: self.load_disks, 2: self.load_plans, 3: lambda: self.ev.load(), 4: self.load_safety, 5: self.mail.load}.get(i, self.ask.setFocus)()

    def load_convs(self):
        self.convs.clear()
        for r in self.db.q("SELECT id,title FROM convs ORDER BY updated DESC,id DESC LIMIT 200"):
            it = QListWidgetItem(r["title"])
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(theme.plain(r["title"]))
            self.convs.addItem(it)
            if r["id"] == self.agent.conv:
                self.convs.setCurrentItem(it)

    def job(self, fn, ok, progress=None, fail=None):
        j = Job(fn)
        j.ok.connect(ok)
        j.failed.connect(fail or (lambda m: QMessageBox.warning(self, APP_NAME, theme.plain(m))))
        if progress:
            j.progress.connect(progress)
        j.finished.connect(lambda: self.jobs.remove(j))
        self.jobs.append(j)
        j.start()
        return j

    # ---------- AI 引擎
    def start_engine(self):
        self.state.setText("正在看這台電腦的顯示卡…")
        base, prefer = self.base, self.db.get("model")
        def look(j):
            return hardware.detect(base, prefer, Path(self.data_dir), models.shared(self.db, hardware.CATALOG, lambda: j.halt)) if base else None
        self.job(look, self._hw_ready, fail=lambda m: self.state.setText("基本功能模式"))

    def _hw_ready(self, c):
        self.hw = c
        if c:
            sig, old = hardware.signature(c), self.db.get("gpu")
            if sig != old:
                self.db.set("gpu", sig)
                if old and c.gpu:
                    self._add(lab(f"我發現顯示卡換成 {c.gpu.name} 了，已經自動調整好。" +
                                  (f"這張卡跑得動更聰明的模型，可以到「記憶與安全」看看。" if c.better else ""), wrap=True))
        if not (c and c.exe and c.model):
            self.state.setText("基本功能模式（還沒裝 AI 模型）")
            if c and c.exe and c.better:
                self._add(self.install_card(c.better))
            elif c and c.exe:
                self._add(lab(hardware.too_small(c), wrap=True))
            return
        self.engine_exe = c.exe
        self.state.setText("AI 正在醒過來…")
        def work(j):
            # 先照挑好的方式開；顯示卡那條路開不起來，就退回只用處理器，不讓使用者卡住
            for extra in ([c.args, ["--device", "none"]] if c.gpu else [c.args]):
                e = Engine(c.exe, c.model, extra=extra, keep=None if stay.synced(self.data_dir) else self.data_dir)
                try:
                    e.start(stop=lambda: j.halt)
                    self.agent.warm(e)          # 先讀一次開場白，第一句話才不用等
                    return e, extra is c.args
                except LLMError as err:
                    e.close()
                    last = err
                    if j.halt:
                        break
            raise last
        def done(r):
            self.engine = self.agent.engine = r[0]
            if not r[1]:
                c.mode, c.speed = "只用處理器（顯示卡沒有啟動成功）", "很慢"
            self.state.setText("AI 已準備好")
            self.agent.read_guide()                # 趁他還沒說話，先讀好「怎麼拆步驟」，第一次交代事情才不用多等
        def fail(m):
            self.engine_error = m
            self.state.setText("AI 沒有啟動，先用基本功能（原因在「記憶與安全」）")
        self.job(work, done, fail=fail)

    def install_card(self, m):
        w = Card("裝上 AI 大腦")
        w.v.addWidget(lab(f"現在只有基本功能。適合這台電腦的是「{m.title}」（{human(m.mib << 20)}）。" + ("這台電腦跑得動，但會比較慢。" if getattr(self.hw, "slow", False) else ""), wrap=True))
        w.v.addWidget(lab("・電腦裡已經有了：按「我已經有了」，選那個檔案。直接用那一份，不會複製，也不會搬動。\n・還沒有：按「打開下載」，下載完再按「我下載好了」。", wrap=True))
        msg = lab("我自己不上網，也不會自己翻你的硬碟。", "sub", True)
        w.v.addWidget(msg)
        def go():
            QDesktopServices.openUrl(QUrl(m.url))
            msg.setText("瀏覽器正在下載。下載完再按「我下載好了」。")
        def ready():
            f, why = models.find(self.downloads(), m)
            if not f:
                msg.setText(why + "。")
                return
            done.setEnabled(False)
            def end(t):
                msg.setText(t)
                done.setEnabled(True)
            def ok(_):
                end("裝好了！「下載」裡的那個檔案你可以自己刪掉。")
                for b in (have_, open_, done):
                    b.hide()
                self.start_engine()
            self.job(lambda j: models.install(f, m, Path(self.data_dir), lambda a, b: j.progress.emit((a, b)), lambda: j.halt), ok,
                     lambda x: msg.setText(f"正在核對並安裝… {x[0] * 100 // x[1]}%"), lambda t: end(t + "。"))
        def have():
            p = QFileDialog.getOpenFileName(self, f"選「{m.file}」", "", "AI 模型 (*.gguf)")[0]
            if not p:
                return
            p = os.path.normpath(p)
            before, why = self.db.get("model_at"), models.use(self.db, Path(p), hardware.CATALOG)
            if self.db.get("model_at") != p:
                msg.setText(why)
                return
            pick = next(x for x in hardware.CATALOG if x.file.lower() == os.path.basename(p).lower())
            for b in (have_, open_, done):
                b.setEnabled(False)
            show = scrub(p)[0]
            def work(j):
                n = [0]
                def step():                                     # 每讀 8 MB 叫一次
                    n[0] += 8
                    j.progress.emit(min(99, n[0] * 100 // pick.mib))
                    return j.halt
                return models.genuine(self.db, Path(p), pick, step)
            def end(ok):
                if ok:
                    msg.setText(f"找到了：{show}\n以後就用這一個，不用再選。")
                    for b in (have_, open_, done):
                        b.hide()
                    self.start_engine()
                    return
                self.db.set("model_at", before)
                msg.setText("這個檔案和官方的不一樣，可能沒有下載完，我先不用。")
                for b in (have_, open_, done):
                    b.setEnabled(True)
            msg.setText(f"找到了：{show}\n正在核對是不是官方的檔案…")
            self.job(work, end, lambda x: msg.setText(f"找到了：{show}\n以後就用這一個，不用再選。正在核對是不是官方的檔案… {x}%"), lambda t: end(False))
        have_, open_, done = btn("我已經有了", have, True), btn("打開下載", go), btn("我下載好了", ready)
        w.buttons(have_, open_, done)
        return w

    def downloads(self):
        return QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

    # ---------- 聊天
    def _chat(self):
        w = QWidget()
        w.setObjectName("page")
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 12, 10, 18)      # 右邊 14 留給捲軸，上下的東西才會對齊
        v.setSpacing(10)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 14, 0)
        self.chat_title = lab("", "sub")
        self.b_drop = btn("刪除這個對話", self.drop_chat)
        self.b_drop.setObjectName("quiet")
        top.addWidget(self.chat_title, 1)
        top.addWidget(self.b_drop)
        v.addLayout(top)
        self.chat_area, outer = scroller()
        outer.setContentsMargins(0, 0, 0, 0)
        self.col = QWidget()
        self.col.setMaximumWidth(920)
        self.talk = QVBoxLayout(self.col)
        self.talk.setContentsMargins(4, 4, 4, 4)
        self.talk.setSpacing(16)
        outer.addLayout(self._center(self.col))
        self.chat_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        v.addWidget(self.chat_area, 1)
        bar = self.chat_area.verticalScrollBar()
        self._stick = True
        bar.valueChanged.connect(lambda x: setattr(self, "_stick", x >= bar.maximum() - 60))
        bar.rangeChanged.connect(lambda a, b: self._stick and bar.setValue(b))
        quiet_bar(self.chat_area)
        self.strip = QFrame()
        self.strip.setObjectName("card")
        sv = QHBoxLayout(self.strip)
        sv.setContentsMargins(18, 10, 12, 10)
        sv.setSpacing(12)
        self.strip_msg = lab("", wrap=True)
        self.b_said = btn("我講完了", lambda: self.talk_ and self.talk_.finish(), True)
        self.b_over = btn("結束", lambda: self.talk_ and self.talk_.end())
        sv.addWidget(self.strip_msg, 1)
        sv.addWidget(self.b_said)
        sv.addWidget(self.b_over)
        self.strip.hide()
        box = QWidget()
        box.setMaximumWidth(920)
        bv = QVBoxLayout(box)
        bv.setContentsMargins(4, 0, 4, 0)
        bv.setSpacing(10)
        bv.addWidget(self.strip)
        h = QHBoxLayout()
        bv.addLayout(h)
        h.setSpacing(12)
        self.ask = Ask()
        self.ask.send.connect(self.say)
        self.send = btn("送出", self._send_or_stop, True)
        self.send.setFixedSize(112, 74)
        self.b_mic = btn("用講的", self.toggle_voice)
        self.b_mic.setFixedSize(112, 74)
        h.addWidget(self.ask, 1)
        h.addWidget(self.b_mic)
        h.addWidget(self.send)
        row = self._center(box)
        row.setContentsMargins(0, 0, 14, 0)
        v.addLayout(row)
        note = lab("小管家是離線的小型 AI，會說錯。重要的事請再查證。", "tiny", False, Qt.AlignCenter)
        note.setContentsMargins(0, 0, 14, 0)
        v.addWidget(note)
        return w

    @staticmethod
    def _center(w):
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(w, 1000)
        h.addStretch(1)
        return h

    def _add(self, w, mine=False):
        h = QHBoxLayout()
        if mine:
            h.addStretch(1)
            h.addWidget(w, 0)
        else:
            h.addWidget(w, 1)
        self.talk.insertLayout(self.talk.count() - 1, h)

    def _clear_talk(self):
        empty(self.talk)
        self.talk.addStretch(1)

    CHIPS = ("陪我聊聊天", "幫我寫一段話", "練英文", "電腦裡有什麼？", "有沒有重複的檔案？", "整理照片")

    def new_chat(self):
        if self.busy:
            return
        if self.talk_ and self.talk_.now != "off":
            self.talk_.end()
        self.agent.open(None)
        self._clear_talk()
        self.go(0)
        self.chat_title.setText("")
        self.b_drop.hide()
        self.hello = QWidget()
        v = QVBoxLayout(self.hello)
        v.setContentsMargins(0, 90, 0, 0)
        v.setSpacing(14)
        name = self.db.get("name")
        v.addWidget(lab("你好！我是小管家" if self.asking else f"{name}，今天想聊什麼？", "big", True, Qt.AlignCenter))
        if self.asking:
            v.addWidget(lab("我該怎麼稱呼你呢？在下面告訴我就好。", "h", True, Qt.AlignCenter))
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(btn("先跳過", lambda: self._named("朋友")))
            row.addStretch(1)
            v.addLayout(row)
        else:
            v.addWidget(lab("什麼都可以聊。找檔案、整理照片、記行程，也交給我。", "sub", True, Qt.AlignCenter))
            v.addSpacing(10)
            g = QGridLayout()
            g.setSpacing(12)
            for i, t in enumerate(self.CHIPS):
                b = btn(t, lambda t=t: self.practice_menu() if t == "練英文" else self.say(t))
                b.setMinimumWidth(210)
                g.addWidget(b, i // 3, i % 3 + 1)
            g.setColumnStretch(0, 1)
            g.setColumnStretch(4, 1)
            v.addLayout(g)
        self._add(self.hello)
        if getattr(self, "hw", None) and not self.hw.model and self.hw.exe and self.hw.better:
            self._add(self.install_card(self.hw.better))
        self.ask.setFocus()

    # ---------- 練英文
    def practice_menu(self):
        if self.busy:
            return
        self.agent.open(None)
        self._clear_talk()
        self.go(0)
        self.chat_title.setText("")
        self.b_drop.hide()
        self.hello = w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 60, 0, 0)
        v.setSpacing(14)
        v.addWidget(lab("想練哪一種情境？", "big", True, Qt.AlignCenter))
        v.addWidget(lab("我會先用英文開口。講錯沒關係，我會先回答你，再告訴你更好的說法。聽不懂就說中文。", "sub", True, Qt.AlignCenter))
        v.addSpacing(8)
        g = QGridLayout()
        g.setSpacing(12)
        items = [(k, x[0]) for k, x in practice.SCENES.items()]
        if self.db.one("SELECT 1 FROM practice"):
            items.append(("review", "複習講錯的"))
        for i, (k, t) in enumerate(items):
            b = btn(t, lambda k=k: self.start_practice(k))
            b.setMinimumWidth(210)
            g.addWidget(b, i // 3, i % 3 + 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(4, 1)
        v.addLayout(g)
        self._add(w)

    def start_practice(self, k):
        if self.busy:
            return
        first = self.agent.practice(k)
        self.open_chat(self.agent.conv)
        if not self.engine:
            self._add(lab("還沒裝 AI 模型，目前沒辦法跟你對話。按「新對話」可以看怎麼安裝。", "bad", True))
        elif not voice.missing(self.data_dir):
            self.toggle_voice(first)

    # ---------- 語音
    def toggle_voice(self, first=""):
        """first：小管家先開口說的話。"""
        t = self.talk_
        if t and t.now != "off" and not first:
            return t.end()
        if self.busy:
            return
        need = voice.missing(self.data_dir)
        if need:
            if getattr(self, "hello", None):
                self.hello.hide()
                self.hello = None
            self._add(self.voice_card(need))
            return
        if t is None:
            self.b_mic.setEnabled(False)
            self._strip("正在準備聲音，第一次要等幾秒…")
            return self.job(lambda j: self.make_talk(), lambda t: self._talk_ready(t, first), fail=lambda m: (self.b_mic.setEnabled(True), self._strip("聲音沒有準備好：" + m, end=True)))
        self._talk_go(first)

    def make_talk(self):
        return Talk(self.data_dir, float(self.db.get("speed", "1.0")))

    def _talk_ready(self, t, first):
        t.moveToThread(self.thread())
        self.talk_ = t
        self.b_mic.setEnabled(True)
        t.begin()
        t.state.connect(self._talk_state)
        t.part.connect(lambda x: self._strip("在聽：" + scrub(x)[0], True))
        t.heard.connect(self._talk_heard)
        t.ended.connect(lambda why: self._strip(why, end=True) if why else self.strip.hide())
        self._talk_go(first)

    def _talk_go(self, first):
        if first is None:
            return
        try:
            self.talk_.start()
        except Exception:
            self._strip("找不到麥克風。請看看麥克風有沒有接好，再到 Windows 設定的「隱私權 → 麥克風」允許應用程式使用。", end=True)
            return
        if first:
            self.talk_.reply()
            self.talk_.done(first)

    def _strip(self, msg, said=False, end=False):
        self.strip_msg.setText(msg)
        self.b_said.setVisible(said)
        self.b_over.setVisible(not end)
        self.strip.show()
        self._stick = True

    def _talk_state(self, st):
        self.b_mic.setText("用講的" if st == "off" else "結束")
        if st == "listen":
            self._strip("麥克風開著，你慢慢講。停下來我才會回答。")
        elif st == "think":
            self._strip("想一想…")
        elif st == "speak":
            self._strip("說話中。點一下畫面，我就停下來聽你說。")

    def _talk_heard(self, text):
        if self.stack.currentIndex():
            self.go(0)
        self.say(text, aloud=True)

    def eventFilter(self, o, e):
        # 說話時，點畫面任何地方（「結束」除外）就閉嘴
        if e.type() == QEvent.MouseButtonPress and self.talk_ and self.talk_.now == "speak" and isinstance(o, QWidget) and o.window() is self and o not in (self.b_over, self.b_mic):
            if self.busy:
                self.busy.halt = True
            self.talk_.hush()
            return True
        return super().eventFilter(o, e)

    def voice_card(self, need):
        w = Card("裝上聲音")
        w.v.addWidget(lab(f"要下載 {len(need)} 個檔案，共 {human(sum(p.mib for p in need) << 20)}，只要一次。裝好就能用講的，也能練英文，一樣不用上網。", wrap=True))
        w.v.addWidget(lab("1. 按「打開下載」，瀏覽器會開始下載。如果它問能不能下載多個檔案，請按允許。\n2. 全部下載完，回來按「我下載好了」。", wrap=True))
        msg = lab("聽：SenseVoice（FunASR，阿里巴巴）　說：Qwen3-TTS（Qwen，Apache-2.0）", "sub", True)
        w.v.addWidget(msg)
        def go():
            for i, p in enumerate(voice.missing(self.data_dir)):
                QTimer.singleShot(1500 * i, lambda p=p: QDesktopServices.openUrl(QUrl(p.url)))
            msg.setText("瀏覽器正在下載。全部下載完再按「我下載好了」。")
        def ready():
            todo, found = voice.missing(self.data_dir), []
            for p in todo:
                f, why = models.find(self.downloads(), p)
                if not f:
                    msg.setText(f"「{p.title}」：{why}。")
                    return
                found.append((f, p))
            done.setEnabled(False)
            def work(j):
                for i, (f, p) in enumerate(found):
                    voice.install(f, p, self.data_dir, lambda a, b, i=i: j.progress.emit((i * b + a, len(found) * b)), lambda: j.halt)
            def ok(_):
                msg.setText("裝好了！按「用講的」就可以開始。「下載」裡的檔案你可以自己刪掉。")
                open_.hide()
                done.hide()
            self.job(work, ok, lambda x: msg.setText(f"正在核對並安裝… {x[0] * 100 // x[1]}%"), lambda t: (msg.setText(t + "。"), done.setEnabled(True)))
        open_, done = btn("打開下載", go, True), btn("我下載好了", ready)
        w.buttons(open_, done)
        return w

    VOICE_HINT = "按下去要等幾秒才會出聲。覺得太快或太慢，對話時說「講慢一點」就好。"

    def try_voice(self, k):
        t = self.talk_
        text = "How are you today? Let's have a chat." if k == "en" else "你好，這是我的聲音，你覺得怎麼樣？"
        def go():
            if self.talk_.now == "off":
                self.talk_.sample(text)
        if t is None:
            self.voice_msg.setText("正在準備聲音，第一次要等一下…")
            def ok(x):
                self.voice_msg.setText(self.VOICE_HINT)
                self._talk_ready(x, None)
                self.strip.hide()
                go()
            self.job(lambda j: self.make_talk(), ok, fail=lambda m: self.voice_msg.setText("聲音沒有準備好：" + m))
        else:
            go()

    def _named(self, name):
        self.db.set("name", name)
        self.asking = False
        self.new_chat()
        n = self.db.one("SELECT COUNT(*) n FROM files")["n"]
        if not n:
            self._add(lab("想讓我幫忙找檔案，先到左邊「我的硬碟」加入一個位置。我只看，不會動任何檔案。", "sub", True, Qt.AlignCenter))

    def open_chat(self, conv):
        if self.busy or not conv:
            return
        self.agent.open(conv)
        self._clear_talk()
        self.hello = None
        self._stick = True
        rows = self.db.q("SELECT * FROM chat WHERE conv=? ORDER BY id DESC LIMIT 100", (conv,))
        for m in reversed(rows):
            if m["role"] == "user":
                self._bubble(m["text"])
            else:
                self._reply(m["text"])
                for c in json.loads(m["cards"] or "[]"):
                    self._add(self.card(c))
        self.chat_title.setText(self.db.one("SELECT title FROM convs WHERE id=?", (conv,))["title"])
        self.b_drop.show()
        self.go(0)

    def drop_chat(self):
        if self.busy or not self.agent.conv:
            return
        if QMessageBox.question(self, "刪除對話", "要刪除這個對話嗎？刪掉就找不回來了。", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.agent.drop(self.agent.conv)
            self.new_chat()

    def _bubble(self, shown):
        me = QFrame()
        me.setObjectName("me")
        mv = QVBoxLayout(me)
        mv.setContentsMargins(18, 12, 18, 12)
        long = len(shown) > 24 or "\n" in shown
        l = lab(shown, wrap=long)
        l.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if long:
            l.setMinimumWidth(min(560, 24 * max(8, max(map(len, shown.split("\n"))))))
        l.setMaximumWidth(600)
        mv.addWidget(l)
        self._add(me, True)

    def _reply(self, text):
        out = lab(text, wrap=True)
        out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._add(out)
        return out

    def _copy(self, text):
        QApplication.clipboard().setText(text)

    def _send_or_stop(self):
        if self.busy:
            self.busy.halt = True
            self.send.setEnabled(False)
        else:
            self.say()

    def say(self, text=None, aloud=False):
        t = (text or self.ask.toPlainText()).strip()
        if not t or self.busy:
            return
        if text is None:
            self.ask.clear()
        if self.asking:
            name = parse_name(t)
            if name:
                return self._named(name)
        if re.fullmatch(r"(我想|我要|來|陪我|幫我)?練(習)?(一下)?英文(吧|好了)?[。！!]?", t) and not aloud:
            self.ask.clear()
            return self.practice_menu()
        if self.talk_ and self.talk_.now != "off" and (m := re.search(r"^.{0,4}(講|說)(話)?.{0,2}(慢|快)(一)?點|\b(slow down|slower|faster)\b", t, re.I)) and len(t) < 24:
            slow = "慢" in m[0] or "slow" in m[0].lower()
            v_ = round(min(1.3, max(0.7, self.talk_.mouth.speed + (-0.12 if slow else 0.12))), 2)
            self.talk_.mouth.speed = v_
            self.db.set("speed", v_)
            self._bubble(t)
            msg = ("Okay, I'll speak more slowly." if slow else "Okay, I'll speak a little faster.") if voice.english(t) else ("我講慢一點。" if slow else "我講快一點。")
            self._reply(msg)
            self.talk_.reply()
            self.talk_.done(msg)
            return
        if getattr(self, "hello", None):
            self.hello.hide()
            self.hello = None
        self._stick = True
        loud = bool(self.talk_ and self.talk_.now != "off")
        if loud:
            self.talk_.reply()
        self._bubble(scrub(t)[0])
        wait = lab("想一想…", "sub")
        out = self._reply("")
        out.hide()
        self._add(wait)
        br = Bridge()
        cards = []
        def live(x):
            if x:
                out.setText(x)
                out.show()
                if loud:
                    self.talk_.feed(x)
        br.step.connect(lambda s: wait.setText(s + "…"))
        br.text.connect(live)
        br.card.connect(cards.append)
        def done(text):
            wait.hide()
            out.setText(text)
            out.show()
            if loud:
                self.talk_.done(text)
            if len(text) > 80:
                b = btn("複製", lambda: self._copy(text))
                b.setObjectName("quiet")
                h = QHBoxLayout()
                h.addWidget(b)
                h.addStretch(1)
                self.talk.insertLayout(self.talk.count() - 1, h)
            # 同一種卡片只留最後一張，畫面才不會亂；要不要記下來放最後
            last = {c["type"]: c for c in cards}
            if o := last.pop("open", None):
                if m := open_it(o):
                    self._add(lab(m, "sub", True))
            for c in sorted(last.values(), key=lambda c: c["type"] == "learn"):
                self._add(self.card(c))
            self._idle()
        self.busy = self.job(lambda j: self.agent.ask(t, br.text.emit, br.card.emit, br.step.emit, lambda: j.halt, loud), done,
                             fail=lambda m: (wait.setText("出了一點問題：" + m), loud and self.talk_.done(""), self._idle()))
        self.busy.bridge = br
        self.send.setText("停止")

    def _idle(self):
        self.busy = None
        self.send.setText("送出")
        self.send.setEnabled(True)
        if self.agent.conv:
            self.chat_title.setText(self.db.one("SELECT title FROM convs WHERE id=?", (self.agent.conv,))["title"])
            self.b_drop.show()
        if self.stack.currentIndex() == 0:
            self.load_convs()
            self.ask.setFocus()

    def card(self, c):
        k = c["type"]
        if k == "learn":
            w = Card("要我記下來嗎？")
            w.v.addWidget(lab(f"「{c['text']}」", wrap=True))
            def pick(yes):
                learn.answer(self.db, c["key"], c["text"], yes)
                empty(w.v)
                w.v.addWidget(lab("好，記住了。到「記憶與安全」隨時可以改或刪。" if yes else "好，不記。", "sub", True))
            w.buttons(btn("好，記下來", lambda: pick(True), True), btn("不用", lambda: pick(False)))
            return w
        if k == "overview":
            w = Card(f"{c['count']:,} 個檔案，共 {human(c['bytes'])}")
            for kind, n, b in c["kinds"][:7]:
                w.row(kind, f"{n:,} 個　{human(b)}")
            w.v.addWidget(lab(f"已確認重複 {c['dup']['count']:,} 個（{human(c['dup']['bytes'])}）　日期不確定的照片影片 {c['unsure']:,} 個", "sub", True))
            return w
        if k == "files":
            w = Card(c.get("title") or f"找到 {c['total']:,} 個，共 {human(c['bytes'])}")
            for r in c["rows"][:6]:
                h = QHBoxLayout()
                h.setSpacing(14)
                tx = QVBoxLayout()
                tx.setSpacing(2)
                tx.addWidget(lab(scrub(r["name"])[0], wrap=True))
                rel = os.path.relpath(r["folder"], r["root"])
                tx.addWidget(lab(("最外層" if rel == "." else rel) + (f"　{r['taken'][:10]}" if r["taken"] else "") + (f"　{r['important']}" if r["important"] else ""), "sub", True))
                h.addLayout(tx, 1)
                h.addWidget(btn("打開位置", lambda p=r["path"]: show_in_folder(p)))
                w.v.addLayout(h)
            if c["total"] > 6:
                w.v.addWidget(lab(f"還有 {c['total'] - 6:,} 個。說得更仔細一點，我可以幫你縮小範圍。", "sub", True))
            return w
        if k == "dups":
            w = Card(f"多出來的重複檔案 {c['extra']:,} 個，占 {human(c['bytes'])}")
            for g in c["rows"][:4]:
                w.row(scrub(g[0]["name"])[0], f"共 {len(g)} 份，每份 {human(g[0]['size'])}")
            w.buttons(btn("列出集中計畫", lambda: self.say("把重複檔案集中起來"), True))
            return w
        if k == "plan":
            w = Card(f"計畫：{c['title']}（{c['count']:,} 個檔案）")
            for f, n in c["folders"][:6]:
                w.row(f, f"{n:,} 個")
            if c["blocked"]:
                w.v.addWidget(lab(f"另外有 {c['blocked']:,} 個不能搬，已經排除。", "sub", True))
            w.v.addWidget(lab("還沒有動任何檔案。看過計畫再決定。", "sub", True))
            w.buttons(btn("看計畫", lambda: self.open_plan(c["plan"]), True))
            return w
        if c["type"] == "mails":
            w = Card(f"信件　{c['total']:,} 封")
            for r in c["rows"][:8]:
                w.row(f"{r['who']}　{r['subject']}", f"期限 {r['due']}" if r["due"] else r["grp"])
            w.buttons(btn("到信件頁看", lambda: self.go(5), True))
            return w
        if c["type"] == "tube":
            w = Card("在 YouTube 找影片")
            w.v.addWidget(lab(f"要搜尋的字：{c['words']}", wrap=True))
            tell = lab("按下去，會用你的瀏覽器打開 YouTube。只有上面這幾個字會送出去，檔案和聊天都不會。", "sub", True)
            w.v.addWidget(tell)
            go = btn("用瀏覽器打開 YouTube", lambda: None, True)
            def start():
                ok = QDesktopServices.openUrl(QUrl(tube.link(c["words"])))
                tell.setText("已經用你的瀏覽器打開了。" if ok else "瀏覽器沒有打開。你可以自己開 YouTube，搜尋上面這幾個字。")
                go.setText("再開一次")
            go.clicked.connect(start)
            def change():
                self.ask.setPlainText(f"YouTube 搜尋：{c['words']}")
                self.ask.moveCursor(QTextCursor.End)
                self.ask.setFocus()
            w.buttons(go, btn("換幾個字", change))
            return w
        if c["type"] == "standby":
            w = Card("要準時提醒你，小管家要一直開著")
            w.v.addWidget(lab("現在這樣，關掉視窗就不會提醒；下次打開才補說。要讓它在右下角待命嗎？待命時不開 AI，幾乎不占記憶體。", "sub", True))
            def choose(n):
                self.set_standby(n)
                empty(w.v)
                w.v.addWidget(lab(("好，開著的時候才提醒。", "好，關掉視窗後會留在右下角，時間到就說。", "好，以後開機就會自己在右下角待命。")[n] + "要改的話，到「行事曆」右下角。", "sub", True))
            w.buttons(btn("開機就待命", lambda: choose(2), True), btn("關掉視窗也待命", lambda: choose(1)), btn("不用", lambda: choose(0)))
            return w
        w = Card("已記到行事曆" if c.get("added") else "行程")
        for r in c["rows"][:8]:
            w.row(r["title"], f"{r['day']}　{r['time'] or '全天'}" + (f"　{remind.every_name(r['every'])}" if r.get("every") else ""))
        return w

    # ---------- 我的硬碟
    def _disks(self):
        w, v = page("我的硬碟", "掃描只看不動。只有打開「可以搬移」的位置，才能在你同意之後搬檔案；建議只開放備用硬碟。")
        h = QHBoxLayout()
        self.b_add = btn("加入位置", self.add_root, True)
        self.b_stop = btn("停止", self.stop_scan)
        self.b_stop.hide()
        h.addWidget(self.b_add)
        h.addWidget(self.b_stop)
        h.addStretch(1)
        v.addLayout(h)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        v.addWidget(self.bar)
        self.scan_msg = lab("", "sub", True)
        v.addWidget(self.scan_msg)
        a, self.roots_v = scroller()
        v.addWidget(a, 1)
        self.scanning = None
        return w

    def load_disks(self):
        empty(self.roots_v)
        rows = self.db.q("SELECT * FROM roots ORDER BY path")
        for r in rows:
            c = Card(r["path"])
            t = self.db.one("SELECT COUNT(*) n,SUM(size) b FROM files WHERE root=?", (r["path"],))
            s = self.db.one("SELECT * FROM scans WHERE root=? AND finished IS NOT NULL ORDER BY id DESC", (r["path"],))
            c.v.addWidget(lab(f"{t['n']:,} 個檔案，{human(t['b'])}" + (f"　上次掃描 {s['finished'][:16]}　跳過系統資料夾 {s['locked_dirs']:,} 個" if s else "　還沒掃描完") +
                              (f"　讀不到 {s['errors']:,} 個" if s and s["errors"] else ""), "sub", True))
            c.v.addWidget(lab("可以搬移（仍要你每次同意）" if r["can_move"] else "只看不動", "ok" if not r["can_move"] else "bad"))
            others = [x["path"] for x in rows if x["path"] != r["path"]]
            more = [btn("核對備份", lambda p=r["path"], c=c, o=others: self.ask_compare(c, p, o))] if others else []
            c.buttons(btn("重新掃描", lambda p=r["path"]: self.do_scan(p)), *more,
                      btn("改成只看不動" if r["can_move"] else "開放搬移", lambda p=r["path"], m=r["can_move"]: self.toggle_move(p, m)))
            self.roots_v.addWidget(c)
        if not rows:
            self.roots_v.addWidget(lab("還沒有加入任何位置。按「加入位置」，選一顆硬碟或一個資料夾。\n第一次可以先選一個小資料夾試試看。", "sub", True))
        self.roots_v.addStretch(1)

    def ask_compare(self, card, src, others):
        """選要跟哪一邊比。直接在卡片上選，不跳視窗。"""
        if self.scanning:
            return
        card.v.addWidget(lab("要核對哪一份備份？我會看這裡的每個檔案，備份裡是不是都有、內容一不一樣。只看不動。", "sub", True))
        card.buttons(*[btn(o, lambda o=o: self.do_compare(src, o)) for o in others[:4]])

    def do_compare(self, src, dst):
        if self.scanning:
            return
        self.b_stop.show()
        self.bar.show()
        self.bar.setRange(0, 0)
        self.b_add.setEnabled(False)
        def work(j):
            for p in (src, dst):             # 先重新看過兩邊，才不會拿舊資料比
                scan.scan(self.db, p, lambda n, b, f: j.progress.emit((0, n)), lambda: j.halt)
            return scan.compare(self.db, src, dst, lambda i, n: j.progress.emit((n, i)), lambda: j.halt)
        def prog(x):
            if x[0]:
                self.bar.setRange(0, x[0])
                self.bar.setValue(x[1])
                self.scan_msg.setText(f"核對內容：{x[1]:,} / {x[0]:,}（要把兩邊都讀一遍，大硬碟會很久）")
            else:
                self.scan_msg.setText(f"先看過兩邊：{x[1]:,} 個檔案")
        def ok(r):
            bad = len(r["missing"]) + len(r["different"]) + len(r["unread"])
            aside = "、".join([f"系統資料夾 {r['system']:,} 個"] * bool(r["system"]) + [f"連結 {r['links']:,} 個"] * bool(r["links"]))
            aside = f"（{aside}沒有核對，裡面如果有你的東西要自己看過。）" if aside else ""
            end("這裡一個檔案都沒有，沒有東西可以核對。" + aside if not bad and not r["same"] else
                "備份完整：" + f"{r['same']:,} 個檔案全部都在，內容一模一樣。" + aside if not bad else
                f"備份還不完整：少了 {len(r['missing']):,} 個，內容不同 {len(r['different']):,} 個，讀不到 {len(r['unread']):,} 個；一樣的有 {r['same']:,} 個。" + aside)
            if bad:
                w = Card("需要注意的檔案")
                for why, k in (("備份裡沒有", "missing"), ("內容不同", "different"), ("讀不到", "unread")):
                    for f in r[k][:8]:
                        w.row(os.path.relpath(f, src), why)
                w.v.addWidget(lab("只列出每種的前 8 個。", "sub"))
                self.roots_v.insertWidget(0, w)
        end = lambda m: self._scan_end(m)
        self.scanning = self.job(work, ok, prog, end)

    def _scan_end(self, msg):
        self.scanning = None
        self.b_stop.hide()
        self.bar.hide()
        self.b_add.setEnabled(True)
        self.scan_msg.setText(msg)
        self.load_disks()

    def add_root(self):
        p = QFileDialog.getExistingDirectory(self, "選一顆硬碟或資料夾")
        if p:
            self.do_scan(os.path.normpath(p))

    def toggle_move(self, p, on):
        if not on and QMessageBox.question(self, "開放搬移", f"{theme.plain(p)}\n\n開放之後，你按「同意，開始搬」時，這裡的檔案才會被搬動。\n建議只開放複製出來的備用硬碟。\n\n要開放嗎？",
                                           QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.db.run("UPDATE roots SET can_move=? WHERE path=?", (0 if on else 1, p))
        self.load_disks()

    def stop_scan(self):
        if self.scanning:
            self.scanning.halt = True

    def do_scan(self, p):
        if self.scanning:
            return
        for b in (self.b_stop, self.bar):
            b.show()
        self.b_add.setEnabled(False)
        self.bar.setRange(0, 0)
        def work(j):
            r = scan.scan(self.db, p, lambda n, b, f: j.progress.emit(("scan", n, b, f)), lambda: j.halt)
            scan.hash_duplicates(self.db, lambda i, n: j.progress.emit(("dup", i, n, "")), lambda: j.halt)
            inside.build(self.db, lambda i, n: j.progress.emit(("doc", i, n, "")), lambda: j.halt)
            inside.look(self.db, lambda i, n: j.progress.emit(("look", i, n, "")), lambda: j.halt)
            return r
        def prog(x):
            if x[0] == "scan":
                self.scan_msg.setText(f"看過 {x[1]:,} 個檔案，{human(x[2])}　{scrub(x[3])[0][-60:]}")
            else:
                self.bar.setRange(0, max(1, x[2]))
                self.bar.setValue(x[1])
                self.scan_msg.setText(f"{ {'doc': '看文件內容', 'look': '看掃描件和收據上的字（可以停止，下次接著看）'}.get(x[0], '比對重複') }：{x[1]:,} / {x[2]:,}")
        end = self._scan_end
        self.scanning = self.job(work, lambda r: end(f"掃描完成：{r['files']:,} 個檔案，{human(r['bytes'])}。按「新對話」就可以問我了。"), prog, end)

    # ---------- 整理計畫
    def _plans(self):
        w, v = page("整理計畫", "打勾的才會搬。搬完不滿意，可以整批復原。這個程式沒有刪除檔案的功能。")
        h = QHBoxLayout()
        h.setSpacing(12)
        self.b_prev, self.b_next = btn("上一個計畫", lambda: self.step_plan(-1)), btn("下一個計畫", lambda: self.step_plan(1))
        self.plan_title = lab("", "h", True)
        h.addWidget(self.plan_title, 1)
        h.addWidget(self.b_prev)
        h.addWidget(self.b_next)
        v.addLayout(h)
        self.plan_msg = lab("", "sub", True)
        v.addWidget(self.plan_msg)
        self.pt = PlanTable(self.db)
        self.pt.checked_changed.connect(self._plan_count)
        v.addWidget(self.pt, 1)
        g = QHBoxLayout()
        g.setSpacing(12)
        self.b_go, self.b_undo = btn("同意，開始搬", self.run_plan, True), btn("復原這一批", self.undo_plan)
        self.b_all, self.b_none = btn("全部打勾", lambda: self.check_all(1)), btn("全部取消", lambda: self.check_all(0))
        for b in (self.b_all, self.b_none):
            g.addWidget(b)
        g.addStretch(1)
        for b in (self.b_undo, self.b_go):
            g.addWidget(b)
        v.addLayout(g)
        self.cur_plan = None
        return w

    def open_plan(self, pid):
        self.cur_plan = pid
        self.go(2)

    def step_plan(self, d):
        ids = [r["id"] for r in self.db.q("SELECT id FROM plans ORDER BY id")]
        if self.cur_plan in ids:
            self.cur_plan = ids[max(0, min(len(ids) - 1, ids.index(self.cur_plan) + d))]
            self.load_plans()

    def check_all(self, v):
        self.db.run("UPDATE moves SET chosen=? WHERE plan=?", (v, self.cur_plan))
        self.load_plans()

    def load_plans(self):
        ids = [r["id"] for r in self.db.q("SELECT id FROM plans ORDER BY id")]
        if self.cur_plan not in ids:
            self.cur_plan = ids[-1] if ids else None
        self.pt.load(self.cur_plan)
        p = self.db.one("SELECT * FROM plans WHERE id=?", (self.cur_plan,)) if ids else None
        self.plan_title.setText(p["title"] if p else "還沒有計畫")
        wait = bool(p) and p["status"] == "waiting"
        for b in (self.b_go, self.b_all, self.b_none):
            b.setVisible(wait)
        self.b_undo.setVisible(bool(p) and p["status"] == "done")
        i = ids.index(self.cur_plan) if ids else 0
        self.b_prev.setEnabled(i > 0)
        self.b_next.setEnabled(i < len(ids) - 1)
        self._plan_count()

    def _plan_count(self):
        if not self.cur_plan:
            self.plan_msg.setText("到「聊天」跟我說「整理照片」，我會先列出計畫給你看。")
            return
        st = self.db.one("SELECT status FROM plans WHERE id=?", (self.cur_plan,))["status"]
        n = self.db.one("SELECT COUNT(*) n,SUM(chosen) c,SUM(status='done') d,SUM(status='skipped') s,SUM(size*chosen) b FROM moves WHERE plan=?", (self.cur_plan,))
        self.plan_msg.setText({"waiting": f"共 {n['n']:,} 個，打勾 {n['c'] or 0:,} 個（{human(n['b'])}）。會放在「整理好的資料」裡，還沒有動任何檔案。" + ("畫面只列前 2,000 個。" if n["n"] > 2000 else ""),
                               "done": f"已搬 {n['d'] or 0:,} 個，跳過 {n['s'] or 0:,} 個。", "undone": "已經復原，檔案都回到原位。",
                               "running": "正在搬…", "cancelled": "沒有搬動任何檔案。"}[st])
        self.b_go.setEnabled(bool(n["c"]))

    def run_plan(self):
        pid = self.cur_plan
        n = self.db.one("SELECT SUM(chosen) c FROM moves WHERE plan=?", (pid,))["c"] or 0
        if QMessageBox.question(self, "開始搬", f"要搬 {n:,} 個檔案。搬完可以整批復原。\n\n確定嗎？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        ok = plans.approve(self.db, pid)
        hint = learn.from_plan(self.db, pid)
        if hint and QMessageBox.question(self, "要我記下來嗎？", f"我發現你留著一個資料夾沒有搬。\n\n以後{theme.plain(hint['text'])}，要記下來嗎？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            learn.answer(self.db, hint["key"], hint["text"], True)
        elif hint:
            learn.answer(self.db, hint["key"], hint["text"], False)
        self._moving(lambda j: plans.execute(self.db, pid, ok, lambda i, n: j.progress.emit((i, n)), lambda: j.halt),
                     lambda r: f"搬好 {r['done']:,} 個" + (f"，跳過 {r['skipped']:,} 個（原因寫在表格裡）" if r["skipped"] else "") + "。")

    def undo_plan(self):
        pid = self.cur_plan
        if QMessageBox.question(self, "復原", "要把這一批檔案全部搬回原來的位置嗎？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._moving(lambda j: plans.undo(self.db, pid, lambda i, n: j.progress.emit((i, n))),
                         lambda r: f"已搬回 {r['back']:,} 個。" + (f"有 {len(r['stuck']):,} 個搬不回去，原因寫在表格裡。" if r["stuck"] else ""))

    def _moving(self, fn, msg):
        for b in (self.b_go, self.b_undo, self.b_all, self.b_none):
            b.setEnabled(False)
        def end(m):
            for b in (self.b_go, self.b_undo, self.b_all, self.b_none):
                b.setEnabled(True)
            self.load_plans()
            self.plan_msg.setText(m)
        self.job(fn, lambda r: end(msg(r)), lambda x: self.plan_msg.setText(f"{x[0]:,} / {x[1]:,}"), end)

    # ---------- 行事曆
    def _calendar(self):
        w, v = page("行事曆", "直接在格子裡輸入，最下面那一列可以新增。填好日期和什麼事就會自動存。")
        self.ev = EventTable(self.db)
        self.ev.changed.connect(lambda: self.nudge and self.nudge.check())
        v.addWidget(self.ev, 1)
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addWidget(btn("刪除打勾的", self.del_events))
        h.addStretch(1)
        self.stand_msg = lab("", "sub")
        h.addWidget(self.stand_msg)
        self.stand_b = [btn(t, lambda n=n: self.set_standby(n)) for n, t in enumerate(self.STANDBY)]
        for b in self.stand_b:
            b.setObjectName("tab")
            b.setCheckable(True)
            h.addWidget(b)
        v.addLayout(h)
        self.show_standby()
        return w

    # 提醒要準時，小管家就要開著。要不要待命由他決定，沒選之前不會自己留在背景
    STANDBY = ("開著才提醒", "關掉視窗也待命", "開機就待命")

    def standby(self) -> int:
        return int(self.db.get("standby") or 0)

    def show_standby(self):
        n = self.standby()
        self.stand_msg.setText("提醒")
        for i, b in enumerate(self.stand_b):
            b.setChecked(i == n)

    def set_standby(self, n):
        try:
            if not autostart(n == 2) and n == 2 and os.name == "nt":
                n = 1
        except OSError:
            n = min(n, 1)
            QMessageBox.information(self, APP_NAME, "Windows 不讓我設定開機自動啟動，先幫你設成「關掉視窗也待命」。")
        self.db.set("standby", str(n))
        self.show_standby()
        self.use_tray()

    def use_tray(self):
        if self.standby() and self.tray is None:
            self.tray = Tray(self)
        if self.tray:
            self.tray.setVisible(bool(self.standby()))

    def watch_reminders(self, home=None):
        self.nudge = Nudge(self.db, self.ev.load)
        self.use_tray()
        knock = Path(home) / "knock" if home else None
        last = [knock.stat().st_mtime if knock and knock.exists() else 0]

        def tick():
            self.nudge.check()

        def listen():                            # 他又按了一次圖示：把已經開著的叫出來
            if knock and knock.exists() and (m := knock.stat().st_mtime) != last[0]:
                last[0] = m
                self.wake()
        for ms, fn in ((10_000, tick), (700, listen)):
            t = QTimer(self)
            t.timeout.connect(fn)
            t.start(ms)
        QTimer.singleShot(1500, tick)

    def wake(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        if self.asleep:
            self.asleep = False
            self.start_engine()

    def rest(self):
        """關掉視窗：留在右下角等時間到，AI 先停掉，把記憶體還給電腦。"""
        self.hide()
        self.asleep = True
        if self.engine:
            self.engine.close()
            self.engine = self.agent.engine = None
        self.state.setText("待命中")

    def quit_all(self):
        self.quitting = True
        self.show()                                  # 要先看得到，關閉時的提示才不會躲起來
        if self.close():
            QApplication.quit()

    def del_events(self):
        ids = list(self.ev.picked)
        if ids and QMessageBox.question(self, "刪除行程", f"要刪除 {len(ids)} 筆行程嗎？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.db.con.executemany("DELETE FROM events WHERE id=?", [(i,) for i in ids])
            self.db.con.commit()
            self.ev.picked.clear()
            self.ev.load()

    # ---------- 記憶與安全
    def _safety(self):
        w, v = page("記憶與安全", "我記得什麼、怎麼防護，都在這裡，隨時可以檢查。")
        a, self.safe_v = scroller()
        v.addWidget(a, 1)
        self.test_result = None
        return w

    def exes(self):
        me = sys.executable
        return [e for e in (me if getattr(sys, "frozen", False) else None, self.engine_exe) if e]

    def load_safety(self):
        empty(self.safe_v)
        c = Card("網路防護")
        st = firewall.status(self.exes())
        c.v.addWidget(lab("第一道：程式內部只准連自己這台電腦　已開啟", "ok", True))
        c.v.addWidget(lab({True: "第二道：Windows 防火牆　已擋住", False: "第二道：Windows 防火牆　還沒設定", None: "第二道：Windows 防火牆　只有在 Windows 上才能檢查"}[st],
                          "ok" if st else "bad", True))
        c.v.addWidget(lab("收信員是另一支程式，連了信箱才會動；它只准連 Gmail 或 Yahoo 的信箱主機，沒有 AI，也不能寄信。", "sub", True))
        for name, ok, why in self.test_result or []:
            c.row(name, ("✓ " if ok else "✗ ") + why)
        bs = [btn("測試防護", self.test_net, True)]
        if st is False:
            bs.append(btn("設定防火牆", self.set_firewall))
        c.buttons(*bs)
        self.safe_v.addWidget(c)
        c = Card("這台電腦和 AI")
        h = self.hw
        if h:
            c.row("顯示卡", f"{h.gpu.name}（{human(h.gpu.total << 20)}）" if h.gpu else "沒有可用的顯示卡")
            c.row("記憶體", human(h.ram << 20))
            c.row("AI 模型", Path(h.model).stem if h.model else "還沒裝")
            if h.model:
                c.row("運作方式", f"{h.mode}，{h.speed}")
            if self.engine_error:
                c.v.addWidget(lab("AI 沒有啟動的原因：" + self.engine_error, "bad", True))
            if h.better:
                c.v.addWidget(lab(f"這台電腦跑得動更聰明的「{h.better.title}」，要下載 {human(h.better.mib << 20)}。" + ("會比現在慢。" if h.slow else ""), "sub", True))
        else:
            c.v.addWidget(lab("還沒裝 AI 模型，目前用基本功能。", "sub", True))
        self.safe_v.addWidget(c)
        c = Card("我記得的事")
        c.v.addWidget(lab("直接在格子裡改，最下面可以自己加。學到的習慣，都是問過你才記的。", "sub", True))
        self.mem = MemoryTable(self.db)
        c.v.addWidget(self.mem)
        learning = learn.on(self.db)
        c.buttons(btn("刪除打勾的", self.forget), btn("暫停學習我的習慣" if learning else "繼續學習我的習慣", self.toggle_learn), btn("全部忘掉", self.forget_all))
        self.safe_v.addWidget(c)
        c = Card("聲音")
        if voice.missing(self.data_dir):
            c.v.addWidget(lab("還沒裝聲音。在聊天按「用講的」就會教你怎麼裝。", "sub", True))
        else:
            c.v.addWidget(lab("中文是 Serena，英文老師是 Claire。", wrap=True))
            self.voice_msg = lab(self.VOICE_HINT, "sub", True)
            c.v.addWidget(self.voice_msg)
            c.buttons(btn("試聽中文", lambda: self.try_voice("zh")), btn("試聽英文", lambda: self.try_voice("en")))
        self.safe_v.addWidget(c)
        c = Card("怎麼稱呼你")
        c.row(self.db.get("name") or "還沒告訴我", "想改的話，在聊天說「以後叫我○○」")
        self.safe_v.addWidget(c)
        c = Card("聊天紀錄")
        n = self.db.one("SELECT COUNT(*) n FROM chat")["n"]
        c.v.addWidget(lab(f"這台電腦裡存了 {n:,} 句。整個資料庫都加密，只有你的 Windows 帳號打得開。卡號、身分證號、護照號碼、帳號、密碼會先遮住才存。", "sub", True))
        c.buttons(btn("清除聊天紀錄", self.clear_chat))
        self.safe_v.addWidget(c)
        self.safe_v.addStretch(1)

    def test_net(self):
        self.job(lambda j: netguard.self_test() + stay.check(), lambda r: (setattr(self, "test_result", r), self.load_safety()))

    def watch_net(self):
        """每 10 秒問一次 Windows：小管家和它的 AI 有沒有任何對外連線。有的話馬上停掉 AI，並且講出來。"""
        t = QTimer(self)
        t.timeout.connect(lambda: self.on_leak(stay.leaks()))
        t.start(10_000)

    def on_leak(self, found):
        if not found:
            return
        if self.busy:
            self.busy.halt = True
        if self.engine:
            self.engine.close()
            self.engine = self.agent.engine = None
        self.engine_error = "發現對外連線（" + "、".join(found[:3]) + "），為了安全已經停掉。"
        self.light.setText("發現對外連線・已停")
        self.light.setObjectName("bad")
        self.light.style().unpolish(self.light)
        self.light.style().polish(self.light)
        self.state.setText("為了安全，AI 已停掉（原因在「記憶與安全」）")

    def set_firewall(self):
        if firewall.install(self.exes(), self.data_dir):
            QTimer.singleShot(2500, self.load_safety)

    def forget(self):
        ids = list(self.mem.picked)
        if ids and QMessageBox.question(self, "忘掉", f"要忘掉打勾的 {len(ids)} 件事嗎？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            for i in ids:
                learn.forget(self.db, i)
            self.load_safety()

    def toggle_learn(self):
        self.db.set("learning", "0" if learn.on(self.db) else "1")
        self.load_safety()

    def forget_all(self):
        if QMessageBox.question(self, "全部忘掉", "要把記得的事和學到的習慣全部忘掉嗎？忘掉就找不回來了。\n（檔案目錄、行事曆、聊天紀錄不受影響）",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            learn.forget_all(self.db)
            self.load_safety()

    def clear_chat(self):
        if QMessageBox.question(self, "清除聊天紀錄", "要清除全部聊天紀錄嗎？清掉就找不回來了。", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.db.run("DELETE FROM chat")
            self.db.run("DELETE FROM convs")
            self.new_chat()
            self.go(4)
            self.load_safety()

    def closeEvent(self, e):
        if any(b.isVisible() and not b.isEnabled() for b in (self.b_go, self.b_undo)) and self.jobs:
            QMessageBox.information(self, APP_NAME, "檔案還在搬，等它搬完再關。")
            e.ignore()
            return
        if self.mail.moving:
            QMessageBox.information(self, APP_NAME, "信還在搬，等它搬完再關。")
            e.ignore()
            return
        if self.standby() and not self.quitting and self.tray:
            if self.busy:
                self.busy.halt = True
            self.rest()
            e.ignore()
            return
        for j in list(self.jobs):
            j.halt = True
        if self.mail.man:
            self.mail.halt()
        if self.talk_:
            self.talk_.shutdown()
        if self.engine:
            self.engine.close()
        for j in list(self.jobs):
            j.wait(8000)
        if self.nudge:
            self.nudge.hide()
        e.accept()
        QApplication.quit()


def data_home():
    return Path(os.environ.get("BUTLER_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "LocalButler")


def tidy_here(app):
    """Python 回收用不到的東西時，可能剛好在背景執行緒，碰到畫面元件會當掉。改成只在畫面這條執行緒定時回收。"""
    gc.disable()
    n = [0]

    def go():
        n[0] += 1
        gc.collect(2 if n[0] % 30 == 0 else 1)
    t = QTimer(app)
    t.timeout.connect(go)
    t.start(2000)


def selftest(app, w, out):
    """打包後自動測試用：真的開啟、掃描、問一句、關閉。只用暫存資料夾。"""
    import tempfile
    import time
    out.mkdir(parents=True, exist_ok=True)
    log = []
    def wait(c, sec):
        t = time.time()
        while time.time() - t < sec and not c():
            app.processEvents()
            time.sleep(0.02)
        return bool(c())
    try:
        w.db.set("name", "測試員")
        w.asking = False
        w.new_chat()
        d = Path(tempfile.mkdtemp())
        (d / "租約 2023.txt").write_text("每月租金兩萬元", encoding="utf-8")
        log.append(f"AI 啟動 {wait(lambda: w.engine, 240)} {w.state.text()} {w.hw and (w.hw.engine, w.hw.gpu, w.hw.mode)}")
        w.do_scan(str(d))
        log.append(f"掃描 {wait(lambda: not w.scanning, 90)}")
        hit = [x["row"]["name"] for x in inside.find(w.db, ["兩萬"])]
        log.append(f"搜內容 {hit}")
        w.say("幫我找租約")
        log.append(f"回答 {wait(lambda: not w.busy, 120)}")
        wait(lambda: False, 1)
        w.grab().save(str(out / "exe.png"))
        w.db.run("INSERT INTO memory(text,created) VALUES('加密檢查字串甲乙丙','')")
        raw = b"".join(p.read_bytes() for p in Path(w.data_dir).glob("butler.*"))
        locked = bool(raw) and "加密檢查字串甲乙丙".encode() not in raw and vault.PLAIN not in raw
        log.append(f"資料庫已加密 {locked}")
        good = locked and hit == ["租約 2023.txt"] and bool(w.engine) and w.db.one("SELECT COUNT(*) n FROM files")["n"] == 1 and all(x[1] for x in netguard.self_test())
        log.append("最後一句：" + w.db.one("SELECT text FROM chat ORDER BY id DESC")["text"])
    except Exception as e:
        good = False
        log.append(repr(e))
    w.close()
    (out / "report.txt").write_text("\n".join([*log, "通過" if good else "失敗"]), encoding="utf-8")
    return 0 if good else 1


def main():
    netguard.install()
    stay.quiet()
    from ..db import DB
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(icon())
    app.setQuitOnLastWindowClosed(False)
    tr = QTranslator(app)
    if tr.load("qtbase_zh_TW", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)          # 「是／否」按鈕用中文
    home = data_home()
    home.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(home / "running.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(300):                       # 已經開著一個：叫它出來，不要兩個同時用同一份資料
        (home / "knock").write_text(dt.datetime.now().isoformat(), encoding="utf-8")
        return 0
    try:
        path, key = vault.unlock(home)
    except vault.CannotOpen as e:
        # 打不開就講清楚，讓他決定；舊檔案只改名收好，不刪
        if QMessageBox.question(None, APP_NAME, f"{theme.plain(e)}。\n\n要重新開始嗎？舊的資料會改名收好，不會刪掉。\n選「否」就先關閉，什麼都不改。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return 1
        vault.set_aside(home)
        path, key = vault.unlock(home)
    db = DB(path, key)
    plans.recover(db)
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parents[2]
    asleep = "--tray" in sys.argv and db.get("standby") in ("1", "2")
    w = Main(db, home, base, asleep=asleep)
    w.resize(1360, 860)
    if not asleep:
        w.show()
    if db.get("standby") == "2" and getattr(sys, "frozen", False) and sys.executable.lower() not in starts_itself().lower():
        autostart(True)                                 # 換過資料夾：把開機啟動改到現在這一支
    tidy_here(app)
    stay.keep_clipboard(app)
    w.watch_net()
    w.watch_reminders(home)
    if os.environ.get("BUTLER_SELFTEST"):
        return selftest(app, w, Path(os.environ["BUTLER_SELFTEST"]))
    return app.exec()
