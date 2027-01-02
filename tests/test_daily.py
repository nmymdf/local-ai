"""日常的事由程式算：繳過的單子、算式、星期幾、檢驗報告、血壓、第二劑、那天有沒有別的事。來自 tests/ai/day7.py。"""
import datetime as dt

import pytest

from butler import bills, everyday, health, think
from test_heard import _desk, _home, zh

T = dt.date(2027, 1, 2)


@pytest.mark.parametrize("q,a", [("三百五乘以十二是多少？", "4,200"), ("1200x8=?", "9,600"), ("一千二乘以三加兩千是多少", "5,600"), ("兩萬五減八千是多少", "17,000"), ("十二萬除以七是多少", "大約是 17,142.86")])
def test_sums(q, a):
    assert a in everyday.sums(q)


@pytest.mark.parametrize("q", ["1/3", "3-5天", "2027-01-02", "02-2700-1234", "三加一隊", "我包了三百", "加油", "五加皮多少錢", "一加一等於一家人"])
def test_not_sums(q):
    assert everyday.sums(q) is None


def test_weekday_and_shift():
    assert "2 月 5 日，星期五" in everyday.weekday("下個月五號禮拜幾？", T)
    assert "沒有 30 日" in everyday.weekday("2 月 30 號禮拜幾", T)
    assert "2 月 8 日，星期一" in everyday.shift("那往後推三天呢", "2027 年 2 月 5 日，星期五，還有 34 天。", T)
    assert everyday.shift("那往後推三天呢", "1 月 5 日和 1 月 8 日都可以", T) is None             # 有兩天就不猜


def test_same_answer_when_doubted(tmp_path):
    _, a = _desk(tmp_path, {})
    a.ask("三百五乘以十二是多少？")
    got = a.ask("不對吧，你再算一次")
    assert "還是一樣" in got and "4,200" in got


def test_paid_bill_is_not_due_any_more(tmp_path):
    db, a = _desk(tmp_path, {"水費單": f"水費通知單\n應繳金額 486 元\n繳費期限 {zh(3)}", "瓦斯費": f"瓦斯費\n應繳金額 612 元\n繳費期限 {zh(4)}"})
    assert "還沒跟我說繳了" in a.ask("水費繳了嗎？")
    assert "486 元" in a.ask("水費繳了，幫我記一下")
    got = a.ask("最近有什麼要繳的？")
    assert "瓦斯費" in got and "水費單" not in got
    assert a.ask("水費繳了沒").startswith("繳了")
    assert "改回還沒繳" in a.ask("水費其實還沒繳")
    assert "水費單" in a.ask("最近有什麼要繳的？")


def test_paid_also_quiets_the_reminder(tmp_path):
    db, a = _desk(tmp_path, {"水費單": f"水費通知單\n應繳金額 486 元\n繳費期限 {zh(9)}"})
    db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,'','繳水費','','前一天','','')", ((dt.date.today() + dt.timedelta(days=9)).isoformat(),))
    db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,'','繳水費','','準時','month','')", ((dt.date.today() + dt.timedelta(days=9)).isoformat(),))
    a.ask("水費繳了")
    rows = [(e["title"], e["remind"]) for e in db.q("SELECT * FROM events ORDER BY id")]
    assert rows == [("繳水費（已繳）", ""), ("繳水費", "準時")]                            # 每個月固定的那個不可以一起關掉


@pytest.mark.parametrize("t", ["我把水費繳了一半", "電費怎麼繳了這麼多", "水費漲了", "如果水費繳了會怎樣", "水費要怎麼繳", "稅繳了好多心好痛"])
def test_talk_about_bills_is_not_paid(tmp_path, t):
    db = _home(tmp_path, **{"水費單": f"水費通知單\n應繳金額 486 元\n繳費期限 {zh(3)}", "電費單": f"電費\n應繳金額 1,486 元\n繳費期限 {zh(3)}"})
    assert bills.hear(db, t) is None and not db.q("SELECT * FROM paid")


LAB = "檢驗報告\n採檢日期：{}\n總膽固醇 {} mg/dL（參考值 200 以下）\n空腹血糖 {} mg/dL（參考值 70-99）\n肌酸酐 {} mg/dL（參考值 0.7-1.3）"


