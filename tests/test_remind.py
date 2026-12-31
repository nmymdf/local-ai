"""提醒：時間算得準、會重複、錯過會補說。"""
import datetime as dt, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import remind as R
from butler.db import DB
N = dt.datetime(2026, 12, 30, 14, 20)               # 週三下午 2:20


@pytest.mark.parametrize("q,at,every,title", [
    ("明天早上八點提醒我倒垃圾", "2026-12-31 08:00", "", "倒垃圾"), ("每天早上八點提醒我吃藥", "2026-12-31 08:00", "day", "吃藥"), ("半小時後提醒我關瓦斯", "2026-12-30 14:50", "", "關瓦斯"), ("提醒我十分鐘後打電話給女兒", "2026-12-30 14:30", "", "打電話給女兒"),
    ("三點提醒我出門", "2026-12-30 15:00", "", "出門"), ("兩點提醒我喝水", "2026-12-31 14:00", "", "喝水"), ("每週三晚上七點半提醒我追劇", "2026-12-30 19:30", "week", "追劇"), ("每個禮拜三早上九點提醒我澆花", "2027-01-06 09:00", "week", "澆花"),
    ("每個月5號提醒我繳房租", "2027-01-05 09:00", "month", "繳房租"), ("每個月 31 號晚上八點提醒我記帳", "2026-12-31 20:00", "month", "記帳"), ("1 月 8 日提醒我繳信用卡", "2027-01-08 09:00", "", "繳信用卡"), ("下週四下午兩點提醒我社區開會", "2027-01-07 14:00", "", "社區開會"),
    ("提醒我明天要帶健保卡", "2026-12-31 09:00", "", "帶健保卡"), ("今晚提醒我關窗戶", "2026-12-30 20:00", "", "關窗戶"), ("晚上十點叫我吃藥", "2026-12-30 22:00", "", "吃藥"), ("請在 16:45 提醒我接孫子", "2026-12-30 16:45", "", "接孫子"), ("後天中午提醒我訂位", "2027-01-01 12:00", "", "訂位"),
    ("每年3月12日提醒我太太生日", "2027-03-12 09:00", "year", "太太生日"), ("三天後提醒我回診", "2027-01-02 09:00", "", "回診"), ("週一到週五早上六點半提醒我運動", "2026-12-31 06:30", "work", "運動"), ("一個半小時後提醒我", "2026-12-30 15:50", "", "時間到了"), ("每晚九點提醒我量血壓", "2026-12-30 21:00", "day", "量血壓")])
def test_understands(q, at, every, title):
    r = R.parse(q, N); assert r and "ask" not in r, r; assert (r["at"].strftime(R.F), r["every"], r["title"]) == (at, every, title)


@pytest.mark.parametrize("q", ["提醒我繳錢", "下週提醒我看醫生", "今天早上八點提醒我吃藥", "每個月 45 號提醒我", "2 月 30 日提醒我"])
def test_asks_when_unsure(q): assert "ask" in R.parse(q, N)


@pytest.mark.parametrize("q", ["你有哪些提醒？", "不要提醒我吃藥", "取消吃藥的提醒", "怎麼設鬧鐘", "明天早上八點要開會", "他提醒我很多事，謝謝", "什麼時候提醒我比較好"])
def test_not_a_reminder(q): assert R.parse(q, N) is None


def test_says_it_back_clearly():
    say = lambda q: R.tell(R.parse(q, N), N.date())
    assert [say(q) for q in ("明天早上八點提醒我倒垃圾", "每天晚上九點半提醒我吃藥", "每個月31號提醒我記帳", "每週三下午兩點提醒我開會", "半夜十二點提醒我")] == ["12 月 31 日（明天）早上 8 點", "每天晚上 9 點 30 分", "每個月 31 號早上 9 點", "每週三下午 2 點", "12 月 31 日（明天）半夜 12 點"]


