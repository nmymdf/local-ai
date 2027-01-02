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
    r = Agent(db).ask("把手機帳單的繳費期限記起來，順便跟我說一共多少錢"); assert "上寫的合計是 1,449 元" in r
    assert "之前就記過了" in Agent(db).ask("幫我把手機帳單的繳費期限記起來") and len(db.q("SELECT 1 FROM events")) == 1


def _visit(tmp_path):
    z = lambda n: (lambda d: f"{d.year} 年 {d.month} 月 {d.day} 日")(dt.date.today() + dt.timedelta(days=n))
    return _home(tmp_path, 心臟=f"預約掛號單\n仁愛醫院 心臟內科 陳醫師\n看診日期：{z(3)} 上午\n看診號碼：27 號\n診間：3 樓 305\n請攜帶健保卡、用藥清單\n抽血：{z(3)} 上午 8 點，抽血前 8 小時不要吃東西，可以喝白開水",
                 眼科=f"預約掛號單\n仁愛醫院 眼科 李醫師\n看診日期：{z(3)} 下午 2 點\n看診號碼：8 號\n診間：2 樓 210\n當天會點散瞳劑，不要自己開車", 舊=f"預約掛號單\n仁愛醫院 骨科\n看診日期：{z(-30)} 上午",
                 媽媽掛號=f"預約掛號單\n病人：林媽媽\n平安診所 皮膚科\n看診日期：{z(5)} 上午 10 點")


def test_a_day_at_the_hospital(tmp_path):
    db = _visit(tmp_path); a = Agent(db); eve = remind.nice(dt.date.today() + dt.timedelta(days=2), dt.date.today())
    r = a.ask("我下次看心臟科是什麼時候？幾號？在哪裡？"); assert "27 號" in r and "3 樓 305" in r and "陳醫師" in r and "眼科" not in r
    r = a.ask("前一天晚上幾點以後不能吃東西？"); assert r.startswith(f"{eve}晚上 12 點以後") and "白開水" in r
    r = a.ask("前一天晚上提醒我"); e = db.one("SELECT * FROM events"); assert e["day"] == (dt.date.today() + dt.timedelta(days=2)).isoformat() and e["time"] == "20:00" and "不要吃東西" in e["title"] and "健保卡" in e["note"]
    r = Agent(db).ask("那天看兩科，幫我排一下順序，從出門到回家"); assert r.index("抽血（") < r.index("27 號") < r.index("午餐") < r.index("8 號，2 樓") and "不要自己開車" in r and "骨科" not in r and "皮膚科" not in r
    assert Agent(db).ask("眼科那天我可以自己開車去嗎？").startswith("不要自己開車")
    r = Agent(db).ask("媽媽什麼時候看醫生？"); assert "皮膚科" in r and "早上 10 點" in r and "心臟" not in r


def test_hospital_words_in_small_talk(tmp_path):
    from butler.clinic import Clinic
    c = Clinic(_visit(tmp_path))
    for t in ("我最近常常跑醫院好累", "心臟科醫生人很好", "理科和文科差在哪裡", "幫我寫一張卡片謝謝陳醫師", "科技新聞"): assert c.hear(t) is None, t


def test_fasting_time_is_counted_back(tmp_path):
    from butler.clinic import Clinic
    d = dt.date.today() + dt.timedelta(days=4)
    db = _home(tmp_path, 健檢=f"門診預約單\n看診日期：{d.year}/{d.month}/{d.day} 09:30 健檢科\n空腹 8 小時")
    assert "半夜 1 點 30 分以後" in Clinic(db).hear("看診前幾點開始不能吃東西？")[0]


def test_pills_are_copied_word_for_word(tmp_path, monkeypatch):
    from butler import hands
    db = _home(tmp_path, 用藥清單="用藥清單\n脈優 5 毫克 每天早上一顆（血壓）\n冠脂妥 已停用\n對盤尼西林過敏"); out = tmp_path / "出"; out.mkdir(); monkeypatch.setattr(hands, "folder", lambda: out)
    a = Agent(db); r = a.ask("我現在在吃哪些藥？"); assert "吃 1 種藥" in r and "已經停的" in r and "對盤尼西林過敏" in r
    r = a.ask("寫成一張小卡片給醫生看，存成 Word"); assert r.index("過敏") < r.index("脈優") and (out / "我的用藥卡.docx").exists()


