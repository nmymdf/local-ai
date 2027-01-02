"""歲數、輪流照顧、領藥、詐騙簡訊、提早叫我、要打的電話：日期和數字由程式算。"""
import datetime as dt, sys; from pathlib import Path
import pytest
ROOT = Path(__file__).parent.parent; sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "ai")]
from butler import think, hands; keep = hands.folder
import day10; hands.folder = keep
from butler import ages, care, health, inside, refill, remind, scan, turns
from butler.agent import Agent
from butler.db import DB
T = dt.date.today(); zh = lambda n: (lambda d: f"{d.month} 月 {d.day} 日")(T + dt.timedelta(days=n))


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    r = tmp_path_factory.mktemp("碟"); d = DB(tmp_path_factory.mktemp("db") / "x.db")
    for n, t in day10.FILES.items(): (r / n).parent.mkdir(exist_ok=True); (r / n).write_text(t, encoding="utf-8")
    scan.scan(d, r); inside.build(d); return d


@pytest.mark.parametrize("q,want", [("媽媽今年幾歲", "滿 84 歲，今年 10 月 12 日滿 85 歲"), ("爸爸跟媽媽差幾歲", "差 3 歲"), ("大姊屬什麼", "屬兔"), ("民國 48 年是西元幾年", "1959"), ("西元 1959 年是民國幾年", "48"), ("我 1959 年生，今年幾歲", "67 歲"), ("媽媽生日還有多久", "283 天"), ("小黑幾歲了？", "滿 7 歲"), ("我民國 48 年 1 月 5 日生，屬什麼", "屬狗")])
def test_ages(db, q, want): r = ages.hear(db, q, "", dt.date(2027, 1, 2)); assert r and want in r[0], (q, r)


@pytest.mark.parametrize("q", ["你幾歲", "孫子幾歲可以喝咖啡", "表哥幾歲", "提醒我媽媽生日", "這棟房子幾歲了", "小孩幾歲開始換牙"])
def test_not_ages(db, q): assert ages.hear(db, q) is None, q


def test_taking_turns(db):
    d, x = T + dt.timedelta(days=5), turns.Turns(db); w = "一二三四五六日"[d.weekday()]
    assert zh(2) in x.hear("接下來我哪幾天要顧媽媽")[0] and zh(5) in x.hear("我什麼時候輪到顧媽媽")[0]
    r = x.hear(f"{d.month}月{d.day}日我有事，跟誰換好")[0]; assert "是輪到你" in r and f"大姊：{zh(4)}" in r.replace("（", "：").replace("：：", "：") or "大姊" in r and zh(4) in r and zh(6) in r, r
    r = x.hear("幫我寫給大姊，問她能不能換")[0]; assert zh(5) in r and zh(4) in r and "小弟" in r and "我不會寄" in r, r
    d = T + dt.timedelta(days=3); assert "不是你" in x.hear(f"{d.month}月{d.day}日我有事，要跟誰換")[0] and x.hear("跟誰換手機比較好") is None and x.hear("幫我寫給大姊，問她好不好") is None


def test_refills(db):
    x = refill.Refill(db); assert "第二次" in x.hear("我的血壓藥什麼時候可以去拿？")[0]; assert "還可以領 2 次" in x.hear("剩幾次可以領")[0]
    r = x.hear("提醒我最後一天以前去拿"); assert r[2]["day"] == (T + dt.timedelta(days=8)).isoformat() and r[2]["remind"] == "3 天前"
    assert "8 天份" in refill.Refill(db).hear("藥還剩幾顆？")[0] and refill.Refill(db).hear("忘記吃藥怎麼辦") is None and refill.Refill(db).hear("血糖藥什麼時候可以拿") is None


def test_yearly_shot(db): r = health.hear(db, "牠狂犬病疫苗什麼時候要再打"); assert "還有 25 天" in r[0] or "還有 26 天" in r[0], r[0]


