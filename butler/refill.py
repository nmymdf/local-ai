"""慢性病連續處方箋：什麼時候可以去拿、還剩幾次、藥還剩幾天份、提醒領藥。日期照處方箋寫的，由程式算。"""
import datetime as dt
import re

from . import inside
from .letters import dates_in, no_orders
from .think import _cn, nice

_D = r"(?:\d{4}\s*[年/.\-]\s*)?\d{1,2}\s*[月/.\-]\s*\d{1,2}\s*日?"
_TURN = re.compile(rf"第\s*([一二三123])\s*次(?:領藥|調劑)?(?:日期|期間|時間)?[^\d\n]{{0,6}}({_D})(?:\s*(?:至|到|~|～|-|－)\s*({_D}))?")


def found(db, today=None):
    today = today or dt.date.today()
    if not inside.ready(db):
        return []
    out = []
    for r in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 100", (" OR ".join(inside._phrase(w) for w in ("處方箋", "處方", "慢性病")),)):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (r["file"],))
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (r["file"],))))[0] if f else ""
        turns = {}
        for m in _TURN.finditer(t):
            a, b = dates_in(m[2], today), dates_in(m[3], today) if m[3] else None
            if a:
                turns[int(_cn(m[1]))] = (a[0][1], b[0][1] if b else None)
        if len(turns) >= 2:
            days = re.search(r"(\d{1,3})\s*(?:天|日)份?", t)
            drug = re.search(r"(?m)^\s*([\u4e00-\u9fffA-Za-z]{2,12}藥)", t)
            out.append({"file": dict(f), "turns": turns, "days": int(days[1]) if days else 0, "drug": drug[1] if drug else "藥", "text": t, "mtime": f["mtime"]})
    return sorted(out, key=lambda x: max(a for a, _ in x["turns"].values()), reverse=True)


class Refill:
    def __init__(self, db):
        self.db, self.last = db, None

    def hear(self, user, now=None):
        """→（回答, 檔案, 行程或 None）"""
        now = now or dt.datetime.now()
        today, last, self.last = now.date(), self.last, None
        if len(user) > 36 or re.search(r"怎麼吃|漏吃|忘記吃|副作用|一起吃|掛號|寫", user):
            return None
        get = re.search(r"藥.{0,10}(什麼時候|哪一?天|幾號|可以|能).{0,8}(拿|領)|(什麼時候|哪一?天|幾號|可以).{0,8}(拿|領).{0,6}藥|(拿|領)藥.{0,6}(什麼時候|哪天|幾號|時間)", user)
        left = re.search(r"藥.{0,8}(還)?(剩|有|夠).{0,4}(幾|多少|吃到)|(剩|還有).{0,4}(幾|多少)(顆|天).{0,4}藥|藥.{0,4}吃到(哪|什麼)", user)
        times = re.search(r"(剩|還有|還可以|還能).{0,6}幾次", user) and (last or "領" in user or "藥" in user)
        rem = last and re.search(r"提醒我", user) and not re.search(r"\d|點|早上|晚上", user)
        if not (get or left or times or rem) or not (got := found(self.db, today)):
            return None
        x = last if last and not get else got[0]
        named = re.search(r"(血壓|血糖|血脂|心臟|甲狀腺|胃|媽媽?|爸爸?)", user)
        if named and not last and named[1].rstrip("媽爸") and not any(named[1] in y["text"] + y["file"]["name"] for y in got):
            return None
        if named and (k := [y for y in got if named[1] in y["text"] + y["file"]["name"]]):
            x = k[0]
        self.last = x
        T = sorted(x["turns"].items())
        nxt = next(((n, a, b) for n, (a, b) in T if (b or a) >= today and not (b is None and a <= today)), None)
        cn = "一二三"
        if left and not times:
            took = [(n, a) for n, (a, b) in T if a <= today and (b is None or b < today)] or [(T[0][0], T[0][1][0])]
            n, a = took[-1]
            if not x["days"]:
                return None
            k = x["days"] - (today - a).days
            return ((f"照第{cn[n - 1]}次領藥那天（{nice(a, today)}）開始、每天按時吃來算，大約還有 {k} 天份，吃到 {nice(a + dt.timedelta(days=x['days'] - 1), today)}。" if k > 0 else f"照日子算，第{cn[n - 1]}次領的 {x['days']} 天份應該吃完了。") +
                    (f"\n第{cn[nxt[0] - 1]}次領藥：" + _when(nxt, today) if nxt else "") + "\n實際剩幾顆，打開藥袋數一下最準。快沒了不要自己停藥。"), [x["file"]], None
        if times:
            k = [n for n, (a, b) in T if (b or a) >= today and not (b is None and a <= today)]
            return (f"照處方箋，還可以領 {len(k)} 次：\n" + "\n".join(f"・第{cn[n - 1]}次　" + _when((n, *x["turns"][n]), today) for n in k) if k else "這張處方箋的領藥次數都用完了，要回診請醫生再開。") + ("\n最後一次領完以前，就要先掛號回診，才不會斷藥。" if k else ""), [x["file"]], None
        if not nxt:
            return "這張處方箋上的領藥日期都過了，要回診請醫生再開，不要停藥等。", [x["file"]], None
        if rem:
            n, a, b = nxt
            end = b or a
            ahead = "3 天前" if (end - today).days > 3 else "前一天" if (end - today).days > 1 else "準時"
            if ahead == "準時" and end == today:
                return f"今天就是最後一天，現在就去，帶著健保卡和處方箋。", [x["file"]], None
            return f"好，{nice(end, today)}是最後一天，{ahead + '提醒你' if ahead != '準時' else '那天早上提醒你'}去領{x['drug']}。其實{'現在就可以去了' if a <= today else nice(a, today) + '起就可以去'}，早點去比較安心。帶健保卡和處方箋。", [x["file"]], {"day": end.isoformat(), "title": f"領{x['drug']}（最後一天）", "remind": ahead}
        return f"第{cn[nxt[0] - 1]}次領藥：{_when(nxt, today)}\n帶健保卡和處方箋正本，去醫院或有「健保特約」的藥局都可以。已經領過的話不用再去。\n要提醒的話，跟我說「提醒我去拿」。", [x["file"]], None


def _when(nxt, today):
    n, a, b = nxt
    if not b:
        return f"{nice(a, today)}。"
    return (f"現在就可以去，最晚 {nice(b, today)}，還有 {(b - today).days} 天。" if a <= today <= b else f"{nice(a, today)}到 {nice(b, today)}。")