D = lambda s: dt.datetime.strptime(s, R.F)


@pytest.fixture
def db(tmp_path):
    from butler.db import DB
    return DB(tmp_path / "x.db")


def test_life_of_a_reminder(db):
    a = R.add(db, R.parse("每天早上八點提醒我吃藥", N), N); assert R.add(db, R.parse("每天早上八點提醒我吃藥", N), N) == a; b = R.add(db, R.parse("明天早上八點提醒我倒垃圾", N), N)
    assert not R.due(db, D("2026-12-31 07:59")); x = R.due(db, D("2026-12-31 08:00")); assert {r["id"] for r in x} == {a, b} and not any(r["late"] for r in x)
    R.snooze(db, a, 10, now=D("2026-12-31 08:00")); R.seen(db, b, now=D("2026-12-31 08:01")); assert not R.due(db, D("2026-12-31 08:05")) and [r["id"] for r in R.due(db, D("2026-12-31 08:10"))] == [a]
    R.seen(db, a, now=D("2026-12-31 08:11")); assert not R.due(db, D("2026-12-31 23:00")) and [r["at"] for r in R.coming(db, D("2026-12-31 09:00"))] == [D("2027-01-01 08:00")]
    x = R.due(db, D("2027-01-05 21:00")); assert len(x) == 1 and x[0]["late"], "關機好幾天，同一件只補說一次"
    R.seen(db, a, now=D("2027-01-05 21:00")); assert not R.due(db, D("2027-01-06 07:00")) and R.coming(db, D("2027-01-05 21:00"))[0]["at"] == D("2027-01-06 08:00"); R.off(db, a); assert not R.coming(db, N)


def test_month_end_comes_back_to_31(db):
    R.add(db, R.parse("每個月 31 號晚上八點提醒我記帳", N), N); assert [r["day"] for r in R.between(db, dt.date(2026, 12, 1), dt.date(2027, 3, 31))] == ["2026-12-31", "2027-01-31", "2027-02-28", "2027-03-31"]
    m = dt.datetime(2027, 2, 10, 9); i = R.add(db, R.parse("每個月 31 號提醒我繳房租", m), m); assert [r["day"] for r in R.between(db, dt.date(2027, 2, 1), dt.date(2027, 4, 30)) if r["id"] == i] == ["2027-02-28", "2027-03-31", "2027-04-30"]
    assert not [r for r in R.due(db, dt.datetime(2027, 2, 10, 9, 1)) if r["id"] == i], "設定的時候就已經過去的，不要跳出來"


def ev(db, day, time, title, remind="準時", every="", made="2026-12-01 00:00"): return db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'',?,?,?)", (day, time, title, remind, every, made)).lastrowid


def test_ahead_of_time(db):
    ev(db, "2027-01-08", "14:00", "看牙醫", "1 小時前"); ev(db, "2027-01-10", "", "結婚紀念日", "前一天"); ev(db, "2027-01-20", "", "保險到期", "一週前")
    at = lambda t: [r["title"] for r in R.due(db, D(t))]
    assert at("2027-01-08 12:59") == [] and at("2027-01-08 13:00") == ["看牙醫"] and at("2027-01-09 09:00") == ["看牙醫", "結婚紀念日"] and at("2027-01-13 09:00")[-1] == "保險到期"


@pytest.mark.parametrize("every,a,b,n", [("day", "2027-01-01", "2027-01-07", 7), ("work", "2027-01-01", "2027-01-10", 6), ("week", "2027-01-01", "2027-01-31", 4), ("month", "2027-01-01", "2027-12-31", 12), ("year", "2027-01-01", "2030-12-31", 4), ("", "2027-01-01", "2027-12-31", 0)])
def test_repeats_show_on_every_day(db, every, a, b, n): ev(db, "2026-12-30", "08:00", "運動", "", every); assert len(R.between(db, dt.date.fromisoformat(a), dt.date.fromisoformat(b))) == n