def test_never_tells_him_to_stop_pills():
    """真 AI 說過「有任何不舒服，要立刻停藥」。"""
    assert care.keep_pills("要定時吃。如果身體有任何不舒服，要立刻停藥並去看醫生。") == "要定時吃。吃藥後覺得不舒服，不要自己停藥，先打電話問開藥的醫院或藥局；喘、胸痛、快昏倒就打 119。"
    for t in ("不要自己停藥，先問醫生。", "起疹子、喘不過氣就立刻停藥，打 119。", "先停車再下來。", "可以問醫生能不能停藥。"): assert care.keep_pills(t) == t


def test_next_two_weeks_sees_everything(tmp_path):
    z = lambda n: (lambda d: f"{d.year} 年 {d.month} 月 {d.day} 日")(dt.date.today() + dt.timedelta(days=n))
    db = _visit(tmp_path)
    for n, t in {"手機帳單": f"電信費帳單\n月租費 999 元\n小額付款 450 元\n合計 1,449 元\n繳費期限 {z(6)}", "火車票": f"台鐵車票\n{z(10)} 普悠瑪 臺北 09:12 開，宜蘭 10:28 到 2 張", "定存單": f"定期存款存單\n到期日 {z(13)}\n到期自動續存：否", "日記": f"{z(7)} 今天天氣很好"}.items(): (tmp_path / "碟" / f"{n}.txt").write_text(t, encoding="utf-8")
    scan.scan(db, tmp_path / "碟"); inside.build(db)
    r = Agent(db).ask("下兩個禮拜我有哪些事要處理？照急的排")
    for w in ("心臟內科看診，27 號", "晚上 12 點以後不要吃東西", "眼科看診", "手機帳單", "普悠瑪", "定存單"): assert w in r, w
    assert "日記" not in r and r.count("手機帳單.txt") == 1 and "最要緊的是" in r and "心臟內科" in r.split("。")[1]


def test_sure_win_is_a_plain_no():
    r = care.sure_win("朋友說有個投資保證每個月賺百分之五，我想把定存拿去投"); assert r.startswith("不要投，也不要先拿一小筆去試") and "60%" in r
    for t in ("這張保單保證領回多少錢", "我保證一定會賺大錢給你花", "定存跟基金哪個好", "租房子的保證金多少"): assert not care.sure_win(t), t


def test_monthly_contracts(tmp_path):
    from butler import monthly
    d = dt.date.today() + dt.timedelta(days=200); t = f"合約到期日 {d.year} 年 {d.month} 月 {d.day} 日"
    db = _home(tmp_path, 手機帳單="電信費帳單\n月租費 999 元\n小額付款 450 元\n合計 1,449 元", 網路合約=f"寬頻網路合約\n每月 899 元\n{t}\n提前解約須付違約金 3,000 元", 租約="房屋租賃契約\n每月 20,000 元 網路另計")
    r = Agent(db).ask("手機跟網路一年總共要花多少？網路現在解約划算嗎？"); assert "一年總共 22,776 元" in r and "賠 3,000 元" in r and "大約省 2,910 元" in r and "每個月要低於 442 元" in r, r
    assert monthly.hear(db, "我想換一支手機，要買哪一支") is None and monthly.hear(db, "第四台一年多少") is None and monthly.hear(db, "一年的電費多少") is None


def test_advice_is_about_his_own_papers(tmp_path):
    d = dt.date.today() + dt.timedelta(days=15); db = _home(tmp_path, 定存單=f"定期存款存單\n本金 500,000 元\n年利率 1.7%\n到期日 {d.year} 年 {d.month} 月 {d.day} 日")
    e = Script("先續存。", "拆開存。"); a = Agent(db, e); a.ask("定存到期要續存還是拿出來？"); assert "500,000" in e.saw[-1] and "8,500 元" in e.saw[-1] and "還有 15 天" in e.saw[-1]
    a.ask("如果我半年後要用二十萬呢？"); assert e.saw[-1].count("8,500 元") == 1


