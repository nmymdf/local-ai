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
    assert zh(20) in r and zh(25) in r and "總共 6 天" in r and "08:30 去程 桃園第二航廈 起飛" in r and "13:20 回程" in r and "15:00 以後入住" in r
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


def test_tax_rules_are_the_checked_ones(db):
    from butler import care
    a = Agent(db, None); r = a.ask("報稅是什麼時候？幫我提醒"); e = db.one("SELECT * FROM events"); assert "5 月 1 日到 5 月 31 日" in r and e["day"].endswith("-05-01") and e["day"] > T.isoformat() and "記好了" in r
    x = care.right_tax("捐款跟醫療費加起來多少？可以抵稅嗎？", "捐款 6,000 元，醫療費 41,300 元，加起來 47,300 元。\n\n醫療費本身不能直接抵稅。建議諮詢會計師。")
    assert x.startswith("捐款 6,000 元") and "47,300" in x and "不能直接抵稅" not in x and "0800-000-321" in x and "保險已經賠的" in x
    assert care.right_tax("今天如何", "稅很重。") == "稅很重。" and not care.tax_when("報稅的資料放在哪裡")


def test_passport_rule_is_not_overstated():
    from butler import care
    x = care.passport("我跟太太的護照出國都還能用嗎？", "太太的護照只剩 3 個月，很多國家要求護照效期要剩六個月以上，可能會被擋在機場。你們要去大阪。")
    assert "擋在機場" not in x and "日本沒有規定" in x and care.passport("", "護照 2031 年到期。") == "護照 2031 年到期。"


def test_daily_reminder_stops_on_the_day_he_said(db):
    from butler import remind
    a = Agent(db, None); r = a.ask("每天早上九點提醒我幫媽媽換藥，換到回診那天"); e = db.one("SELECT * FROM events")
    assert (e["title"], e["until"]) == ("幫媽媽換藥", D(6).isoformat()) and "為止" in r and zh(6) in r and "為止" in e["note"]
    days = [x["day"] for x in remind.between(db, T, D(60))]; assert days[-1] == D(6).isoformat()
    assert not remind.due(db, dt.datetime.combine(D(9), dt.time(23))) or remind.due(db, dt.datetime.combine(D(9), dt.time(23)))[0]["on"] <= D(6).isoformat()
    r = a.ask("每天晚上八點提醒我吃藥，連續七天"); e = db.one("SELECT * FROM events ORDER BY id DESC LIMIT 1"); assert e["title"] == "吃藥" and (dt.date.fromisoformat(e["until"]) - dt.date.fromisoformat(e["day"])).days == 6
    r = a.ask("每天早上七點提醒我量血壓，量到出國那天"); assert "找不到" in r and db.one("SELECT until FROM events ORDER BY id DESC LIMIT 1")["until"] == ""


@pytest.mark.parametrize("q", ["每天早上八點提醒我吃藥", "每個禮拜三提醒我倒垃圾", "每天晚上提醒我走到公園", "明天提醒我去銀行"])
def test_ordinary_reminders_have_no_end(db, q):
    from butler import remind
    assert remind.until(db, q) is None


def test_hospital_cost_question_is_not_a_packing_list(db):
    e = Script("合計 26,150 元"); a = Agent(db, e); a.ask("住院花了多少？保險可以賠嗎？要準備什麼文件？"); assert "八到十二項" not in str(e.saw) and "26,150" in str(e.saw)


def test_medicine_last_day_is_counted_from_the_paper(db):
    from butler import care
    a = Agent(db, None); r = a.ask("媽媽的藥怎麼吃？吃到哪一天？"); assert zh(5) in r and zh(6) not in r and "抗生素 早晚" in r and "藥師" in r
    assert care.medicine(db, "爸爸的藥吃到哪一天？") is None and care.medicine(db, "媽媽什麼時候回診") is None and care.medicine(db, "吃藥好累") is None


def test_receipt_known_only_by_its_file_name_is_read(db):
    from butler import think
    t = str(think.look_up(db, "住院花了多少？保險可以賠嗎？要準備什麼文件？")[0]); assert "26,150" in t and "診斷證明書" in t


def test_a_correct_sum_of_three_is_not_doubted():
    from butler import care, think
    know = "捐款 6,000 元 醫療 41,300 元 合計 26,150 元 日額 2,000 元 差額 9,000 元"
    assert think.no_proof("捐款 6,000 元，醫療 26,150 元和 41,300 元，總共 73,450 元。", know) == []
    assert think.no_proof("捐款 6,000 元，醫療 26,150 元和 41,300 元，總共 73,540 元。", know) and think.no_proof("總共 73,450 元。", know)
    t = care.right_tax("可以抵稅嗎", "加起來 73,450 元。\n捐款通常要捐給慈善機構，醫療費則要超過一定門檻才能列報。\n可以抵稅。"); assert "門檻" not in t and "73,450" in t


def test_ticket_plus_hotel(db, tmp_path):
    from butler import trip
    t = trip.cost(db, "這趟機票加飯店總共多少錢？還要付飯店多少？")[0]; assert "57,100" in t and "27,500" in t
    assert "15:00 以後入住" in trip.when(db, "我們去大阪是哪幾天？")[0] and trip.cost(db, "飯店多少錢") is None
    a = Agent(db, None); r = a.ask("幫我把大阪行程排成一張表，存成 Excel"); assert "「大阪行程.xlsx」" in r


