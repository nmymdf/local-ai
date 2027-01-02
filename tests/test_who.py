"""稱呼和署名：平常叫「大哥」，幫他寫給別人的信不可以署名「大哥」。"""
import os
import pytest
from butler import who, letters_ai
from butler.agent import Agent
from butler.db import DB

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def db(tmp_path):
    return DB(tmp_path / "x.db")


class Say:
    def __init__(self, t): self.t, self.saw = t, ""
    def chat(self, msgs, *a, **k): self.saw = "\n".join(str(m["content"]) for m in msgs); return {"text": self.t, "calls": [], "cut": False}


def test_old_name_becomes_the_new_call(db):
    db.set("name", "Archie"); who.settle(db); who.settle(db); assert (db.get("name"), who.sign(db)) == ("大哥", "Archie")


def test_first_time_and_his_own_choice(db):
    who.settle(db); assert db.get("name") == "大哥" and who.sign(db) == ""
    db.set("name", "阿明"); who.settle(db); assert db.get("name") == who.sign(db) == "阿明"


def test_he_can_say_how_to_sign(db):
    r = Agent(db, None).ask("以後寫信署名用陳大明"); assert "陳大明" in r and who.sign(db) == "陳大明" and Agent(db, None).name == "大哥"
    for t in ("署名用什麼比較好", "信尾的署名要怎麼寫", "幫我寫一封信署名用陳大明"): assert not who.asked_sign(t), t


def test_what_is_my_name(db):
    who.settle(db); r = Agent(db, None).ask("你知道我叫什麼名字嗎"); assert "大哥" in r and "還沒告訴我" in r
    db.set("sign", "陳大明"); assert "陳大明" in Agent(db, None).ask("我叫什麼名字？")


def test_letters_are_not_signed_with_the_call(db):
    who.settle(db); ask = "幫我寫一封信給王老師，謝謝他照顧"
    assert Agent(db, Say("王老師您好：\n\n謝謝您的照顧。\n\n大哥 敬上")).ask(ask).rstrip().endswith("〔你的名字〕 敬上")
    db.set("sign", "陳大明"); assert Agent(db, Say("王老師您好：\n\n謝謝您的照顧。\n\n敬祝平安，\n大哥")).ask(ask).rstrip().endswith("陳大明")
    assert Agent(db, Say("弟弟：\n\n天冷了，多穿一點。\n\n大哥")).ask("幫我寫一封信給弟弟，叫他多穿一點").rstrip().endswith("大哥")


@pytest.mark.parametrize("sign,want", [("", "〔你的名字〕"), ("陳大明", "陳大明")])
def test_reply_to_a_mail(sign, want):
    r = dict(text="週六六點聚餐，方便嗎？", name="小林", addr="a@b.c", subject="聚餐", day="2027-01-02", due="")
    e = Say("小林你好：\n謝謝你的邀約，週六六點我〔可以／沒辦法〕過去。\n\n大哥"); t = letters_ai.work(e, r, "reply", "大哥", sign=sign)
    assert "大哥" not in t and want in t and f"署名寫「{want}」" in e.saw


def test_ai_knows_it_is_only_a_call(db):
    e = Say("好"); Agent(db, e).ask("我有點無聊，隨便說點什麼"); assert "你叫他「大哥」" in e.saw and "他的哥哥" in e.saw


def test_welcome_screen(db, tmp_path):
    from PySide6.QtWidgets import QApplication, QLabel
    from butler import AUTHOR
    from butler.ui.app import Main
    app = QApplication.instance() or QApplication([]); db.set("standby", "0"); db.set("name", "Archie"); w = Main(db, tmp_path, None)
    seen = [x.text() for x in w.findChildren(QLabel)]; w.quitting = True; w.close()
    assert any("大哥，今天想聊什麼" in x for x in seen) and not any("Archie" in x and "ArchieKUO" not in x and "署名" not in x for x in seen)
    assert AUTHOR.endswith("ArchieKUO") and any("ArchieKUO" in x for x in seen)