def test_parcel_messages():
    a = care.parcel("我收到一個簡訊說包裹地址錯誤要我點連結"); assert "不要點" in a and "不要從那個連結" in care.parcel("可是我真的有買東西", a)
    assert care.scam("有人加我 LINE 說是我同學要借錢") and "不要在那裡回" in care.scam_say("有人加我 LINE 說是我同學要借錢") and care.scam("銀行打來說我的帳戶有問題，要我去提款機操作")
    for q in ("幫我寫一個簡訊給宅配問包裹", "包裹到了嗎", "我同學說要借錢給我", "可是我真的有買東西"): assert not care.parcel(q) and not care.scam(q), q


def test_call_me_early(tmp_path):
    d = DB(tmp_path / "x.db"); n = dt.datetime(2027, 1, 2, 9, 0); t = remind.Talk(d)
    r = t.hear("三點半要去接孫子，提早十五分鐘叫我", n)[0]; e = d.one("SELECT * FROM events"); assert "下午 3 點 15 分" in r and e["time"] == "15:30" and "接孫子" in e["title"] and not remind.due(d, n.replace(hour=15, minute=10)) and remind.due(d, n.replace(hour=15, minute=15)), (r, dict(e))
    assert "5 分鐘後" in t.hear("等等提醒我關瓦斯", n)[0] and d.one("SELECT time FROM events WHERE title='關瓦斯'")["time"] == "09:05"
    assert "30 分鐘" in t.hear("明天早上十點看牙醫，提前半小時提醒我", n)[0]


class E:
    port, exe, turn, ctx = 0, None, 0, 8192
    def __getattr__(s, n): return lambda *a, **k: None
    def chat(s, m, tools=None, *a, **k): return {"text": "〔模型〕", "calls": []}


def test_calls_to_make(tmp_path):
    a = Agent(DB(tmp_path / "x.db"), E()); a.ask("幫我列今天要打的電話：水電行、大姊、銀行"); assert "還剩 2 個" in a.ask("打完水電行了") and a.ask("還有誰沒打") == "還有 2 個沒打：大姊、銀行。"
    assert "記住了" in a.ask("客廳的燈泡是 E27 的，記一下"); a.ask("我的狗叫什麼名字？"); assert "我的狗叫小黑" in a.ask("牠叫小黑，記起來")


def test_pills_left(db): assert "天份" in Agent(db, E()).ask("藥還剩幾顆？")


def test_one_plain_plan(tmp_path):
    d = DB(tmp_path / "x.db"); n = dt.datetime(2027, 1, 2, 9, 0); h = lambda q: remind.Talk(d).hear(q, n)[0]
    assert "1 月 4 日（後天）下午「去剪頭髮」" in h("後天要去剪頭髮，下午") and "早上 10 點「去看牙」" in h("下週三要去看牙，早上十點") and "下午 3 點" in h("明天下午三點要去銀行")
    k = d.one("SELECT COUNT(*) n FROM events")["n"]; assert k == 3
    for q in ("明天下午要去爬山好期待", "後天要去剪頭髮嗎", "明天早上可能要去銀行", "明天要去哪裡玩", "下週三要去看牙，好緊張", "明天下午會去下雨的地方嗎", "明天下午要去做什麼"): assert not h(q), q
    assert d.one("SELECT COUNT(*) n FROM events")["n"] == k


def _ask(tmp_path, files):
    """沒有 AI 也要答得出來的：用真的檔案。"""
    import test_daily
    return test_daily._desk(tmp_path, files)


def test_wedding_then_eve(tmp_path):
    z = lambda n: (lambda d: f"{d.year} 年 {d.month} 月 {d.day} 日")(dt.date.today() + dt.timedelta(days=n))
    db, a = _ask(tmp_path, {"喜帖 阿德": f"喜帖\n長子 志德 與 雅婷 小姐\n謹訂於 {z(15)} 中午 12 時\n席設：福華飯店 3 樓\n敬請 {z(6)} 前回覆人數", "喜帖 小玲": f"喜帖\n長女 小玲\n謹訂於 {z(40)} 中午 12 時\n席設：君悅"})
    got = a.ask("阿德的喜酒是哪一天？在哪裡？"); d = dt.date.today() + dt.timedelta(days=15)
    assert f"{d.month} 月 {d.day} 日" in got and "福華飯店 3 樓" in got and "12:00" in got and "君悅" not in got
    assert "3,600" in a.ask("紅包要包多少？")
    assert "前一天" in a.ask("提醒我前一天去領錢")
    e = db.one("SELECT * FROM events"); assert e["day"] == d.isoformat() and "領錢" in e["title"] and e["remind"] == "前一天 08:00"


