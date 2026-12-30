"""測速畫面從頭按到尾（假的量測），順便可以拍照：SPEED_SHOTS=資料夾"""
import os, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QPushButton, QLabel
from butler.ui import theme
from speedtest import finder, measure as M, ui

PC = M.PC("NVIDIA GeForce GTX 1050 Ti", 4096, "Intel Core i7-8700", 32700, 21500, "581.42")
R = dict(load=41.3, first_short=2.4, first_long=128.6, long_tokens=2900, chars=287, rate=6.2, tokens=4.1, read=23.1, vram_used=3412, vram_model=2900, layers="12/33", engine="vulkan", on_gpu=True)
WORDS = "秋天的山上，葉子一片一片轉紅，風吹過來的時候，整條步道都是沙沙的聲音。" * 4


class Fake:
    fail = None
    def __init__(self, base, model): self.halt = False
    def stop(self): self.halt = True
    def run(self, step, on_text):
        for n, v in enumerate([None, 41.3, 2.4, 6.2]):
            step(n, v)
            if n == 2: on_text(WORDS)
            t = time.time()
            while time.time() - t < .5:
                if self.halt: raise M.Stopped
                time.sleep(.01)
            if self.fail: raise self.fail
        return M.Result(PC, **R)


@pytest.fixture(params=[True, False], ids=["dark", "light"])
def make(request, tmp_path):
    app = QApplication.instance() or QApplication([]); app.setStyle("Fusion"); app.setStyleSheet(theme.qss(theme.colors(request.param)))
    ws = []
    def go(model=Path("D:/AI模型/Qwen3.5-9B-Q4_K_M.gguf"), test=Fake):
        w = ui.Main(tmp_path, look=lambda b: (PC, None), search=lambda *a, **k: model, test=test, drives=lambda: [])
        w.tag = request.param; w.resize(980, 740); w.show(); ws.append(w); return w
    yield go
    for w in ws: w.close()


def until(c, sec=8):
    t = time.time()
    while not c():
        QApplication.processEvents(); time.sleep(.005); assert time.time() - t < sec, "等太久"


def shot(w, n):
    for _ in range(10): QApplication.processEvents()
    for x in w.findChildren(QLabel):                    # 字不可以被切掉
        if x.isVisible() and x.text() and not x.wordWrap(): assert x.width() >= x.sizeHint().width() - 1, x.text()
    if d := os.environ.get("SPEED_SHOTS"): w.grab().save(f"{d}/{n}_{'dark' if w.tag else 'light'}.png")


def press(w, t): next(b for b in w.foot.findChildren(QPushButton) if b.text() == t and not b.isHidden()).click()


def test_all_the_way(make):
    w = make(); until(lambda: w.state == "可以開始"); shot(w, "1_找到模型")
    press(w, "開始測速"); until(lambda: w.at == 2 and w.words.text()); shot(w, "3_正在量")
    until(lambda: w.state == "量好了"); press(w, "複製結果"); shot(w, "4_量好了")
    assert "每秒 6.2 個字" in QGuiApplication.clipboard().text() and "GTX 1050 Ti" in QGuiApplication.clipboard().text()
    press(w, "再量一次"); until(lambda: w.state == "正在量" and w.at == 1); press(w, "停止"); until(lambda: w.state == "可以開始")


def test_no_model_yet(make, monkeypatch, tmp_path):
    opened = []; monkeypatch.setattr(ui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    w = make(None); w.downloads = lambda: str(tmp_path); until(lambda: w.state == "沒有模型"); shot(w, "2_沒有模型")
    press(w, "用瀏覽器下載"); assert opened == [finder.MODEL.url]
    (tmp_path / "x.crdownload").write_bytes(b""); (tmp_path / "Unconfirmed 1.crdownload").write_bytes(b"")
    press(w, "我下載好了"); assert "還在下載" in w.say.text(); shot(w, "2_還在下載")
    bad = tmp_path / "別的.gguf"; bad.write_bytes(b"GGUF"); w.use(bad); shot(w, "2_檔案不對")
    assert w.state == "沒有模型" and any("大小不對" in x.text() for x in w.findChildren(QLabel))


def test_failure_is_said_and_can_retry(make):
    class Bad(Fake): fail = M.LLMError("AI 引擎中途停掉了，可能是記憶體不夠。關掉一些程式再試一次")
    w = make(test=Bad); until(lambda: w.state == "可以開始"); press(w, "開始測速")
    until(lambda: w.state == "可以開始"); shot(w, "5_沒量完")
    assert any("記憶體不夠" in x.text() for x in w.findChildren(QLabel))


def test_pick_while_still_searching(make, monkeypatch, tmp_path):
    w = make(None); w.state = "找"; monkeypatch.setattr(finder, "wrong", lambda p, size=None: ""); w.pc = None; w.use(tmp_path / "m.gguf")
    assert w.state == "等電腦資料"; until(lambda: w.state == "可以開始"); assert w.model.name == "m.gguf"