def test_japan_passport_says_one_thing_and_japanese_is_kept():
    from butler import care
    from butler.agent import tw
    t = care.passport("我跟太太的護照去大阪能用嗎", "太太的到 2027 年 4 月 19 日。\n很多國家要求剩六個月以上，可能會被日本拒關。建議你盡快幫太太換新護照，不然可能白跑一趟。")
    assert "拒關" not in t and "換新" not in t and "4 月 19 日" in t and "日本沒有規定" in t
    assert tw("午後八時頃に到着いたします。") == "午後八時頃に到着いたします。" and tw("着急") == "著急"


def test_choosing_a_contractor_and_a_deposit():
    from butler import think, wisdom
    b = ("兩張防水的估價單差在哪裡？",)
    for q in ("你覺得選哪一家好？", "可是乙比較便宜啊"):
        h = wisdom.hint(q, b); assert "做完才付清" in h and "尾款" in h, q
    assert wisdom.about("兩張防水的估價單差在哪裡？") is None and wisdom.about("幫我寫訊息給甲，問能不能算便宜一點", b) is None
    k = "甲 合計 68,000 元 付款：訂金三成，完工付清"; assert think.no_proof("訂金是 20,400 元，尾款 47,600 元。", k) == [] and think.no_proof("訂金是 21,400 元。", k)


def test_passports_are_compared_with_the_way_home(db, tmp_path):
    from butler import inside, scan, think, trip
    t = trip.passports(db, "我跟太太的護照出國都還能用嗎？")[0]
    assert t.startswith("去日本都可以用") and "2031 年 5 月 2 日" in t and "剩不到半年" in t and "日本沒有規定" in t and zh(25) in t and "趕快" not in t
    assert trip.passports(db, "護照放在哪裡") is None and trip.passports(db, "護照怎麼換") is None
    p = next((tmp_path / "碟").rglob("護照 林太太.txt")); d = D(22); p.write_text(f"護照\n效期截止日期：{d.year} 年 {d.month} 月 {d.day} 日", encoding="utf-8")
    scan.scan(db, tmp_path / "碟"); inside.build(db); t = trip.passports(db, "護照都還能用嗎")[0]; assert t.startswith("有護照不能用") and "要先換" in t and "日本沒有規定" not in t
    n = "\n（「50」我在資料裡對不到，請自己再核對一次。）"; assert "對不到" not in think.note_still_fits("總共 67,450 元。" + n) and "對不到" in think.note_still_fits("總共 50 元。" + n)


def test_passport_that_runs_out_before_he_goes(tmp_path):
    """護照 6 月 1 日到期、6 月想去日本：不可以說「可以用」。"""
    import datetime as dt
    from butler import inside, scan, trip
    from butler.db import DB
    r = tmp_path / "碟"; r.mkdir(); d = DB(tmp_path / "x.db"); (r / "護照影本.txt").write_text("中華民國護照\n效期截止日期 2027 年 6 月 1 日", encoding="utf-8"); scan.scan(d, r); inside.build(d); T = dt.date(2027, 1, 2)
    t = trip.passports(d, "我的護照還能用嗎？六月想去日本", T)[0]; assert t.startswith("有護照不能用") and "要先換" in t and "兩個禮拜" in t and "日本沒有規定" not in t, t
    t = trip.passports(d, "我的護照還能用嗎？四月想去日本", T)[0]; assert t.startswith("去日本可以用") and "4 月去還有效" in t, t
    t = trip.passports(d, "護照還能用嗎 明年 1 月要去韓國", T)[0]; assert t.startswith("有護照不能用"), t


def test_which_trip_cost_more(tmp_path):
    from butler import inside, scan, trip
    from butler.db import DB
    r = tmp_path / "碟"; d = DB(tmp_path / "x.db")
    F = {"2019 日本 大阪/住宿.txt": "大阪 難波旅館\n2019 年 4 月 3 日 入住\n2019 年 4 月 7 日 退房\n總金額 32,000 元", "2023 韓國/機票.txt": "台北 - 首爾\n2023 年 10 月 12 日 出發\n2023 年 10 月 16 日 回程\n兩人 21,600 元"}
    for n, t in F.items(): (r / n).parent.mkdir(parents=True); (r / n).write_text(t, encoding="utf-8")
    scan.scan(d, r); inside.build(d); t = trip.dearer(d, "跟日本那次比哪次貴？", "我上次去韓國是什麼時候？花多少機票錢？")[0]
    assert t.startswith("沒辦法直接比") and "住宿 32,000 元" in t and "機票車票 21,600 元" in t, t
    (r / "2019 日本 大阪/機票.txt").write_text("機票 台北 - 大阪\n2019 年 4 月 3 日\n兩人 24,000 元", encoding="utf-8"); scan.scan(d, r); inside.build(d)
    t = trip.dearer(d, "日本跟韓國那次比，哪次貴")[0]; assert "只有機票車票兩次都有單子：日本那次比較貴，多 2,400 元" in t, t
    assert trip.dearer(d, "日本跟韓國比哪個好玩") is None and trip.dearer(d, "這次比上次貴嗎") is None
