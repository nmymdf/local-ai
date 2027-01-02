"""歲數、民國年、屬什麼、差幾歲、生日還有多久：生日寫在他自己的檔案裡，數字由程式算。"""
import datetime as dt
import re

from . import inside
from .everyday import lunar
from .letters import no_orders
from .think import _cn, nice

_Y = r"(?:(?P<roc>民國)\s*(?P<r>\d{1,3}|[一二三四五六七八九十]{1,4})|(?:西元)?\s*(?P<w>(?:19|20)\d\d))\s*年"
_BORN = re.compile(_Y + r"(?:\s*(?P<m>\d{1,2})\s*月(?:\s*(?P<d>\d{1,2})\s*[日號])?)?\s*(?:出生|生|次)")
_ANIMAL = "鼠牛虎兔龍蛇馬羊猴雞狗豬"
_ME = ("我", "自己", "我自己")


def _year(m):
    return 1911 + int(_cn(m["r"]) or 0) if m["roc"] else int(m["w"])


def _born(text):
    """→（年, 月或 None, 日或 None）"""
    m = _BORN.search(text)
    if not m:
        return None
    y, mo, d = _year(m), int(m["m"]) if m["m"] else None, int(m["d"]) if m["d"] else None
    try:
        dt.date(y, mo or 1, d or 1)
    except ValueError:
        return None
    return y, mo, d


