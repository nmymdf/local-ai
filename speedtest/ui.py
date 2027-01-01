"""AI 測速的畫面（示意圖 v2，Archie 2027-01-01 同意，26B 優先）。"""
from __future__ import annotations
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)
from butler import netguard, stay
from butler.ui import theme
from . import AUTHOR, VERSION, finder, measure as M


def lab(text="", name="", wrap=True):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.PlainText)
    return w


def btn(text, fn, main=False):
    b = QPushButton(text)
    b.setObjectName("main" if main else "")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: fn())
    return b


def card(*items):
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(22, 16, 22, 16)
    v.setSpacing(6)
    for x in items:
        v.addWidget(x)
    return f


class Bridge(QObject):
    call = Signal(object)                  # 背景工作要改畫面，一律排隊回主畫面做


def extra(c):
    return f"""
QFrame#pick {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:12px; }}
QFrame#pick[on="true"] {{ border:2px solid {c['gold']}; }}
QFrame#pick:hover, QFrame#pick:focus {{ border-color:{c['gold']}; }}
QFrame#dot {{ border:2px solid {c['sub']}; border-radius:12px; background:transparent; }}
QFrame#dot[on="true"] {{ border:7px solid {c['gold']}; }}
"""


class Row(QFrame):
    """一個可以選的模型：點一下，或 Tab 移過來按空白鍵。"""
    def __init__(self, m, on, found, choose):
        super().__init__(objectName="pick")
        self.m, self.choose = m, lambda x: QTimer.singleShot(0, lambda: choose(x))      # 選了會整頁重畫，要等這次點擊處理完
        self.setProperty("on", on)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        h = QHBoxLayout(self)
        h.setContentsMargins(20, 11, 20, 11)
        h.setSpacing(16)
        dot = QFrame(objectName="dot")
        dot.setProperty("on", on)
        dot.setFixedSize(24, 24)
        h.addWidget(dot)
        a, b = QVBoxLayout(), QVBoxLayout()
        a.addWidget(lab(f"{m.short}　{m.hint}", "strong", False))
        a.addWidget(lab(m.about, "sub", False))
        b.addWidget(lab(m.gb, "", False), 0, Qt.AlignRight)
        b.addWidget(lab("找到了", "ok", False) if found else lab("還沒下載", "sub", False), 0, Qt.AlignRight)
        h.addLayout(a)
        h.addStretch()
        h.addLayout(b)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.choose(self.m)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.choose(self.m)
        else:
            super().keyPressEvent(e)


