"""帶著他做事：看全盤，挑最該先做的一件，說為什麼、第一步做什麼；做完接下一件。
順序、日期、金額由程式排。要花錢、要簽、要不要續的，只把要想的事列出來，由他決定；付錢、寄信都是他自己做。"""
from __future__ import annotations
import datetime as dt
import re
from . import bills, clinic, expiry, post, remind, think
from .letters import no_orders

_ASK = re.compile(r"(小管家|欸|嗯|請問)?[，, ]*(我)?(今天|現在|等一下|接下來|這禮拜|這週|這幾天|最近)*(我)?(到底)?(應該|該|要|可以|需要)?(先|從哪)?(做|處理|忙|弄|辦|開始)(些|點)?(什麼|哪一?(件|個)|哪些)(事情?)?(好|比較好|才好)?(呢|啊)?"
                  r"|(我)?(的)?下一步(我)?(是|要|該|應該)*(做)?什麼(呢|啊)?|(我)?(要|該|應該)?從(哪|什麼)(一?件|裡|邊)?(事)?(開始|先)(做|弄|處理)?(好|呢|啊)*"
                  r"|(幫我)?(看看|想想|想一下|看一下|檢查)?我?(是不是|有沒有)(還)?(忘了?|漏了?|忘記)(做|處理|掉)?(了)?(什麼|哪些)(事情?|沒做|沒處理)*|我(好像)?(忘了|漏了|忘記)什麼(事|沒做)*|(幫我)?看(看|一下)?(我)?(還)?有(什麼|哪些)(事情?)?(還)?沒(有)?(做|弄|處理|辦)(完|好)?(的)?"
                  r"|(你)?(來)?(帶|陪|教)(著)?我(一件一件|一步一步|一件件)(的|地)?(做|處理|弄|來)?|(你)?(來)?幫我(安排|排)(一下)?(今天|現在)(要做的事|的事情?|該做的事)?|(事情|事)(好多|太多|一堆|很多)[，, ]*(不知道|不曉得)(要|該)?(從哪|先做|怎麼)(裡|什麼)?(開始|下手|好)?(做)?(起)?")
_DONE = re.compile(r"(這件|那件|這個|好了?|嗯|已經|都|我)*[，, ]*(做|弄|繳|付|處理|辦|回|寄|打|用|完成)(好|完|過|掉|了)+(了)?(喔|啦|[，, ]*(下一(件|個|步)|然後呢|接下來呢?|再來呢?|還有呢?))?|完成|搞定了?|OK了")
_NEXT = re.compile(r"(好|嗯|先)?[，, ]*(下一(件|個|步)(呢|是什麼)?|再來(呢)?|接下來(呢)?|然後(呢)?|還有(呢|嗎|別的嗎)?|繼續|跳過|(這件|這個)?(先)?(跳過|不做|不管|不急|放著|等等再說|等一下再(做|弄|說)|晚點再(做|弄|說)))")
_ALL = re.compile(r"(全部|所有|總共|一共|後面)?(還)?有(哪些|哪幾件|幾件)(事)?|(全部|都)(列|給我看|列出來).{0,4}|後面(還有|是)(什麼|哪些)")
_WHY = re.compile(r"為什麼(要)?(先做|是|先|選|排)?(這(個|件)|它)?(事)?(先)?|(這件|這個)?(很|有那麼|真的)?急嗎")
_YES = re.compile(r"(好|好的|好啊|可以|要|對|嗯|OK|ok|麻煩|幫我|請|開始|做|吧|啊|呀|你|來|先|設|提醒|[，,。！! ])+")
_LATER = re.compile(r"(這件|這個)?(我)?(明天|後天|晚上|今晚|下午|週末|星期.|下週.?)(再)?(做|弄|處理|說|繳|回|打)(吧|好了)?")
_BIG = re.compile(r"租約|租賃|租期|合約|契約|保險|保單|險|續約|續保|定存")
_PAY = re.compile(r"繳|帳單|費|稅|款|信用卡")
_CARD = re.compile(r"護照|駕照|行照|健保卡|身分證|居留|證照|會員卡")