def test_hours_between_train_and_hotel(tmp_path):
    z = lambda n: (lambda d: f"{d.year} 年 {d.month} 月 {d.day} 日")(dt.date.today() + dt.timedelta(days=n))
    db = _home(tmp_path, 宜蘭民宿=f"訂房確認\n入住 {z(10)} 下午 3 點後\n退房 {z(11)} 上午 11 點前\n雙人房一晚 3,800 元，已付訂金 1,000 元", 火車票=f"台鐵車票\n{z(10)} 普悠瑪 臺北 09:12 開，宜蘭 10:28 到 2 張\n{z(11)} 自強 宜蘭 16:05 開，臺北 17:40 到 2 張\n票價合計 872 元")
    assert "中間有 5 個小時 5 分鐘" in Agent(db).ask("第二天退房到上車中間有幾個小時？")
    e = Script("可以去咖啡廳。"); Agent(db, e).ask("到了宜蘭離可以入住還有多久？這段時間可以做什麼？太太膝蓋不好"); assert "4 個小時 32 分鐘" in e.saw[-1]
    r = Agent(db).ask("這趟總共要花多少？還有多少沒付？"); assert "車票 872 元" in r and "總共 4,672 元" in r and "還要付 2,800 元" in r


def test_packing_list_knows_his_pills(tmp_path):
    db = _home(tmp_path, 用藥清單="用藥清單\n脈優 5 毫克 每天早上一顆（血壓）\n冠脂妥 已停用"); e = Script("・脈優\n・護膝"); r = Agent(db, e).ask("幫我列一張宜蘭要帶的東西，兩天一夜，記得她的膝蓋和我的藥")
    assert "護膝" in r and "脈優 5 毫克" in e.saw[-1] and "冠脂妥" not in e.saw[-1]


def test_same_sound_finds_the_file(tmp_path):
    db = _home(tmp_path, 宜蘭民宿="訂房確認\n入住 2031 年 1 月 12 日 下午 3 點後\n退房 2031 年 1 月 13 日 上午 11 點前\n雙人房一晚 3,800 元，已付訂金 1,000 元", 上期電費="電費 500 元", 手機帳單="電信費帳單", 台東飯店="訂房")
    for a, b in {"那個宜籃的民宿錢付清了沒": "那個宜蘭的民宿錢付清了沒", "台中飯店在哪": "台中飯店在哪", "本期電費多少": "本期電費多少", "幫我收集帳單": "幫我收集帳單", "宜蘭的民宿": "宜蘭的民宿", "收集帳單": "收集帳單"}.items(): assert heard.names(db, a) == b
    r = Agent(db).ask("那個宜籃的民宿錢付清了沒"); assert r.startswith("還沒付清") and "還差 2,800 元" in r


def test_windows_how_to():
    from butler import pc
    for t, w in {"電腦的字太小了怎麼放大？": "縮放", "我的電腦變很慢怎麼辦？": "重新開機", "怎麼把手機的照片弄到電腦裡？": "DCIM", "我不小心把檔案刪掉了，救得回來嗎？": "資源回收筒", "密碼太多記不住，可以請你幫我記嗎？": "不要交給我記", "複製貼上要按什麼？": "Ctrl＋V", "怎麼截圖": "Shift＋S", "影片沒聲音怎麼辦": "喇叭", "密碼要怎麼設才安全": "四個不相干的詞", "隨身碟插了沒反應": "磁碟管理"}.items():
        assert w in pc.hear(t) and "Mac" not in pc.hear(t), t
    for t in ("照片裡的字太小可以放大嗎", "孫子的字太小怎麼辦", "公車開得很慢", "手機要買哪一支？", "把這個檔案複製到 D 槽", "我的檔案不見了，放在哪裡？", "幫我把首爾的照片縮小", "最近吃飯吃得很慢", "幫我寫一段怎麼截圖的說明"): assert not pc.hear(t), t