def test_bring_is_copied(tmp_path):
    """26B 沒有再看一次通知，就編了登山鞋、1.5 公升的水，還說是照文件寫的。"""
    db, a = _ask(tmp_path, {"登山隊通知": "登山隊通知\n車站集合\n費用 350 元\n帶水、雨衣、午餐"})
    f = db.one("SELECT * FROM files"); a._before = ("", "", [{"type": "files", "rows": [dict(f)]}]); a._cards = a._before[2]
    got = __import__("butler.think", fromlist=["x"]).bring(db, "要帶什麼？", [dict(f)])
    assert "水、雨衣、午餐" in got[0] and "登山鞋" not in got[0]
    assert think.again(db, [dict(f)])[0][1].startswith("登山隊通知")


def test_ticket_follow_up(tmp_path):
    db, a = _ask(tmp_path, {"x": "y"}); a.history = [{"role": "user", "content": "我那張罰單多少錢"}, {"role": "assistant", "content": "900 元"}]
    assert "強制執行" in a.ask("可以不繳嗎")


def test_get_up():
    from butler import trip
    a = ["好，1 月 10 日（下週日）早上 6 點 30 分「爬山集合（準備東西）」，前一天晚上 8 點提醒你準備東西，也記到行事曆了。"]
    got = trip.rise("那天幾點要起床？我家到車站四十分鐘", a)
    assert got.startswith("凌晨 4 點 50 分起床，早上 5 點 40 分出門") and "路上 40 分鐘" in got
    assert "早上 7 點 20 分出門" in trip.rise("九點要到公司，車程一個半小時，幾點要出門") and not trip.rise("幾點要起床", a) and not trip.rise("那天幾點要起床？路上四十分鐘", ["今天天氣不錯"])


def test_where_the_password_is(tmp_path):
    db, a = _ask(tmp_path, {"WiFi": "家裡的無線網路\n名稱：HOME-5G\n密碼：abcd1234", "水費": "水費 300 元"})
    got = a.ask("家裡 wifi 密碼多少"); assert "WiFi.txt" in got and "打開" in got and "abcd" not in got
    for q in ("電腦密碼忘了怎麼辦", "幫我想一個密碼", "銀行密碼多少", "密碼要怎麼改"): assert not think.secret(db, q), q


def test_short_follow_up_sees_the_paper(tmp_path):
    """「股利會領多少」「匯費呢」：第二句也要看得到那張通知。"""
    import test_daily
    db, a = _ask(tmp_path, {"股利通知": "現金股利發放通知\n甲公司 1,000 股 每股 3.5 元\n匯費 10 元"}); seen = []
    class E:
        def __getattr__(s, n): return lambda *k, **w: None
        def chat(s, m, tools=None, *k, **w): seen.append(str(m)); return {"text": "照收據寫的。", "calls": []}
    a.engine = E(); a.ask("股利會領多少"); n = len(seen); a.ask("匯費呢")
    assert len(seen) > n and "每股 3.5 元" in seen[n]


def test_birthday_and_money_said_in_passing(tmp_path):
    db, a = _ask(tmp_path, {"x": "y"})
    assert "每年" in a.ask("阿姨下個月八號生日") and "8 日" in a.ask("阿姨生日哪一天？")
    e = db.one("SELECT * FROM events"); assert e["title"] == "阿姨生日" and e["every"] == "year"
    a.ask("買菜花了 560"); assert "560" in a.ask("今天花多少？"); a.ask("好"); assert "560" in a.ask("今天花多少？")
    h = lambda q: remind.Talk(db).hear(q, dt.datetime(2027, 1, 2, 9))[0]
    for q in ("媽媽今年 3 月 5 日生日怎麼過", "誰下個月八號生日", "媽媽農曆三月五日生日"): assert "記到行事曆了" not in h(q), q
    assert "119" in a.ask("今天量血壓 185/122").split("\n")[0]


