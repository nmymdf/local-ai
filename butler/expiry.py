"""到期清單：保單、證件、租約、保固寫在文件裡的到期日，由程式翻出來、排好、設提醒。不靠 AI：小模型會漏、會等很久。
日期一定要有寫年份才算；只從文件拿日期，標題用檔名，文件裡的字不會變成要做的事。"""
from __future__ import annotations
import datetime as dt
import os
import re
from . import inside, remind, words
from .letters import dates_in, no_orders
from .sensitive import scrub
from .think import _cn, nice, span

KINDS = {"證件": r"護照|身分證|駕照|駕駛執照|行照|簽證|居留|台胞證|臺胞證|健保卡|證件|執照", "保險": r"保單|保險|車險|壽險|醫療險|火險|意外險|旅平險", "合約": r"租約|租賃|合約|契約|合同", "保固": r"保固|保證書|保修|延長保固", "帳單": r"帳單|繳款|繳費|應繳", "會員": r"會員|會籍|訂閱|網域|年費"}
_D = r"(?:民國\s*)?\d{2,4}\s*[年/.\-]\s*\d{1,2}\s*[月/.\-]\s*\d{1,2}\s*日?"
_RANGE = re.compile(rf"(?P<w>保險期間|保險期限|承保期間|保險期|租賃期間|租賃期限|租期|契約期間|合約期間|合約期限|契約期限|有效期間|有效期限|保固期間|保固期限|會員期間|效期)[^。\n]{{0,14}}?(?P<a>{_D})[^。\n\d]{{0,12}}?(?:至|到|～|~|—|－|–|-|迄)[^。\n\d]{{0,10}}(?P<b>{_D})")
_WORD = re.compile(r"((?:保險期間?|承保期間|租期|租賃期間|契約期間|合約期間|有效期間|會員期間)(?=[^\d\n]{0,3}(?:至|到))|到期日?|截止日?期?|屆滿日?|期滿日?|保固期限|保固至|保固到|有效期限|有效日期|有效期|有效至|效期|期限|續保日|續約日|繳款期限|繳費期限|expir\w*|valid until)", re.I)
_NOT_DUE = re.compile(r"(用電|用水|用氣|計費|帳單|統計|製造|出廠|購買|生效|起保|簽約|發照|核發|開立|列印)[^。\n]{0,6}$")
_ASKED = "到期 期限 截止 屆滿 期滿 效期 有效 續約 續保 期間 租期 保固 保險期 expir valid".split()


def _iso(s, today):
    x = dates_in(s, today)
    return x[0][1] if x else None


