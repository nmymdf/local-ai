"""小管家的本子：說一句就記一筆。沒叫我記的第一次要先問；日常聊天不可以被當成記帳。"""
import datetime as dt, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from butler import book as B
from butler.agent import Agent
from butler.db import DB
from test_desk import SMALL_TALK
from test_think import Script


@pytest.fixture
def a(tmp_path):
    db = DB(tmp_path / "x.db"); db.set("name", "Archie"); db.set("standby", "0"); return Agent(db, Script(*["〔問模型〕"] * 40))


def talk(a, *qs): return [a.ask(q) for q in qs]


def test_todo_list(a):
    r = talk(a, "待辦：換燈泡、打給水電行、繳停車費", "我還有什麼沒做？", "燈泡換好了", "還剩什麼？", "待辦加上訂蛋糕", "把剛做好的存成 Excel")
    assert "3" not in r[0] and "換燈泡、打給水電行、繳停車費" in r[0] and "還有 3 樣" in r[1] and "畫掉了：換燈泡" in r[2] and "打給水電行、繳停車費" in r[2] and "還有 2 樣" in r[3] and "3 樣沒做" in r[4], r


def test_shopping_list(a):
    r = talk(a, "幫我記一下要買蛋、醬油和衛生紙", "購物清單有什麼？", "牛奶和蛋買好了", "把米加到購物清單", "露營清單：帳篷、睡袋", "露營清單有什麼？")
    assert "蛋、醬油、衛生紙" in r[0] and "・醬油" in r[1] and "畫掉了：蛋" in r[2] and "3 樣沒買" in r[3] and "帳篷" in r[5], r


def test_money_asks_first_then_remembers(a):
    r = talk(a, "今天買菜花了 350 元", "好", "午餐 120", "昨天加油 1,200 元", "這個月花了多少？", "這個月吃的花了多少？", "取消剛才那筆", "今年總共花了多少？")
    assert "要我記下來嗎" in r[0] and "記好了" in r[1] and "午餐 120 元" in r[2] and "加油 1,200" in r[3] and "拿掉了：加油" in r[6] and "470" in r[7], r
    if dt.date.today().day > 1: assert "1,670" in r[4] and "・交通 1,200 元" in r[4] and "470" in r[5]


def test_says_no(a): r = talk(a, "今天買菜花了 350 元", "不用"); assert r[1] == "好，不記。" and not a.db.q("SELECT * FROM notes")


def test_changing_the_subject_does_not_record(a): talk(a, "今天買菜花了 350 元", "明天有什麼事？", "好"); assert not a.db.q("SELECT * FROM notes")


def test_blood_pressure(a):
    r = talk(a, "血壓 135/85", "好", "血壓 128/82", "血壓 185/110", "我最近血壓怎麼樣？"); assert "135/85" in r[0] and "前幾次是 135/85" in r[2] and "119" in r[3] and "平均 149/92" in r[4] and "185/110" in r[4], r


def test_who_owes_whom(a):
    r = talk(a, "我借給阿明三千塊", "好", "跟小華借了 500 元", "誰還欠我錢？", "阿明還了一千元", "阿明還錢了", "誰還欠我錢？")
    assert "阿明現在欠你 3,000" in r[1] and "你現在欠小華 500" in r[2] and "・阿明欠你 3,000" in r[3] and "2,000" in r[4] and "結清" in r[5] and "阿明" not in r[6], r


def test_places_phones_birthdays_go_to_memory(a):
    r = talk(a, "護照放在書房抽屜第二格", "好", "我的護照放哪裡？", "王師傅電話 0912-345-678，修水管的", "好", "修水管的電話幾號？", "阿明生日是 5 月 3 日", "好", "阿明生日是哪天？", "5 月誰生日？")
    assert "書房抽屜第二格" in r[2] and "0912-345-678" in r[5] and "5 月 3 日" in r[8] and "阿明" in r[9] and len(a.db.q("SELECT * FROM memory")) == 3, r


def test_wiping_needs_a_second_yes(a):
    talk(a, "記帳：午餐 120"); r = talk(a, "把記帳全部刪掉", "你覺得呢"); assert "確定刪掉" in r[0] and a.db.q("SELECT * FROM notes")
    r = talk(a, "把記帳全部刪掉", "確定刪掉"); assert "都刪掉了" in r[1] and not a.db.q("SELECT * FROM notes")


@pytest.mark.parametrize("q", [*SMALL_TALK, "我買了一本書，很好看", "他還了我一個人情", "借我靠一下", "昨天花了三個小時整理房間", "這件事做完了，好累", "我想買車，預算六十萬", "一斤 120 元算貴嗎", "午餐 120 元會太貴嗎？", "我把心放在家人身上", "媽媽生日要送什麼？",
                               "有人打電話來說我中獎", "房租每個月 12000", "我們約三點", "這本書 350 頁", "血壓多少算高？", "體重想減到 65", "錢都花在小孩身上", "蛋糕做好了要冰多久", "他欠我一個道歉", "明天要付 3000 元"])
def test_chat_is_not_recorded(a, q):
    b = B.Book(a.db); r = b.hear(q); assert r is None or not a.db.q("SELECT * FROM notes") and "要我記下來嗎" not in r, (q, r)
    B.Book(a.db).put([{"kind": "記帳", "title": "早餐", "n": 60}, ]); B.Book(a.db).put([{"kind": "待辦", "title": "整理房間的燈"}]); B.Book(a.db).put([{"kind": "借還", "title": "x", "n": 100, "who": "阿土"}])
    r = b.hear(q); assert len(a.db.q("SELECT * FROM notes WHERE done=''")) == 3, (q, r)
