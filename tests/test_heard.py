"""語音輸入、中途改口、一口氣好幾件：都是 tests/ai/day5.py 試出來的。"""
import datetime as dt

import pytest

from butler import care, heard, inside, remind, scan
from butler.agent import Agent
from butler.db import DB
from test_think import Script

NOW = dt.datetime(2027, 1, 2, 10, 0)                       # 星期六


@pytest.mark.parametrize("a,b", [
    ("帮我看一下我什么时候要去看心脏科", "幫我看一下我什麼時候要去看心臟科"),
    ("这个后天下午要处理", "這個後天下午要處理"),
    ("提醒我禮拜五要教電話費", "提醒我禮拜五要繳電話費"),
    ("後天下午三點要去拿要", "後天下午三點要去拿藥"),
    ("那個那個我想問一下喔就是我定存快到了是哪一張", "我定存快到了是哪一張"),
    ("明天早上提醒我，欸不是，後天早上八點，提醒我打電話給銀行", "後天早上八點，提醒我打電話給銀行"),
    ("明天下午三點提醒我倒垃圾，不對，四點", "明天下午四點提醒我倒垃圾"),
    ("明天下午三點提醒我倒垃圾，說錯了，後天", "後天下午三點提醒我倒垃圾"),
])
def test_hears_what_he_meant(a, b):
    assert heard.fix(a) == b


@pytest.mark.parametrize("t", [
    "只有我一個人去", "皇后的貢品在公里外", "我不要拿，要去散步", "他要教我電腦", "這件事不要教壞小孩", "我身體不舒服，不是，是心情不好", "那個呢？",
    "我要的不是這個，明天再說", "D:\\照片\\旅游 2015 在哪", "幫我把簡體字改成繁體：这个", "他說不對，明天要重做", "我想要買藥", "我明天不想去，不是，我是說後天才有空嗎？",
])
def test_leaves_normal_words_alone(t):
    assert heard.fix(t) == t


def test_splits_only_unrelated_errands():
    assert heard.apart("明天早上十點提醒我打給民宿，然後幫我記一下王先生欠我五百塊") == ["明天早上十點提醒我打給民宿", "幫我記一下王先生欠我五百塊"]
    assert len(heard.apart("幫我把手機帳單的繳費期限記起來，順便跟我說一共多少錢，還有定存什麼時候到期")) == 3
    for t in ("把會議記錄整理成重點，然後存成 Word", "看一下宜蘭住幾天，然後寫一段話傳給太太", "把照片縮小，再做成一個 PDF，然後打開", "明天去銀行，還有後天早上洗牙，都記下來", "我昨天去公園，然後遇到老朋友", "提醒我明天買牛奶還有雞蛋"):
        assert heard.apart(t) == [t], t


def test_two_errands_are_both_done(tmp_path):
    a = Agent(DB(tmp_path / "x.db"))
    r = a.ask("明天早上十點提醒我打給民宿，然後幫我記一下王先生欠我五百塊")
    assert "「打給民宿」" in r and "王先生現在欠你 500 元" in r and "花了" not in r
    assert [x["title"] for x in a.db.q("SELECT title FROM events")] == ["打給民宿"]


def test_changes_his_mind_again_and_again(tmp_path):
    t = remind.Talk(DB(tmp_path / "x.db")); say = lambda s: t.hear(s, NOW)[0]; row = lambda: dict(t.db.one("SELECT * FROM events"))
    assert "1 月 6 日" in say("下週三下午兩點跟老張喝咖啡，記一下")
    assert "1 月 7 日" in say("不對，是下週四") and row()["time"] == "14:00"
    assert "下午 3 點" in say("改三點")
    assert "拿掉嗎" in say("老張說他不來了，取消") and row()
    assert "自己去喝咖啡" in say("算了還是留著，改成自己去") and row()["day"] == "2027-01-07"
    assert say("對") == "" and row()                             # 已經說留著，之後的「對」不可以把它拿掉


def test_reminder_grows_word_by_word(tmp_path):
    t = remind.Talk(DB(tmp_path / "x.db")); say = lambda s: t.hear(s, NOW)[0]
    say("提醒我明天早上九點吃藥"); assert "每天早上 9 點" in say("每天都要")
    assert "1 月 31 日" in say("只要提醒到月底") and t.db.one("SELECT until FROM events")["until"] == "2027-01-31"
    assert "到 1 月 31 日為止" in say("現在有哪些提醒？")


@pytest.mark.parametrize("t", ["是啊，明天應該會下雨", "是明天的天氣好", "每天都要這樣過真累", "不要了", "我自己去就好", "到時候再說"])
def test_chat_after_a_reminder_is_not_a_change(tmp_path, t):
    k = remind.Talk(DB(tmp_path / "x.db")); k.hear("提醒我明天早上九點吃藥", NOW); old = dict(k.db.one("SELECT * FROM events"))
    k.hear(t, NOW); assert dict(k.db.one("SELECT * FROM events")) == old


def _home(tmp_path, **files):
    r = tmp_path / "碟"; r.mkdir(); db = DB(tmp_path / "x.db")
    for n, t in files.items(): (r / f"{n}.txt").write_text(t, encoding="utf-8")
    scan.scan(db, r); inside.build(db); return db


def test_allergy_comes_first(tmp_path):
    db = _home(tmp_path, 用藥清單="用藥清單\n脈優 每天早上一顆\n對盤尼西林過敏")
    r = Agent(db, Script("記得吃完整個療程。")).ask("牙醫要開抗生素給我，要注意什麼？"); assert r.startswith("先說最要緊的") and "對盤尼西林過敏" in r and "療程" in r
    assert not care.allergy(db, "媽媽要開抗生素") and not care.allergy(db, "今天天氣好") and not care.allergy(db, "用藥局的袋子")


def test_no_allergy_is_not_an_allergy(tmp_path):
    assert not care.allergy(_home(tmp_path, 用藥清單="用藥清單\n藥物過敏：無\n如有過敏請停藥"), "要開抗生素給我")


def test_fake_virus_warning(tmp_path):
    r = Agent(DB(tmp_path / "x.db")).ask("網頁跳出來說我電腦中毒，叫我打電話給微軟"); assert r.startswith("不要打那支電話")
    for t in ("我的電腦變很慢怎麼辦", "孫子腸病毒，老師叫我打電話給醫院", "電腦中毒怎麼辦"): assert not care.fake_alarm(t), t


def test_bill_deadline_is_noted_by_the_program(tmp_path):
    d = dt.date.today() + dt.timedelta(days=6); db = _home(tmp_path, 手機帳單=f"電信費帳單\n合計 1,449 元\n繳費期限 {d.year} 年 {d.month} 月 {d.day} 日")
    r = Agent(db).ask("幫我把手機帳單的繳費期限記起來"); e = db.one("SELECT * FROM events"); assert "3 天前" in r and e["day"] == d.isoformat() and e["title"] == "繳手機帳單"
    assert "之前就記過了" in Agent(db).ask("幫我把手機帳單的繳費期限記起來") and len(db.q("SELECT 1 FROM events")) == 1
