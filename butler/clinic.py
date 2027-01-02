"""看病那一天：掛號單上的日子、號碼、診間，抽血前幾點開始不能吃，同一天看兩科怎麼排。都照單子算，不經過 AI。"""
import datetime as dt
import re

from . import inside, remind
from .letters import no_orders
from .remind import nice, _say
from .sensitive import scrub

_D = r"(20\d\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?"
_KIN = ("媽媽", "爸爸", "母親", "父親", "太太", "先生", "老婆", "老公", "兒子", "女兒", "孫子", "孫女", "阿公", "阿嬤", "爺爺", "奶奶", "外公", "外婆")
_DEPT = re.compile(r"[\u4e00-\u9fff]{1,5}?科(?!技|學|目)")
_EAT = re.compile(r"(?:前|之前)\s*(\d{1,2})\s*(?:個)?\s*小時[^。\n]{0,6}(?:不要|不可以?|不能|請勿|勿|禁止|禁)\s*(?:再)?(?:吃|進食|喝|飲食|食)[^，,。；\n]{0,8}|空腹\s*(\d{1,2})\s*(?:個)?\s*小時(?:以上)?")


def _time(s, day):
    """（幾點, 上午還是下午）；只寫上午就沒有幾點。"""
    c = remind.clock(s)
    part = re.search(r"上午|早上|下午|晚上|中午", s)
    return (dt.datetime.combine(day, dt.time(c[0], c[1])) if c else None), part[0] if part else ""


def visits(db, today=None) -> list[dict]:
    """還沒到的每一張掛號單、預約單。"""
    today, out = today or dt.date.today(), []
    if not inside.ready(db):
        return out
    for f in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 300", (f'{inside._phrase("掛號")} OR {inside._phrase("看診")} OR {inside._phrase("門診")}',)):
        row = db.one("SELECT * FROM files WHERE id=? AND locked=''", (f["file"],))
        if not row:
            continue
        t = scrub(no_orders("\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 4", (f["file"],))))[0])[0]
        lines = [x.strip(" ・-*") for x in t.splitlines() if x.strip()]
        at = next((x for x in lines if re.search(r"(看診|就診|門診|預約|掛號)(日期?|時間|時段)", x) and re.search(_D, x)), "")
        if not at or re.search(r"收據|費用明細|證明", t[:40]):
            continue
        m = re.search(_D, at)
        try:
            day = dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            continue
        if day < today:
            continue
        time, part = _time(at[m.end():], day)
        v = {"file": dict(row), "day": day, "time": time, "part": part, "text": t, "lines": lines, "blood": None, "fast": None, "bring": "", "care": []}
        d = next((_DEPT.search(re.sub(r"[\u4e00-\u9fff]{2,10}(醫院|診所|醫學中心)", " ", x)) for x in lines if _DEPT.search(x)), None)
        v["dept"] = d[0] if d else ""
        v["place"] = (re.search(r"[\u4e00-\u9fff]{2,10}(?:醫院|診所|醫學中心)", t) or [""])[0]
        v["doctor"] = (re.search(r"[\u4e00-\u9fff]{1,2}(?:醫師|醫生)", t) or [""])[0]
        v["no"] = (re.search(r"(?:看診|掛號|就診)?(?:號碼|序號|號次)\s*[:：]?\s*(\d{1,3})\s*號?", t) or ["", ""])[1]
        v["room"] = (re.search(r"\d+\s*樓[^\n，,。]{0,12}|診間\s*[:：]?\s*([^\n，,。]{1,12})", t) or [""])[0]
        v["who"] = next((w for w in _KIN if w in row["path"] + "\n" + t), "")
        for x in lines:
            if re.search(r"抽血|檢查|報到|超音波|採檢", x) and x != at and (b := re.search(_D, x)):
                v["blood"] = (_time(x[b.end():], dt.date(int(b[1]), int(b[2]), int(b[3])))[0], re.search(r"抽血|檢查|報到|超音波|採檢", x)[0])
            if k := _EAT.search(x):
                v["fast"] = (int(k[1] or k[2]), "可以喝白開水" if re.search(r"可以?喝(白開|開)?水", x) else "")
            if re.search(r"(攜帶|帶著?|準備)", x):
                v["bring"] = re.sub(r"^.*?(請)?(記得)?(攜帶|帶著?|準備)[:： ]*", "", x).strip("。")
            if re.search(r"不要|不可|請勿|避免|看不清楚|散瞳", x) and not _EAT.search(x):
                v["care"].append(x.rstrip("。"))
        out.append(v)
    return sorted(out, key=lambda v: (v["day"], v["time"] or dt.datetime.combine(v["day"], dt.time(8 if re.search("上午|早", v["part"]) else 12 if v["part"] == "中午" else 13 if v["part"] == "下午" else 18))))