def test_two_lab_reports(tmp_path):
    db = _home(tmp_path, **{"檢驗報告 上次": LAB.format(zh(-180), 231, 104, 0.9), "檢驗報告 這次": LAB.format(zh(-5), 188, 111, 1.0)})
    got, fs = health.labs(db, "兩次檢驗報告差在哪裡？有沒有要注意的？")
    assert "總膽固醇：231 → 188，少了 43。上次偏高，這次正常了" in got and "空腹血糖：104 → 111，多了 7。現在偏高" in got
    assert "肌酸酐：0.9 → 1.0，多了 0.1。都在正常範圍" in got and "拿給醫生看" in got and len(fs) == 2
    got, _ = health.labs(db, "我的檢驗報告有沒有超標？")
    assert "1 項不在參考值裡" in got and "空腹血糖：111" in got and "比上次更高" in got
    assert health.labs(db, "檢驗報告什麼時候會好") is None and health.labs(db, "健檢費用比較貴嗎") is None


def test_report_it_cannot_read_goes_to_the_ai(tmp_path):
    assert health.labs(_home(tmp_path, 檢驗報告="一切大致正常，請半年後追蹤。"), "檢驗報告有沒有要注意的") is None


def test_pressure(tmp_path):
    db = _home(tmp_path, 血壓紀錄=f"{zh(-2)} 早上 142/88\n{zh(-1)} 早上 124/76")
    got, _ = health.pressure(db, "我這幾天血壓怎麼樣？")
    assert "平均 133／82" in got and "1 次在 130／80 以上" in got and "不要自己加或停" in got
    assert health.pressure(db, "血壓藥怎麼樣") is None


def test_very_high_pressure_says_119(tmp_path):
    assert "119" in health.pressure(_home(tmp_path, 血壓紀錄=f"{zh(-1)} 早上 192/110"), "血壓怎麼樣")[0]


def test_second_dose(tmp_path):
    db, a = _desk(tmp_path, {"疫苗卡": "帶狀疱疹疫苗 第一劑 2026 年 11 月 15 日\n第二劑 間隔 2 到 6 個月"})
    got, _ = health.dose(db, "帶狀疱疹第二劑什麼時候要打？", T)
    assert "最早 2027 年 1 月 15 日，最晚 2027 年 5 月 15 日" in got
    a.history = [{"role": "user", "content": "帶狀皰疹第二劑什麼時候要打？"}, {"role": "assistant", "content": got.replace("2027", str(dt.date.today().year + 1))}]
    assert "1 月 15 日" in a.ask("幫我記最早那天")
    assert db.one("SELECT title FROM events")["title"].startswith("帶狀皰疹第二劑")


def test_anything_else_that_day(tmp_path):
    db, a = _desk(tmp_path, {"演講邀請": f"敬邀\n社區講座「手機攝影入門」\n時間：{zh(10)} 下午 2 點到 4 點\n請於 {zh(4)} 前回覆是否出席"}, f"講座是 {zh(10)} 下午 2 點，照「演講邀請.txt」寫的。")
    a.ask("有人邀我去演講，是什麼時候？")
    assert "沒有別的事" in a.ask("那天我有別的事嗎？")
    db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,'14:00','看牙','','','','')", ((dt.date.today() + dt.timedelta(days=10)).isoformat(),))
    a.history[-1]["content"] = f"講座是 {zh(10)} 下午 2 點，照「演講邀請.txt」寫的。"
    assert "看牙" in a.ask("那天我有別的事嗎？")
    a.ask("提醒我回覆期限")
    e = db.one("SELECT * FROM events WHERE title LIKE '回覆%'")
    assert e["day"] == (dt.date.today() + dt.timedelta(days=4)).isoformat() and e["remind"] == "前一天"


def test_cannot_breathe_is_119():
    from butler import care
    assert "119" in care.keep_pills("如果吃完藥後出現紅疹或呼吸困難，要立刻停藥並去看醫生。")
    assert care.keep_pills("爬樓梯會呼吸困難，要多休息。") == "爬樓梯會呼吸困難，要多休息。"


@pytest.mark.parametrize("q,how", [("太正式了", "輕鬆"), ("這樣太長了", "短"), ("太短了", "長"), ("不要那麼客氣", "直接"), ("有點太肉麻了", "平實"), ("太口語了", "正式"), ("再正式一點", "正式"), ("客氣一點", "客氣")])
def test_too_much_means_the_other_way(q, how):
    from butler import revise
    assert revise.wants(q, True)["how"] == how


def test_too_something_without_a_draft_is_just_talk():
    from butler import revise
    assert revise.wants("太正式了", False) is None and revise.wants("今天太冷了", True) is None