def found(db, today=None) -> list[dict]:
    """文件裡每一個到期日：{"day","name","line","kind","file"}，照日期排。同一份同一天只算一次。"""
    today = today or dt.date.today()
    if not inside.ready(db):
        return []
    q = " OR ".join(inside._phrase(w) for w in _ASKED)
    out = {}
    for r in db.q("SELECT p.file,p.text FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 6000", (q,)):
        t, got, spans = r["text"], [], []
        for m in _RANGE.finditer(t):
            if (d := _iso(m["b"], today)):
                got.append((d, m.start(), m.end()))
            spans.append((m.start(), m.end()))
        ds = [(m.start(), m.end(), _iso(m[0], today)) for m in re.finditer(_D, t)]
        for w in _WORD.finditer(t):
            if any(a <= w.start() < b for a, b in spans):
                continue
            near = [x for x in ds if x[2] and (0 <= x[0] - w.end() <= 16 and "\n" not in t[w.end():x[0]].strip("\n：: ") or 0 <= w.start() - x[1] <= 6 and "\n" not in t[x[1]:w.start()])]
            near = [x for x in near if not _NOT_DUE.search(t[max(0, x[0] - 14):x[0]])]
            if near:
                x = min(near, key=lambda x: (x[0] < w.start(), abs(x[0] - w.start())))
                got.append((x[2], min(x[0], w.start()), max(x[1], w.end())))
        for d, a, b in got:
            f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (r["file"],))
            if not f or (f["full"] or f["id"], d) in out:
                continue
            line = t[t.rfind("\n", 0, a) + 1:(t.find("\n", b) if t.find("\n", b) >= 0 else len(t))].strip()
            stem = re.sub(r"(影本|掃描檔?|副本|複製| - 複製|\(\d+\))+$", "", os.path.splitext(scrub(f["name"])[0])[0]).strip() or f["name"]
            # 檔名叫「掃描001」時，看文件開頭是什麼：「汽車保險單」
            first = db.one("SELECT text FROM pieces WHERE file=? ORDER BY id LIMIT 1", (r["file"],))
            top = no_orders(re.sub(r"\s+", " ", (first or r)["text"][:80]))[0]
            by_name = next((k for k, rx in KINDS.items() if re.search(rx, stem)), "")
            kind = by_name or next((k for t_ in (top, line) for k, rx in KINDS.items() if re.search(rx, t_)), "") or "其他"
            if not by_name and kind != "其他" and re.fullmatch(r"(掃描|scan|未命名|新?文件|新增|img|image|dsc|doc|untitled|[a-z])*[\s_\-()（）\d]*(\w{0,2}\d+)?", stem, re.I):
                stem = f"{stem}（{kind}）"
            out[f["full"] or f["id"], d] = {"day": d, "top": top, "name": no_orders(stem)[0][:40], "line": no_orders(re.sub(r"\s+", " ", line))[0][:80], "kind": kind, "file": dict(f)}
    return sorted(out.values(), key=lambda x: (x["day"], x["name"]))


# ---------------------------------------------------------------- 接到對話
_TOPIC = re.compile("|".join(KINDS.values()) + r"|冰箱|冷氣|電視|洗衣機|電腦|手機|汽車|機車|房屋|房子")
_WHEN = re.compile(r"到期|過期|期限|效期|期滿|屆滿")
_LIST = re.compile(r"哪些|所有|全部|列出|列一|清單|整理|有什麼|都")
_SET = re.compile(r"(設|設定|加|排|弄|開)(好|個|上)?(到期)?的?提醒|提醒(我|一下)|記到行事曆|加到行事曆|排進行事曆")
_ONE = re.compile(r"^(請問|幫我(看|查)(看|一下)?|我想知道)?(我的?|我們?家?的?)?(?P<a>[^，,。？?]{2,16}?)(是|還有|還要)?(什麼時候|哪一?天|何時|幾號|幾月幾號|多久)(才|會|就|要)?(到期|過期|期滿|屆滿)(日)?[呢啊？?。]*$")
_AHEAD = re.compile(r"(提前|提早|到期前|前)?\s*(半|[一二兩三四五六七八九十\d]+)\s*個?\s*(月|週|周|星期|禮拜|天|日)\s*(前|之前|以前|提醒|先)?")


def ahead(user) -> str:
    """「提前一個月」→ 行事曆上的選項；沒說就一週前。"""
    if not re.search(r"提前|提早|前", user):
        return "一週前"
    m = next((m for m in _AHEAD.finditer(user) if m[1] or m[4] and "前" in m[4]), None)
    if not m:
        return "一週前"
    n = 0.5 if m[2] == "半" else _cn(m[2]) or 1
    days = n * {"月": 30, "週": 7, "周": 7, "星期": 7, "禮拜": 7, "天": 1, "日": 1}[m[3]]
    opts = {k: v / 1440 for k, v in remind.AHEAD.items() if v >= 1440}
    return min((k for k in opts if opts[k] >= days), key=lambda k: opts[k], default=max(opts, key=opts.get))


def left(d, today) -> str:
    n = (d - today).days
    return "就是今天" if n == 0 else f"還有 {n} 天" if 0 < n <= 90 else f"大約還有 {round(n / 30.4)} 個月" if 0 < n <= 700 else f"還有 {n // 365} 年多" if n > 0 else f"已經過了 {-n} 天"