def _stop_eating(v):
    """最晚幾點開始不能吃。抽血幾點沒寫，就用看診的時間；都沒有就不算。"""
    base = v["blood"] and v["blood"][0] or v["time"]
    return base - dt.timedelta(hours=v["fast"][0]) if v["fast"] and base else None


def _clock(t, today) -> str:
    """半夜 12 點要說是「前一天晚上 12 點」，不然會差一天。"""
    if t.hour == 0 and t.minute == 0:
        return f"{nice(t.date() - dt.timedelta(days=1), today)}晚上 12 點"
    return nice(t.date(), today) + _say(t.time())


def _when(v, today) -> str:
    return nice(v["day"], today) + (_say(v["time"].time()) if v["time"] else v["part"])


def _name(v) -> str:
    return v["who"] * bool(v["who"]) + (v["dept"] or "看診")


def brief(v, today) -> str:
    """一行說完這次看診，給「下週有什麼事」用。"""
    s = _stop_eating(v)
    return ((_say(v["time"].time()) if v["time"] else v["part"]) + f"{_name(v)}看診" + (f"，{v['no']} 號" if v["no"] else "") + (f"，{_say(v['blood'][0].time()).strip()}先{v['blood'][1]}" if v["blood"] and v["blood"][0] else "")
            + (f"（{_clock(s, today)}以後不要吃東西）" if s else "")).strip()