class Main(QMainWindow):
    def __init__(self, base: Path, search=finder.search, test=M.Test, tight=M.tight):
        super().__init__()
        self.base, self._search, self._test, self._tight = Path(base), search, test, tight
        self.m, self.at_file, self.tests, self.test, self.closing = finder.MODELS[0], {}, {}, None, False
        self.state, self.began, self.done, self.at = "", 0.0, [], 0
        self.bridge = Bridge()
        self.bridge.call.connect(lambda f: None if self.closing else f())
        self.setWindowTitle(f"AI 測速 v{VERSION}")
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QFrame(objectName="top")
        h = QHBoxLayout(top)
        h.setContentsMargins(24, 12, 24, 12)
        h.setSpacing(14)
        h.addWidget(lab("AI 測速", "title", False))
        h.addWidget(lab("不會上網，也不會改你的檔案", "sub", False))
        h.addStretch()
        h.addWidget(lab(f"作者：{AUTHOR}", "author", False))
        h.addWidget(lab(f"v{VERSION}", "ver", False))
        v.addWidget(top)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.area, 1)
        self.foot = QWidget()
        self.fh = QHBoxLayout(self.foot)
        self.fh.setContentsMargins(26, 10, 26, 22)
        self.fh.setSpacing(12)
        v.addWidget(self.foot)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.find()

    # ---------- 共用
    def later(self, f):
        try:
            self.bridge.call.emit(f)
        except RuntimeError:                       # 視窗已經關掉
            pass

    def job(self, work, ok, bad=None):
        def go():
            try:
                r = work()
            except Exception as e:                 # 任何意外都要說出來，不可以停在那裡沒反應
                if bad:
                    self.later(lambda e=e: bad(e))
                return
            self.later(lambda: ok(r))
        threading.Thread(target=go, daemon=True).start()

    def show_(self, state, items, buttons):
        self.state = state
        page = QWidget(objectName="page")
        v = QVBoxLayout(page)
        v.setContentsMargins(26, 22, 26, 10)
        v.setSpacing(16)
        for x in items:
            v.addWidget(x)
        v.addStretch()
        self.area.setWidget(page)
        while self.fh.count():
            if w := self.fh.takeAt(0).widget():
                w.hide()
                w.deleteLater()
        for b in buttons:
            self.fh.addWidget(b)
            b.show()
        self.fh.addStretch()
        if buttons:
            buttons[0].setFocus()

    # ---------- 打開：選要測哪一個
    def find(self):
        """只看固定幾個地方，馬上就好，不翻硬碟。"""
        for m in finder.MODELS:
            if (p := self.at_file.get(m.short)) and not finder.wrong(p, m.size):
                continue                                       # 他自己選過的位置還在
            self.at_file[m.short] = self._search(finder.places(self.base, self.downloads()), m.size)
        self.choose()

    def downloads(self):
        return QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

    def choose(self, m=None, bad=""):
        self.m = m = m or self.m
        have = self.at_file.get(m.short)
        items = [lab("要測哪一個？點一下選它。一次測一個。", "sub"), *(Row(x, x is m, self.at_file.get(x.short), self.choose) for x in finder.MODELS)]
        if have:
            warn = self._tight(M.free_ram(), m.size)
            items += [lab(warn, "bad")] if warn else []
            items.append(lab("大約要幾分鐘到十幾分鐘。量的時候先不要用別的程式，數字才準。", "sub"))
            buttons = [btn("開始測速", self.start, True), btn("換一個檔案", self.pick)]
        else:
            items.append(lab("按「用瀏覽器下載」，下載完檔案留在「下載」，再按「我下載好了」。\n想放在別的硬碟也可以，搬過去之後按「我自己選檔案」。", "sub"))
            buttons = [btn("用瀏覽器下載", self.browser, True), btn("我下載好了", self.got), btn("我自己選檔案", self.pick)]
        self.say = lab(bad, "bad")
        self.say.setVisible(bool(bad))
        self.show_("可以開始" if have else "沒有模型", [*items, self.say], buttons)

    def pick(self):
        f, _ = QFileDialog.getOpenFileName(self, f"選 {self.m.short} 的模型檔", self.downloads(), "AI 模型 (*.gguf)")
        if f:
            self.use(Path(f))

    def use(self, p):
        """選到的檔案是哪一個模型，看大小就知道，不用他自己對。"""
        for m in sorted(finder.MODELS, key=lambda x: x is not self.m):
            if not (why := finder.wrong(p, m.size)):
                self.at_file[m.short] = p
                return self.choose(m)
            if m is self.m:
                first = why
        self.choose(bad=f"「{p.name}」不能用：{first}。")

    def tell(self, text):
        self.say.setText(text)
        self.say.setVisible(True)

    def browser(self):
        ok = QDesktopServices.openUrl(QUrl(self.m.url))
        self.tell(f"瀏覽器正在下載 {self.m.short}（{self.m.gb}）。下載完再按「我下載好了」。" if ok else "瀏覽器打不開，請告訴我，我換別的方法。")

    def got(self):
        f, why = finder.downloaded(self.downloads(), self.m)
        self.use(f) if f else self.tell(why + "。")

    # ---------- 正在量
    def start(self):
        self.done, self.at, self.began = [], 0, time.time()
        self.test = t = self._test(self.base, self.at_file[self.m.short])
        self.now, self.bar, self.count = lab("", "strong"), QProgressBar(), lab("", "sub")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.lines, self.words = lab("", "ok"), lab("", "sub")
        self.doing = lab("")
        self.show_("正在量", [card(self.now, self.bar, self.count), card(self.lines, self.doing, self.words)], [btn("停止", self.stop)])
        self._step(0, None)
        self.clock.start(500)

        def work():
            awake(True)
            try:
                return t.run(lambda n, v: self.later(lambda: self._step(n, v)), lambda x: self.later(lambda: self._words(x)))
            finally:
                awake(False)

        def bad(e):
            self.clock.stop()
            if isinstance(e, M.Stopped):
                self.choose()
            else:
                self.choose(bad="沒有量完：" + (str(e) if isinstance(e, M.LLMError) else f"{type(e).__name__} {e}") + "。")
        self.job(work, self.finish, bad)

    def _step(self, n, v):
        if self.state != "正在量":
            return
        if n and v is not None:
            self.done.append(f"✓　{('載入模型', '短的問題，第一個字', '寫字速度')[n - 1]}　" + (f"每秒 {v:.1f} 個字" if n == 3 else M.secs(v)))
        self.at = n
        self.now.setText(f"{self.m.short}　正在量：" + ("載入模型", "第一個字要等多久", "每秒寫幾個字", "附一長段資料，第一個字要等多久")[n])
        self.lines.setText("\n".join(self.done))
        self.lines.setVisible(bool(self.done))
        self.doing.setText("●　" + ("正在載入，第一次會比較久……", "正在等第一個字……", "正在寫……", "正在讀一長段資料，這一步最久……")[n])
        self.words.setVisible(False)
        self.bar.setValue((3, 25, 45, 75)[n])
        self._tick()

    def _words(self, text):
        if self.state == "正在量" and self.at == 2:
            t = " ".join(text.split())
            self.words.setText(("……" if len(t) > 90 else "") + t[-90:])
            self.words.setVisible(True)
            self.bar.setValue(45 + min(29, len(t) // 12))

    def _tick(self):
        s = int(time.time() - self.began)
        self.count.setText(f"第 {self.at + 1} 步，共 4 步　已經過了 " + (f"{s // 60} 分 {s % 60} 秒" if s >= 60 else f"{s} 秒"))

    def stop(self):
        self.clock.stop()
        self.show_("正在停", [card(lab("正在停下來…", "strong"))], [])
        threading.Thread(target=self.test.stop, daemon=True).start()

    # ---------- 量好了
    def finish(self, r):
        self.clock.stop()
        self.tests.pop(self.m.short, None)
        self.tests[self.m.short] = (self.m.short, self.at_file[self.m.short].name, r)        # 剛量好的排最後一欄
        box = QFrame(objectName="card")
        g = QGridLayout(box)
        g.setContentsMargins(22, 8, 22, 8)
        g.setHorizontalSpacing(26 if len(self.tests) < 3 else 16)
        g.setVerticalSpacing(7)
        g.setColumnStretch(0, 1)
        cols = [(n, M.cells(x), "gold") for n, _, x in self.tests.values()] + [(M.OLD_NAME, M.OLD, "sub")]
        for c, (name, vals, look) in enumerate(cols, 1):
            g.addWidget(lab(name, look, False), 0, c, Qt.AlignRight)
            for n, v in enumerate(vals):
                g.addWidget(lab(v, "strong" if look == "gold" else "sub", False), 2 * n + 2, c, Qt.AlignRight)
        for n, t in enumerate(M.LABELS):
            line = QFrame(objectName="line")
            line.setFixedHeight(1)
            g.addWidget(line, 2 * n + 1, 0, 1, len(cols) + 1)
            g.addWidget(lab(t, "", False), 2 * n + 2, 0)
        items = [box, lab(f"顯示卡　{M.card(r.pc)}", "sub")]
        items += [lab(f"{self.m.short} 執行時至少要用的記憶體　{M.ram_line(r)}", "sub")] if r.ram else []
        items += [lab(x + "。", "sub") for x in r.note]
        self.say = lab("", "ok", False)
        self.show_("量好了", items, [btn("複製結果", self.copy, True), btn("再量一次", self.start), btn("測另一個", self.find), self.say])

    def copy(self):
        QGuiApplication.clipboard().setText(M.report(list(self.tests.values())))
        self.say.setText("已複製，貼上就好")

    def closeEvent(self, e):
        """關視窗就全部關掉，不留引擎在背景。"""
        self.closing = True
        self.clock.stop()
        if self.test:
            self.test.stop()
        e.accept()


def awake(on):
    """量的時候請電腦不要睡著；量完就恢復。"""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def base_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(os.environ.get("SPEED_BASE") or Path(__file__).parent.parent)


def main():
    stay.quiet()
    netguard.install()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    paint = lambda *_: app.setStyleSheet(theme.qss(theme.colors()) + extra(theme.colors()))
    paint()
    app.styleHints().colorSchemeChanged.connect(paint)
    stay.keep_clipboard(app)
    w = Main(base_dir())
    r = app.primaryScreen().availableGeometry()
    w.resize(min(980, r.width() - 40), min(780, r.height() - 60))
    w.show()
    if out := os.environ.get("SPEED_SELFTEST"):
        return selftest(app, w, Path(out))
    return app.exec()


def selftest(app, w, out):
    """打包後自己從頭按一遍、每一步拍照（只有自動測試會用到）。"""
    log = []
    try:
        def wait(state, sec):
            t = time.time()
            while w.state != state:
                app.processEvents()
                time.sleep(.02)
                if time.time() - t > sec:
                    raise TimeoutError(f"等「{state}」太久，現在是「{w.state}」")
        def press(text):
            next(b for b in w.foot.findChildren(QPushButton) if b.text() == text and not b.isHidden()).click()
        def shot(n):
            for _ in range(20):
                app.processEvents()
                time.sleep(.01)
            w.grab().save(str(out / f"{n}.png"))
        for n, m in enumerate([x for x in finder.MODELS if w.at_file.get(x.short)]):
            if n:
                press("測另一個")
            w.choose(m)
            wait("可以開始", 10)
            shot(f"exe_{n}1_找到模型")
            press("開始測速")
            while w.state == "正在量" and not (w.at == 2 and len(w.words.text()) > 60):
                app.processEvents()
                time.sleep(.02)
            shot(f"exe_{n}3_正在量")
            wait("量好了", 1500)
            press("複製結果")
            shot(f"exe_{n}4_量好了")
        t = QGuiApplication.clipboard().text()
        assert w.tests and t == M.report(list(w.tests.values())), "複製的內容不對"
        log += ["對外連線：" + str(stay.leaks()), t, "OK"]
    except Exception:
        log.append(traceback.format_exc())
    w.close()
    (out / "report.txt").open("x", encoding="utf-8").write("\n".join(log))
    return 0 if log[-1] == "OK" else 1