def test_small_sums(tmp_path):
    from butler import everyday as e, trip, book
    T0 = dt.date(2027, 1, 2); h = lambda q: e.hear(q, T0) or ""
    for q, w in (("200 的八折是多少", "160 元"), ("1280 打 85 折多少", "1,088 元"), ("三個人平分 2450", "816 元，還多 2 元"), ("2400 三個人分", "一個人 800 元"), ("存 50 萬利率 1.7 一年利息多少", "8,500 元"), ("下禮拜三是幾號", "1 月 6 日"), ("兩點到五點四十中間幾個小時", "3 小時 40 分鐘"),
                 ("昨天十一點半睡到六點十分，睡了幾個小時", "6 小時 40 分鐘"), ("下午兩點到晚上八點總共幾個小時", "6 小時"), ("十點到一點是幾個小時", "3 小時"), ("早上九點到下午五點半是幾個小時", "8 小時 30 分鐘"), ("凌晨一點睡到七點，睡多久", "6 小時"), ("華氏 100 度是幾度", "37.8")): assert w in h(q), (q, h(q))
    for q in ("三個人去吃飯", "打折的東西可以退嗎", "三點到五點有空嗎", "從兩點等到五點好累", "八折卡放在哪"): assert not h(q), (q, h(q))
    assert "下午 2 點 40 分" in trip.rise("三點二十到高鐵站，車程半小時，幾點出門")
    assert book.items("牛奶雞蛋") == ["牛奶", "雞蛋"] and book.items("雞蛋麵包") == ["雞蛋", "麵包"] and book.items("雞蛋糕") == ["雞蛋糕"] and book.items("牛肉麵") == ["牛肉麵"] and book.items("咖啡牛奶") != []


def test_cancel_means_the_last_thing(tmp_path):
    """「剛剛那個取消」：上一句記的是提醒，不可以把更早記的步數拿掉。"""
    db, a = _ask(tmp_path, {"x": "y"}); a.ask("幫我記今天走了 6500 步"); a.ask("每個月 5 號提醒我繳管理費")
    assert "繳管理費" in a.ask("剛剛那個取消"); a.ask("對")
    assert db.one("SELECT COUNT(*) n FROM notes")["n"] == 1 and not db.one("SELECT 1 FROM events")
    assert "健保卡" in a.ask("明天要記得帶健保卡") and db.one("SELECT title FROM events")["title"] == "帶健保卡"
    a.ask("買菜花了 300，記一下"); a.ask("剛剛那筆取消"); assert db.one("SELECT COUNT(*) n FROM notes WHERE kind='記帳'")["n"] == 0


def test_said_once(tmp_path):
    d = DB(tmp_path / "x.db"); n = dt.datetime(2027, 1, 2, 9, 0); t = remind.Talk(d); h = lambda q: t.hear(q, n)[0]
    assert "1 月 8 日" in h("大姊說禮拜五要來吃飯") and "大姊來吃飯" in h("禮拜五有誰要來") and "移到 1 月 9 日" in h("把禮拜五的改到禮拜六") and "大姊" in h("1 月 9 日有誰要來") + h("下禮拜六有誰要來")
    assert "4 月 2 日" in h("冰箱的濾心三個月換一次，今天剛換") and "4 月 2 日" in h("什麼時候要換濾心")
    got = h("上午十點跟下午三點都要吃藥，提醒我"); assert "早上 10 點" in got and "下午 3 點" in got and "「吃藥」" in got
    assert [e["time"] for e in d.q("SELECT time FROM events WHERE title='吃藥' ORDER BY time")] == ["10:00", "15:00"]
    h("每天早上八點和晚上八點都要量血壓，提醒我"); assert d.one("SELECT COUNT(*) n FROM events WHERE title='量血壓' AND every='day'")["n"] == 2
    assert "40 分" in h("衣服洗好了提醒我去晾，四十分鐘")
    k = d.one("SELECT COUNT(*) n FROM events")["n"]
    for q in ("颱風說禮拜五會來", "氣象說禮拜五會來颱風", "女兒說明天可能會來", "三個月換一次好嗎", "牙刷三個月換一次就好", "誰禮拜五要來", "什麼時候要換工作", "孫子明天要來嗎"): h(q)
    assert d.one("SELECT COUNT(*) n FROM events")["n"] == k, [e["title"] for e in d.q("SELECT title FROM events")]