# ---------------------------------------------------------------- 第六批（tests/ai/day6.py）：家裡的單子、過年、接著說
def _desk(tmp_path, files, *chat):
    db = _home(tmp_path, **files)
    return db, Agent(db, Script(*chat))


def zh(n):
    d = dt.date.today() + dt.timedelta(days=n)
    return f"{d.year} 年 {d.month} 月 {d.day} 日"


def test_time_with_spaces_keeps_its_minutes():
    from butler import think
    assert think.values("早上 10 點 30 分")["times"] == {(10, 30)}


@pytest.mark.parametrize("t,day,title", [("除夕那天早上提醒我去拿年菜", "2027-02-05", "去拿年菜"), ("中秋節下午三點提醒我烤肉", "2027-09-15", "烤肉"), ("大年初一早上八點提醒我打電話拜年", "2027-02-06", "打電話拜年")])
def test_reminds_on_festivals(t, day, title):
    r = remind.parse(t, NOW)
    assert r["at"].date().isoformat() == day and r["title"] == title


def test_nothing_this_week_but_tells_what_is_next(tmp_path):
    from butler import think
    db, a = _desk(tmp_path, {"瓦斯費": f"瓦斯費繳費通知\n應繳金額 612 元\n繳費期限 {zh(20)}", "信用卡帳單": f"信用卡帳單\n本期應繳總額 18,240 元\n最低應繳金額 1,824 元\n繳款截止日 {zh(22)}"})
    got = a.ask("這個禮拜有什麼要繳的？")
    assert "沒有要繳的錢" in got and "瓦斯費" in got and "信用卡帳單" in got
    got = a.ask("總共要準備多少錢？")
    assert "18,852 元" in got and "1,824" not in got                 # 最低應繳不可以算進去


def test_side_question_does_not_lose_the_day(tmp_path):
    db, a = _desk(tmp_path, {"媽媽 看診單": f"預約掛號單\n病人：林媽媽\n平安醫院 骨科 王醫師\n看診日期：{zh(9)} 上午 10 點 30 分\n看診號碼：12 號\n請攜帶 X 光片"})
    assert "10 點 30 分" in a.ask("媽媽什麼時候看醫生？")
    assert "X 光片" in a.ask("要帶什麼？")
    a.ask("提前一天提醒我")
    e = db.one("SELECT * FROM events")
    assert (e["title"], e["time"], e["remind"]) == ("媽媽看醫生", "10:30", "前一天")
    assert "早上 8 點提醒你" in a.ask("改成當天早上八點")
    e = dict(db.one("SELECT * FROM events"))
    day = dt.date.today() + dt.timedelta(days=9)
    assert e["time"] == "10:30" and remind._when(e, day) == dt.datetime.combine(day, dt.time(8))
    assert "來不及" in a.ask("改成當天下午三點")
    assert len(db.q("SELECT 1 FROM events")) == 1


def test_when_to_pay_then_remind(tmp_path):
    db, a = _desk(tmp_path, {"孫子 學費": f"學費繳費單\n學生：林小寶\n學費 28,500 元\n合計 33,700 元\n繳費期限 {zh(12)}"}, "學費是 28,500 元，照「孫子 學費.txt」寫的。")
    a.ask("學費多少？")
    assert "還有 12 天" in a.ask("什麼時候要繳？")
    a.ask("那天我不在，提前三天提醒我")
    e = db.one("SELECT * FROM events")
    assert e["title"] == "孫子學費繳費期限" and e["remind"] == "3 天前"


def test_a_notice_at_home_beats_the_general_list():
    from butler import wisdom
    assert wisdom.told("停水要先準備什麼？") and not wisdom.told("哪天停水？要先準備什麼？")


def test_he_can_see_this_computer(tmp_path):
    from butler import pc
    from butler.db import DB
    d = DB(tmp_path / "x.db"); d.set("gpu", "NVIDIA GeForce GTX 1050 Ti|4096")
    a = pc.spec("怎麼看這台電腦的顯示卡跟記憶體", d); assert "1050 Ti（4 GB）" in a and "記憶體：大約" in a
    d.set("gpu", "沒有顯示卡"); assert "沒有看到" in pc.spec("我的電腦顯示卡是什麼", d)
    for q in ("要換什麼顯示卡比較好", "電腦記憶體不夠要買多大", "什麼是記憶體", "手機記憶體多大"): assert not pc.spec(q, d), q