class Clinic:
    def __init__(self, db):
        self.db, self.last = db, []

    def _card(self, vs):
        return [{"type": "files", "title": "照這些單子說的", "total": len(vs), "bytes": sum(v["file"]["size"] for v in vs), "rows": [v["file"] for v in vs]}]

    def _pick(self, t, vs):
        who = next((w for w in _KIN if w in t), "")
        vs = [v for v in vs if v["who"] == who]
        named = [v for v in vs if v["dept"] and (v["dept"] in t or len(v["dept"]) > 2 and (v["dept"][:2] in t or v["dept"][-3:] in t))]
        return named, vs

    def hear(self, t, now=None):
        """（回答, 卡片）；不是在說看病那天，或單子上沒寫，就回 None。"""
        now = now or dt.datetime.now()
        today, last, self.last = now.date(), self.last, []
        if len(t) > 50:
            return None
        sick = re.search(r"看診|看病|看醫[生師]|掛號|門診|回診|抽血|醫院|看[一兩二三]科|[\u4e00-\u9fff]科(?!技|學|目)|心臟|眼睛", t)
        evening = re.fullmatch(r"(好|嗯|那|請)?[，, ]*(請|麻煩)?(幫我)?(在)?(前一天|前一晚|前晚)的?(晚上|傍晚|下午|早上)?(?P<c>.{0,6}?)(再|要|記得)?(提醒我|叫我|跟我說)(一下)?[。！! ]*", t)
        if not sick and not last or not (sick or evening or re.search(r"吃|喝|空腹|開車|幾號|哪裡|帶什麼|順序|幾點", t)):
            return None
        vs = visits(self.db, today)
        if not vs:
            return None
        named, mine = self._pick(t, vs)
        if not sick and last and not next((w for w in _KIN if w in t), ""):          # 剛講媽媽的骨科，接著問「要帶什麼」：還是在講媽媽的
            mine = [v for v in vs if v["file"]["id"] in last]
        use = named or [v for v in mine if last and v["file"]["id"] in last] or mine
        if not use:
            return None
        got = self._eve(use, evening, now, today) if evening and last else self._answer(t, use, mine, bool(named), today)
        if got:
            self.last = [v["file"]["id"] for v in (got[2] if len(got) > 2 else use)]
            return got[0], got[1]
        self.last = last if evening else []
        return None

    def _answer(self, t, use, mine, named, today):
        if re.search(r"(幾點|多久|什麼時候|何時).{0,8}(不能|不要|不可以|別|禁止?|開始).{0,3}(吃|喝|食|空腹)|(不能|不要|不可以).{0,3}(吃|喝).{0,8}(幾點|多久|什麼時候)|空腹|禁食|可以吃(早餐|東西)嗎", t):
            v = next((v for v in use if v["fast"]), None)
            if not v:
                return None
            stop, (b, kind) = _stop_eating(v), v["blood"] or (v["time"], "看診")
            if not stop:
                return f"單子上寫{kind}前 {v['fast'][0]} 小時不要吃東西，可是沒寫幾點{kind}，我算不出來。打電話問一下醫院比較準。", self._card([v]), [v]
            return f"{_clock(stop, today)}以後就不要再吃東西了" + (f"，{v['fast'][1]}" if v["fast"][1] else "") + f"。\n因為 {nice(b.date(), today)}{_say(b.time())}要{kind}，單子上寫要空 {v['fast'][0]} 小時。早餐等{kind}完再吃；平常早上要吃的藥，先問醫院那天要不要照吃。\n要的話，跟我說「前一天晚上提醒我」。", self._card([v]), [v]
        if re.search(r"(帶|準備)(些|點)?(什麼|哪些)|什麼.{0,3}要帶", t) and not re.search(r"順序|排一下", t):
            hit = [v for v in use if v["bring"]]
            if not hit:
                return None
            return "\n".join(f"{_name(v)}（{_when(v, today)}）要帶：{v['bring']}。" for v in hit[:4]) + ("" if any("健保" in v["bring"] for v in hit) else "\n單子上沒特別寫，不過健保卡也要記得帶。"), self._card(hit[:4]), hit[:4]
        if re.search(r"開車|騎車", t):
            hit = [(v, c) for v in use for c in v["care"] if re.search(r"開車|騎車|看不清楚|散瞳", c)]
            if not hit:
                return None
            v, c = hit[0]
            return f"不要自己開車。{_name(v)}的單子上寫「{c}」。\n去的時候就坐車或請家人載，不然看完車子開不回來。回家走路、上下樓梯也要慢一點，最好有人陪。", self._card([v]), [v]
        if re.search(r"順序|流程|安排|排一下|排(好|出)?(行程|時間)|從出門", t):
            days = {}
            for v in use if named else mine:
                days.setdefault(v["day"], []).append(v)
            day = next((d for d, x in days.items() if len(x) > 1), None) if re.search(r"[兩二三]科", t) else min(days)
            return self._plan(days[day], day, today) if day else None
        if re.search(r"什麼時候|哪一?天|何時|幾點|幾號|哪裡|哪邊|幾樓|診間|幾月", t) and (named or re.search(r"看診|看病|看醫|掛號|門診|抽血|下次|醫院", t)):
            if re.search(r"回診|上次|去年|以前", t) and not named:
                return None
            out = []
            for v in use[:4]:
                x = f"{_name(v)}是 {_when(v, today)}" + (f"，看診號碼 {v['no']} 號" if v["no"] else "") + f"，在{v['place']}{' ' if v['room'] else ''}{re.sub(r'^診間[:： ]*', '', v['room'])}".rstrip("在，") + (f"，{v['doctor']}" if v["doctor"] else "") + "。"
                if v["blood"] and v["blood"][0]:
                    x += f"\n・{_say(v['blood'][0].time()).strip()}要先{v['blood'][1]}" + (f"，{_clock(_stop_eating(v), today)}以後不要吃東西" + (f"（{v['fast'][1]}）" if v["fast"][1] else "") if v["fast"] else "") + "。"
                x += f"\n・要帶：{v['bring']}。" if v["bring"] else ""
                x += "".join(f"\n・{c}。" for c in v["care"])
                out.append(x)
            return "\n\n".join(out) + "\n\n" + ("這些是" if len(out) > 1 else "") + "照掛號單寫的" + ("。" if len(out) > 1 else "。") + "要提醒的話，跟我說「前一天晚上提醒我」。", self._card(use[:4]), use[:4]
        return None

    def _plan(self, vs, day, today):
        out, first = [], None
        for v in vs:
            if v["fast"] and (s := _stop_eating(v)):
                out.append((s, f"{_clock(s, today)}以後：不要吃東西" + (f"，{v['fast'][1]}" if v["fast"][1] else "")))
        seq = []
        for v in vs:
            if v["blood"] and v["blood"][0] and v["blood"][0].date() == day:
                seq.append((v["blood"][0], f"{_say(v['blood'][0].time()).strip()}：{v['blood'][1]}（{v['dept'] or '看診'}要的）。" + (f"{v['blood'][1]}完就可以吃早餐" if v["fast"] and v["blood"][0].hour < 11 else "")))
            rough = v["time"] or dt.datetime.combine(day, dt.time(9 if re.search("上午|早", v["part"]) else 12 if v["part"] == "中午" else 14 if v["part"] == "下午" else 18))
            seq.append((rough, f"{_say(v['time'].time()).strip() if v['time'] else v['part']}：{v['dept'] or '看診'}" + (f" {v['doctor']}" if v["doctor"] else "") + (f"，{v['no']} 號" if v["no"] else "") + (f"，{re.sub(r'^診間[:： ]*', '', v['room'])}" if v["room"] else "")))
        seq.sort(key=lambda x: x[0])
        for a, b in zip(seq, seq[1:]):
            if a[0].hour < 12 and b[0].hour >= 13:
                seq.insert(seq.index(b), (b[0], "中間：在醫院附近吃午餐、休息一下。上午如果看得慢，先去下一科的櫃檯說一聲"))
                break
        bring = "、".join(dict.fromkeys(x for v in vs for x in re.split(r"[、，,]", v["bring"]) if x))
        note = [f"{v['dept']}：{c}" for v in vs for c in v["care"]]
        head = f"{nice(day, today)}，{vs[0]['place'] or '醫院'}，我照單子上的時間排：\n"
        say = head + "\n".join("・" + x for _, x in out) + ("\n" if out else "") + (f"・出門前：帶{bring}\n" if bring else "") + "\n".join("・" + x for _, x in seq)
        say += "\n\n要注意：\n" + "\n".join("・" + x for x in note) if note else ""
        drive = any(re.search(r"開車|看不清楚|散瞳", x) for x in note)
        say += "\n所以那天不要自己開車去，回家坐車或請家人接。" if drive else ""
        return say + "\n幾點出門要看你家離醫院多遠，" + (f"最晚要在{_say(seq[0][0].time()).strip()}以前到。" if seq and (vs[0]["time"] or vs[0]["blood"]) else "跟我說要多久，我幫你算。"), self._card(vs), vs

    def _eve(self, use, m, now, today):
        v = next((v for v in use if v["fast"]), use[0])
        day = v["day"] - dt.timedelta(days=1)
        c = remind.clock((m[6] or "晚上") + (m["c"] or "")) if m["c"] else None
        at = dt.time(c[0], c[1]) if c else dt.time({"早上": 9, "下午": 15, "傍晚": 18}.get(m[6], 20))
        when = dt.datetime.combine(day, at)
        if when <= now:
            return f"前一天是 {nice(day, today)}，{_say(at).strip()}已經過了。跟我說今天幾點，我再提醒你。", []
        s = _stop_eating(v)
        title = f"明天{v['part'] if not v['time'] else _say(v['time'].time()).strip()}看{_name(v)}" + (f"，{'晚上 12 點' if s.hour == 0 and not s.minute else _say(s.time()).strip()}以後不要吃東西" if s else "")
        if not self.db.one("SELECT 1 FROM events WHERE day=? AND title=?", (day.isoformat(), title)):
            self.db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,?,'準時','',?)", (day.isoformat(), at.strftime("%H:%M"), title, ("要帶" + v["bring"]) if v["bring"] else "", now.strftime(remind.F)))
        e = dict(self.db.one("SELECT * FROM events WHERE day=? AND title=?", (day.isoformat(), title)))
        return f"好，{nice(day, today)}{_say(at)}提醒你「{title}」。" + (f"\n要帶{v['bring']}，我也寫在備註裡。" if v["bring"] else ""), [{"type": "events", "rows": [e], "added": True}], [v]
