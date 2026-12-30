"""9B 測速的畫面（示意圖 v1，Archie 12/30 說可以動手）。"""
from __future__ import annotations
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)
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


class Main(QMainWindow):
    def __init__(self, base: Path, look=M.look, search=finder.search, test=M.Test, drives=finder.fixed_drives):
        super().__init__()
        self.base, self._look, self._search, self._test, self._drives = Path(base), look, search, test, drives
        self.pc, self.model, self.result, self.test, self.halt, self.closing = None, None, None, None, False, False
        self.state, self.began, self.done, self.at = "", 0.0, [], 0
        self.bridge = Bridge()
        self.bridge.call.connect(lambda f: None if self.closing else f())
        self.setWindowTitle(f"9B 測速 v{VERSION}")
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QFrame(objectName="top")
        h = QHBoxLayout(top)
        h.setContentsMargins(24, 12, 24, 12)
        h.setSpacing(14)
        h.addWidget(lab("9B 測速", "title", False))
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

    def pc_card(self):
        p = self.pc
        out = [lab("這台電腦", "strong")]
        out.append(lab(f"顯示卡　{p.gpu}（{M.gb(p.vram)}）" if p.gpu else "顯示卡　沒有找到可以用的，會只用處理器量"))
        out += [lab(f"處理器　{p.cpu or '不明'}"), lab(f"記憶體　{M.gb(p.ram)}，現在空著 {M.gb(p.free)}")]
        return card(*out)

    # ---------- 打開：找模型
    def find(self):
        self.halt = False
        self.where = lab("先看最常放的地方", "sub")
        self.show_("找", [card(lab("正在看這台電腦有沒有 9B 模型…", "strong"), self.where)], [btn("我自己選檔案", self.pick)])
        n = [0.0]

        def seen(d):
            if time.time() - n[0] > .3:
                n[0] = time.time()
                self.later(lambda: self.state == "找" and self.where.setText("正在看　" + (d if len(d) < 60 else d[:57] + "…")))

        def work():
            pc = self._look(self.base)[0]
            return pc, self._search(finder.places(self.base, self.downloads()), self._drives(), seen, lambda: self.halt)

        def ok(r):
            self.pc = r[0]
            if self.state == "找":
                self.model = r[1]
                self.ready() if self.model else self.missing()
            elif self.state == "等電腦資料":
                self.ready()
        self.job(work, ok, lambda e: self.missing(f"找的時候出了問題：{e}"))

    def downloads(self):
        return QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

    def pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "選 9B 模型檔", self.downloads(), "AI 模型 (*.gguf)")
        if f:
            self.use(Path(f))

    def use(self, p):
        if bad := finder.wrong(p):
            return self.missing(bad + "。", tried=p)
        self.model = p
        self.halt = True                           # 不用再找了
        if self.pc:
            self.ready()
        else:
            self.show_("等電腦資料", [card(lab("正在看這台電腦的顯示卡…", "strong"))], [])

    def missing(self, why="", tried=None):
        head = lab("這個檔案不能用" if tried else "這台電腦還沒有 9B 模型", "bad")
        items = [card(head, *([lab(tried.name), lab(why)] if tried else [lab("要先下載一次，5.68 GB。以後三個 App 都用這一份，不用再下載。")])),
                 card(lab("1.　按「用瀏覽器下載」，瀏覽器會自己開始下載。"), lab("2.　等瀏覽器下載完，檔案留在「下載」裡就好，不用打開。"), lab("3.　回到這裡按「我下載好了」。"))]
        self.say = lab("" if tried else why, "bad")
        self.say.setVisible(bool(self.say.text()))
        self.show_("沒有模型", [*items, self.say], [btn("用瀏覽器下載", self.browser, True), btn("我下載好了", self.got), btn("我自己選檔案", self.pick)])

    def tell(self, text):
        self.say.setText(text)
        self.say.setVisible(True)

    def browser(self):
        ok = QDesktopServices.openUrl(QUrl(finder.MODEL.url))
        self.tell("瀏覽器正在下載。下載完再按「我下載好了」。" if ok else "瀏覽器打不開，請告訴我，我換別的方法。")

    def got(self):
        f, why = finder.downloaded(self.downloads())
        self.use(f) if f else self.tell(why + "。")

    def ready(self, extra=""):
        items = [self.pc_card(), card(lab("找到模型了", "ok"), lab(f"{self.model.name}（5.68 GB）"), lab(str(self.model.parent), "sub")),
                 lab("大約要幾分鐘到十幾分鐘。量的時候先不要用別的程式，數字才準。", "sub")]
        if extra:
            items.insert(0, card(lab(extra, "bad")))
        self.show_("可以開始", items, [btn("開始測速", self.start, True), btn("換一個檔案", self.pick)])

    # ---------- 正在量
    def start(self):
        self.done, self.at, self.began = [], 0, time.time()
        self.test = t = self._test(self.base, self.model)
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
                self.ready()
            else:
                self.ready("沒有量完：" + (str(e) if isinstance(e, M.LLMError) else f"{type(e).__name__} {e}"))
        self.job(work, self.finish, bad)

    def _step(self, n, v):
        if self.state != "正在量":
            return
        if n and v is not None:
            self.done.append(f"✓　{('載入模型', '短的問題，第一個字', '寫字速度')[n - 1]}　" + (f"每秒 {v:.1f} 個字" if n == 3 else M.secs(v)))
        self.at = n
        self.now.setText("正在量：" + ("載入模型", "第一個字要等多久", "每秒寫幾個字", "附一長段資料，第一個字要等多久")[n])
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
        self.result = r
        box = QFrame(objectName="card")
        v = QVBoxLayout(box)
        v.setContentsMargins(22, 6, 22, 6)
        v.setSpacing(0)
        rows = M.rows(r)
        for i, (a, b) in enumerate(rows):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 9, 0, 9)
            h.addWidget(lab(a, wrap=False))
            h.addStretch()
            h.addWidget(lab(b, "strong", False))
            v.addWidget(w)
            if i < len(rows) - 1:
                line = QFrame(objectName="line")
                line.setFixedHeight(1)
                v.addWidget(line)
        self.say = lab("", "ok", False)
        items = [box, card(lab(M.summary(r)))]
        items += [lab(x + "。", "sub") for x in r.note]
        self.show_("量好了", items, [btn("複製結果", self.copy, True), btn("再量一次", self.start), self.say])

    def copy(self):
        QGuiApplication.clipboard().setText(M.report(self.result, self.model))
        self.say.setText("已複製，到對話裡貼上就好")

    def closeEvent(self, e):
        """關視窗就全部關掉，不留引擎在背景。"""
        self.closing = self.halt = True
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
    paint = lambda *_: app.setStyleSheet(theme.qss(theme.colors()))
    paint()
    app.styleHints().colorSchemeChanged.connect(paint)
    stay.keep_clipboard(app)
    w = Main(base_dir())
    r = app.primaryScreen().availableGeometry()
    w.resize(min(980, r.width() - 40), min(740, r.height() - 60))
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
        wait("可以開始", 300)
        shot("exe_1_找到模型")
        press("開始測速")
        while w.state == "正在量" and not (w.at == 2 and len(w.words.text()) > 60):
            app.processEvents()
            time.sleep(.02)
        shot("exe_3_正在量")
        wait("量好了", 1500)
        press("複製結果")
        shot("exe_4_量好了")
        t = QGuiApplication.clipboard().text()
        assert t == M.report(w.result, w.model), "複製的內容不對"
        log += ["對外連線：" + str(stay.leaks()), t, "OK"]
    except Exception:
        log.append(traceback.format_exc())
    w.close()
    (out / "report.txt").open("x", encoding="utf-8").write("\n".join(log))
    return 0 if log[-1] == "OK" else 1