def _left(d, t) -> str:
    n = (d - t).days
    return f"已經過了 {-n} 天" if n < 0 else "就是今天" if not n else "明天就到了" if n == 1 else f"還有 {n} 天"


def _step(name, d, t) -> tuple[str, str, bool]:
    """（第一步, 要不要我幫忙, 是不是要他決定的大事）"""
    late = d is not None and d < t
    if _CARD.search(name) and not _PAY.search(name):
        return ("先看上面的日期，再決定要不要換。" + ("護照要本人去外交部領事事務局或郵局、旅行社代辦，大約要 10 個工作天。" if "護照" in name else "先打電話問要帶什麼、能不能請人代辦。"), "remind", False)
    if re.search(r"保固|保修", name):
        return ("想想這樣東西有沒有怪聲音、漏水、不順的地方。有的話趁現在打電話叫修，過了就要自己付錢；沒有就不用做什麼。", "" if late else "remind", False)
    if re.search(r"定存", name):
        return ("這要你決定：續存，還是領出來。先看這筆錢半年內會不會用到，再打電話問銀行到期會不會自動續存。", "remind", True)
    if re.search(r"租", name):
        return ("這要你決定：續租，還是搬。先翻合約看要幾天前通知，再打給對方談。在你決定以前，不要先簽新的。", "remind", True)
    if _BIG.search(name):
        return ("這要你決定：續不續。先看現在的保障還需不需要、保費漲了多少，有空再找另一家比一比。" + ("過期了就沒有保障，強制險過期開車會被罰，先打電話給保險公司。" if late else ""), "remind", True)
    if _PAY.search(name):
        return (("先打單子上的電話，問過期了還能不能照原來的方式繳、有沒有違約金。" if late else "把單子找出來繳掉。") + "付錢要你自己來，繳好跟我說「繳好了」，我就記起來。", "" if late else "remind", False)
    return ("先確認還需不需要做；要的話，今天就做第一步。" if late else "先看一下單子上寫要準備什麼。", "" if late else "remind", False)


def _text(db, x) -> str:
    return " ".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 8", (x["file"]["id"],)))


def _set(db, name, t):
    """他已經說過「明天再做」或設好提醒的：那天以前不要再問一次。"""
    k = re.sub(r"\s", "", name or "")
    return next((dt.date.fromisoformat(r["day"]) for r in db.q("SELECT * FROM events WHERE day>? AND every='' AND remind!='' ORDER BY day", (t.isoformat(),)) if len(k) > 2 and k in re.sub(r"\s", "", r["title"])), None)


def _notice(db, x, t):
    """「退租應於 14 日前通知」：真正的最後一天，比到期日早。"""
    text = _text(db, x)
    m = re.search(r"([\d一二兩三四五六七八九十]{1,3})\s*(個月|天|日|週|星期)\s*(以?前|之前)[^。；;\n]{0,10}(通知|告知|提出|書面)", text)
    n = int(think._cn(m[1]) or 0) * {"個月": 30, "週": 7, "星期": 7}.get(m[2], 1) if m else 0
    return (x["day"] - dt.timedelta(days=n), f"{m[1]} {m[2]}") if 0 < n <= 180 else None


