"""語音對話的流程：用假的耳朵、嘴巴、麥克風，不需要模型。"""
import os
import sys
import threading
import time
from pathlib import Path
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent))
np = pytest.importorskip("numpy")
from PySide6.QtWidgets import QApplication
from butler import voice
from butler.ui import talk


class Ear:
    def __init__(self, home): self.n = 0
    def reset(self): self.n = 0
    def finish(self): return "手動講完"
    def feed(self, x):
        self.n += 1
        return x[0] if isinstance(x[0], tuple) else None


class Mouth:
    def __init__(self, home, play, *a, engine=None): self.said, self.idle, self.speed = [], threading.Event(), 1.0; self.idle.set()
    def say(self, t): self.said.append(t); self.idle.clear()
    def stop(self): self.idle.set()
    def close(self): pass


class Mic:
    opened = 0
    def __init__(self, push): Mic.opened += 1; self.push = push
    def close(self): Mic.opened -= 1


class Speaker:
    def play(self, *a): pass
    def stop(self): pass
    def close(self): pass
    def empty(self): return True


@pytest.fixture
def t(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(voice, "Ear", Ear); monkeypatch.setattr(voice, "Mouth", Mouth); Mic.opened = 0
    x = talk.Talk("x", mic=Mic, speaker=Speaker); x.begin()
    def pump(cond=lambda: False, sec=1.0):
        end = time.time() + sec
        while time.time() < end and not cond(): app.processEvents(); time.sleep(.005)
        return cond()
    x.pump = pump
    yield x
    x.shutdown()


def test_whole_round(t):
    heard, why = [], []
    t.heard.connect(heard.append); t.ended.connect(why.append)
    assert Mic.opened == 0, "沒按之前不可以開麥克風"
    t.start(); assert t.now == "listen" and Mic.opened == 1
    t.mic.push([("done", "你好")]); assert t.pump(lambda: heard == ["你好"]) and t.now == "think"
    t.mic.push([("done", "自己的聲音")]); t.pump(sec=.15); assert heard == ["你好"], "想和說的時候不可以收音"
    t.reply(); t.feed("嗨，很高興見到你。"); assert t.now == "speak"
    t.feed("嗨，很高興見到你。今天好嗎？"); t.done("嗨，很高興見到你。今天好嗎？")
    assert "".join(t.mouth.said) == "嗨，很高興見到你。今天好嗎？", "不可以漏唸或重唸"
    t.pump(sec=.15); assert t.now == "speak"
    t.mouth.idle.set(); assert t.pump(lambda: t.now == "listen"), "講完要自動繼續聽"
    t.mic.push([("nobody", "")]); assert t.pump(lambda: t.now == "off") and Mic.opened == 0 and why[-1]


def test_hush_and_finish(t):
    heard = []; t.heard.connect(heard.append)
    t.start(); t.finish(); assert t.pump(lambda: heard == ["手動講完"])
    t.reply(); t.feed("這是一段很長很長的回答。"); t.hush(); assert t.now == "listen" and t.mouth.idle.is_set()
    n = len(t.mouth.said); t.feed("這是一段很長很長的回答。還有後面。"); t.done("這是一段很長很長的回答。還有後面。")
    assert len(t.mouth.said) == n, "叫它停了就不可以再說"


def test_changed_answer_only_adds_new(t):
    t.start(); t.reply(); t.feed("我記下來了。"); t.done("我剛剛沒有記成功。")
    assert t.mouth.said[-1].strip() == "我剛剛沒有記成功。"


def test_no_microphone(monkeypatch, t):
    def none(push): raise OSError("no device")
    t.new_mic = none
    with pytest.raises(OSError): t.start()
    assert t.now == "off"