def test_notes_the_day_just_said(tmp_path):
    db, a = _desk(tmp_path, {"公告": f"公告\n{zh(5)} 上午 9 點至下午 5 點清洗水塔，全棟停水，請提前儲水。\n{zh(9)} 晚上 7 點 30 分召開住戶大會。"},
                  f"{zh(5)}早上 9 點到下午 5 點停水，請先儲水。", f"住戶大會是 {zh(9)}晚上 7 點 30 分，在一樓。")
    a.ask("哪天停水？要先準備什麼？")
    a.ask("前一天提醒我")
    a.ask("住戶大會是什麼時候")
    a.ask("幫我記到行事曆")
    assert [(e["title"], e["time"], e["remind"]) for e in db.q("SELECT * FROM events ORDER BY day")] == [("停水", "09:00", "前一天"), ("住戶大會", "19:30", "前一天")]


def test_pay_the_loan_or_keep_it():
    from butler import wisdom
    got = wisdom.hint("有一筆二十萬，要先還房貸還是存起來？", own="「貸款明細」剩餘本金 1,200,000 元")
    assert "半年的生活費" in got and "急著簽" not in got and "1,200,000" in got


def test_lending_things(tmp_path):
    db, a = _desk(tmp_path, {})
    assert "小陳跟你借了「電鑽」" in a.ask("借小陳一把電鑽")
    assert "你跟老王借了「梯子」" in a.ask("跟老王借了一個梯子")
    got = a.ask("誰跟我借了東西？")
    assert "電鑽，你借給小陳" in got and "梯子，你跟老王借的" in got
    assert "還沒還的" in a.ask("電鑽還我了")
    assert "沒有別的東西" in a.ask("梯子還了")


@pytest.mark.parametrize("t", ["借我一把傘", "可以借小陳一把電鑽嗎", "他還我公道", "天氣還好了", "借過一下", "還我錢", "借小陳五百塊", "我想跟老王借一個梯子"])
def test_not_lending(tmp_path, t):
    from butler.book import Book
    b = Book(DB_(tmp_path))
    assert not b._lent(t, t) and not b.used("借物")


def DB_(p):
    from butler.db import DB
    return DB(p / "x.db")


def test_twice_a_week_is_two_rows(tmp_path):
    from butler import remind
    now = dt.datetime(2027, 1, 2, 10)
    for q in ("每個禮拜二四要去運動，早上七點", "每週二、四早上七點提醒我去運動"):
        db = DB_(tmp_path / str(len(q)))
        got = remind.Talk(db).hear(q, now)[0]
        assert "每週二、四早上 7 點「去運動」" in got
        assert [(e["day"], e["time"], e["every"]) for e in db.q("SELECT * FROM events ORDER BY day")] == [("2027-01-05", "07:00", "week"), ("2027-01-07", "07:00", "week")]
    for q in ("每個禮拜二四要去運動好嗎？", "每週一到五早上七點要運動", "每個禮拜二都要上課好累"):
        assert remind.Talk(DB_(tmp_path / "n"))._each_week(q, now) is None


def test_push_a_whole_day(tmp_path):
    from butler import remind
    now, db = dt.datetime(2027, 1, 2, 10), DB_(tmp_path)
    for t, e in (("看牙", ""), ("繳水費", ""), ("吃藥", "day")):
        db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES('2027-01-03','09:00',?,'','準時',?,'')", (t, e))
    got = remind.Talk(db).hear("把明天的事都往後延一天", now)[0]
    assert "「看牙」" in got and "我沒有動" in got
    assert {e["title"]: e["day"] for e in db.q("SELECT * FROM events")} == {"看牙": "2027-01-04", "繳水費": "2027-01-03", "吃藥": "2027-01-03"}


@pytest.mark.parametrize("t,ok", [("十分鐘後叫我", True), ("明早記得叫我帶傘", True), ("他叫我不要去", False), ("媽媽叫我起床幹嘛", False), ("大家都叫我老王", False), ("後天叫我們去", False)])
def test_call_me(t, ok):
    from butler import remind
    r = remind.parse(t, dt.datetime(2027, 1, 2, 10))
    assert bool(r and "at" in r) is ok


def test_pack_the_night_before(tmp_path):
    db, a = _desk(tmp_path, {}, )
    a.history = [{"role": "user", "content": "爬山那個什麼時候集合？"}, {"role": "assistant", "content": f"爬山是 {zh(9)}早上 6 點 30 分集合。"},
                 {"role": "user", "content": "報名到什麼時候？"}, {"role": "assistant", "content": f"報名到 {zh(3)}。"}]
    got = a.ask("幫我記起來，前一天晚上提醒我準備東西")
    e = db.one("SELECT * FROM events")
    assert e["day"] == (dt.date.today() + dt.timedelta(days=9)).isoformat() and e["remind"] == "前一天 20:00" and "準備東西" in e["title"], got