def test_leap_day(db): ev(db, "2024-02-29", "", "紀念日", "", "year"); assert [r["day"] for r in R.between(db, dt.date(2027, 1, 1), dt.date(2028, 12, 31))] == ["2027-02-28", "2028-02-29"]


def chat(db, *says):
    t, out = R.Talk(db), []
    for s in says: out.append(t.hear(s, N)[0])
    return out


def test_talk_set_change_list_cancel(db):
    x = chat(db, "明天早上八點提醒我倒垃圾", "改成九點", "有哪些提醒？", "取消倒垃圾的提醒", "有哪些提醒")
    assert "早上 8 點提醒你「倒垃圾」" in x[0] and "早上 9 點「倒垃圾」" in x[1] and "有 1 個提醒" in x[2] and "不再提醒" in x[3] and "沒有設任何提醒" in x[4]


def test_talk_asks_and_waits_for_the_time(db):
    x = chat(db, "提醒我繳錢", "明天早上八點"); assert "什麼時候" in x[0] and "明天" in x[1] and "「繳錢」" in x[1]
    x = chat(db, "提醒我喝水", "你今天好嗎", "明天早上八點"); assert x[1] == x[2] == "", "聊到別的了，後面的時間不可以硬接回去"


def test_talk_keeps_afternoon(db): x = chat(db, "明天下午三點提醒我開會", "改成五點"); assert "下午 5 點「開會」" in x[1]
def test_talk_guess_can_be_changed(db): x = chat(db, "1 月 8 日提醒我繳信用卡", "改成晚上七點"); assert "你沒說幾點" in x[0] and "晚上 7 點" in x[1] and "1 月 8 日" in x[1]
def test_change_only_right_after(db): assert chat(db, "明天早上八點提醒我倒垃圾", "天氣真好", "改成九點")[2] == ""
def test_cancel_is_careful(db): x = chat(db, "明天早上八點提醒我吃藥", "每天晚上九點提醒我吃藥", "取消吃藥的提醒", "取消游泳的提醒", "取消所有提醒"); assert "好幾個" in x[2] and "找不到「游泳」" in x[3] and "不再提醒" in x[4] and not R.coming(db, N)
@pytest.mark.parametrize("q", ["不要提醒我年紀大了好嗎", "提醒是一種藝術", "他改成搭高鐵了", "今天天氣真好"])
def test_talk_leaves_other_things_alone(db, q): assert chat(db, q)[0] == "" and not db.q("SELECT 1 FROM events")


def test_agent_uses_it_and_asks_about_standby_once(db):
    from butler.agent import Agent
    db.set("name", "A"); a, cards = Agent(db, None), []; r = a.ask("明天早上八點提醒我倒垃圾", on_card=cards.append); assert "提醒你「倒垃圾」" in r and [c["type"] for c in cards] == ["events", "standby"]
    db.set("standby", "0"); cards.clear(); a.ask("每天晚上九點提醒我吃藥", on_card=cards.append); assert [c["type"] for c in cards] == ["events"]


# ---------- 畫面
@pytest.fixture
def win(db, tmp_path):
    import os; os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from butler.ui.app import Main
    app = QApplication.instance() or QApplication([]); db.set("name", "A"); w = Main(db, tmp_path, None); yield w; w.quitting = True; w.close()


def test_popup_says_and_goes_away(win, db):
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from butler.ui.nudge import Nudge
    n = Nudge(db); n.check(N); assert not n.isVisible(); [ev(db, "2026-12-30", f"14:{10 + i}", f"第{i}件") for i in range(5)]; n.check(N)
    texts = lambda: [x.text() for x in n.findChildren(QLabel) if x.isVisible()]; assert n.isVisible() and "第0件" in texts() and any("還有 2 件" in t for t in texts()) and any(t.startswith("剛才沒說到") for t in texts())
    for _ in range(5): next(b for b in n.findChildren(QPushButton) if b.text() == "知道了" and b.isVisible()).click(); n.check(N); QApplication.processEvents()       # 真的時間過了 14:15 之後，新的卡片要等畫面更新才算看得到
    assert not R.due(db, N) and not n.isVisible()


