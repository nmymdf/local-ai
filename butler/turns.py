"""輪流照顧、值班表：「這禮拜我哪幾天要顧媽媽」「星期四我有事，跟誰換好」「幫我寫給大姊，問她能不能換」。"""
import datetime as dt
import os
import re

from . import inside
from .letters import dates_in, no_orders
from .think import nice, span

_LINE = re.compile(r"^\s*((?:\d{4}\s*[年/.\-]\s*)?\d{1,2}\s*[月/.\-]\s*\d{1,2}\s*日?)\s*(?:[（(][^)）]{1,4}[)）])?\s*[:：]?\s*([\u4e00-\u9fffA-Za-z]{1,6})\s*$")


def found(db, today) -> list:
    """每一張輪值表：（檔案, {日期: 誰}）。"""
    if not inside.ready(db):
        return []
    q, out = " OR ".join(inside._phrase(w) for w in ("輪值", "值班", "輪流", "排班", "照顧")), []
    for r in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 200", (q,)):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (r["file"],))
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 8", (r["file"],))))[0] if f else ""
        rows = {d[0][1]: m[2] for x in t.split("\n") if (m := _LINE.match(x)) and (d := dates_in(m[1], today))}
        if len(rows) >= 3 and len(set(rows.values())) >= 2 and max(rows) >= today:
            out.append((dict(f), rows))
    return out


class Turns:
    def __init__(self, db):
        self.db, self.swap = db, None

    def hear(self, user, today=None):
        today = today or dt.date.today()
        swap, self.swap = self.swap, None
        if len(user) > 44:
            return None
        if swap and (m := re.search(r"(?:寫|傳|問|跟|給|找)(?:一?[段個則封])?(?:話|訊息)?(?:給|問|跟)?(" + "|".join(map(re.escape, swap["who"])) + r")", user)) and re.search(r"寫|傳|訊息|問", user) and re.search(r"換|寫|傳", user):
            w = m[1]
            d = swap["who"][w]
            rest = [x for x in swap["who"] if x != w]
            self.swap = swap
            return (f"這樣寫好嗎？\n\n{w}，{_d(swap['day'])}輪到我{swap['job']}，可是那天我有事。可以跟你 {_d(d)}換嗎？" + (f"不方便的話跟我說一聲，我再問{rest[0]}。" if rest else "不方便的話跟我說一聲，我再想辦法。") +
                    "謝謝！\n\n（這是草稿，我不會寄。講好了以後，輪值表要自己改一下。）"), []
        mine = re.search(r"我(是|要)?.{0,4}(哪幾天|哪一?天|什麼時候|幾號|幾天).{0,8}(顧|照顧|輪|值班|當班)|(什麼時候|哪幾天|哪一?天|下次).{0,4}(輪到|換)我|輪到我.{0,4}(哪|什麼時候|幾)", user)
        who = re.search(r"(今天|明天|後天|(下下|下|這)?個?(週|周|星期|禮拜)[一二三四五六日天]).{0,4}(輪到誰|誰(顧|照顧|值班|輪))", user)
        trade = re.search(r"(跟|找|和)誰(換|調)|(誰可以|能不能|可不可以).{0,4}(換|調)班?", user)
        if not (mine or who or trade) or len(got := found(self.db, today)) != 1:
            return None
        f, rows = got[0]
        job = "顧" + m[1] if (m := re.search(r"(媽媽?|爸爸?|阿公|阿嬤|爺爺|奶奶|外公|外婆)", user + os.path.splitext(f["name"])[0])) else "值班"
        s = span(user, today)
        if not s or s[0] == s[1] < today:
            if got := dates_in(user, today):
                s = (got[0][1], got[0][1], "")
            elif m := re.search(r"(週|周|星期|禮拜)([一二三四五六日天])", user):         # 只說「星期四」：最近的那一個
                d = today + dt.timedelta(days=("一二三四五六日".index(m[2].replace("天", "日")) - today.weekday()) % 7)
                s = (d, d, m[0])
        if mine:
            a, b = (max(s[0], today), s[1]) if s else (today, max(rows))
            ds = [d for d, w in sorted(rows.items()) if w in ("我", "自己") and a <= d <= b]
            late = [d for d, w in sorted(rows.items()) if w in ("我", "自己") and d > b][:2]
            say = (f"{s[2] if s else '接下來'}你要{job} {len(ds)} 天：" + "、".join(nice(d, today) for d in ds) + "。") if ds else f"{s[2] if s else '接下來'}沒有輪到你。"
            return say + ("\n再來是 " + "、".join(nice(d, today) for d in late) + "。" if late else "") + f"\n照「{f['name']}」寫的。", [f]
        if not s or s[0] != s[1]:
            return None
        d, w = s[0], rows.get(s[0])
        if not w:
            return f"{nice(d, today)}輪值表上沒有排人。", [f]
        if who:
            return f"{nice(d, today)}輪到{'你' if w == '我' else w}。", [f]
        if w != "我":
            return f"{nice(d, today)}輪到{w}，不是你，不用換。", [f]
        near = {}
        for x, n in sorted(rows.items(), key=lambda r: (abs((r[0] - d).days), r[0])):
            if n != "我" and x >= today and x != d:
                near.setdefault(n, x)
        if not near:
            return f"{nice(d, today)}是輪到你，可是表上沒有別人可以換的日子。", [f]
        self.swap = {"day": d, "who": near, "job": job}
        first = next(iter(near))
        note = re.search(r"[^\n]*(請假|換班|調班)[^\n]*", no_orders("\n".join(r["text"] for r in self.db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 8", (f["id"],))))[0])
        return (f"{nice(d, today)}是輪到你。最好換的是前後兩天的人：\n" + "\n".join(f"・{n}：{nice(x, today)}，換成那天你去" for n, x in near.items()) + (f"\n表上寫：「{note[0].strip()}」。" if note else "") +
                f"\n要我寫給誰？例如「幫我寫給{first}，問能不能換」。"), [f]


def _d(d):
    return f"{d.month} 月 {d.day} 日（週{'一二三四五六日'[d.weekday()]}）"
