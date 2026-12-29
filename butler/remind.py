"""提醒：聽懂「每天早上八點提醒我吃藥」，到時間告訴他，電腦關著時錯過的，開機後補說。
時間全部由程式算，不靠 AI。（畫面要等 Archie 看過示意圖才接上去）"""
from __future__ import annotations
import calendar
import datetime as dt
import re
from .sensitive import scrub
from .think import WEEK, _cn, nice, span

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, at TEXT NOT NULL, first TEXT NOT NULL, every TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'on', later TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS i_remind ON reminders(state, at);
"""
F = "%Y-%m-%d %H:%M"
EVERY = {"day": "每天", "work": "週一到週五", "week": "每週", "month": "每個月", "year": "每年"}
ASK = re.compile(r"提醒(我|一下)|(叫|喊)我(起床|吃藥|出門|關|去|要|回|打|看|做|一聲|一下)|(設|定)(一?個)?鬧鐘|別讓我忘")
_NOT = re.compile(r"(怎麼|如何|為什麼|不要|不用|別|取消|有沒有|哪些|什麼).{0,6}(提醒|鬧鐘)|提醒.{0,6}(哪些|什麼時候|有哪|取消|刪)|剛才提醒|謝謝|提醒我(自己|什麼)")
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


def parse(user, now=None):
    """回傳 {"at","every","title","guess"}；看不懂時間就回傳 {"ask": 要問他的話}；不是要提醒的話回傳 None。"""
    now = (now or dt.datetime.now()).replace(second=0, microsecond=0)
    if not ASK.search(user) or _NOT.search(user):
        return None
    t, used, every, day, guess = user, [], "", None, ""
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
        first_day = first if every == "month" else day.day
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
    t = re.sub(r"\s+", "", t).strip("，,。！!？?、的要在 ")
    title = scrub(t)[0][:60] or "時間到了"
    return {"at": at, "every": every, "title": title, "guess": guess, "first": first or at.day}


def _month_day(y, m, d):
    return dt.date(y, m, min(d, calendar.monthrange(y, m)[1]))      # 31 號在小月就是月底


def _next(at, every, first):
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
    w = "半夜" if h < 5 else "早上" if h < 11 else "中午" if h < 13 else "下午" if h < 18 else "晚上"
    return f"{w} {h if h <= 12 else h - 12} 點" .replace("半夜 0 點", "半夜 12 點") + (f" {t.minute} 分" if t.minute else "")


def tell(r, today=None) -> str:
    """說清楚設成什麼，讓他一聽就知道對不對。"""
    at = r["at"] if isinstance(r["at"], dt.datetime) else dt.datetime.strptime(r["at"], F)
    when = {"day": "每天", "work": "週一到週五", "week": f"每週{WEEK[at.weekday()]}", "month": f"每個月 {r['first'] if isinstance(r['first'], int) else at.day} 號", "year": f"每年 {at.month} 月 {at.day} 日"}.get(r["every"]) or nice(at.date(), today) + " "
    return f"{when}{_say(at.time())}"


def add(db, r) -> int:
    """r 是 parse 的結果。一模一樣的不重複設。"""
    at = r["at"].strftime(F)
    old = db.one("SELECT id FROM reminders WHERE state='on' AND at=? AND every=? AND title=?", (at, r["every"], r["title"]))
    return old["id"] if old else db.run("INSERT INTO reminders(at,first,every,title,created) VALUES(?,?,?,?,?)", (at, str(r["first"]), r["every"], r["title"], dt.datetime.now().strftime(F))).lastrowid


def due(db, now=None) -> list[dict]:
    """現在該說的。電腦關著時錯過的也在裡面，late=True；重複的提醒錯過好幾次也只說一次。"""
    now = now or dt.datetime.now()
    out = []
    for r in db.q("SELECT * FROM reminders WHERE state='on' AND (CASE WHEN later<>'' THEN later ELSE at END)<=? ORDER BY at", (now.strftime(F),)):
        at = dt.datetime.strptime(r["later"] or r["at"], F)
        out.append({**dict(r), "late": now - at > dt.timedelta(minutes=5)})
    return out


def seen(db, i, now=None):
    """他按了「知道了」：只有一次的結束，重複的排下一次。"""
    now = now or dt.datetime.now()
    r = db.one("SELECT * FROM reminders WHERE id=?", (i,))
    if not r or r["state"] != "on":
        return
    if not r["every"]:
        db.run("UPDATE reminders SET state='done',later='' WHERE id=?", (i,))
        return
    at = dt.datetime.strptime(r["at"], F)
    while at <= now:
        at = _next(at, r["every"], int(r["first"]))
    db.run("UPDATE reminders SET at=?,later='' WHERE id=?", (at.strftime(F), i))


def snooze(db, i, minutes=10, now=None):
    db.run("UPDATE reminders SET later=? WHERE id=? AND state='on'", (((now or dt.datetime.now()) + dt.timedelta(minutes=minutes)).strftime(F), i))


def off(db, i):
    db.run("UPDATE reminders SET state='off' WHERE id=?", (i,))


def coming(db) -> list:
    return db.q("SELECT * FROM reminders WHERE state='on' ORDER BY at")
