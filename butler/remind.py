"""提醒：聽懂「每天早上八點提醒我吃藥」，到時間告訴他，電腦關著時錯過的，開機後補說。
時間全部由程式算，不靠 AI。提醒就是行事曆上的一筆，多了「提醒」和「重複」兩欄，所以只有一個地方要看。"""
from __future__ import annotations
import calendar
import datetime as dt
import re
from .sensitive import scrub
from .think import WEEK, _cn, nice, span

F = "%Y-%m-%d %H:%M"
EVERY = {"day": "每天", "work": "週一到週五", "week": "每週", "month": "每個月", "year": "每年"}
_STEP = {"day": "天", "week": "週", "month": "個月", "year": "年"}


def every_name(x) -> str:
    """「month:3」→ 每 3 個月。"""
    k, _, n = (x or "").partition(":")
    return EVERY.get(x) or (f"每 {n} {_STEP[k]}" if k in _STEP and n.isdigit() else "")


AHEAD = {"準時": 0, "10 分鐘前": 10, "30 分鐘前": 30, "1 小時前": 60, "前一天": 1440, "3 天前": 4320, "一週前": 10080, "兩週前": 20160, "一個月前": 43200, "兩個月前": 86400}
_AT = re.compile(r"(當天|前一天|3 天前|一週前|兩週前|一個月前|兩個月前) (\d\d:\d\d)")
NINE = "09:00"                       # 沒寫幾點的事，早上九點說
ASK = re.compile(r"提醒(我|一下)|(叫|喊)我(起床|吃藥|出門|關|去|要|回|打|看|做|一聲|一下|帶|拿|買|繳|倒|吃|出發)|(?:後|明早|明天|明晚|今晚|後天|記得|[點分半])(?:再|要|記得)*(?:叫|喊)我(?=[。！! ]*$)|(設|定)(一?個)?鬧鐘|別讓我忘")
_NOT = re.compile(r"(朋友|同事|鄰居|同學|醫生|醫師|老闆|銀行|業務|對方|專員|理專|他們?|她們?|人家|有人|兒子|女兒|太太|老婆|先生|老公|媽媽?|爸爸?)(一直|又|都|剛剛?|昨天|今天)*(叫|喊)我|(怎麼|如何|為什麼|不要|不用|別|取消|有沒有|哪些|什麼).{0,6}(提醒|鬧鐘)|提醒.{0,6}(哪些|什麼時候|有哪|取消|刪)|剛才提醒|謝謝|提醒我(自己|什麼)")
_NUM = r"(?:\d{1,3}|[一二兩三四五六七八九十]{1,3}|半)"


def _part(word, h):
    """早上、下午、晚上 → 24 小時制。沒有說的話，白天的時間照常理猜，並且會寫清楚給他看。"""
    if h >= 13 or h == 0:
        return h % 24
    if re.search(r"下午|傍晚", word):
        return h if h == 12 else h + 12
    if re.search(r"晚|睡前", word):
        return 0 if h == 12 else h + 12 if h >= 5 else h      # 晚上兩點是半夜兩點
    if re.search(r"中午", word):
        return h if h in (11, 12) else h + 12
    if re.search(r"凌晨|半夜", word):
        return h % 12
    if re.search(r"早|上午|清晨", word):
        return h
    return h if h >= 7 else h + 12                             # 「三點提醒我」當作下午三點


def clock(t):
    """(時, 分, 用掉的字)。"""
    if m := re.search(r"(凌晨|半夜|清晨|一?早上?|上午|中午|下午|傍晚|今晚|明晚|晚上?|睡前)?\s*(\d{1,2})\s*[:：]\s*(\d{2})", t):
        h, n = int(m[2]), int(m[3])
        return (_part(m[1] or "早", h), n, m[0]) if h < 24 and n < 60 else None
    if m := re.search(rf"(凌晨|半夜|清晨|一?早上?|上午|中午|下午|傍晚|今晚|明晚|晚上?|睡前)?的?\s*({_NUM})\s*點(鐘|整)?\s*(半|一刻|三刻|({_NUM})\s*分?)?", t):
        h = _cn(m[2]) if m[2] != "半" else None
        n = {"半": 30, "一刻": 15, "三刻": 45, None: 0}.get(m[4], None)
        n = n if n is not None else int(_cn(m[5]) or 0)
        return (_part(m[1] or "", int(h)), n, m[0]) if h is not None and h <= 24 and n < 60 else None
    if m := re.search(r"(中午|半夜)", t):
        return (12 if m[1] == "中午" else 0), 0, m[0]
    return None