def test_wan_parking_and_again(tmp_path):
    from butler import book
    assert book._n("三萬") == 30000 and book._n("三萬二") == 32000 and book._n("一萬二千") == 12000 and book._n("三百五") == 350
    db, a = _ask(tmp_path, {"x": "y"})
    a.ask("借我兒子三萬"); a.ask("好"); a.ask("兒子還了一萬"); assert "兒子欠你 20,000 元" in a.ask("兒子還欠多少")
    a.ask("我把車停在 B2 的 36 號"); a.ask("車停在路邊全家對面"); got = a.ask("車停哪"); assert "全家對面" in got and "B2" not in got
    assert a.ask("剛剛說的再說一次") == got and "5,050" in a.ask("1 加到 100 是多少")
    assert "32,000" in a.ask("買沙發花了三萬二") and "350" in a.ask("吃飯花了三百五")


def test_time_said_last(tmp_path):
    """「早上叫我起床，六點半」以前設成晚上六點半。"""
    n = dt.datetime(2027, 1, 2, 15, 0); at = lambda q, n=n: remind.parse(q, n)["at"].strftime("%m-%d %H:%M")
    for q, w in (("早上叫我起床，六點半", "01-03 06:30"), ("明天早上叫我起床，六點半", "01-03 06:30"), ("六點半叫我起床", "01-03 06:30"), ("晚上提醒我吃藥，九點", "01-02 21:00"), ("下午提醒我開會，三點", "01-03 15:00"), ("週末提醒我澆花", "01-03 09:00"), ("下個月第一個禮拜一提醒我開會", "02-01 09:00"), ("每個月最後一天提醒我對帳", "01-31 09:00"), ("半小時後叫我起床", "01-02 15:30"), ("下午五點叫我起床", "01-02 17:00")): assert at(q) == w, (q, at(q))
    assert remind.parse("早上叫我起床，六點半", n)["title"] == "起床"
    d = DB(tmp_path / "x.db"); t = remind.Talk(d); f = dt.datetime(2027, 2, 3, 8); t.hear("每個月最後一天提醒我對帳", f)
    assert d.one("SELECT 1 FROM events WHERE day='2027-02-28'")
    t.hear("吃飯前提醒我量血糖", f); assert "幾月幾號" not in t.hear("今天幾月幾號", f)[0]
    t.hear("把提醒都關掉", f); assert not d.one("SELECT 1 FROM events WHERE remind<>''")


def test_last_time(tmp_path):
    d = DB(tmp_path / "x.db"); t = remind.Talk(d); n = dt.datetime(2027, 1, 2, 9); assert "剪頭髮" in t.hear("昨天剪頭髮，記一下", n)[0]
    assert "40 天前" not in t.hear("上次剪頭髮是什麼時候", dt.datetime(2027, 2, 9, 9))[0] and "39 天前" in t.hear("上次剪頭髮是什麼時候", dt.datetime(2027, 2, 9, 9))[0] and not t.hear("上次洗牙是什麼時候", n)[0]


def test_medicine_log(tmp_path):
    """吃過沒有說錯會害他多吃一次：沒說過就說不知道，不可以說「還沒」。"""
    db, a = _ask(tmp_path, {"x": "y"}); got = a.ask("我今天吃了血壓藥了嗎")
    assert "不知道" in got and "不要再補" in got
    assert "記下來" in a.ask("血壓藥吃了") and "吃了血壓藥" in a.ask("今天的藥吃了沒") and "多吃" in a.ask("血壓藥吃了")
    n = db.one("SELECT COUNT(*) n FROM notes")["n"]
    for q in ("藥吃多了怎麼辦", "忘了吃藥", "藥還沒吃", "媽媽不吃藥怎麼辦", "感冒藥吃完了要再去看嗎"): a.ask(q)
    assert db.one("SELECT COUNT(*) n FROM notes")["n"] == n