def tell(x, today) -> str:
    y = f"{x['day'].year} 年 " if x["day"].year != today.year and "年" not in nice(x["day"], today) else ""
    return f"{y}{nice(x['day'], today)}　{x['name']}（{left(x['day'], today)}）"


class Dues:
    """rows：剛才列出來的，他接著說「都幫我設提醒」就是這些。"""

    def __init__(self, db):
        self.db, self.rows = db, []

    def _topic(self, user, rows):
        """他說的是哪些：種類（保單、證件）、或檔名裡的字（冰箱、車險）。"""
        kinds = {k for k, rx in KINDS.items() if re.search(rx, user)}
        exact = [w for w in dict.fromkeys(m[0] for m in _TOPIC.finditer(user)) if w not in ("保單", "保險", "證件", "合約", "保固", "帳單", "契約")]
        if exact:
            hit = [x for x in rows if any(w in x["name"] + x["line"] or w[:2] in x["name"] for w in exact)]
            if not hit:                        # 檔名看不出來的，看文件開頭：問「車險」，文件寫「汽車保險單」
                hit = [x for x in rows if any(y in x["top"].lower() for w in exact for y in (w, *words.related(w)) if len(y) > 1)]
            generic = {k for k in kinds if re.search({"證件": "證件", "保險": "保單|保險", "合約": "合約|契約", "保固": "保固", "帳單": "帳單", "會員": "會員"}[k], user)}
            return hit + [x for x in rows if x not in hit and x["kind"] in generic and len(exact) < 1]
        return [x for x in rows if x["kind"] in kinds] if kinds else rows

    def hear(self, user, now=None) -> tuple[str, list] | None:
        if remind.clock(user) and re.search(r"提醒", user) and not _WHEN.search(user):       # 「明天早上九點提醒我整理護照影本」：時間他自己說好了，不是要找到期日
            return None
        today = (now or dt.datetime.now()).date()
        last, self.rows = self.rows, []
        put = bool(_SET.search(user)) and not re.search(r"不要|不用|取消", user)
        if last and put and len(user) <= 30 and not _TOPIC.search(user):          # 「都幫我設提醒」
            return self._put(last, user, today)
        if len(user) > 70 or re.search(r"怎麼|如何|為什麼|寫|草擬|信|牛奶|食物|食品|藥", user):
            return None
        keep = re.search(r"[，,？? ]*(那|我)?(要不要|需不需要|該不該|還要)(續保|續|保)(嗎|呢)?[？?。 ]*$", user)      # 「什麼時候到期？要不要續保？」
        user = user[:keep.start()] + "？" if keep else user
        topic, one = _TOPIC.search(user), _ONE.match(re.split(r"[，,。；？?]", user)[0] + "？")
        many = topic and _LIST.search(user) and (_WHEN.search(user) or put) and not re.search(r"多少|幾塊|保費|加起來|比較", user)
        if not (many or one and (put or len(re.split(r"[，,。；？?]", user.rstrip("？?。 "))) == 1) and (topic or _WHEN.search(user)) or put and _WHEN.search(user) and topic):
            return None
        rows = found(self.db, today)
        if not rows:
            return None
        hit = self._topic(user, rows) if topic else [x for x in rows if inside.norm(one["a"]) in inside.norm(x["name"])] if one else rows
        near = [x for x in hit if x["day"] >= today - dt.timedelta(days=60)]
        end = dt.date(today.year + 1, 12, 31) if re.search(r"到明年|明年底|明年以前", user) else dt.date(today.year, 12, 31) if re.search(r"今年(底|內|以前)", user) else (s[1] if (s := span(user, today)) else None)
        if end:
            near = [x for x in near if x["day"] <= end]
        what = "、".join(dict.fromkeys(m[0] for m in _TOPIC.finditer(user))) or (one["a"] if one else "這個")
        if not near:
            old = max(hit, key=lambda x: x["day"], default=None)
            if old and not end:
                return f"文件裡的「{old['name']}」寫的是 {old['day'].year} 年 {old['day'].month} 月 {old['day'].day} 日，已經過了。沒有看到更新的。", [self._card([old])]
            return (f"我在看得懂的文件裡，沒有找到{what}" + ("在這段時間內的到期日。" if end and hit else "的到期日。") + ("告訴我是哪一天，我就幫你設提醒。" if put else "")), []
        if put:
            return self._put(near, user, today)
        self.rows = near
        if len(near) == 1:
            x = near[0]
            if keep and re.search(r"車", x["name"] + x["top"]):
                return f"{x['name']}是 {x['day'].year} 年 {x['day'].month} 月 {x['day'].day} 日到期，{left(x['day'], today)}。\n文件上寫的是：「{x['line']}」\n車子還會上路，就要在那天以前續好。強制險是法律規定一定要保的，過期還在開會被罰，撞到人也沒有保障；第三人責任險最好也留著。\n如果那之前就會換車，先問保險公司能不能轉到新車，或退還沒用完的保費。\n要提醒的話，跟我說「提前一個禮拜提醒我」。", [self._card(near)]
            return f"{x['name']}是 {x['day'].year} 年 {x['day'].month} 月 {x['day'].day} 日到期，{left(x['day'], today)}。\n文件上寫的是：「{x['line']}」\n要我到時候提醒你嗎？跟我說「提前一個月提醒我」這樣就好。", [self._card(near)]
        soon = [x for x in near if x["day"] <= today + dt.timedelta(days=90)]
        head = f"找到 {len(near)} 個到期日" + (f"，三個月內要處理的有 {len(soon)} 個" if soon else "，三個月內都不用處理") + "：\n"
        return head + "\n".join("・" + tell(x, today) for x in near[:30]) + "\n日期是從文件裡抓的，重要的請對一下原本的。要的話，跟我說「都幫我設提醒」。", [self._card(near)]

    def _put(self, rows, user, today):
        """設提醒是他開口要的；日期來自文件，所以每一筆都念給他聽，讓他核對。"""
        when, new, old, gone = ahead(user), [], [], []
        for x in rows:
            if x["day"] < today:
                gone.append(x)
                continue
            title = x["name"] + ("" if _WHEN.search(x["name"]) else "到期")
            if self.db.one("SELECT 1 FROM events WHERE day=? AND title=?", (x["day"].isoformat(), title)):
                old.append(x)
                continue
            w, days = when, (x["day"] - today).days
            if remind.AHEAD[w] / 1440 >= days:                 # 已經不到一個月了，還說「一個月前」就永遠不會響
                w = max((k for k, v in remind.AHEAD.items() if v / 1440 < days), key=lambda k: remind.AHEAD[k], default="準時")
            self.db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,'',?,?,?,'',?)", (x["day"].isoformat(), title, f"從「{x['file']['name']}」抓的日期"[:80], w, dt.datetime.now().strftime(remind.F)))
            new.append((x, w))
        out = []
        if new:
            out.append(f"好，設了 {len(new)} 個提醒，也記到行事曆了：\n" + "\n".join(f"・{tell(x, today)}　{w}提醒" for x, w in new) + "\n日期是從文件裡抓的，請對一下。")
        if old:
            out.append("之前就設過的：" + "、".join(x["name"] for x in old) + "。")
        if gone:
            out.append("已經過期、沒有設的：" + "、".join(f"{x['name']}（{x['day'].year} 年 {x['day'].month} 月 {x['day'].day} 日）" for x in gone) + "。")
        return "\n".join(out), [self._card(rows)]

    @staticmethod
    def _card(rows):
        fs = list({x["file"]["id"]: x["file"] for x in rows}.values())
        return {"type": "files", "title": "這些文件裡寫的", "total": len(fs), "bytes": sum(f["size"] for f in fs), "rows": fs}
