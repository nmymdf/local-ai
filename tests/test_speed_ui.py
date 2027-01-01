"""測速畫面從頭按到尾（假的量測），順便可以拍照：SPEED_SHOTS=資料夾"""
import os, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QLabel
from butler.ui import theme
from speedtest import finder, measure as M, ui

PC = M.PC("NVIDIA GeForce GTX 1050 Ti", 4096, "Intel Core i7-8700", 32700, 21500, "581.42")
R = dict(load=41.3, first_short=2.4, first_long=128.6, long_tokens=2900, chars=287, rate=6.2, tokens=4.1, read=23.1, vram_used=3412, vram_model=2900, layers="12/33", engine="vulkan", on_gpu=True, ram=14000)
WORDS = "秋天的山上，葉子一片一片轉紅，風吹過來的時候，整條步道都是沙沙的聲音。" * 4
BIG, MID, SMALL = finder.MODELS


class Fake:
    fail = None
    def __init__(self, base, model): self.halt = False
    def stop(self): self.halt = True
    def run(self, step, on_text):
        for n, v in enumerate([None, 41.3, 2.4, 6.2]):
            step(n, v)
            if n == 2: on_text(WORDS)
            t = time.time()
            while time.time() - t < .3:
                if self.halt: raise M.Stopped
                time.sleep(.01)
            if self.fail: raise self.fail
        return M.Result(PC, **R)


@pytest.fixture(params=[True, False], ids=["dark", "light"])
def make(request, tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([]); app.setStyle("Fusion"); c = theme.colors(request.param); app.setStyleSheet(theme.qss(c) + ui.extra(c))
    monkeypatch.setattr(ui.Main, "downloads", lambda self: str(tmp_path)); ws = []
    def go(have=(BIG, MID), test=Fake, tight=lambda *a: ""):
        monkeypatch.setattr(finder, "wrong", lambda p, size: "" if Path(p).name in [m.file for m in have if m.size == size] else "檔案大小不對，可能沒有下載完，或不是同一個模型")
        w = ui.Main(tmp_path, search=lambda d, size: next((Path("D:/AI模型") / m.file for m in have if m.size == size), None), test=test, tight=tight)
        w.tag = request.param; w.resize(980, 780); w.show(); ws.append(w); return w
    yield go
    for w in ws: w.close()


def until(c, sec=8):
    t = time.time()
    while not c():
        QApplication.processEvents(); time.sleep(.005); assert time.time() - t < sec, "等太久"


def shot(w, n):
    for _ in range(10): QApplication.processEvents()
    for x in w.findChildren(QLabel):                    # 字不可以被切掉，也不可以跑到視窗外面
        if x.isVisible() and x.text() and not x.wordWrap():
            assert x.width() >= x.sizeHint().width() - 1 and x.mapTo(w, x.rect().topRight()).x() < w.width(), x.text()
    if d := os.environ.get("SPEED_SHOTS"): w.grab().save(f"{d}/{n}_{'dark' if w.tag else 'light'}.png")


def press(w, t): next(b for b in w.foot.findChildren(QPushButton) if b.text() == t and not b.isHidden()).click()
def row(w, m): return next(r for r in w.area.widget().findChildren(ui.Row) if r.m is m)
def seen(w, t): return any(t in x.text() for x in w.area.widget().findChildren(QLabel) if not x.isHidden())


def test_both_models_side_by_side(make):
    w = make(); assert w.state == "可以開始" and w.m is BIG; shot(w, "2_找到模型")
    press(w, "開始測速"); until(lambda: w.at == 2 and w.words.text()); assert "26B" in w.now.text(); shot(w, "3_正在量")
    until(lambda: w.state == "量好了"); press(w, "複製結果"); shot(w, "4_量好了")
    press(w, "測另一個"); QTest.mouseClick(row(w, MID), Qt.LeftButton); until(lambda: w.m is MID)
    press(w, "開始測速"); until(lambda: w.state == "量好了"); press(w, "複製結果"); shot(w, "4_兩個一起比")
    t = QGuiApplication.clipboard().text()
    assert all(x in t for x in ("【Gemma 4 26B】", "【Gemma 4 12B】", "【千問 9B（上次）】", "6.2 個字", "7.1 個字", "GTX 1050 Ti"))
    press(w, "再量一次"); until(lambda: w.state == "正在量" and w.at == 1); press(w, "停止"); until(lambda: w.state == "可以開始"); assert w.m is MID


def test_three_models_still_fit(make):
    w = make(finder.MODELS)
    for m in finder.MODELS: w.at_file[m.short] = Path(m.file); w.m = m; w.finish(M.Result(PC, **R))
    shot(w, "4_三個一起比")


def test_no_model_yet(make, monkeypatch, tmp_path):
    opened = []; monkeypatch.setattr(ui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    w = make(()); assert w.state == "沒有模型"; shot(w, "1_還沒下載")
    press(w, "用瀏覽器下載"); assert opened == [BIG.url]; shot(w, "1_正在下載")
    (tmp_path / "Unconfirmed 1.crdownload").write_bytes(b"")
    press(w, "我下載好了"); assert "還在下載" in w.say.text()
    w.use(tmp_path / "別的.gguf"); assert w.state == "沒有模型" and seen(w, "大小不對"); shot(w, "1_檔案不對")
    row(w, SMALL).setFocus(); QTest.keyClick(row(w, SMALL), Qt.Key_Space); until(lambda: w.m is SMALL)


def test_picking_a_file_knows_which_model_it_is(make):
    w = make((MID,)); assert w.m is BIG and w.state == "沒有模型"
    w.use(Path("E:/模型") / MID.file); assert w.m is MID and w.state == "可以開始" and w.at_file[MID.short].parent == Path("E:/模型")
    w.find(); assert w.at_file[MID.short].parent == Path("E:/模型")                  # 測另一個再回來，不用重選


def test_says_when_memory_is_tight(make):
    w = make(tight=M.tight and (lambda free, size: M.tight(9000, size))); assert seen(w, "請先關掉其他程式"); shot(w, "2_記憶體不夠")
    assert M.tight(21000, BIG.size) == "" and "9 GB" in M.tight(9000, BIG.size) and "14 GB" in M.tight(9000, BIG.size)


def test_failure_is_said_and_can_retry(make):
    class Bad(Fake): fail = M.LLMError("AI 引擎中途停掉了，可能是記憶體不夠。關掉一些程式再試一次")
    w = make(test=Bad); press(w, "開始測速"); until(lambda: w.state == "可以開始"); assert seen(w, "記憶體不夠"); shot(w, "5_沒量完")