def test_plain_meeting_and_place(tmp_path):
    d = DB(tmp_path / "x.db"); t = remind.Talk(d); n = dt.datetime(2027, 1, 2, 9); h = lambda q: t.hear(q, n)[0]
    assert "下午 3 點「開會」" in h("明天下午三點開會") and "下午 4 點" in h("改到四點") and "台北車站" in h("地點在台北車站") and "台北車站" in h("明天的會在哪")
    assert "4 月 2 日" in h("醫生說三個月後回診") and "4 月 2 日" in h("什麼時候回診")
    k = d.one("SELECT COUNT(*) n FROM events")["n"]
    for q in ("明天下午三點開會會不會太趕", "明天三點開會好嗎", "昨天下午三點開會", "明天下午三點有空嗎", "什麼時候退休"): h(q)
    assert d.one("SELECT COUNT(*) n FROM events")["n"] == k


def test_odds():
    from butler import everyday as e
    h = lambda q: e.hear(q, dt.date(2027, 1, 2)) or ""
    for q, w in (("幫我算 BMI，168 公分 72 公斤", "25.5"), ("美金 300 元，匯率 31.5 是多少台幣", "9,450"), ("油價一公升 29.8，加 35 公升多少錢", "1,043"), ("我要存一年 12 萬，一個月要存多少", "10,000"), ("2 月有幾天", "28 天"), ("今年是閏年嗎", "2028"), ("兩打是幾個", "24")): assert w in h(q), (q, h(q))
    one = h("幫我抽籤，小明 小華 小美 選一個")             # 只抽一次再看，抽三次當然會不一樣
    assert any(x in one for x in ("小明", "小華", "小美")) and not h("抽菸對身體好嗎") and not h("美金現在匯率多少")


def test_noon_and_half_past_six():
    """「18:30」以前記成早上 6:30，「12:00」記成半夜。"""
    f = lambda s: think.one_day(s, dt.date(2027, 1, 2))[1]
    for s, w in (("1 月 17 日（下下週日） 12:00，在福華", "12:00"), ("1 月 17 日中午 12 點", "12:00"), ("1 月 17 日 18:30", "18:30"), ("1 月 17 日下午 2 點 30 分", "14:30"), ("1 月 17 日早上 9 點", "09:00"), ("1 月 17 日晚上 8 點", "20:00"), ("1 月 17 日 0:30", "00:30")): assert f(s) == w, (s, f(s))


def test_rsvp():
    from butler.gather import rsvp
    b = "喜酒是 1 月 17 日"; got = rsvp("幫我回覆說兩個人去，有一個吃素", b)
    assert "我們兩個人會到" in got and "一位吃素" in got and not rsvp("幫我回覆說兩個人去", "天氣") and "沒辦法到" in rsvp("幫我回覆說不能去", b) and not rsvp("我兩個人去可以嗎", b)


def test_phone_on_the_same_line(tmp_path):
    db, a = _ask(tmp_path, {"會員名單": "王小明 0911-000-111\n李大華 0922-000-222", "健康手冊": "仁愛動物醫院 02-2345-1111\n體重 12 公斤", "兩支": "水電行 02-1111-2222\n水電行 0933-111-222"})
    assert "0911-000-111" in a.ask("小明電話") and "02-2345-1111" in a.ask("動物醫院電話幾號？")
    for q in ("水電行電話", "林先生電話", "我的電話", "電話怎麼打"): assert not think.phone(db, q), q


def test_fee_per_month(tmp_path):
    db, a = _ask(tmp_path, {"管理費收據": "管理費收據\n2026 年 12 月 1 日\n11 月、12 月 管理費 共 4,800 元", "網路": "網路費 每月 899 元", "電費一": "1 月到 2 月 電費 共 1,200 元", "電費二": "3 月到 4 月 電費 共 1,600 元"})
    assert "2,400 元" in a.ask("管理費一個月多少") and "28,800" in a.ask("一年呢") and "10,788" in a.ask("網路費一年多少")
    from butler import bills
    assert not bills.each_month(db, "電費一個月多少") and not bills.each_month(db, "一年呢", "今天天氣")