def find(db, who):
    """檔案裡寫的「媽媽 民國 31 年 10 月 12 日生」→（生日, 檔案）。有兩種說法就不猜。"""
    if not inside.ready(db) or len(who) < 2 or not inside._phrase(who):
        return None
    got = {}
    ids = [r["file"] for r in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 200", (inside._phrase(who),))]
    ids += [r["id"] for r in db.q("SELECT id FROM files WHERE locked='' AND kind='文件' AND name LIKE ? LIMIT 50", (f"%{who}%",))]
    for i in dict.fromkeys(ids):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (i,))
        t = no_orders("\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (i,))))[0] if f else ""
        lines = [x for x in t.split("\n") if who in x and _BORN.search(x)]
        if not lines and who in (f["name"] if f else "") and len(_BORN.findall(t)) == 1:
            lines = [t]
        for x in lines:
            if b := _born(x[x.find(who):] if who in x else x):
                got.setdefault(b, dict(f))
    return next(iter(got.items())) if len(got) == 1 else None


def _age(b, today):
    y, m, d = b
    return today.year - y - (1 if m and (today.month, today.day) < (m, d or 1) else 0)


def _say(who, b, today):
    y, m, d = b
    n = _age(b, today)
    if not m:
        return f"{who} {y} 年生，今年滿 {today.year - y} 歲；生日還沒到的話，現在是 {today.year - y - 1} 歲。"
    when = f"{m} 月" + (f" {d} 日" if d else "")
    return f"{who}現在滿 {n} 歲" + (f"，今年 {when}{'滿' if d else '就滿'} {n + 1} 歲。" if (today.month, today.day) < (m, d or 1) else "，今年的生日就是今天，生日快樂。" if d and (today.month, today.day) == (m, d) else "，今年的生日已經過了。")


def _animal(b):
    y, m, d = b
    if m and m < 3:                                            # 過年前出生的算前一年
        if not d:
            return None
        k = lunar(dt.date(y, m, d))
        if not k:
            return None
        y = k[0]
    return _ANIMAL[(y - 4) % 12]


def _in(y, d):
    try:
        return d.replace(year=y)
    except ValueError:
        return dt.date(y, 2, 28)


def hear(db, user, before="", today=None):
    """→（回答, 檔案清單）。檔案裡沒有生日就不答，交給後面。"""
    today = today or dt.date.today()
    s = re.sub(r"[？?。！!呢啊 ]+$|^(請問|那|小管家)[，, ]*", "", user.strip())
    if len(s) > 36:
        return None
    if m := re.fullmatch(r"民國\s*(\d{1,3}|[一二三四五六七八九十]{1,4})\s*年(是|等於|換算)*(西元|公元)?(的)?(幾年|哪一?年|多少)?", s):
        n = int(_cn(m[1]) or 0)
        return (f"民國 {n} 年是西元 {1911 + n} 年。民國年加 1911 就是西元年。", []) if n and re.search(r"幾|哪|多少|西元|公元", s) else None
    if m := re.fullmatch(r"(?:西元|公元)?\s*((?:19|20)\d\d)\s*年(是|等於|換算)*民國(的)?(幾年|哪一?年|多少)", s):
        return (f"西元 {m[1]} 年是民國 {int(m[1]) - 1911} 年。", []) if int(m[1]) > 1911 else None
    if m := re.search(r"^(?P<who>[\u4e00-\u9fff]{0,4}?)(?:是|在)?\s*" + _Y + r"(?:\s*(?P<m>\d{1,2})\s*月(?:\s*(?P<d>\d{1,2})\s*[日號])?)?\s*(?:出生|生|次)的?[，,、 ]*(?P<q>.*)$", s):
        b = (_year(m), int(m["m"]) if m["m"] else None, int(m["d"]) if m["d"] else None)
        who = {"我": "你"}.get(m["who"], m["who"])
        if b[0] > today.year:
            return None
        if re.search(r"屬什麼|生肖", m["q"]):
            a = _animal(b)
            return (f"屬{a}。" + ("\n一月、二月初出生的，要看那年過年是哪一天，跟我說幾月幾號最準。" if not b[1] else ""), []) if a else None
        return (_say(who, b, today), []) if re.search(r"幾歲|多大", m["q"]) else None
    if re.search(r"提醒|寫|記|照片|拍|時候|那年|幾歲(可以|就|才|以上|開始|要)", s):
        return None
    if m := re.fullmatch(r"(?P<a>[\u4e00-\u9fff]{2,4}?)(?:跟|和|與)(?P<b>[\u4e00-\u9fff]{2,4}?)(?:年紀|歲數)?(?:差|相差)(?:了)?(?:幾歲|多少歲|多少)", s):
        x, y = find(db, m["a"]), find(db, m["b"])
        if not x or not y:
            return None
        p, q = sorted([(x[0], m["a"]), (y[0], m["b"])], key=lambda v: (v[0][0], v[0][1] or 0, v[0][2] or 0))
        n = q[0][0] - p[0][0]
        return f"差 {n} 歲（照出生的年份算），{p[1]}比較大。\n{p[1]} {p[0][0]} 年生，{q[1]} {q[0][0]} 年生。", list({f["id"]: f for f in (x[1], y[1])}.values())
    if k := re.fullmatch(r"(?P<w>[\u4e00-\u9fff]{2,5}?)的?生日(是|在)?(哪一?天|什麼時候|幾月幾[號日]|幾[號日]|何時|還有(多久|幾天))", s):      # 行事曆上記過的
        if (r := db.q("SELECT DISTINCT day FROM events WHERE title=?", (f"{k['w']}生日",))) and len({x["day"][5:] for x in r}) == 1:
            d = dt.date.fromisoformat(max(x["day"] for x in r))
            d = d if d >= today else next((x for y in (today.year, today.year + 1) if (x := _in(y, d)) >= today))
            return f"{k['w']}的生日是 {nice(d, today)}" + (f"，還有 {(d - today).days} 天。" if d > today else "，就是今天。") + "行事曆上記的。", []
    m = re.fullmatch(r"(?P<w>[\u4e00-\u9fff]{1,5}?)(?:的)?(?P<q>(今年|現在|到底)*(是)?(幾歲|多大|多大年紀)了?|(是)?(屬什麼|什麼生肖|生肖是?什麼)的?|(的)?生日(還有|還要)?(多久|幾天)(才到|到)?)", s)
    if not m:
        return None
    w = m["w"]
    if w in ("牠", "他", "她", "它") and (k := re.match(r"(?P<w>[\u4e00-\u9fff]{2,4}?)(?:的|今年|現在|幾歲|屬|生日|什麼)", before)):
        w = k["w"]
    if w in _ME or not (got := find(db, re.sub(r"^我(家|們家)?的?(?=..)", "", w))):
        return None
    w = re.sub(r"^我(家|們家)?的?(?=..)", "", w)
    b, f = got
    if "屬" in m["q"] or "生肖" in m["q"]:
        a = _animal(b)
        return (f"{w}屬{a}，{b[0]} 年生的。", [f]) if a else None
    if "生日" in m["q"]:
        if not b[1] or not b[2]:
            return None
        try:
            d = dt.date(today.year, b[1], b[2])
            d = d if d >= today else dt.date(today.year + 1, b[1], b[2])
        except ValueError:
            return None
        return (f"{w}的生日是 {nice(d, today)}，" + (f"還有 {(d - today).days} 天，那天滿 {d.year - b[0]} 歲。要提醒的話，跟我說「提前一個禮拜提醒我」。" if d > today else f"就是今天，滿 {d.year - b[0]} 歲。"), [f])
    return _say(w, b, today), [f]
