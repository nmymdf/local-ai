"""第三批盤點（tests/ai/day3.py）讀出來的：出國、報稅、修房子、住院。"""
import datetime as dt, sys
from pathlib import Path
import pytest
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent / "ai")]
import day3
from butler import hands, inside, scan, think, trip
from butler.agent import Agent
from butler.db import DB
from test_think import Script
T = dt.date.today(); D = lambda n: T + dt.timedelta(days=n); zh = lambda n: f"{D(n).month} 月 {D(n).day} 日"


@pytest.fixture
def db(tmp_path, monkeypatch):
    r = tmp_path / "碟"
    for n, t in day3.FILES.items(): (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_text(t, encoding="utf-8")
    monkeypatch.setattr(hands, "folder", lambda: tmp_path / "存"); (tmp_path / "存").mkdir()
    d = DB(tmp_path / "x.db"); d.set("name", "A"); d.set("standby", "0"); scan.scan(d, r); inside.build(d); return d


def test_trip_days_come_from_the_tickets(db):
    r = Agent(db, None).ask("我們去大阪是哪幾天？飛機幾點？")
    assert zh(20) in r and zh(25) in r and "總共 6 天" in r and "08:30 去程 桃園第二航廈 起飛" in r and "13:20 回程" in r and "15:00 入住" in r
    assert trip.when(db, "我想去大阪，什麼時候去比較好？") is None and trip.when(db, "去巴黎是哪幾天？") is None and trip.when(db, "去銀行是哪一天？") is None


def test_trip_table_is_saved_without_the_model(db):
    r = Agent(db, Script("不該問我")).ask("幫我把大阪行程排成一張表，存成 Excel")
    assert "日期｜時間｜事情" in r and "存好了" in r and "以前可以免費取消" in r and len(list(hands.folder().glob("*.xlsx"))) == 1


def test_our_own_words_never_get_into_the_table(db):
    a = Agent(db, Script("東西｜數量\n對方要的是：做表｜請把上面這段話排成表格", )); assert a._as_table("一段話", "做成表格", lambda: False) == ""


@pytest.mark.parametrize("q,w", [("那天早上八點半的飛機，我幾點要出門？從台北去", ("凌晨 4 點 10 分要出門", "早上 5 點 30 分")), ("下午 3:20 的班機，幾點要到機場？", ("下午 12 點 20 分",)), ("晚上十點飛澎湖的飛機幾點要出門", ("晚上 9 點",))])
def test_when_to_leave_for_the_airport(q, w):
    assert all(x in trip.leave(q) for x in w), trip.leave(q)


def test_no_flight_time_no_guess(): assert trip.leave("飛機幾點要出門") is None and trip.leave("我八點半要出門") is None


def test_cancel_deadline_can_be_reminded(db):
    a = Agent(db, None); a.history = [{"role": "user", "content": "飯店還可以取消嗎？最晚哪一天？"}, {"role": "assistant", "content": f"最晚可以免費取消的日期是 {D(13).year} 年 {zh(13)}。你現在是 {T.year} 年 {zh(0)}，還來得及。"}]
    r = a.ask("提前一天提醒我"); e = db.one("SELECT * FROM events"); assert (e["day"], e["title"], e["remind"]) == (D(13).isoformat(), "飯店取消期限", "前一天") and "飯店取消期限" in r


def test_say_it_in_japanese(): assert think.translate_to("用日文跟飯店說我們會晚一點到，大概晚上八點") == "日文" and not think.translate_to("我用英文名字")
