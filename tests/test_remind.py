"""提醒：時間算得準、會重複、錯過會補說。"""
import datetime as dt, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import remind as R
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
    assert [say(q) for q in ("明天早上八點提醒我倒垃圾", "每天晚上九點半提醒我吃藥", "每個月31號提醒我記帳", "每週三下午兩點提醒我開會", "半夜十二點提醒我")] == ["12 月 31 日（明天） 早上 8 點", "每天晚上 9 點 30 分", "每個月 31 號早上 9 點", "每週三下午 2 點", "12 月 31 日（明天） 半夜 12 點"]


@pytest.fixture
def db(tmp_path):
    from butler.db import DB
    d = DB(tmp_path / "x.db"); d.con.executescript(R.SCHEMA); return d


def test_life_of_a_reminder(db):
    D = lambda s: dt.datetime.strptime(s, R.F); a = R.add(db, R.parse("每天早上八點提醒我吃藥", N)); assert R.add(db, R.parse("每天早上八點提醒我吃藥", N)) == a; b = R.add(db, R.parse("明天早上八點提醒我倒垃圾", N))
    assert not R.due(db, D("2026-12-31 07:59")); x = R.due(db, D("2026-12-31 08:00")); assert {r["id"] for r in x} == {a, b} and not any(r["late"] for r in x)
    R.snooze(db, a, 10, D("2026-12-31 08:00")); R.seen(db, b, D("2026-12-31 08:01")); assert not R.due(db, D("2026-12-31 08:05")) and [r["id"] for r in R.due(db, D("2026-12-31 08:10"))] == [a]
    R.seen(db, a, D("2026-12-31 08:11")); assert [r["at"] for r in R.coming(db)] == ["2027-01-01 08:00"]
    x = R.due(db, D("2027-01-05 21:00")); assert len(x) == 1 and x[0]["late"], "關機好幾天，同一件只補說一次"
    R.seen(db, a, D("2027-01-05 21:00")); assert R.coming(db)[0]["at"] == "2027-01-06 08:00"; R.off(db, a); assert not R.coming(db)


def test_month_end_comes_back_to_31(db):
    a = R.add(db, R.parse("每個月 31 號晚上八點提醒我記帳", N)); got = []
    for _ in range(4): r = R.coming(db)[0]; got.append(r["at"][:10]); R.seen(db, a, dt.datetime.strptime(r["at"], R.F))
    assert got == ["2026-12-31", "2027-01-31", "2027-02-28", "2027-03-31"]