def test_red_envelopes():
    from butler.everyday import Gifts
    g = Gifts(); assert "6,000 元" in g.hear("孫子三個、外甥兩個，一個人包一千二，要準備多少？"); r = g.hear("孫子改包兩千"); assert "8,400 元" in r and "外甥 2 個，每人 1,200 元" in r, r
    assert "10,400 元" in g.hear("孫子其實有四個"); assert g.hear("今天好冷") is None and g.hear("孫子改包兩千") is None
    assert "12,000 元" in Gifts().hear("5個孫子 1個外甥 每人發2000 總共多少")
    for q in ("孫子三個都好可愛", "兩個小孩一個人一間房要多少錢", "幫我寫紅包上的字給孫子", "三個朋友一起吃飯 一個人多少"): assert Gifts().hear(q) is None, q


def test_tell_her_about_it(tmp_path):
    """剛查完看診，「順便寫一段話跟姊姊說」：說的就是剛剛那件事，不要再問他要寫什麼。"""
    import sys; from pathlib import Path; from butler import hands; keep = hands.folder; sys.path.insert(0, str(Path(__file__).parent / "ai")); import day6; hands.folder = keep
    from butler.agent import Agent
    said = []
    class E:
        port, exe, turn, ctx = 0, None, 0, 8192
        def __getattr__(s, n): return lambda *a, **k: None
        def chat(s, m, tools=None, *a, **k): said.append(m[-1]["content"] if isinstance(m[-1]["content"], str) else ""); return {"text": "姊，媽媽 1 月 4 日看骨科。", "calls": []}
    a = Agent(d := DB(tmp_path / "x.db"), E())
    for n, t in day6.FILES.items(): (p := tmp_path / "碟" / n).parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding="utf-8")
    scan.scan(d, tmp_path / "碟"); inside.build(d); a.ask("媽媽什麼時候看醫生？"); a.ask("提前一天提醒我"); said.clear(); a.ask("順便寫一段話跟姊姊說")
    t = "\n".join(said); assert "傳給姊姊的短訊息" in t and "骨科" in t and "提醒你" not in t.split("只寫這些")[1][:200], t[:600]
    b = Agent(DB(tmp_path / "y.db"), E()); assert "哪一個" in b.ask("幫我看一下那個")


def test_what_to_do_about_the_pressure():
    from butler import health
    last = "你記的血壓：\n・1 月 1 日早上　135／82\n平均 138／85，3 次裡有 3 次在 130／80 以上。"
    r = health.after(last, "要不要去看醫生"); assert "家醫科" in r and "138／85" in r and "開刀" not in r and "手術" not in r
    assert health.after(last.replace("138／85", "118／72"), "那需要看醫生嗎").startswith("不用特地") and not health.after("今天好冷", "要不要去看醫生") and not health.after(last, "媽媽什麼時候看醫生")


def test_cannot_sleep():
    from butler import health
    assert "起床" in health.sleep("最近都睡不好，半夜三點就醒") and "醫" in health.sleep("這陣子一直失眠")
    for q in ("孫子晚上睡不好", "跟太太吵架睡不著", "媽媽半夜會醒來", "我昨天睡得很好", "幫我寫一段失眠的文章", "早上醒來去散步"): assert not health.sleep(q), q


def test_a_file_name_he_really_has(tmp_path):
    from butler import think
    d = DB(tmp_path / "x.db"); r = tmp_path / "碟"; r.mkdir()
    for n in ("水電行 名片.txt", "電費 1月.txt", "電費 2月.txt"): (r / n).write_text("x", encoding="utf-8")
    scan.scan(d, r); f = lambda t: think.right_file_name(d, t)
    assert f("根據「水電行 名名片.txt」，有開。") == "根據「水電行 名片.txt」，有開。" and f("在「電費 3月.txt」") == "在「電費 3月.txt」" and f("在「電費 1月.txt」") == "在「電費 1月.txt」"