def gather(db, now=None) -> list[dict]:
    """手上全部的事，照急的排。每件：what、day、why、do、offer、big、key。"""
    now = now or dt.datetime.now()
    t, out = now.date(), []
    a, b = t - dt.timedelta(days=30), t + dt.timedelta(days=30)

    def put(rank, what, day, why, do, offer="", big=False, **more):
        if not any(x["what"] == what for x in out):
            out.append({"rank": rank, "what": what, "day": day, "why": why, "do": do, "offer": offer, "big": big, **more})
    names = set()
    for x in expiry.found(db, t):
        if not a <= x["day"] <= b or x["kind"] == "藥" or bills.is_paid(db, x["file"]["path"], x["day"]):
            continue
        late, n = x["day"] < t, (x["day"] - t).days
        do, offer, big = _step(x["name"] + x["line"], x["day"], t)
        bill = bool(re.search(r"繳|付款|應付", x["line"]))
        if late and not bill and n < -14:
            continue
        money = bills._amount(db, x) if bill else 0
        act, why = x["day"], f"{'最晚' if bill else '到期日'} {think.nice(x['day'], t)}，{_left(x['day'], t)}。"
        if big and (k := _notice(db, x, t)):
            act, n, do = k[0], (k[0] - t).days, do.replace("先翻合約看要幾天前通知，再打給對方談。", "先想好，再打給對方談。")
            why = f"{think.nice(x['day'], t)}到期，可是上面寫要 {k[1]}前通知，所以最晚 {think.nice(act, t)}就要決定，{_left(act, t)}。" if n >= 0 else f"{think.nice(x['day'], t)}到期，上面寫要 {k[1]}前通知，{think.nice(act, t)}就該說了，已經晚了，今天就打電話。"
        if big and re.search(r"險|保單", x["name"] + x["line"]) and "強制險" in _text(db, x):
            do = "強制險法律規定一定要有，到期前要續好，不能斷，斷了開車會被罰，出事要自己賠。這要你決定：在哪一家買，第三人責任險和車體險要不要一起續。先打電話問今年的保費，再找另一家比一比。"
        names.add(re.sub(r"\s", "", x["name"]))
        put((0 if late and bill else 1 if n <= 3 or big and n <= 7 else 4 if n <= 14 else 6, n), x["name"] + (f" {money:,} 元" if money else ""), act, why, do, offer, big, file=x["file"], name=x["name"], bill=bill)
    if db.one("SELECT 1 FROM boxes"):
        for r in post.listing(db):
            g = post.group(r)
            if g in ("可疑", "廣告"):
                continue
            who, sub = no_orders(r["name"])[0] or r["addr"], no_orders(r["subject"])[0]
            d = dt.date.fromisoformat(r["due"]) if r["due"] else None
            if d and a <= d <= b and not any(k and k[:3] in who + sub for k in names):
                do, offer, big = _step(who + sub, d, t)
                n = (d - t).days
                put((0 if n < 0 else 1 if n <= 3 else 4, n), f"{who}：{sub}", d, f"信上寫的期限 {think.nice(d, t)}，{_left(d, t)}。", do + "不要點信裡的連結，照你平常的方式去弄。" if not big else do, offer, big, name=sub[:20])
            elif g == "要處理" and not d:
                days = (t - dt.date.fromisoformat(r["day"][:10])).days
                put((3, -days), f"回{who}的信：{sub}", None, f"對方在等你回，已經 {days} 天了。" if days > 0 else "今天寄來的，對方在等你回。", "我可以先擬好回信，你看過、改過，再自己寄。", "mail", False, who=who)
    for r in remind.between(db, t, t + dt.timedelta(days=1)):
        if r["every"] in ("day", "work") or "（已繳）" in r["title"] or r["day"] == t.isoformat() and r["time"] and r["time"] < now.strftime("%H:%M"):
            continue
        if any(re.sub(r"\s", "", r["title"]).startswith(k[:4]) for k in names):
            continue
        d = dt.date.fromisoformat(r["day"])
        if r["time"]:                                          # 有約好時間的不是「現在先做掉」的事，另外提醒他留時間
            continue
        put((1 if d == t else 2, 0), f"{r['title']}", d, f"記在{'今天' if d == t else '明天'}的行事曆。", "可以的話，現在先弄掉。", "", False, event=r["id"])
    for v in clinic.visits(db, t):
        if t <= v["day"] <= t + dt.timedelta(days=7):
            put((1 if (v["day"] - t).days <= 1 else 4, (v["day"] - t).days), clinic.brief(v, t), v["day"], f"{think.nice(v['day'], t)}，{_left(v['day'], t)}。", "先把健保卡、正在吃的藥和想問醫生的事準備好。單子上有寫要空腹的，前一晚就要開始。", "remind", False, name="看診", file=v["file"])
    if db.one("SELECT 1 FROM sqlite_master WHERE name='notes'"):
        for r in db.q("SELECT * FROM notes WHERE kind='待辦' AND done='' ORDER BY day,id"):
            days = (t - dt.date.fromisoformat(r["day"][:10])).days
            put((5, -days), r["title"], None, f"你 {days} 天前記在待辦裡的，還沒做。" if days > 0 else "你今天記在待辦裡的。", "如果十分鐘內做得完，現在就做掉；做不完的，先做第一小步。", "remind", False, todo=r["id"], name=r["title"])
    if p := db.one("SELECT * FROM plans WHERE status='waiting' ORDER BY id DESC"):
        put((7, 0), f"整理計畫「{p['title']}」", None, "已經排好了，在等你看，還沒有動任何檔案。", "到「整理計畫」看一遍，覺得對再按「同意，開始搬」。不急，想清楚再按。", "", True)
    for x in list(out):
        if (d := _set(db, x.get("name"), t)) and not (x["day"] and x["day"] < d):
            if x.get("todo"):
                out.remove(x)
            elif x["offer"] == "remind":
                x["offer"], x["why"] = "", x["why"] + f"已經設好 {think.nice(d, t)}提醒你。"
    return sorted(out, key=lambda x: x["rank"])