def _tidy(s, now):
    """把繞著說的時間整理好：「早上叫我起床，六點半」不是晚上六點半；「週末」「下個月第一個禮拜一」「每個月最後一天」換成日子。"""
    tm = rf"(?:\d{{1,2}}|{_NUM})\s*(?:點(?:鐘|整|半|\s*(?:\d{{1,2}}|{_NUM})\s*分?)?|[:：]\s*\d{{2}})"
    if (m := re.fullmatch(rf"(?P<a>.*?(?:{_PART.pattern}))(?P<x>[^，,]*(?:提醒|叫|喊)[^，,]*)[，, ]+(?:大概)?(?P<t>{tm})(?:左右|喔|吧)?[。！! ]*", s)) and not re.search(r"[點:：]", m["x"]) and not m["a"].endswith(("點", "分")):
        s = m["a"] + m["t"] + m["x"]
    if "起床" in s and not _PART.search(s) and not re.search(r"[後内內]|午睡|睡午覺|小睡", s) and (m := re.search(tm, s)) and 3 <= int(_cn(re.match(rf"\d+|{_NUM}", m[0])[0]) or 0) <= 11:
        s = s[:m.start()] + "早上" + s[m.start():]                 # 「六點半叫我起床」
    s = re.sub(r"每個?月的?(?:最後一天|月底)|每個?月底", "每個月31號", s)
    s = re.sub(r"每個?(?:週末|周末)", "每週六", s)
    if m := re.search(r"(?P<k>這個月|下個?月)的?第(?P<n>[一二三四1-4])個?(?:週|周|星期|禮拜)(?P<d>[一二三四五六日天])", s):
        k = now.month - 1 + (m["k"][0] == "下")
        one = dt.date(now.year + k // 12, k % 12 + 1, 1)
        d = one + dt.timedelta(days=("一二三四五六日".index(m["d"].replace("天", "日")) - one.weekday()) % 7 + 7 * (int(_cn(m["n"]) or 1) - 1))
        s = s.replace(m[0], f"{d.year}年{d.month}月{d.day}日", 1)
    if re.search(r"(?<![每下上])(這個?)?(週末|周末)", s) and "下個週末" not in s:
        d = now.date() + dt.timedelta(days=5 - now.weekday() if now.weekday() < 5 else 0 if now.hour < 9 else 1 if now.weekday() == 5 else 6)
        s = re.sub(r"(這個?)?(週末|周末)", f"{d.month}月{d.day}日", s, count=1)
    return s


def parse(user, now=None):
    """回傳 {"at","every","title","guess"}；看不懂時間就回傳 {"ask": 要問他的話}；不是要提醒的話回傳 None。"""
    now = (now or dt.datetime.now()).replace(second=0, microsecond=0)
    if not ASK.search(user) or _NOT.search(user):
        return None
    user = _tidy(user, now)
    t, used, every, day, guess = user, [], "", None, ""
    if (m := re.search(r"(大年)?(除夕|初一|元宵|端午|七夕|中元|中秋|重陽|元旦|聖誕|母親節|父親節)(節)?(那一?天|當天)?", user)) and not re.search(r"每|前|\d\s*月", user):       # 「除夕那天早上提醒我去拿年菜」
        from .everyday import feast
        if got := feast(m[0].replace("大年", "").replace("初一", "大年初一"), now.date()):
            user = t = user.replace(m[0], f"{got[1].year}年{got[1].month}月{got[1].day}日", 1)
    if m := re.search(rf"({_NUM})\s*個半\s*(小時|鐘頭)\s*(之後|以後|後)", t):       # 一個半小時後
        return _done(user, [m[0]], now + dt.timedelta(minutes=int(_cn(m[1]) * 60 + 30)), "", "")
    if m := re.search(rf"({_NUM})\s*個?\s*(分鐘|分|小時|鐘頭|天|星期|禮拜|週)(半)?\s*(之後|以後|後)", t):
        n = 0.5 if m[1] == "半" else _cn(m[1])
        unit = {"分鐘": 1, "分": 1, "小時": 60, "鐘頭": 60, "天": 1440}.get(m[2], 10080)
        mins = int(round(n * unit)) + (unit // 2 if m[3] else 0)
        if unit < 1440:
            return _done(user, [m[0]], now + dt.timedelta(minutes=max(1, mins)), "", "")
        day = now.date() + dt.timedelta(minutes=mins)
        used.append(m[0])
    c = clock(t)
    if c:
        used.append(c[2])
    tm = dt.time(c[0], c[1]) if c else None
    if day is None and (m := re.search(rf"每(?:隔)?\s*({_NUM})\s*(天|個?(?:週|周|星期|禮拜)|個月|年)(?:一次)?", t)) and int(_cn(m[1]) or 0) > 1:       # 「每三個月提醒我換濾心」：從今天算起，隔那麼久說一次
        n, u = int(_cn(m[1])), "day" if m[2] == "天" else "month" if m[2] == "個月" else "year" if m[2] == "年" else "week"
        used.append(m[0])
        rest = t.replace(m[0], " ", 1)
        got = span(rest, now.date())
        day, every = got[0] if got and got[0] == got[1] else now.date(), f"{u}:{n}"
        if got and got[0] == got[1]:
            used.append(re.search(r"大後天|後天|明天|今天", rest)[0] if re.search(r"大後天|後天|明天|今天", rest) else got[2])
        else:
            day = _next(dt.datetime.combine(day, dt.time()), every, day.day).date()
    if day is None:
        if m := re.search(r"(每天|天天|每日|每(早|晚)(?!餐))", t):
            every, day = "day", now.date()
            used.append(m[1][:2] if m[2] is None else "每")
            if m[2] and not c:
                tm, guess = dt.time(8 if m[2] == "早" else 20, 0), "你沒說幾點，我先設"
                used.append(m[2] + "上" if m[2] + "上" in t else m[2])
        elif m := re.search(r"(週|周|星期|禮拜)一到(週|周|星期|禮拜)?五|(每個?)?(平日|上班日|工作日)", t):
            every, day = "work", now.date()
            used.append(m[0])
        elif m := re.search(r"每個?(週|周|星期|禮拜)([一二三四五六日天])", t):
            every, day = "week", now.date() + dt.timedelta(days=(WEEK.index(m[2].replace("天", "日")) - now.weekday()) % 7)
            used.append(m[0])
        elif m := re.search(rf"每個?月\s*的?\s*({_NUM})\s*[號日]", t):
            d = int(_cn(m[1]) or 0)
            if not 1 <= d <= 31:
                return {"ask": "每個月的哪一天？請說 1 到 31 號。"}
            every, day = "month", _month_day(now.year, now.month, d)
            used.append(m[0])
            first = d
        elif m := re.search(rf"每年\s*({_NUM})\s*月\s*({_NUM})\s*[號日]?", t):
            try:
                day, every = dt.date(now.year, int(_cn(m[1])), int(_cn(m[2]))), "year"
            except (ValueError, TypeError):
                return {"ask": "這個日期好像不對，請再說一次幾月幾號。"}
            used.append(m[0])
        elif m := re.search(rf"(?:(\d{{4}})\s*[年/\-]\s*)?({_NUM})\s*[月/\-]\s*({_NUM})\s*[號日]?", t):
            try:
                day = dt.date(int(m[1] or now.year), int(_cn(m[2]) or 0), int(_cn(m[3]) or 0))
            except (ValueError, TypeError):
                return {"ask": "這個日期好像不對，請再說一次幾月幾號。"}
            if day < now.date() and not m[1]:
                day = day.replace(year=day.year + 1)
            used.append(m[0])
        elif m := re.search(rf"(下個月)?\s*({_NUM})\s*[號日](?!子|常|本|語|文|記|用)", t):
            d = int(_cn(m[2]) or 0)
            if not 1 <= d <= 31:
                return {"ask": "哪一天？請說幾月幾號。"}
            y, mo = now.year, now.month
            if m[1] or d < now.day:
                y, mo = (y + mo // 12, mo % 12 + 1)
            day = _month_day(y, mo, d)
            used.append(m[0])
        elif s := span(t, now.date()):
            if s[0] != s[1]:
                return {"ask": f"「{s[2]}」是哪一天？幾點？"}
            day = s[0]
            used.append(re.search(r"大後天|後天|明天|明早|明晚|今天|今晚|今早", t)[0] if re.search(r"大後天|後天|明天|明早|明晚|今天|今晚|今早", t) else s[2])
        elif m := re.search(r"(週|周|星期|禮拜)([一二三四五六日天])", t):
            day = now.date() + dt.timedelta(days=(WEEK.index(m[2].replace("天", "日")) - now.weekday()) % 7)
            used.append(m[0])
    if day is not None and not every and re.search(r"每年|年年", t):          # 「太太生日是 3 月 12 日，每年提醒我」
        every = "year"
    if day is None and tm is None and (m := re.search(r"等一下|等等|等下|待會兒?|一會兒?", t)):       # 「等等提醒我關瓦斯」：不要反問，爐火的先設五分鐘
        n = 5 if re.search(r"瓦斯|爐|火|水龍頭|放水|鍋|煮|燉|烤", t) else 30
        return _done(user, [m[0]], now + dt.timedelta(minutes=n), "", f"你沒說多久，我先設 {n} 分鐘後，")
    if day is None and tm is None:
        return {"ask": "好，什麼時候提醒你？例如「明天早上八點」或「半小時後」。"}
    if tm is None:
        h = 20 if re.search(r"今晚|明晚|晚上|睡前", t) else 15 if "下午" in t else 9
        tm, guess = dt.time(h, 0), "你沒說幾點，我先設"
        if day == now.date() and not every and dt.datetime.combine(day, tm) <= now:
            return {"ask": "今天幾點提醒你？"}
    if day is None:
        day = now.date()
        if dt.datetime.combine(day, tm) <= now:
            day += dt.timedelta(days=1)                       # 「三點提醒我」，三點已經過了就是明天
    at = dt.datetime.combine(day, tm)
    if every:
        first_day = first if every == "month" and first else day.day
        while at <= now:
            at = _next(at, every, first_day)
        return _done(user, used, at, every, guess, first_day)
    if at <= now:
        return {"ask": f"{nice(day, now.date())} {_say(tm)}已經過了，要改成什麼時候？"}
    return _done(user, used, at, "", guess)


def _done(user, used, at, every, guess, first=0):
    t = user
    for u in used:
        t = t.replace(u, " ", 1)
    t = re.sub(r"小管家|請|麻煩|幫我|記得|記住|設(定)?一?個?鬧鐘|定一?個?鬧鐘|(要)?提醒一下我?|(要)?提醒我|別讓我忘(了|記)?|的時候|(叫|喊)我(一聲|一下)?|^\s*(在|要|到|就)\s", " ", t)
    t = re.sub(r"(幫我)?(記住|記得|記下來|記一下)|每年|每個?月|每天(?=$|，)", "", t)
    t = re.sub(r"[，,、。\s]+(?=[，,、。\s]|$)|^[，,、。\s]+", "", re.sub(r"\s+", "", t))
    t = re.sub(r"(?<=.{2})[喔哦啦唷](?=[，,、。]|$)", "", re.sub(r"(是|在|到)(?=[，,、。]|$)", "", t)).strip("，,。！!？?、的要在 ")
    if "你沒說幾點" in guess and len(x := re.sub(r"^(早上|上午|中午|下午|晚上)(?=.{2})", "", t)) < len(t):       # 「除夕那天早上提醒我去拿年菜」：早上已經算進時間了
        t = x
    title = scrub(t)[0][:60] or "時間到了"
    return {"at": at, "every": every, "title": title, "guess": guess, "first": first or at.day}


def _month_day(y, m, d):
    return dt.date(y, m, min(d, calendar.monthrange(y, m)[1]))      # 31 號在小月就是月底


def _next(at, every, first):
    k, _, n = every.partition(":")
    if n:
        n = int(n)
        if k in ("day", "week"):
            return at + dt.timedelta(days=n * (7 if k == "week" else 1))
        m = at.year * 12 + at.month - 1 + n * (12 if k == "year" else 1)
        return dt.datetime.combine(_month_day(m // 12, m % 12 + 1, first), at.time())
    if every == "day":
        return at + dt.timedelta(days=1)
    if every == "work":
        at += dt.timedelta(days=1)
        while at.weekday() > 4:
            at += dt.timedelta(days=1)
        return at
    if every == "week":
        return at + dt.timedelta(days=7)
    if every == "month":
        y, m = at.year + at.month // 12, at.month % 12 + 1
        return dt.datetime.combine(_month_day(y, m, first), at.time())
    return dt.datetime.combine(_month_day(at.year + 1, at.month, first), at.time())      # 2 月 29 日平年用 28 日


def _say(t) -> str:
    h = t.hour
    w = "半夜" if h < 5 else "早上" if h < 12 else "中午" if h < 13 else "下午" if h < 18 else "晚上"
    return f"{w} {h if h <= 12 else h - 12} 點" .replace("半夜 0 點", "半夜 12 點") + (f" {t.minute} 分" if t.minute else "")


def tell(r, today=None) -> str:
    """說清楚設成什麼，讓他一聽就知道對不對。"""
    at = r["at"] if isinstance(r["at"], dt.datetime) else dt.datetime.strptime(r["at"], F)
    when = {"day": "每天", "work": "週一到週五", "week": f"每週{WEEK[at.weekday()]}", "month": f"每個月 {r['first'] if isinstance(r['first'], int) else at.day} 號", "year": f"每年 {at.month} 月 {at.day} 日"}.get(r["every"]) or (f"{every_name(r['every'])}一次，下一次 {nice(at.date(), today)}" if ":" in (r["every"] or "") else nice(at.date(), today))
    return f"{when}{_say(at.time())}"


def occurs(e, a, b) -> list[dt.date]:
    """這件事在 a 到 b 之間（含頭尾）是哪幾天。"""
    d0 = dt.date.fromisoformat(e["day"])
    if not e["every"]:
        return [d0] if a <= d0 <= b else []
    if "until" in e.keys() and e["until"] >= e["day"]:                  # 「換藥換到回診那天」：過了那天就不再提醒
        b = min(b, dt.date.fromisoformat(e["until"]))
    out, d = [], max(a, d0)
    if ":" in e["every"]:                                              # 每三個月、每兩週：從第一次開始一次一次數
        x = dt.datetime.combine(d0, dt.time())
        while x.date() <= b and len(out) < 1000:
            if x.date() >= a:
                out.append(x.date())
            x = _next(x, e["every"], d0.day)
        return out
    if e["every"] in ("day", "work"):
        while d <= b and len(out) < 1000:
            if e["every"] == "day" or d.weekday() < 5:
                out.append(d)
            d += dt.timedelta(days=1)
    elif e["every"] == "week":
        d += dt.timedelta(days=(d0.weekday() - d.weekday()) % 7)
        while d <= b and len(out) < 1000:
            out.append(d)
            d += dt.timedelta(days=7)
    else:
        y, m = d.year, d.month if e["every"] == "month" else d0.month
        while (x := _month_day(y, m, d0.day)) <= b and len(out) < 1000:
            if x >= d:
                out.append(x)
            y, m = (y + m // 12, m % 12 + 1) if e["every"] == "month" else (y + 1, m)
    return out


_UNTIL = re.compile(r"[，,、 ]*(?:並且|然後)?(?:一直)?(?:[\u4e00-\u9fff]{0,2}?)到\s*(?P<x>[^，,。]{1,14}?)\s*(?P<e>那天|當天|那日|為止|就好|結束|停止?)(?:為止|就好|停止?)?(?=[，,。！! ]|$)")
_DAYS = re.compile(rf"[，,、 ]*(?:連續|總共|一共|為期|要)?\s*(?:[吃擦換做]\s*)?(?P<n>{_NUM})\s*(?P<u>天|週|周|個?星期|個?禮拜|個?月)(?:就好|為止|的藥)?(?=[，,。！! ]|$)")


def until(db, user, now=None):
    """「每天早上九點提醒我換藥，換到回診那天」→（去掉那半句的話, 哪一天, 他說的是什麼）。沒有說到哪天就回 None。"""
    today = (now or dt.datetime.now()).date()
    if not re.search(r"每天|天天|每日|每(早|晚)|每(個)?(週|周|星期|禮拜)|週一到週五", user) or not ASK.search(user):
        return None
    if m := _UNTIL.search(user):
        x = m["x"].strip(" 的")
        rest = (user[:m.start()] + user[m.end():]).strip("，, ")
        if clock(x) and not span(x, today):                  # 「到晚上八點」說的是時間，不是哪一天
            return None
        if d := span(x, today):
            return rest, d[1], x
        for e in between(db, today, today + dt.timedelta(days=400)):
            if not e["every"] and x in e["title"]:
                return rest, dt.date.fromisoformat(e["day"]), x
        from . import inside
        from .letters import no_orders
        days = []
        for r in db.q("SELECT p.text FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 60", (inside._phrase(x),)) if len(x) > 1 and inside.ready(db) else ():
            for ln in no_orders(r["text"])[0].splitlines():
                if x in ln and (k := re.search(r"(20\d\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})", ln)):
                    try:
                        days.append(dt.date(int(k[1]), int(k[2]), int(k[3])))
                    except ValueError:
                        pass
        days = sorted({d for d in days if d >= today})
        return rest, days[0] if len(days) == 1 else None, x
    if (m := _DAYS.search(user)) and m.start() > 0 and re.search(r"連續|總共|一共|為期|就好|為止|[吃擦換做]\s*[^，,]{0,2}$|，|,", user[:m.end()][m.start() - 1:]):
        n = int(_cn(m["n"]) or 0) * (1 if m["u"] == "天" else 30 if "月" in m["u"] else 7)
        if n > 0:
            return (user[:m.start()] + user[m.end():]).strip("，, "), n, m[0].strip("，,、 ")
    return None


def between(db, a, b) -> list[dict]:
    """行事曆上這段時間的每一件，會重複的也照日子展開。"""
    out = [{**dict(e), "base": e["day"], "day": d.isoformat()} for e in db.q("SELECT * FROM events WHERE day<=? AND (every<>'' OR day>=?)", (b.isoformat(), a.isoformat())) for d in occurs(e, a, b)]
    return sorted(out, key=lambda r: (r["day"], r["time"] or "", r["id"]))


def several(db, user, now=None) -> tuple[str, list]:
    """「下禮拜三早上九點看牙、下午兩點去銀行、晚上六點跟女兒吃飯，幫我排一下，有沒有太趕」
    → 照時間排好、算出中間隔多久、和行事曆上原來的事有沒有撞到；要不要記，等他說好。"""
    now = now or dt.datetime.now()
    if re.search(r"提醒|[？?].{6,}|如果|昨天|上(個)?(週|禮拜|星期)", user) or not re.search(r"排|記|安排|行程|太趕|來得及|行事曆", user):
        return "", []
    got, day = [], None
    for part in re.split(r"[、，,；;。\n]|然後|接著", user):
        if not (c := clock(part)) or re.fullmatch(r"中午|半夜", c[2].strip()):
            continue
        own = _day_words(part) != part
        if not own and day is None:
            return "", []                                            # 不知道哪一天，不猜
        r = parse(("" if own else f"{day.month}月{day.day}日") + part.strip() + "，提醒我", now)
        if not r or "ask" in r or r["every"] or not _strip(r["title"]):
            return "", []
        day = r["at"].date()
        got.append((r["at"], r["title"]))
    if len(got) < 2:
        return "", []
    got.sort(key=lambda x: x[0])
    from .think import nice
    days = sorted({a.date() for a, _ in got})
    out, near = [], []
    for d in days:
        mine = [(a, t, "") for a, t in got if a.date() == d]
        old = [(dt.datetime.combine(d, dt.time(*map(int, e["time"].split(":")))), e["title"], "（行事曆上原本就有）") for e in between(db, d, d) if e["time"] and e["title"] not in {t for _, t, _ in mine}]
        line = sorted([*mine, *old], key=lambda x: x[0])
        out.append(nice(d) + "：\n" + "\n".join(f"・{a:%H:%M} {t}{w}" for a, t, w in line))
        near += [(a, b, int((b[0] - a[0]).total_seconds() // 60)) for a, b in zip(line, line[1:])]
    long = lambda m: f"{m // 60} 小時" + (f" {m % 60} 分" if m % 60 else "") if m >= 60 else f"{m} 分鐘"
    tight = [x for x in near if x[2] < 90]
    if tight:
        say = "比較趕的是：" + "、".join(f"「{a[1]}」到「{b[1]}」只隔 {long(m)}" for a, b, m in tight) + "。"
    else:
        say = "不會太趕，" + "、".join(f"「{a[1]}」到「{b[1]}」隔 {long(m)}" for a, b, m in near) + "。" if near else "每天只有一件，不會太趕。"
    return "\n".join(out) + f"\n\n{say}每件事要花多久、路上要多久我不知道，這是從開始的時間算的。\n\n要記進行事曆嗎？說「好」我就記。", [{"day": a.date().isoformat(), "time": f"{a:%H:%M}", "title": t[:60]} for a, t in got]


def shown(e, today=None) -> str:
    """畫面上的日期：會重複的顯示下一次。"""
    if not e["every"]:
        return e["day"]
    t = today or dt.date.today()
    x = occurs(e, t, t + dt.timedelta(days=370))
    return x[0].isoformat() if x else e["day"]


def add(db, r, now=None) -> int:
    """r 是 parse 的結果。一模一樣的不重複設。"""
    day, time = r["at"].strftime("%Y-%m-%d"), r["at"].strftime("%H:%M")
    if r["every"] == "month" and r["at"].day != int(r["first"]):          # 31 號：從有 31 號的那個月算起，之後才會回到 31 號
        y, m = r["at"].year, r["at"].month
        while calendar.monthrange(y, m)[1] < int(r["first"]):
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        day = dt.date(y, m, int(r["first"])).isoformat()
    old = db.one("SELECT id FROM events WHERE day=? AND time=? AND every=? AND title=? AND remind<>''", (day, time, r["every"], r["title"]))
    return old["id"] if old else db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'','準時',?,?)", (day, time, r["title"], r["every"], (now or dt.datetime.now()).strftime(F))).lastrowid


def _when(e, d) -> dt.datetime:
    """哪一天的那一次，什麼時候要說。"""
    if m := _AT.fullmatch(e["remind"] or ""):                     # 「當天 08:00」「前一天 20:00」：他指定幾點
        return dt.datetime.combine(d - dt.timedelta(days=AHEAD.get(m[1], 0) // 1440), dt.time.fromisoformat(m[2]))
    return dt.datetime.combine(d, dt.time.fromisoformat(e["time"] or NINE)) - dt.timedelta(minutes=AHEAD.get(e["remind"], 0))


def due(db, now=None) -> list[dict]:
    """現在該說的。電腦關著時錯過的也在裡面，late=True；重複的提醒錯過好幾次也只說一次。"""
    now = now or dt.datetime.now()
    out = []
    for e in db.q("SELECT * FROM events WHERE remind<>'' ORDER BY day,time"):
        if e["later"]:
            at = dt.datetime.strptime(e["later"], F)
            if at <= now:
                out.append({**dict(e), "on": e["said"], "at": at, "late": now - at > dt.timedelta(minutes=5)})
            continue
        made = dt.datetime.strptime(e["made"], F) if e["made"] else dt.datetime.min
        a = max(dt.date.fromisoformat(e["day"]), now.date() - dt.timedelta(days=400)) if e["every"] else dt.date.fromisoformat(e["day"])
        for d in reversed(occurs(e, a, now.date() + dt.timedelta(days=62))):
            at = _when(e, d)
            if d.isoformat() <= e["said"] or at < made:             # 說過了；或是記下來的時候就已經過了
                break
            if at <= now:
                out.append({**dict(e), "on": d.isoformat(), "at": at, "late": now - at > dt.timedelta(minutes=5)})
                break
    return sorted(out, key=lambda r: r["at"])


def seen(db, i, on=None, now=None):
    """他按了「知道了」。on 是哪一天的那一次。"""
    on = on or next((r["on"] for r in due(db, now) if r["id"] == i), None)
    if on:
        db.run("UPDATE events SET said=?,later='' WHERE id=?", (on, i))


def snooze(db, i, minutes=10, on=None, now=None):
    now = now or dt.datetime.now()
    on = on or next((r["on"] for r in due(db, now) if r["id"] == i), "")
    db.run("UPDATE events SET said=?,later=? WHERE id=?", (on, (now + dt.timedelta(minutes=minutes)).strftime(F), i))


def off(db, i):
    """不提醒了。本來就是為了提醒才記的，整筆拿掉；行事曆上自己的行程只關掉提醒。"""
    db.run("UPDATE events SET remind='',later='' WHERE id=?", (i,))


def fresh(db, i):
    """日期、時間、提醒改過了：重新算，不拿舊的「說過了」來擋。"""
    db.run("UPDATE events SET said='',later='',made=? WHERE id=?", (dt.datetime.now().strftime(F), i))


def coming(db, now=None) -> list[dict]:
    """還會提醒的，照下一次的時間排。"""
    now, out = now or dt.datetime.now(), []
    for e in db.q("SELECT * FROM events WHERE remind<>''"):
        for d in occurs(e, now.date(), now.date() + dt.timedelta(days=400)):
            if d.isoformat() > e["said"] and _when(e, d) > now:
                out.append({**dict(e), "at": _when(e, d), "on": d.isoformat()})
                break
    return sorted(out, key=lambda r: r["at"])


def line(e) -> str:
    """一行說清楚：每天早上 8 點「吃藥」。"""
    d = dt.date.fromisoformat(shown(e))
    t = dt.time.fromisoformat(e["time"] or NINE)
    head = tell({"at": dt.datetime.combine(d, t), "every": e["every"], "first": dt.date.fromisoformat(e["day"]).day if e["every"] == "month" else d.day})
    return f"{head}「{e['title']}」" + (f"（{e['remind']}說）" if e["remind"] not in ("", "準時") else "") + (f"（到 {int(e['until'][5:7])} 月 {int(e['until'][8:])} 日為止）" if e["every"] and e.get("until") else "")


# ---------------------------------------------------------------- 接到對話
_LIST = re.compile(r"(有|設了?|還有)?(哪些|什麼|多少|幾個)(提醒|鬧鐘)|(提醒|鬧鐘)(有哪些|清單|列出來)|(列出|看一下|看看)(所有|全部|我的)?的?(提醒|鬧鐘)")
_OFF = re.compile(r"(取消|關掉|刪掉|刪除|拿掉|停掉)(?P<a>.{0,20}?)(的)?(提醒|鬧鐘)|(不要|不用|別)再?提醒我?(?P<b>.{0,20})|(?P<c>.{1,20}?)的?(提醒|鬧鐘)(取消|關掉|刪掉|拿掉|不用了|不要了)")
_FIX = re.compile(r"^(不對|不是|錯了|說錯了|等一下|欸|啊|喔|那|還是)*[，, ]*(時間|日期)?(改成|改到|改為|改在|換成|換到|應該是|是|改)")
_EACH = re.compile(r"^(不對|不是|喔|對了|那|我是說|改成|改為|要)*[，, ]*(?P<e>每天|天天|每(個)?(週|周|星期|禮拜)([一二三四五六日天])?|每個?月|每年|平日)(都)?(要|提醒|提醒我|要提醒我?|這樣|一次)*[。！! ]*$")
_TILL = re.compile(r"^(那)?(只要|只|就)?(提醒|提醒我)?到(?P<x>[^，,。？?]{2,12}?)(就好|為止|就可以了?|就停|結束|停)*[。！! ]*$")
_KEEP = re.compile(r"^(算了|不用|不要|不對|等等|等一下|還是|喔|嗯)*[，, ]*(先|就)?(留著|不要(取消|拿掉|刪)|別(取消|拿掉|刪)|保留)(好了|吧|就好)?")
_ALONE = re.compile(r"(?:^|[，, ])(?:改成|改為|變成)?(?P<x>(?:我|自己|我自己)(?:一個人)?去)(?:就好|好了|吧)?[。！! ]*$")


# 行程本身：「把洗牙改到大後天早上」「洗牙取消」「明天下午去銀行，後天早上洗牙，都記下來」
_MOVE = re.compile(r"^(?:小管家)?[，, ]*(?:請|麻煩)?(?:幫我)?(?:把|將)?(?P<w>[^，,。]{1,24}?)(?:的時間|的行程|那天)?\s*(?:改到|改成|改為|延到|延後到|延期到|提前到|提早到|移到|挪到|換到)\s*(?P<t>[^，,。]{2,20})[。！! ]*$")
_DROP = re.compile(r"^(?:小管家)?[，, ]*(?:請|麻煩)?(?:幫我)?(?:取消|刪掉|刪除|拿掉)(?P<a>[^，,。？?]{1,24}?)(?:的)?(?:行程|約|安排)?[。！! ]*$|^(?P<b>[^，,。？?]{1,20}?)(?:的行程|那件事?)?(?:取消了?|不去了|不用去了|不約了)[。！! ]*$")
_NOTE = re.compile(r"[，,。 ]*(請|麻煩)?(都|全部|通通)?(幫我)?(都|全部)?(記下來|記一下|記起來|記到行事曆|加到行事曆|排進行事曆|寫進行事曆|記行事曆|記著|幫我記)(喔|哦|吧|，?謝謝)?[。！! ]*$|^(請|麻煩)?幫我(把)?(記|記下|記一下|加到行事曆|排)[，,：: ]*(一下)?")
_YES = re.compile(r"^(對|是|好|嗯|可以|沒錯|確定|拿掉|取消|刪掉)(的|啊|了|吧)?[，,。！! ]*(拿掉|取消|刪掉)?(吧|了)?[。！! ]*$")
_PART = re.compile(r"凌晨|清晨|一早|早上|上午|中午|下午|傍晚|晚上|今晚|明晚|明早|今早")


_PLAN = re.compile(r"^(?:小管家)?[，, ]*(?:請|麻煩)?(?:你)?(?:幫我|替我)?(?:排|安排|規劃)(?:一下|好)?(?:我)?(?P<d>大後天|後天|明天|今天|(?:下下|下|這)?個?(?:週|周|星期|禮拜)[一二三四五六日天]|\d{1,2}\s*[月/]\s*\d{1,2}\s*[日號]?)(?:的)?(?:時間|行程|事情?|一天)?[：:，, ]\s*(?P<x>.{4,300})$", re.S)


def _day_words(t) -> str:
    return re.sub(rf"大後天|後天|明天|今天|今晚|明晚|明早|今早|(下下|下|這|本)?個?(週|周|星期|禮拜)[一二三四五六日天]|(\d{{4}}\s*年)?\s*{_NUM}\s*月\s*{_NUM}\s*[號日]?|\d{{1,2}}/\d{{1,2}}", "", t)


def _rest(t) -> str:
    """拿掉日期、時間之後剩下的字。"""
    c = clock(t)
    return re.sub(r"(才對|啦|喔|吧|好了)+[。！! ]*$", "", _PART.sub("", _day_words(t.replace(c[2], "") if c else t)))


def _strip(s) -> str:
    return re.sub(r"[，,。！!？?\s]|了$|的$|這個|那個|我", "", s or "")


def _that(s, today):
    """「下個月八號」「3 月 5 日」→ 接下來的那一天；沒有這一天就是 None。"""
    m = re.match(rf"(?:(?P<n>下個?月|這個月)|(?P<m>{_NUM})\s*[月/])\s*(?P<d>{_NUM})", s)
    if not m:
        return None
    y, k, d = today.year, int(_cn(m["m"]) or 0) if m["m"] else today.month + m["n"].startswith("下"), int(_cn(m["d"]) or 0)
    y, k = (y + 1, 1) if k == 13 else (y, k)
    for y in (y, y + 1):
        try:
            if (x := dt.date(y, k, d)) >= today:
                return x
        except ValueError:
            pass
    return None


class Talk:
    """聊天裡說的提醒。last：剛設好的那一筆，馬上說「改成九點」就改它；half：剛才問他時間，等他補。"""

    def __init__(self, db):
        self.db, self.last, self.half, self.drop = db, None, "", []

    def hear(self, user, now=None) -> tuple[str, list]:
        """（要回他的話, 給畫面的卡片）；跟提醒無關就回 ("", [])。"""
        if (m := re.fullmatch(r"(?:我)?(?P<d>大後天|後天|明天|明早|明晚|今晚|(?:下|這)個?(?:週|周|星期|禮拜)[一二三四五六日天])(?P<t>早上|上午|中午|下午|晚上|出門前?)?(?:我)?(?:一定)?(?:要|得)?記得(?:要)?(?P<x>[^，,。？?嗎]{2,16}?)(?:喔|哦|吧|啦)?[。！! ]*", user.strip())) and not re.search(r"提醒|叫我|記得我|說過|什麼", user):           # 「明天要記得帶健保卡」
            user = f"{m['d']}{'早上' if m['t'] and m['t'][0] == '出' else m['t'] or ''}提醒我{m['x']}"
        if got := self._small(user.strip(), now or dt.datetime.now()):
            return got
        if m := re.fullmatch(rf"(?P<w>[^，,。？?]{{2,12}}?)?[，, ]*(?:請|記得)?(?:提醒|叫)我(?P<x>[^，,。？?\d]{{1,12}})[，, ]+(?:大概)?(?P<n>{_NUM})\s*個?(?P<u>分鐘|分|小時|鐘頭)(?:以?後)?[。！! ]*", user.strip()):          # 「衣服洗好了提醒我去晾，四十分鐘」
            user = f"{m['n']}{m['u']}後提醒我{m['x']}" + (f"（{m['w'].strip()}）" if m["w"] else "")
        half, self.half = self.half, ""
        drop, self.drop = self.drop, []
        if drop and _YES.match(user):
            for i in drop:
                self.db.run("DELETE FROM events WHERE id=?", (i,))
            return "好，從行事曆拿掉了。", []
        if self.last and (got := self._follow(user, now or dt.datetime.now(), drop)):
            return got
        if half and len(user) <= 16 and not re.search(r"^改|你|嗎|呢|幾|什麼|[？?]", user) and (clock(user) or span(user, (now or dt.datetime.now()).date()) or re.search(r"\d+\s*[月號日/]|[分時]鐘?後", user)) and not ASK.search(user):
            user = user.strip("。！! ") + half                         # 「提醒我繳錢」→「什麼時候？」→「明天早上八點」
        if self.last and (m := _FIX.match(user)) and len(user) <= 24 and not re.search(r"[？?嗎]", user) and (len(_strip(_rest(user[m.end():]))) < 2 or not re.match(r"是|改$", m[m.lastindex or 0] or "")) and (clock(user) or span(user)):
            return self._change(user[m.end():], now)
        if got := self._early(user, now or dt.datetime.now()):
            return got
        if _LIST.search(user):
            rows = coming(self.db, now)
            if not rows:
                return "現在沒有設任何提醒。要的話，跟我說「明天早上八點提醒我倒垃圾」這樣就好。", []
            return f"有 {len(rows)} 個提醒：\n" + "\n".join("・" + line(r) for r in rows[:15]), []
        if re.fullmatch(r"(?:幫我)?(?:把|將)?(?:所有|全部)?的?(?:提醒|鬧鐘)(?:都|全部|通通)+(?:關掉|取消|拿掉|停掉|刪掉)(?:吧|好了)?[。！! ]*", user.strip()):
            return self._off("全部", now), []
        if (m := _OFF.search(user)) and not re.search(r"[嗎？?]|怎麼", user):
            return self._off(_strip(m["a"] or m["b"] or m["c"]), now), []
        if self.db is not None and not ASK.search(user):
            for f in (self._move, self._cancel, self._day, self._many, self._plain):
                if got := f(user, now or dt.datetime.now()):
                    rows = got[1][0]["rows"] if got[1] else []
                    self.last = rows[0]["id"] if len(rows) == 1 else None if rows else self.last       # 只有一件，接著說「不對，是週四」就是在講它
                    return got
        if self.db is not None and (got := self._each_week(user, now or dt.datetime.now()) or self._push(user, now or dt.datetime.now())):
            self.last = None
            return got
        end = until(self.db, user, now) if self.db is not None else None
        r = parse(end[0], now) if end else None
        if not r or "ask" in r:
            end, r = None, parse(user, now)
        if not r:
            self.last = None                                    # 已經聊到別的，之後的「改成」就不是在講這個
            return "", []
        if "ask" in r:
            self.half = user
            return r["ask"], []
        here = now or dt.datetime.now()
        if re.search(r"每個?月的?(最後一天|月底)|每個?月底", user) and calendar.monthrange(here.year, here.month)[1] < 31:            # 這個月沒有 31 號，也要提醒到
            z = dt.date(here.year, here.month, calendar.monthrange(here.year, here.month)[1])
            self._add(z, r["at"].strftime("%H:%M"), r["title"], "準時", here)
        i = self.last = add(self.db, r, now)
        e = dict(self.db.one("SELECT * FROM events WHERE id=?", (i,)))
        text = f"好，{tell(r, (now or dt.datetime.now()).date())}提醒你「{r['title']}」。"
        if end and r["every"]:
            stop = r["at"].date() + dt.timedelta(days=end[1] - 1) if isinstance(end[1], int) else end[1]
            if stop and stop >= r["at"].date():
                self.db.run("UPDATE events SET until=?,note=? WHERE id=?", (stop.isoformat(), f"到 {stop.month} 月 {stop.day} 日為止", i))
                e = dict(self.db.one("SELECT * FROM events WHERE id=?", (i,)))
                text = text.rstrip("。") + f"，提醒到 {nice(stop, (now or dt.datetime.now()).date())}為止。"
            else:
                text += f"\n你說的「到{end[2]}」是哪一天，我找不到，所以會先一直提醒。跟我說不用了，我就停。"
        if r["guess"]:
            text += f"\n{r['guess']}{_say(r['at'].time())}，要改就說「改成幾點」。"
        return text, [{"type": "events", "rows": [{**e, "day": shown(e)}], "added": True}]

    def _early(self, user, now):
        """「三點半要去接孫子，提早十五分鐘叫我」：記的是三點半，十五分鐘前說。"""
        m = re.match(rf"^(?P<a>.{{3,60}}?)[，,、 ]*(?:記得|請|幫我)?(?:在)?提[早前]\s*(?P<n>{_NUM})\s*個?(?P<u>分鐘|分|小時|鐘頭)(?:前)?(?:再|要|先)?(?:提醒|叫|通知|喊)我?(?:一聲|一下)?[。！! ]*$", user)
        if not m or not clock(m["a"]) or self.db is None:
            return None
        r = parse(m["a"] + "，提醒我", now)
        n = int(round((.5 if m["n"] == "半" else _cn(m["n"]) or 0) * (60 if m["u"] in ("小時", "鐘頭") else 1)))
        if not r or "ask" in r or r["every"] or not 0 < n < 720:
            return None
        early = r["at"] - dt.timedelta(minutes=n)
        if early <= now:
            return f"{_say(r['at'].time())}的前 {n} 分鐘已經過了，要現在就準備囉。", []
        i = self.last = add(self.db, r, now)
        how = next((k for k, v in AHEAD.items() if v == n and "分鐘" in k or v == n and "小時" in k), None) or ("當天 " + early.strftime("%H:%M") if early.date() == r["at"].date() else "準時")
        self.db.run("UPDATE events SET remind=? WHERE id=?", (how, i))
        e = dict(self.db.one("SELECT * FROM events WHERE id=?", (i,)))
        return f"好，{nice(r['at'].date(), now.date())}{_say(r['at'].time())}「{r['title']}」，我{_say(early.time())}先叫你（早 {n} 分鐘）。", [{"type": "events", "rows": [{**e, "day": shown(e)}], "added": True}]

    def _follow(self, user, now, drop):
        """剛記好一件，接著說的短話：「每天都要」「到月底就好」「取消」「算了還是留著，改成自己去」。"""
        e = self.db.one("SELECT * FROM events WHERE id=?", (self.last,))
        if not e or len(user) > 30 or re.search(r"[？?嗎]", user):
            return None
        e, card = dict(e), lambda: [{"type": "events", "rows": [dict(self.db.one("SELECT * FROM events WHERE id=?", (e["id"],)))], "added": True}]
        if re.fullmatch(r"(.{1,10}[，, ])?(那|就|先|幫我)*(把)?((剛剛|剛才|上面)?(那|這)(個|筆|件|一筆|一件))?(取消|不去了|拿掉|刪掉|不用了)(好了|吧|掉|它)*[。！! ]*", user) and not re.search(r"提醒|鬧鐘", user):
            self.drop = [e["id"]]
            return f"要把{self._row(e)}從行事曆拿掉嗎？說「對」我就拿掉。", []
        m = re.fullmatch(r"(不對|不是|喔|那|還是)*[，, ]*(改成|改到|改為|改在|換成)?(?P<d>當天|那天|前一天|前一晚|前晚)的?(?P<t>.{2,8}?)(就好|好了|再)?(提醒我?|叫我)?(就好|好了|吧)*[。！! ]*", user)       # 「改成當天早上八點」：改的是什麼時候說，不是那件事的時間
        if m and (c := clock(("晚上" if m["d"] in ("前一晚", "前晚") and not _PART.search(m["t"]) else "") + m["t"])) and e["remind"]:
            new = {**e, "remind": f"{'當天' if m['d'] in ('當天', '那天') else '前一天'} {c[0]:02d}:{c[1]:02d}"}
            d = dt.date.fromisoformat(shown(e))
            at, start = _when(new, d), dt.datetime.combine(d, dt.time.fromisoformat(e["time"])) if e["time"] else None
            if at <= now:
                return f"{nice(at.date(), now.date())} {_say(at.time())}已經過了，要改成什麼時候？", []
            if start and at > start:
                return f"那件事是 {_say(start.time()).strip()}，{_say(at.time()).strip()}才提醒就來不及了。要改成幾點？", []
            self.db.run("UPDATE events SET remind=? WHERE id=?", (new["remind"], e["id"]))
            fresh(self.db, e["id"])
            return f"改好了，{nice(at.date(), now.date())}{_say(at.time())}提醒你「{e['title']}」" + (f"（{_say(start.time()).strip()}的）" if start else "") + "。", card()
        keep, alone = _KEEP.match(user), _ALONE.search(user)
        if alone and re.search(r"[跟和][^，,。]{1,8}?(?=去|吃|喝|看|打|聊|逛|爬|見)", e["title"]):
            title = re.sub(r"[跟和][^，,。]{1,8}?(?:去)?(?=吃|喝|看|打|聊|逛|爬|見|去)", "自己去", e["title"], count=1).replace("去去", "去")
            self.db.run("UPDATE events SET title=? WHERE id=?", (title, e["id"]))
            return ("好，留著。" if keep else "") + f"改成{self._row({**e, 'title': title})}了。", card()
        if keep:
            return f"好，留著：{self._row(e)}。", []
        if (m := _EACH.match(user)) and e["remind"]:
            w = m["e"]
            every = "day" if w in ("每天", "天天") else "week" if re.search("週|周|星期|禮拜", w) else "month" if "月" in w else "year" if "年" in w else "work"
            day = dt.date.fromisoformat(e["day"])
            if m[5]:
                day += dt.timedelta(days=(WEEK.index(m[5].replace("天", "日")) - day.weekday()) % 7)
            self.db.run("UPDATE events SET every=?,day=? WHERE id=?", (every, day.isoformat(), e["id"]))
            fresh(self.db, e["id"])
            new = card()
            return f"改好了：{line(new[0]['rows'][0])}，從 {nice(day, now.date())}開始。", new
        if e["every"] and (m := _TILL.match(user)):
            y, x = now.date(), m["x"]
            last = lambda a: (dt.date(a.year + a.month // 12, a.month % 12 + 1, 1) - dt.timedelta(days=1))
            s = span(x, y)
            stop = last(y) if re.fullmatch(r"(這個?|本)?月底", x) else last(last(y) + dt.timedelta(days=1)) if re.fullmatch(r"下個?月底", x) else dt.date(y.year, 12, 31) if re.fullmatch(r"(今|這)?年底", x) else s[1] if s else None
            if not stop or stop < dt.date.fromisoformat(e["day"]):
                return None
            self.db.run("UPDATE events SET until=?,note=? WHERE id=?", (stop.isoformat(), f"到 {stop.month} 月 {stop.day} 日為止", e["id"]))
            new = card()
            return f"好，{line({**new[0]['rows'][0], 'until': ''})}，提醒到 {nice(stop, y)}為止。", new
        return None

    def _which(self, what, now) -> list[dict]:
        """行事曆上接下來、名字對得上的那幾件。"""
        w = _strip(_day_words(what))
        w = re.sub(r"^(去|要|跟|和)|的?(行程|約|安排|事)$", "", w)
        if len(w) < 2 and not w:
            return []
        rows = {}
        for e in between(self.db, now.date(), now.date() + dt.timedelta(days=400)):
            t = _strip(e["title"])
            if w in t or len(t) > 1 and t in w:
                rows.setdefault(e["id"], e)
        s = span(what, now.date())
        return [e for e in rows.values() if not s or s[0].isoformat() <= e["day"] <= s[1].isoformat()] or list(rows.values())

    def _move(self, user, now):
        m = _MOVE.match(user)
        if not m or not (clock(m["t"]) or span(m["t"], now.date()) or re.search(r"月|/", m["t"])):
            return None
        hit = self._which(m["w"], now)
        if not hit:
            return None
        if len(hit) > 1:
            return f"行事曆上有 {len(hit)} 件像「{_strip(m['w'])}」的，要改哪一件？\n" + "\n".join("・" + self._row(e) for e in hit[:8]), []
        e, t = hit[0], m["t"]
        r = parse(t + "提醒我" + e["title"], now)
        c, dayed = clock(t), _day_words(t) != t
        if not r or "ask" in r and not dayed and not c:
            return (r or {}).get("ask") or None, []
        day = (r["at"].date().isoformat() if "at" in r else (span(t, now.date()) or (dt.date.fromisoformat(e["day"]),))[0].isoformat()) if dayed else e["day"]
        if day < now.date().isoformat():
            return "那一天已經過了，要改到什麼時候？", []
        time = f"{c[0]:02d}:{c[1]:02d}" if c else "" if _PART.search(t) else e["time"]
        note = " ".join(x for x in (_PART.search(t)[0] if _PART.search(t) and not c else "", _PART.sub("", e["note"]).strip()) if x)
        self.db.run("UPDATE events SET day=?,time=?,note=? WHERE id=?", (day, time, note, e["id"]))
        fresh(self.db, e["id"])
        new = dict(self.db.one("SELECT * FROM events WHERE id=?", (e["id"],)))
        return f"改好了，「{e['title']}」從{self._row(e, False)}改到{self._row(new, False)}。" + self._clash(new), [{"type": "events", "rows": [new], "added": True}]

    def _each_week(self, user, now):
        """「每個禮拜二四要去運動，早上七點」：一個禮拜兩天，就是兩筆；少記一天他會漏掉。"""
        m = re.search(r"每個?(?:週|周|星期|禮拜)(?P<a>[一二三四五六日天])(?P<b>(?:[、跟和及,，]?(?:週|周|星期|禮拜)?[一二三四五六日天](?![點個天月號]))*)", user)
        if not m or not clock(user) or re.search(r"[？?嗎]|到(週|星期|禮拜)?[一二三四五六日]", user) or len(user) > 40:
            return None
        ds = list(dict.fromkeys(re.findall(r"[一二三四五六日天]", re.sub(r"週|周|星期|禮拜", "", m["a"] + m["b"]))))
        if len(ds) < 2 and ASK.search(user) or not ASK.search(user) and not re.search(r"要|得|記", user):
            return None                                       # 只有一天又說了「提醒我」，原本那條路就會
        rows = []
        for d in ds:
            s = user.replace(m[0], f"每週{d}", 1)
            r = parse(s if ASK.search(s) else "提醒我" + re.sub(r"(幫我)?(記一下|記下來|記起來)", "", s), now)
            if not r or "ask" in r or r["every"] != "week":
                return None
            rows.append({**r, "title": re.sub(r"^要(?=去|上|做|打)", "", r["title"])})
        es = [dict(self.db.one("SELECT * FROM events WHERE id=?", (add(self.db, r, now),))) for r in rows]
        return f"記好了，每週{'、'.join(ds)}{_say(rows[0]['at'].time())}「{es[0]['title']}」，時間到會提醒你。", [{"type": "events", "rows": es, "added": True}]

    def _push(self, user, now):
        """「把明天的事都往後延一天」：那天行事曆上的一起移，重複的和繳費期限不動。"""
        m = re.fullmatch(r"(?:幫我)?(?:把|將)?(?P<d>今天|明天|後天|大後天|(?:這|下)?個?(?:週|周|星期|禮拜)[一二三四五六日天])的?(?:事情?|行程|安排)(?:都|全部|通通)*(?:往後|延後|延|順延)(?:延|移|推|挪)?(?P<n>[一二兩三四五六七\d])(?P<u>天|個?(?:禮拜|星期|週))[。！! ]*", user)
        s = m and span(m["d"], now.date())
        if not s or s[0] != s[1]:
            return None
        n = int(_cn(m["n"])) * (1 if m["u"] == "天" else 7)
        es = [dict(e) for e in between(self.db, s[0], s[0])]
        go = [e for e in es if not e["every"] and not re.search(r"繳|期限|到期|截止", e["title"])]
        stay = [e for e in es if e not in go]
        if not go:
            return f"{nice(s[0], now.date())}行事曆上沒有可以移的事。" + (f"「{'」「'.join(e['title'] for e in stay)}」是固定的或有期限，我沒有動。" if stay else ""), []
        new = (s[0] + dt.timedelta(days=n))
        for e in go:
            self.db.run("UPDATE events SET day=? WHERE id=?", (new.isoformat(), e["id"]))
            fresh(self.db, e["id"])
        rows = [dict(self.db.one("SELECT * FROM events WHERE id=?", (e["id"],))) for e in go]
        return f"改好了，{len(go)} 件從 {nice(s[0], now.date())}移到 {nice(new, now.date())}：" + "、".join(f"「{e['title']}」" for e in go) + "。" + (f"\n「{'」「'.join(e['title'] for e in stay)}」是固定的或有期限，我沒有動。" if stay else "") + "\n跟別人約好的，記得通知他們。", [{"type": "events", "rows": rows, "added": True}]

    def _cancel(self, user, now):
        m = _DROP.match(user)
        if not m or not (hit := self._which(m["a"] or m["b"], now)):
            return None
        if len(hit) > 1:
            return f"行事曆上有 {len(hit)} 件，要拿掉哪一件？\n" + "\n".join("・" + self._row(e) for e in hit[:8]), []
        self.drop = [hit[0]["id"]]
        return f"要把 {self._row(hit[0])} 從行事曆拿掉嗎？" + ("（會重複的，會整個拿掉。）" if hit[0]["every"] else "") + "說「對」我就拿掉。", []

    def _add(self, day, time, title, remind, now):
        """同一天同一件事只記一次。"""
        title = scrub(title)[0]
        old = self.db.one("SELECT * FROM events WHERE day=? AND time=? AND title=?", (day.isoformat(), time, title))
        return dict(old or self.db.one("SELECT * FROM events WHERE id=?", (self.db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'',?,'',?)", (day.isoformat(), time, title, remind, now.strftime(F))).lastrowid,)))

    def _small(self, s, now):
        """一句話就夠清楚的幾種：兩個時間同一件事、計時還剩多久、誰要來、過多久換一次。"""
        if self.db is None or len(s) > 50:
            return None
        today = now.date()
        # 「上午十點跟下午三點都要吃藥，提醒我」
        t = rf"(?:早上|上午|中午|下午|傍晚|晚上|睡前)?\s*(?:\d{{1,2}}|{_NUM})\s*點(?:半|\s*(?:\d{{1,2}}|{_NUM})\s*分?)?"
        if (m := re.fullmatch(rf"(?P<e>每天|今天|明天|後天)?(?P<a>{t})(?:跟|和|還有|、|，|,)(?P<b>{t})\s*(?:都|各)?(?:要|得)?(?P<x>[^，,。？?\d]{{2,14}}?)[，, ]*(?:記得|要|請)?提醒我[。！! ]*", s)) and (a := clock(m["a"])) and (b := clock(m["b"])):
            day = today + dt.timedelta(days={"明天": 1, "後天": 2}.get(m["e"], 0))
            rows = []
            for h, n in (a[:2], b[:2]):
                at = dt.datetime.combine(day, dt.time(h, n))
                at += dt.timedelta(days=at <= now)
                rows.append(self._add(at.date(), f"{h:02d}:{n:02d}", m["x"], "準時", now))
                if m["e"] == "每天":
                    self.db.run("UPDATE events SET every='day' WHERE id=?", (rows[-1]["id"],))
            self.last = None
            rows = [dict(self.db.one("SELECT * FROM events WHERE id=?", (r["id"],))) for r in rows]
            return "好，這兩次都會提醒你「" + scrub(m["x"])[0] + "」：\n" + "\n".join(f"・{'每天' if m['e'] == '每天' else nice(dt.date.fromisoformat(r['day']), today)}{_say(dt.time.fromisoformat(r['time']))}" for r in rows) + ("" if m["e"] == "每天" else "\n每天都要的話，跟我說「每天" + m["a"] + "跟" + m["b"] + "都要" + m["x"] + "，提醒我」。"), [{"type": "events", "rows": rows, "added": True}]
        if re.fullmatch(r"(計時|倒數)?(還剩|還有|還要)(多久|幾分鐘|幾分)(時間)?[呢啊]?[？? ]*", s) and (r := self.db.one("SELECT * FROM events WHERE title LIKE '計時%' AND day>=? ORDER BY id DESC LIMIT 1", (today.isoformat(),))) and r["time"]:
            k = int((dt.datetime.combine(dt.date.fromisoformat(r["day"]), dt.time.fromisoformat(r["time"])) - now).total_seconds())
            return (f"大約還有 {k // 60 + 1} 分鐘，{_say(dt.time.fromisoformat(r['time'])).strip()}會叫你。" if k > 0 else f"時間已經到了（{_say(dt.time.fromisoformat(r['time'])).strip()}）。"), []
        # 「醫生說三個月後回診」：還沒約到日子，先放一個提醒
        if m := re.fullmatch(rf"(?:醫生|醫師|醫院)(?:說|講|叫我|要我)+(?P<n>{_NUM})\s*(?P<u>個月|個?(?:禮拜|星期)|週|天)(?:以?後|之後)(?:再|要)*(?P<x>回診|回去看|再來|複診|追蹤|檢查|抽血)[^，,。？?]{{0,6}}[。！! ]*", s):
            from .lease import _month
            n = int(_cn(m["n"]) or 0)
            d = _month(today, n) if "月" in m["u"] else today + dt.timedelta(days=n * (1 if m["u"] == "天" else 7))
            title = {"再來": "回診", "回去看": "回診"}.get(m["x"], m["x"])
            r = self._add(d, "", title, "一週前" if (d - today).days > 8 else "前一天", now)
            self.db.run("UPDATE events SET note='大概的日子，還沒掛號' WHERE id=?", (r["id"],))
            self.last = r["id"]
            return f"先記在行事曆：{nice(d, today)}「{title}」，{'一個禮拜前' if (d - today).days > 8 else '前一天'}提醒你。這是照{m['n']}{m['u']}推的，還沒掛號；掛好了跟我說是哪一天、幾點，我再改。", [{"type": "events", "rows": [r], "added": True}]
        # 剛記好一件，接著說「地點在台北車站」
        day0 = r"(?P<d>今天|明天|後天|大後天|(?:這|下)?個?(?:週|周|星期|禮拜)[一二三四五六日天])"
        if self.last and (m := re.fullmatch(r"(?:喔|對了)?[，, ]*(?:地點|地方|約)(?:是|在|就在|約在)+(?P<x>[^，,。？?]{2,20})[。！! ]*", s)) and (e := self.db.one("SELECT * FROM events WHERE id=?", (self.last,))):
            self.db.run("UPDATE events SET note=? WHERE id=?", ("；".join(x for x in (e["note"], "地點：" + scrub(m["x"])[0]) if x), e["id"]))
            row = dict(self.db.one("SELECT * FROM events WHERE id=?", (e["id"],)))
            return f"加上去了：「{e['title']}」在{scrub(m['x'])[0]}。", [{"type": "events", "rows": [row], "added": True}]
        if m := re.fullmatch(rf"(?:{day0}的?)?(?P<x>[\u4e00-\u9fff]{{1,8}}?)(?:是|約)?在(?:哪裡?|哪兒|哪邊|什麼地方)[呢啊]?[？? ]*", s):
            d = self._on(m["d"], today) if m["d"] else None
            es = [dict(e) for e in self.db.q("SELECT * FROM events WHERE day>=? AND note LIKE '%地點：%' ORDER BY day,time", (today.isoformat(),)) if m["x"] in e["title"] and (not d or e["day"] == d.isoformat())]
            if es:
                e = es[0]
                return f"「{e['title']}」在{e['note'].split('地點：')[1].split('；')[0]}，{nice(dt.date.fromisoformat(e['day']), today)}{_say(dt.time.fromisoformat(e['time'])) if e['time'] else ''}。", [{"type": "events", "rows": [e]}]
        # 「什麼時候回診」：只有行事曆上剛好一件的才答
        if m := re.fullmatch(r"(?:我)?(?:下次)?(?:什麼時候|哪一?天|何時)(?:要|該)?(?:去)?(?P<x>[\u4e00-\u9fff]{2,8}?)[呢啊]?[？? ]*", s):
            es = [dict(e) for e in self.db.q("SELECT * FROM events WHERE day>=? AND made<>'' ORDER BY day,time", (today.isoformat(),)) if m["x"] in e["title"]]
            if len(es) == 1:
                e = es[0]
                return f"{nice(dt.date.fromisoformat(e['day']), today)}{_say(dt.time.fromisoformat(e['time'])) if e['time'] else ''}「{e['title']}」" + (f"（{e['note']}）" if e["note"] else "") + "，行事曆上記的。", [{"type": "events", "rows": es}]
        # 「上次剪頭髮是什麼時候」：行事曆上過去的那一次
        if m := re.fullmatch(r"(?:我)?(?:上一?次|最近一次)(?:我)?(?:去)?(?P<x>[^，,。？?]{2,10}?)(?:是|在)?(?:什麼時候|哪一?天|多久以前|幾號)[呢啊]?[？? ]*", s):
            r = self.db.one("SELECT * FROM events WHERE every='' AND day<=? AND title LIKE ? ORDER BY day DESC LIMIT 1", (today.isoformat(), f"%{m['x']}%"))
            if r:
                d = dt.date.fromisoformat(r["day"])
                return f"行事曆上記的是 {d.year} 年 {nice(d, today)}「{r['title']}」" + (f"，{(today - d).days} 天前。" if d < today else "。"), [{"type": "events", "rows": [dict(r)]}]
        # 「今天剪頭髮了，記一下」
        if m := re.fullmatch(r"(?:我)?(?P<d>今天|昨天|前天)(?:我)?(?:剛|才)?(?P<x>(?:去)?(?:剪|換|洗|修|打|看|拔|補|做|保養|檢查)[^，,。？?\d]{1,10}?)(?:了|完|好)*[，, ]*(?:幫我)?(?:記一下|記下來|記起來)[。！! ]*", s):
            d = today - dt.timedelta(days={"今天": 0, "昨天": 1, "前天": 2}[m["d"]])
            r = self._add(d, "", m["x"], "", now)
            return f"記好了，{nice(d, today)}「{r['title']}」。之後問我「上次{re.sub('^去', '', m['x'])}是什麼時候」就查得到。", [{"type": "events", "rows": [r], "added": True}]
        # 「大姊說禮拜五要來吃飯」
        day = r"(?P<d>今天|今晚|明天|明晚|後天|大後天|(?:這|下)?個?(?:週|周|星期|禮拜)[一二三四五六日天])"
        if (m := re.fullmatch(rf"(?P<w>[\u4e00-\u9fff]{{2,8}}?)(?:剛剛|剛才)?(?:說|講)?(?:他們?|她們?)?{day}(?P<t>{t}|早上|上午|中午|下午|晚上)?(?:會|要)(?P<x>(?:回)?來[^，,。？?嗎]{{0,10}}|回家[^，,。？?嗎]{{0,6}})[。！! ]*", s)) and not re.search(r"颱風|月經|誰|什麼|可能|應該|不會|如果|天氣|冷氣團|鋒面|地震", s) and (d := self._on(m["d"], today)):
            c = clock(m["t"]) if m["t"] and "點" in m["t"] else None
            part = "晚上" if m["d"].endswith("晚") else m["t"] if m["t"] and not c else ""
            r = self._add(d, f"{c[0]:02d}:{c[1]:02d}" if c else "", f"{m['w']}{m['x']}", "", now)
            if part:
                self.db.run("UPDATE events SET note=? WHERE id=?", (part, r["id"]))
            self.last = r["id"]
            return f"記到行事曆了：{nice(d, today)}{_say(dt.time(c[0], c[1])) if c else part}「{r['title']}」。" + ("" if c else "\n知道幾點了再跟我說。") + "要準備什麼的話，也可以叫我提醒你。", [{"type": "events", "rows": [r], "added": True}]
        if (m := re.fullmatch(rf"{day}(?:有)?(?:誰|哪些人|什麼人)(?:會|要)?(?:來|回來)[^，,。？?]{{0,4}}[呢啊]?[？? ]*", s)) and (d := self._on(m["d"], today)):
            es = [dict(e) for e in between(self.db, d, d) if re.search(r"來|回家", e["title"])]
            return (f"{nice(d, today)}：" + "、".join(f"{_say(dt.time.fromisoformat(e['time'])).strip() if e['time'] else ''}{e['title']}" for e in es) + "。" if es else f"{nice(d, today)}行事曆上沒有記誰要來。"), [{"type": "events", "rows": es}] if es else []
        # 「冰箱的濾心三個月換一次，今天剛換」
        if (m := re.fullmatch(rf"(?:家裡)?(?P<x>[\u4e00-\u9fff]{{2,10}}?)(?:要|是|大概)?每?(?P<n>{_NUM}|半)\s*(?P<u>個月|年|個?(?:禮拜|星期)|週|天)(?:要)?(?P<v>換|洗|清|清洗|保養|檢查)一次[，, ]*(?:我)?(?P<g>今天|昨天|前天)?(?:才|剛)*(?:換|洗|清|清洗|保養|檢查)(?:過|好)?(?:了)?[。！! ]*", s)):
            from .lease import _month
            a, n = today - dt.timedelta(days={"昨天": 1, "前天": 2}.get(m["g"], 0)), 0 if m["n"] == "半" else int(_cn(m["n"]) or 0)
            k = 6 if m["n"] == "半" and "年" in m["u"] else n * 12 if "年" in m["u"] else n if "月" in m["u"] else 0
            d = _month(a, k) if k else a + dt.timedelta(days=n * (1 if m["u"] == "天" else 7))
            if d <= today:
                return None
            r = self._add(d, "09:00", f"{m['v']}{re.sub('的$', '', m['x'])}", "準時", now)
            return f"好，{m['g'] or '今天'}{m['v']}過了，下一次是 {nice(d, today)}，到時候提醒你「{r['title']}」。到時候{m['v']}好了，照今天這樣再跟我說一次，我接著算下一次。", [{"type": "events", "rows": [r], "added": True}]
        if m := re.fullmatch(r"(?:什麼時候|哪一?天|何時)(?:要|該)?(?P<x>(?:換|洗|清洗?|保養|檢查)[\u4e00-\u9fff]{2,8}?)[呢啊]?[？? ]*", s):
            es = [dict(e) for e in self.db.q("SELECT * FROM events WHERE day>=? ORDER BY day", (today.isoformat(),)) if m["x"][1:] in e["title"] and e["title"][0] == m["x"][0]]
            return (f"{nice(dt.date.fromisoformat(es[0]['day']), today)}，行事曆上記的「{es[0]['title']}」。", [{"type": "events", "rows": es[:1]}]) if es else None
        # 「把禮拜五的改到禮拜六」
        if (m := re.fullmatch(rf"(?:幫我)?(?:把|將)?{day}的?(?:事情?|行程|約)?(?:都|全部)?(?:改|移|換|延|挪)(?:到|成)(?P<e>明天|後天|大後天|(?:這|下)?個?(?:週|周|星期|禮拜)[一二三四五六日天])[。！! ]*", s)) and (d := self._on(m["d"], today)) and (e := self._near(m["e"], d, today)) and d != e:
            es = [dict(x) for x in between(self.db, d, d)]
            go = [x for x in es if not x["every"] and not re.search(r"繳|期限|到期|截止|生日", x["title"])]
            if not go:
                return None
            for x in go:
                self.db.run("UPDATE events SET day=? WHERE id=?", (e.isoformat(), x["id"]))
            rows = [dict(self.db.one("SELECT * FROM events WHERE id=?", (x["id"],))) for x in go]
            self.last = rows[0]["id"] if len(rows) == 1 else None
            stay = [x["title"] for x in es if x not in go]
            return f"改好了，從 {nice(d, today)}移到 {nice(e, today)}：" + "、".join(f"「{x['title']}」" for x in go) + "。" + (f"\n「{'」「'.join(stay)}」是固定的或有期限，我沒有動。" if stay else ""), [{"type": "events", "rows": rows, "added": True}]
        return None

    def _near(self, w, d, today):
        """「把禮拜五的改到禮拜六」：同一個禮拜的禮拜六；已經過了就是再下一個。"""
        if m := re.fullmatch(r"(?:週|周|星期|禮拜)([一二三四五六日天])", w):
            e = d + dt.timedelta(days="一二三四五六日".index(m[1].replace("天", "日")) - d.weekday())
            return e if e >= today else e + dt.timedelta(days=7)
        return self._on(w, today)

    @staticmethod
    def _on(w, today):
        """「禮拜五」沒說這個還是下個：接下來的那一個。"""
        w = {"今晚": "今天", "明晚": "明天"}.get(w, w)
        if m := re.fullmatch(r"(?:週|周|星期|禮拜)([一二三四五六日天])", w):
            return today + dt.timedelta(days=("一二三四五六日".index(m[1].replace("天", "日")) - today.weekday()) % 7)
        got = span(w, today)
        return got[0] if got and got[0] == got[1] and got[0] >= today else None

    def _plain(self, user, now):
        """「後天要去剪頭髮，下午」「下週三早上十點要去看牙」：一句話就只有一件行程，直接放上行事曆。還沒決定的、在聊心情的都不算。"""
        s = re.sub(r"(喔|哦|啦|唷|囉|[。！! ])+$", "", user.strip())
        if b := re.fullmatch(r"(?:我)?(?P<w>[\u4e00-\u9fff]{2,4}?)的?(?:生日)?(?:是|在)?(?P<d>(?:下個?月|這個月)\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[號日]?|(?:\d{1,2}|十[一二]?|[一二三四五六七八九])\s*月\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[號日]?)(?:過)?(?:是|的)?(?:生日)?", s):
            d = _that(b["d"], now.date()) if s.count("生日") == 1 and not re.search(r"今年|去年|農曆|什麼|誰|哪|國曆", b["w"]) else None
            if d:                                      # 「阿姨下個月八號生日」
                title, day = f"{scrub(b['w'])[0]}生日", d
                old = self.db.one("SELECT * FROM events WHERE day=? AND title=?", (day.isoformat(), title))
                row = dict(old or self.db.one("SELECT * FROM events WHERE id=?", (self.db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,'',?,'','3 天前','year',?)", (day.isoformat(), title, now.strftime(F))).lastrowid,)))
                return f"記到行事曆了：{title}，{nice(day, now.date())}，每年都會提前 3 天提醒你。是農曆的話跟我說。", [{"type": "events", "rows": [row], "added": True}]
        when = rf"(?:{_PART.pattern})?\s*(?:(?:\d{{1,2}}|{_NUM})\s*(?:點(?:鐘|整|半|\s*(?:\d{{1,2}}|{_NUM})\s*分?)?|[:：]\s*\d{{2}}))?"
        m = re.fullmatch(rf"(?:我)?(?P<d>大後天|後天|明天|(?:下下|下|這)個?(?:週|周|星期|禮拜)[一二三四五六日天]|\d{{1,2}}\s*[月/]\s*\d{{1,2}}\s*[日號]?)(?:的)?(?P<a>{when})\s*(?:我)?(?:要|得|會)(?P<x>(?:去|帶|陪|跟|開會|看|剪|繳|拿|接|洗|打)[^，,。？?！!、]{{1,16}}?)(?:[，, ]+(?P<b>{when}))?", s)
        if not m:          # 「明天下午三點開會」：說了幾點，就是一件行程
            m = re.fullmatch(rf"(?:我)?(?P<d>今天|大後天|後天|明天|(?:下下|下|這)個?(?:週|周|星期|禮拜)[一二三四五六日天]|\d{{1,2}}\s*[月/]\s*\d{{1,2}}\s*[日號]?)(?:的)?(?P<a>(?:{_PART.pattern})?\s*(?:\d{{1,2}}|{_NUM})\s*(?:點(?:鐘|整|半|\s*(?:\d{{1,2}}|{_NUM})\s*分?)?|[:：]\s*\d{{2}}))(?:我)?(?:要|得|有)?(?P<x>(?:開會|看診|看牙|上課|聚餐|聚會|面試|考試|開庭|門診|演講|理髮|剪頭髮|打球|健身|爬山|上班|值班|吃飯|喝咖啡|簽約|看房子|看電影|搬家|報到|回診|開家長會|家長會|會議|約會|跟[^，,。？?！!、]{{1,8}}(?:開會|吃飯|見面|聚餐|喝咖啡|打球|碰面))[^，,。？?！!、]{{0,8}}?)(?P<b>)", s)
        if not m or not (m["a"] or m["b"]) or m["a"] and m["b"] or re.search(r"嗎|呢|會不會|太|有空|可以|取消|什麼|怎麼|好煩|不想|應該|可能|好不好|期待|緊張|怕|累|天氣|下雨|變冷", s):
            return None
        d, t = span(m["d"], now.date()) or ((x := _that(m["d"], now.date())) and (x, x)), m["a"] or m["b"]
        if not d or d[0] != d[1] or d[0] < now.date():
            return None
        c, title = clock(t) if re.search(r"點|[:：]", t) else None, scrub(m["x"])[0]
        hm = f"{c[0]:02d}:{c[1]:02d}" if c else ""
        old = self.db.one("SELECT * FROM events WHERE day=? AND title=?", (d[0].isoformat(), title))
        row = dict(old or self.db.one("SELECT * FROM events WHERE id=?", (self.db.run("INSERT INTO events(day,time,title,note,made) VALUES(?,?,?,?,?)", (d[0].isoformat(), hm, title, "" if c else t, now.strftime(F))).lastrowid,)))
        return (f"記到行事曆了：{nice(d[0], now.date())}{_say(dt.time(c[0], c[1])) if c else t}「{title}」。" + (self._clash(row) if c else "") + ("\n要提醒的話，跟我說「提前一小時提醒我」。" if c else f"\n知道幾點了再跟我說，例如「改到{t}三點」。"),
                [{"type": "events", "rows": [row], "added": True}])

    def _day(self, user, now):
        """「幫我排明天：早上運動、去銀行、下午寫報告、五點接孫子」：一段一件，沒說幾點的照前後順序放。"""
        m = _PLAN.match(user.strip())
        s = m and span(m["d"], now.date())
        if not s or s[0] != s[1] or s[0] < now.date() or re.search(r"[？?]|怎麼|什麼|建議", user):
            return None
        new, part = [], ""
        for p in [x.strip() for x in re.split(r"[，,、；;。\n]|然後|(?<=.)(?:還有|再(?=去|來))(?=.)", m["x"]) if x.strip(" ！!")]:
            c, w = clock(p), _PART.search(p)
            part = w[0] if w else part
            if c and not w and part and c[0] < 12 and re.search("下午|傍晚|晚", part):
                c = (c[0] + 12, c[1], c[2])                    # 前面說下午，後面的「五點」就是下午五點
            elif c and not w and 1 <= c[0] <= 6:
                c = (c[0] + 12, c[1], c[2])
            if c and c[0] >= 12 and not w:
                part = "下午" if c[0] < 18 else "晚上"
            title = _PART.sub("", p.replace(c[2], "") if c else p)
            title = scrub(re.sub(r"^(我)?(要|得|先|再|就|會|到|是|的)+(?=.{2})|[！!的 ]+$", "", title.strip()))[0][:60]
            if len(title) < 2:
                return None
            new.append((s[0].isoformat(), f"{c[0]:02d}:{c[1]:02d}" if c else "", title, "" if c else part))
        if len(new) < 2:
            return None
        rows = []
        for d, t, title, note in new:
            old = self.db.one("SELECT * FROM events WHERE day=? AND time=? AND title=?", (d, t, title))
            rows.append(dict(old or self.db.one("SELECT * FROM events WHERE id=?", (self.db.run("INSERT INTO events(day,time,title,note,made) VALUES(?,?,?,?,?)", (d, t, title, note, now.strftime(F))).lastrowid,))))
        loose = [r["title"] for r in rows if not r["time"]]
        self.batch = [r["id"] for r in rows]
        return (f"排好了，{nice(s[0], now.date())}一共 {len(rows)} 件，都在行事曆上：\n" + "\n".join(f"・{r['time'] or r['note'] or '沒說幾點'}　{r['title']}" for r in rows) +
                (f"\n「{'」「'.join(loose)}」沒說幾點，要定時間就說「{loose[0]}改到十點」。" if loose else "") + "".join(dict.fromkeys(self._clash(r) for r in rows if r["time"]))), [{"type": "events", "rows": rows, "added": True}]

    def _many(self, user, now):
        """一句話好幾件：每一段都要看得出哪一天，才由程式記；有一段看不懂就全部交回去問。"""
        if not _NOTE.search(user) or re.search(r"[？?]|每天|每週|每個?月|每年", user):
            return None
        body, new = _NOTE.sub("", _NOTE.sub("", user)), []
        for p in [x.strip() for x in re.split(r"[，,；;。\n]|(?<=.)(?:然後|還有)(?=.)", body) if x.strip()]:
            c, rest = clock(p), _day_words(p)
            if rest == p:
                if new and not c:                          # 「明天去銀行，要帶印章」：後面那句是備註
                    new[-1][3] = (new[-1][3] + " " + p).strip()
                    continue
                return None
            r = parse(p + "提醒我", now)
            s = span(p, now.date())
            if s and s[0] != s[1] or not (r and "at" in r or s):
                return None
            day = s[0] if s else r["at"].date()
            part = _PART.search(p)
            title = _PART.sub("", rest.replace(c[2], "") if c and c[2] in rest else re.sub(r"\d{1,2}[:：]\d{2}|[一二兩三四五六七八九十\d]+點(半|鐘|\d+分)?", "", rest))
            title = scrub(re.sub(r"^(是(?=我|他|她|爸|媽|太太|先生|老婆|老公|女兒|兒子|孫))?(我(?!們?的?(結婚|生日|媽|爸|太太|先生|老婆|老公|兒子|女兒|孫)))?(要|得|會|去(?=去)|的)*|[，,。！! 的]+$", "", title.strip()))[0]
            if len(title) < 2 or day < now.date():
                return None
            new.append([day.isoformat(), f"{c[0]:02d}:{c[1]:02d}" if c else "", title[:60], part[0].replace("今", "").replace("明", "") + "上" * (part[0] in ("今晚", "明晚", "明早", "今早")) if part and not c else ""])
        if not new:
            return None
        rows, say = [], []
        for d, t, title, note in new:
            old = self.db.one("SELECT * FROM events WHERE day=? AND time=? AND title=?", (d, t, title))
            i = old["id"] if old else self.db.run("INSERT INTO events(day,time,title,note,made) VALUES(?,?,?,?,?)", (d, t, title, note, now.strftime(F))).lastrowid
            e = dict(self.db.one("SELECT * FROM events WHERE id=?", (i,)))
            rows.append(e)
            say.append("・" + self._row(e) + ("（之前就記過了）" if old else "") + self._clash(e))
        return ("記好了：\n" if len(rows) > 1 else "記好了，") + "\n".join(say).lstrip("・" if len(rows) == 1 else "") + ("。" if len(rows) == 1 else ""), [{"type": "events", "rows": rows, "added": True}]

    def _clash(self, e) -> str:
        if not e["time"]:
            return ""
        m = lambda s: int(s[:2]) * 60 + int(s[3:])
        d = dt.date.fromisoformat(e["day"])
        near = [x for x in between(self.db, d, d) if x["id"] != e["id"] and x["time"] and abs(m(x["time"]) - m(e["time"])) < 60]
        return f"（注意：{'、'.join(_say(dt.time.fromisoformat(x['time'])) + '有「' + x['title'] + '」' for x in near)}，時間很近）" if near else ""

    @staticmethod
    def _row(e, title=True) -> str:
        part = _PART.search(e["note"] or "")
        when = _say(dt.time.fromisoformat(e["time"])) if e["time"] else part[0] if part else ""
        return nice(dt.date.fromisoformat(e["day"])) + when + (f"「{e['title']}」" if title else "")

    def _change(self, text, now):
        e = self.db.one("SELECT * FROM events WHERE id=?", (self.last,))
        if not e:
            self.last = None
            return "剛才那個提醒已經不在了，請再說一次要提醒什麼。", []
        r = parse(text + "提醒我" + e["title"], now)
        c, s = clock(text), span(text, (now or dt.datetime.now()).date())
        if not r or "ask" in r:
            return (r or {}).get("ask") or "這個時間我沒聽懂，請再說一次，例如「改成早上九點」。", []
        day = r["at"].date().isoformat() if s or not e["every"] and not c else e["day"]
        if c and not s and not e["every"] and dt.datetime.combine(dt.date.fromisoformat(day), dt.time(c[0], c[1])) <= (now or dt.datetime.now()):
            day = r["at"].date().isoformat()
        if c and not re.search(r"早|上午|下午|晚|中午|半夜|凌晨", text) and e["time"] >= "12:00" and c[0] < 12 and not re.search(r"[:：]", text):
            c = (c[0] + 12, c[1], c[2])                             # 原本是下午，「改成五點」就是下午五點
        self.db.run("UPDATE events SET day=?,time=? WHERE id=?", (day, f"{c[0]:02d}:{c[1]:02d}" if c else e["time"], e["id"]))
        fresh(self.db, e["id"])
        e = dict(self.db.one("SELECT * FROM events WHERE id=?", (e["id"],)))
        return f"改好了：{line(e)}。", [{"type": "events", "rows": [{**e, "day": shown(e)}], "added": True}]

    def _off(self, what, now=None) -> str:
        rows = [dict(r) for r in self.db.q("SELECT * FROM events WHERE remind<>''")]
        rows = [r for r in rows if r["every"] or r["id"] in {x["id"] for x in coming(self.db, now)} | {x["id"] for x in due(self.db, now)}]
        if not rows:
            return "現在沒有設任何提醒，不用取消。"
        if what in ("全部", "所有", "全部都"):
            hit = rows
        else:
            hit = [r for r in rows if what and (what in _strip(r["title"]) or _strip(r["title"]) in what)] or (rows if len(rows) == 1 and not what else [])
        if not hit:
            return (f"我找不到「{what}」的提醒。" if what else "要取消哪一個？") + "現在有的是：\n" + "\n".join("・" + line(r) for r in rows[:10])
        if len(hit) > 1 and what not in ("全部", "所有", "全部都"):
            return "符合的有好幾個，要取消哪一個？說清楚一點，或到行事曆把「提醒」那一格改成「不提醒」：\n" + "\n".join("・" + line(r) for r in hit[:10])
        for r in hit:
            off(self.db, r["id"])
        self.last = None
        return "好，不再提醒：" + "、".join(line({**r, "remind": ""}) for r in hit[:6]) + "。行事曆上還留著，不要的話可以在那裡勾選刪掉。"