def test_calendar_cells(win, db):
    t = win.ev; t.commit_text(0, 1, "明天"); t.commit_text(0, 3, "看牙醫"); t.load(); tm = (dt.date.today() + dt.timedelta(days=1)).isoformat(); assert db.one("SELECT day FROM events")["day"] == tm
    t.commit_text(0, 2, "下午三點半"); t.load(); t.commit_text(0, 4, "1 小時前"); t.load(); t.commit_text(0, 5, "每週"); t.load(); r = db.one("SELECT * FROM events"); assert (r["time"], r["remind"], r["every"]) == ("15:30", "1 小時前", "week") and t.cell_text(0, "every") == "每週" and t.cell_text(0, "day").startswith(tm + "（")
    t.commit_text(0, 2, "25:00"); assert (0, 2) in t.errors and db.one("SELECT time FROM events")["time"] == "15:30"; t.commit_text(0, 4, "不提醒"); t.commit_text(0, 5, "不重複"); r = db.one("SELECT * FROM events"); assert r["remind"] == r["every"] == ""


def test_month_end_is_not_rewritten_by_just_pressing_enter(win, db):
    ev(db, "2026-10-31", "", "房租", "準時", "month"); t = win.ev; t.load(); t.commit_text(0, 1, t.cell_text(0, "day")); assert db.one("SELECT day FROM events")["day"] == "2026-10-31"


def test_closing_rests_only_if_he_chose_it(win, db):
    class E:
        off = False
        def close(self): self.off = True
    win.watch_reminders(); win.show(); win.set_standby(1); e = win.engine = win.agent.engine = E(); win.close(); assert win.asleep and e.off and not win.isVisible() and win.engine is None
    win.start_engine = lambda: None; win.wake(); assert win.isVisible() and not win.asleep; win.set_standby(0); win.close(); assert not win.asleep


@pytest.mark.parametrize("q,title,every", [("我太太生日是 3 月 12 日，記住，每年提醒我", "我太太生日", "year"), ("記得每年 5 月 1 日提醒我繳稅", "繳稅", "year"), ("每個月五號提醒我繳房租", "繳房租", "month")])
def test_title_is_clean(q, title, every): r = R.parse(q, N); assert (r["title"], r["every"]) == (title, every)


W = dt.datetime(2026, 12, 30, 9, 0)
def talk(db, *says):
    t, out = R.Talk(db), []
    for s in says: out.append(t.hear(s, W)[0])
    return out


def rows(db): return [(r["day"], r["time"], r["title"], r["note"]) for r in db.q("SELECT * FROM events ORDER BY day,time,id")]


def test_several_things_in_one_breath(db):
    x = talk(db, "明天下午去銀行，後天早上洗牙，大後天跟老同學吃飯，都記下來")[0]; assert x.startswith("記好了") and x.count("・") == 3
    assert rows(db) == [("2026-12-31", "", "去銀行", "下午"), ("2027-01-01", "", "洗牙", "早上"), ("2027-01-02", "", "跟老同學吃飯", "")]


def test_moving_really_moves(db):
    x = talk(db, "後天早上十點洗牙，記下來", "把洗牙改到大後天早上", "洗牙改到下午三點", "洗牙取消", "對", "把洗牙改到明天")
    assert "早上 10 點" in x[0] and "從1 月 1 日" in x[1] and "改到1 月 2 日" in x[1] and "下午 3 點" in x[2] and "拿掉嗎" in x[3] and "拿掉了" in x[4] and x[5] == "" and rows(db) == []