def booked(db, now) -> str:
    """今天已經約好時間、還沒到的事。"""
    rs = [r for r in remind.between(db, now.date(), now.date()) if r["time"] and r["time"] >= now.strftime("%H:%M") and r["every"] not in ("day", "work")]
    return "今天 " + "、".join(f"{r['time']} {r['title']}" for r in rs[:4]) + "，記得把時間留下來。" if rs else ""


class Lead:
    """一次只說一件。做完、跳過、明天再做，都接得下去。"""

    def __init__(self, db):
        self.db, self.items, self.at, self.fresh, self.offered, self.did, self.idle = db, [], 0, False, False, 0, False

    def offer(self, now=None) -> str:
        """早安之後：事情有兩件以上，問他要不要一件一件做。"""
        self.items, self.at, self.did = gather(self.db, now), 0, 0
        self.offered = len(self.items) > 1
        return "要我照急的順序，帶你一件一件做嗎？" if self.offered else ""

    def hear(self, user, now=None) -> tuple[str, list, str] | None:
        """（要說的話, 卡片, 要接著交給對話去做的一句話）。"""
        now = now or dt.datetime.now()
        s = re.sub(r"[。！!？?~～ ]+$", "", user.strip())
        active, offered, self.offered = self.fresh, self.offered, False
        self.fresh, idle, self.idle = False, self.idle, False
        if idle and _NEXT.fullmatch(s):                        # 剛說沒事了，他又問「下一步呢」
            self.idle = True
            return "真的沒有別的了，今天可以輕鬆一點。", [], ""
        if offered and _YES.fullmatch(s):
            return self._say(now)
        if len(s) <= 30 and _ASK.fullmatch(s):
            self.items, self.at, self.did = gather(self.db, now), 0, 0
            m, b = self._say(now, True), booked(self.db, now)
            return (m[0].replace("現在沒有急著要做的事。", "沒有別的急事。") if b else m[0]) + (f"\n{b}" if b else ""), m[1], ""
        if not active or self.at >= len(self.items) or len(s) > 24:
            return None
        x = self.items[self.at]
        if _ALL.fullmatch(s):
            self.fresh = True
            return "照急的順序：\n" + "\n".join(f"{i}. {y['what']}" + (f"（{think.nice(y['day'], now.date())}）" if y["day"] else "") for i, y in enumerate(self.items[self.at:], 1)) + "\n要做第一件，還是說「下一件」跳過？", [], ""
        if _WHY.fullmatch(s):
            self.fresh = True
            return x["why"] + "我照期限排：過期沒繳的最前面，再來是今天和三天內的，然後是有人在等你回的，最後才是沒有期限的。", [], ""
        if _LATER.fullmatch(s):
            self.at += 1
            when = re.search(r"明天|後天|晚上|今晚|下午|週末|星期.|下週.?", s)[0].replace("週末", "星期六")
            return "", [], f"{when}{'早上九點' if when not in ('晚上', '今晚', '下午') else '八點' if when != '下午' else '三點'}提醒我{re.sub(r' [0-9,]+ 元$', '', x['what'])}"
        if _DONE.fullmatch(s):
            head = self._close(x, now)
            self.at += 1
            self.did += 1
            m = self._say(now)
            return head + "\n\n" + m[0], m[1], ""
        if _NEXT.fullmatch(s):
            self.at += 1
            return self._say(now)
        if x["offer"] and _YES.fullmatch(s):
            if x["offer"] == "mail":
                return "", [], f"幫我回{x['who']}的信"
            return self._remind(x, now)
        return None

    def _say(self, now, first=False):
        left = self.items[self.at:]
        if not left:
            self.idle = True
            return ("我看過行事曆、待辦、信和文件，現在沒有急著要做的事。可以休息，或做一件你自己想做的。" if first else f"{'都做完了，' + ('今天辛苦了。' if self.did else '') if self.did else '沒有別的了。'}要記什麼、要找什麼，再跟我說。"), [], ""
        x, n = left[0], len(left) - 1
        self.fresh = True
        ask = {"remind": "要我設提醒嗎？", "mail": "要我現在擬嗎？"}.get(x["offer"], "")
        out = [("先做這一件：" if first and n else "只有這一件：" if not n and first else "最後一件：" if not n else "接下來：") + x["what"], "為什麼：" + x["why"], ("要想的：" if x["big"] else "第一步：") + x["do"]]
        if first and n:
            out.append(f"後面還有 {n} 件" + ("：" + "、".join(y["what"] for y in left[1:4]) + ("……" if n > 3 else "") if n else "") + "。")
        out.append(ask + ("" if x["big"] and not n else "做好了說「做好了」，要先跳過說「下一件」。" if n else "做好了跟我說一聲。"))
        f = x.get("file")
        return "\n".join(out), [{"type": "files", "total": 1, "bytes": f["size"], "rows": [f]}] if f else [], ""

    def _close(self, x, now) -> str:
        if x.get("bill") and (got := next((y for y in expiry.found(self.db, now.date()) if y["file"]["id"] == x["file"]["id"] and y["day"] == x["day"]), None)):
            return bills._paid(self.db, got, [], got["name"], now)[0].split("\n")[0]
        if x.get("todo"):
            self.db.run("UPDATE notes SET done=? WHERE id=?", (now.date().isoformat(), x["todo"]))
            return f"好，待辦的「{x['what']}」畫掉了。"
        return f"好，「{x['what'][:24]}」這次就不再提了。"

    def _remind(self, x, now):
        """期限前一天早上九點；要他決定的早一個星期；沒有期限的，明天早上九點。"""
        days = (x["day"] - now.date()).days if x["day"] else 0
        at = dt.datetime.combine((x["day"] - dt.timedelta(days=min(7, max(1, days - 1)) if x["big"] else 1)) if x["day"] else now.date() + dt.timedelta(days=1), dt.time(9))
        if at <= now:
            at = dt.datetime.combine(x["day"], dt.time(9)) if x["day"] and dt.datetime.combine(x["day"], dt.time(9)) > now else now.replace(second=0, microsecond=0) + dt.timedelta(hours=1)
        i = remind.add(self.db, {"at": at, "every": "", "title": ("決定要不要續：" if x["big"] else "") + (x.get("name") or x["what"]), "first": at.day}, now)
        row = dict(self.db.one("SELECT * FROM events WHERE id=?", (i,)))
        self.at += 1
        more = ""
        if self.at < len(self.items):
            self.fresh, more = True, f"\n\n接下來是「{self.items[self.at]['what']}」。要現在看嗎？"
            self.offered = True
        return f"好，{think.nice(at.date(), now.date())}{remind._say(at.time())}提醒你「{row['title']}」。不要的話說「取消提醒」。{more}", [{"type": "events", "rows": [row], "added": True}], ""