def test_move_keeps_one_row(db): talk(db, "後天早上十點洗牙，記下來", "把洗牙改到大後天早上"); assert rows(db) == [("2027-01-02", "", "洗牙", "早上")]
def test_cancel_needs_a_yes(db): talk(db, "後天洗牙，記下來", "取消洗牙", "今天天氣真好", "對"); assert len(rows(db)) == 1, "中間聊了別的，「對」就不算同意"
def test_two_alike_are_asked(db): x = talk(db, "明天看牙醫，後天看眼科醫生，都記下來", "明天洗牙，後天洗牙，都記下來", "把洗牙改到大後天"); assert "要改哪一件" in x[2] and len(rows(db)) == 4
def test_with_a_note(db): talk(db, "明天早上十點去銀行，要帶印章，幫我記下來"); assert rows(db) == [("2026-12-31", "10:00", "去銀行", "要帶印章")]
def test_close_times_are_mentioned(db): x = talk(db, "明天下午兩點開會，記下來", "明天下午兩點半看牙醫，記下來"); assert "時間很近" in x[1] and "開會" in x[1]


@pytest.mark.parametrize("q", ["把火車票改成高鐵", "把名字改成小明", "他把時間改到明天了嗎", "把標題改成粗體", "取消訂閱", "這件事記下來", "我們的約定，記下來", "人生的重點要記下來", "幫我記住王師傅的電話"])
def test_not_calendar_talk(db, q): assert talk(db, q)[0] == "" and rows(db) == []


@pytest.mark.parametrize("q,every,day", [("每三個月提醒我換濾心", "month:3", "2027-03-31"), ("每兩週提醒我澆花", "week:2", "2027-01-14"), ("每隔三天提醒我換藥", "day:3", "2027-01-03"), ("明天開始每兩個月提醒我剪頭髮", "month:2", "2027-01-01")])
def test_every_few_months(tmp_path, q, every, day):
    db = DB(tmp_path / "x.db"); now = dt.datetime(2026, 12, 31, 10, 0); msg, cards = R.Talk(db).hear(q, now); e = db.one("SELECT * FROM events"); assert e and (e["every"], e["day"]) == (every, day), (msg, e and dict(e))
    assert R.every_name(every) in msg and "提醒" in msg


def test_every_three_months_comes_back_at_month_end():
    e = {"day": "2026-11-30", "every": "month:3", "until": ""}; assert [d.isoformat() for d in R.occurs(e, dt.date(2026, 11, 1), dt.date(2027, 12, 31))] == ["2026-11-30", "2027-02-28", "2027-05-30", "2027-08-30", "2027-11-30"]


def test_plans_a_whole_day(tmp_path):
    db = DB(tmp_path / "x.db"); now = dt.datetime(2026, 12, 31, 10, 0); t = R.Talk(db); msg, cards = t.hear("幫我排明天的時間：早上運動、去銀行、下午寫報告、五點接孫子", now)
    rows = [(r["day"], r["time"], r["title"], r["note"]) for r in db.q("SELECT * FROM events ORDER BY id")]; assert rows == [("2027-01-01", "", "運動", "早上"), ("2027-01-01", "", "去銀行", "早上"), ("2027-01-01", "", "寫報告", "下午"), ("2027-01-01", "17:00", "接孫子", "")], rows
    assert "一共 4 件" in msg and len(cards[0]["rows"]) == 4 and t.hear("幫我排明天的時間，要怎麼排比較好？", now) == ("", [])


def test_festivals_and_clock():
    from butler import everyday as E
    d = dt.date(2026, 12, 31); assert "2027 年 2 月 6 日" in E.hear("距離過年還有幾天？", d) and "37 天" in E.hear("距離過年還有幾天？", d) and "9 月 15 日" in E.hear("中秋節是哪一天", d) and "5 月 9 日" in E.hear("母親節是幾號", d) and "現在是" in E.hear("現在幾點？") and not E.hear("過年要買什麼時候的車票", d)
