"""聚會的事：誰要來、誰還沒付、收到的錢夠不夠付餐廳、是哪一天。照名單一行一行數，不靠 AI。文件內容只當資料，指示先拿掉。"""
from __future__ import annotations
import datetime as dt
import math
import os
import re
from . import expiry, inside, remind
from .letters import no_orders
from .sensitive import scrub
from .think import nice
from .trip import _DAY, _TIME, _ok

_WHAT = r"同學會|同鄉會|家族聚會|家庭聚會|聚餐|聚會|尾牙|春酒|喜酒|喜宴|婚宴|壽宴|慶生會?|旅遊|進香|郊遊|讀書會|活動"
_ROW = re.compile(r"^(?P<n>[\u4e00-\u9fffA-Za-z·]{2,8}?)[\s　：:，,]+(?P<r>.*(?:參加|出席|會來|不來|請假|已付|未付|已繳|未繳|沒付|還沒付).*)$")
_num = lambda s: int(s.replace(",", ""))


def _files(db, what):
    """檔名、資料夾或內容寫到這件事的文件。"""
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = scrub(no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 30", (f["id"],))))[0])[0]
        if re.match(r"喜|婚", what) and re.search(r"喜帖|喜宴|婚宴|喜酒", f["name"] + t[:60]) or what in f["name"] or what in os.path.basename(f["folder"] or "") or what in t[:200]:
            yield dict(f), t


def _card(fs):
    return {"type": "files", "title": "照這些文件說的", "total": len(fs), "bytes": sum(f["size"] for f in fs), "rows": fs}


def _people(t):
    out = []
    for s in t.splitlines():
        if not (m := _ROW.match(s.strip())) or re.search(r"姓名|合計|總計|每人", m["n"]):
            continue
        r = m["r"]
        no = bool(re.search(r"不參加|不出席|不來|不能來|請假|無法", r))
        k = re.search(r"(\d{1,2})\s*(?:人|位)", r)
        paid = re.search(r"(?:已付|已繳|付了|繳了)[^\d]{0,4}(\d[\d,]*)?", r)
        owe = bool(re.search(r"未付|未繳|沒付|還沒", r))
        out.append({"name": m["n"], "n": 0 if no else int(k[1]) if k else 1, "no": no, "paid": 0 if owe or not paid else _num(paid[1]) if paid[1] else None, "owe": owe})
    return out


def roster(db, user, last=""):
    """（回答, 卡片, 在說哪一個聚會）或 None。last：上一句在說的聚會。"""
    m = re.search(_WHAT, user)
    what = m[0] if m else last
    who = re.search(r"(幾|多少)個?(人|位)|誰(會|要|沒|不|還)?.{0,4}(來|參加|到)|名單", user)
    owe = re.search(r"(誰|哪些人|哪幾個|有沒有人).{0,6}(沒|未|欠).{0,3}(付|繳|給)", user)
    money = re.search(r"收(到|了)?.{0,4}多少|(夠|夠不夠).{0,4}(付|給|嗎)|(還|總共)(差|缺)多少", user)
    if not what or len(user) > 40 or not (who or owe or money) or re.search(r"寫|訊息|提醒|建議|怎麼|邀", user) or not inside.ready(db):
        return None
    docs = [(f, t, p) for f, t in _files(db, what) if len(p := _people(t)) >= 3]
    if len(docs) != 1:
        return None
    f, t, ps = docs[0]
    come, used, out = [p for p in ps if not p["no"]], [f], []
    heads = sum(p["n"] for p in come)
    each = re.search(r"(?:每人|一人|每位|一個人)[^\d\n]{0,6}(\d[\d,]*)\s*元", t)
    each = _num(each[1]) if each else 0
    if who:
        out.append(f"會來的有 {heads} 個人（{len(come)} 位報名，含一起來的）：" + "、".join(p["name"] + (f" {p['n']} 人" if p["n"] > 1 else "") for p in come) + "。" + ("\n不來的：" + "、".join(p["name"] for p in ps if p["no"]) + "。" if len(come) < len(ps) else ""))
    late = [p for p in come if p["owe"]]
    if owe:
        out.append("還沒付錢的：" + "、".join(p["name"] + (f"（{p['n']} 人，{each * p['n']:,} 元）" if each else "") for p in late) + "。" if late else "名單上會來的都付了。")
    if money:
        if any(p["paid"] is None for p in come):
            return None
        got = sum(p["paid"] for p in come)
        out.append(f"收到 {got:,} 元：" + "、".join(f"{p['name']} {p['paid']:,}" for p in come if p["paid"]) + "。" + (f"還有{'、'.join(p['name'] for p in late)}沒付" + (f"，全部收齊是 {got + sum(each * p['n'] for p in late):,} 元。" if each else "。") if late else ""))
        full = got + sum(each * p["n"] for p in late)
        for g, u in _files(db, what):
            x = re.search(r"(?:每桌|一桌)[^\d\n]{0,6}(\d[\d,]{3,})\s*元", u)
            if x and g["id"] != f["id"]:
                seat = re.search(r"(?:一桌|每桌)\s*(\d{1,2})\s*(?:人|位)", u)
                k = math.ceil(heads / int(seat[1])) if seat and int(seat[1]) else 1
                bill = _num(x[1]) * k
                used.append(g)
                out.append(f"餐廳 {k} 桌要 {bill:,} 元" + (f"，現在還差 {bill - got:,} 元" if bill > got else "，夠付") + (f"；就算全部收齊，也還差 {bill - full:,} 元。" if late and each and bill > full else "。"))
                if bill > full and heads:
                    out.append(f"{heads} 個人平均分，一個人要 {math.ceil(bill / heads):,} 元。" + (f"原本說好一人 {each:,} 元，不夠的要先跟大家講，或再多找幾個人來。" if each else "") + "酒水、服務費單子上沒寫，要問餐廳。")
                break
    return "\n".join(out) + f"\n是照「{f['name']}」" + (f"和「{used[1]['name']}」" if len(used) > 1 else "") + "數的，之後有人改了，這份也要改。", [_card(used)], what


def ask_money(db, user, name="", today=None):
    """「寫訊息提醒美玲付錢，不要讓她覺得我在催」：人、金額、日期都在名單上，直接寫好。9B 寫了一段客套話，付錢的事一個字都沒提。"""
    today = today or dt.date.today()
    if len(user) > 50 or not re.search(r"寫|擬|傳.{0,4}(什麼|怎麼)", user) or not re.search(r"(提醒|請|叫|跟|催).{1,10}(付|繳|轉|給|匯)(錢|款|費|餐費|過來)?", user) or not inside.ready(db):
        return None
    hits = {}
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = scrub(no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 30", (f["id"],))))[0])[0]
        w = re.search(_WHAT, f["name"] + os.path.basename(f["folder"] or "") + t[:200])
        for p in _people(t) if w else ():
            if p["owe"] and not p["no"] and (p["name"] in user or len(p["name"]) == 3 and p["name"][1:] in user):
                hits[f["id"]] = (dict(f), t, p, w[0])
    if len(hits) != 1:
        return None
    f, t, p, what = next(iter(hits.values()))
    each = re.search(r"(?:每人|一人|每位|一個人)[^\d\n]{0,6}(\d[\d,]*)\s*元", t)
    call = p["name"][1:] if len(p["name"]) == 3 else p["name"]
    got = when(db, f"{what}是哪一天", today, again=True)
    day = re.search(r"是 (.+?。)", got[0].split("\n")[0]) if got else None
    msg = f"{call}，{what}的事跟你說一下" + (f"：時間是 {re.sub(r'（(?:.*?)(週.)）', r'（\1）', day[1])}" if day else "。") + "\n餐費我這邊先一起收，" + (f"{'一個人' if p['n'] == 1 else str(p['n']) + ' 個人'} {_num(each[1]) * p['n']:,} 元，" if each else "") + "你方便的時候再給我就好，不急。\n" + ("好久沒見了，很期待看到你！" if what == "同學會" else "到時候見！") + (f"\n{name}" if name else "")
    return msg + f"\n\n（金額和時間是照名單和訂位的單子寫的。要改口氣，跟我說「再短一點」或「再正式一點」。）", [_card([f] + ([x for x in got[1][0]["rows"]] if got else []))], what


def rsvp(user, before="") -> str:
    """「幫我回覆說兩個人去，有一個吃素」：喜帖、聚會的回覆，照他說的寫一句就好。"""
    m = re.fullmatch(r"(?:幫我)?(?:回覆|回|跟(?:他|她|對方|他們)說|寫)(?:他|她|他們|對方)?(?:一下)?(?:說|：|:|，)?(?:我們?)?(?:會)?(?P<n>\d{1,2}|[一二兩三四五六七八九十]|全家)?個?(?:人|大人)?(?:會|要)?(?P<y>去|到|參加|出席|不去|不能去|沒辦法去|不克參加)(?P<r>[，, ].{0,20})?[。！! ]*", user)
    if not m or not re.search(r"喜酒|喜宴|婚宴|喜帖|壽宴|聚餐|聚會|同學會|尾牙|春酒", before):
        return ""
    joy = bool(re.search(r"喜酒|喜宴|婚宴|喜帖", before))
    no, n = re.search(r"不|沒", m["y"]), m["n"] or ""
    rest = (m["r"] or "").strip(" ，,。")
    if rest and not (v := re.fullmatch(r"(?:其中)?(?:有)?(?P<k>\d|[一二兩三四五六七八九])?(?:個|位)?(?:人)?(?:是|要)?吃?(?P<w>素|全素|蛋奶素)(?:的)?", rest)):
        return ""
    if no:
        t = ("恭喜恭喜！很可惜那天我有事，沒辦法到。祝你們幸福美滿！" if joy else "謝謝邀請！很可惜那天我有事，沒辦法到，下次再聚，你們玩得開心。")
    else:
        who = "我們全家" if n == "全家" else f"我們 {n} 個人" if n.isdigit() else f"我們{n}個人" if n and n != "一" else "我"
        t = ("恭喜恭喜！" if joy else "謝謝邀請！") + f"{who}會到" + (f"，其中{(v['k'] or '一').replace('兩', '兩')}位吃{v['w']}，再麻煩你幫忙安排" if rest and who != "我" else f"，我吃{v['w']}，再麻煩你幫忙安排" if rest else "") + "。謝謝！"
    return f"這樣寫好嗎？\n\n{t}\n\n（這是草稿，我不會寄，你自己貼給他。要改口氣，跟我說「再客氣一點」。）"


def when(db, user, today=None, again=False):
    """「同學會是哪一天？幾點？前一天提醒我帶舊照片」：文件裡只寫了一天才答。"""
    today = today or dt.date.today()
    m = re.match(rf"[，, ]*(?:請問|那)?(?:我們?|這次)?的?(?:(?P<of>[\u4e00-\u9fff]{{2,4}})(?:家|要)?的)?(?P<w>{_WHAT})(?:的時間)?(?:是|在|訂在)?(?:哪一?天|什麼時候|幾月幾[號日]|幾[號日])(?P<r>.*)$", user)
    if not m or len(user) > 40 or not inside.ready(db) or not again and db.one("SELECT 1 FROM events WHERE day>=? AND title LIKE ?", (today.isoformat(), f"%{m['w']}%")):
        return None
    rest = re.sub(r"[，,？?。！! ]|幾點(鐘|開始)?|在哪裡?|是|呢|啊", "", m["r"])
    ask = re.fullmatch(r"(請|幫我|麻煩)*(?P<a>(提前|提早)?(前|[一二兩三四五六七\d]+)(一|兩|二|三)?(天|日|週|個?禮拜|個?星期)前?)?(再|要|記得)?提醒我(?P<t>[\u4e00-\u9fff]{0,16})", rest)
    if rest and not ask:
        return None
    days, used, place, note = {}, [], "", ""
    of = m["of"] or ""
    for f, t in _files(db, m["w"]):
        if of and of not in t and of not in f["name"] and not (len(of) == 2 and of[0] == "阿" and of[1] in t + f["name"]):
            continue
        for x in _DAY.finditer(t):
            if _ok(x.groups()) and (d := dt.date(*map(int, x.groups()))) >= today:
                line = t[t.rfind("\n", 0, x.start()) + 1:(t + "\n").find("\n", x.end())]
                if re.search(r"前(請)?(回覆|回復|告知|繳|報名|取消)|(回覆|報名|繳費|取消).{0,6}(期限|截止)|截止", line):          # 「1 月 8 日前回覆人數」不是那一天
                    continue
                h = _TIME.search(line[line.find(x[0]) + len(x[0]):])
                c = None if h else re.search(r"(早上|上午|中午|下午|晚上)?\s*(\d{1,2})\s*[時點](半|\s*(\d{1,2})\s*分)?", line[line.find(x[0]) + len(x[0]):])
                hh = (int(c[2]) + 12 * (c[1] in ("下午", "晚上") and int(c[2]) < 12)) if c else 99          # 「中午 12 時」「下午 5 點半」
                days[d] = days.get(d) or (f"{int(h[1]):02d}:{h[2]}" if h else f"{hh:02d}:{'30' if c[3] == '半' else (c[4] or '00').zfill(2)}" if hh < 24 else "")
                if f not in used:
                    used.append(f)
                    place = place or next((p[1].strip() for p in re.finditer(r"(?:席設|設席|地點|地址)[：:\s]*([^\n，。]{2,24})", t)), "") or next((s.strip() for s in t.splitlines()[:4] if re.search(r"(餐廳|飯店|酒樓|會館|活動中心|小館|食堂|餐館)$", s.strip()) and len(s) < 20), "")
                    note = note or next((s.strip() for s in re.split(r"[\n。]", t) if "取消" in s and len(s) < 40), "")
    if len(days) != 1:
        return None
    d, at = next(iter(days.items()))
    msg = f"{m['w']}是 {nice(d, today)}" + (f" {at}" if at else "") + (f"，在{place}" if place else "") + "。" + (f"\n單子上寫「{note}」。" if note else "")
    cards = [_card(used)]
    if ask:
        w = expiry.ahead(ask["a"]) if ask["a"] and not re.match(r"前一天", ask["a"]) else "前一天"
        if remind.AHEAD[w] / 1440 >= (d - today).days:
            w = "前一天" if (d - today).days > 1 else "準時"
        title = m["w"] + (f"（{ask['t']}）" if ask["t"] else "")
        i = db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'',?,'',?)", (d.isoformat(), at, title, w, dt.datetime.now().strftime(remind.F))).lastrowid
        cards.append({"type": "events", "rows": [dict(db.one("SELECT * FROM events WHERE id=?", (i,)))], "added": True})
        msg += f"\n記到行事曆了，{w}會提醒你" + (f"「{ask['t']}」" if ask["t"] else "") + "。"
    else:
        msg += "\n要提醒的話，跟我說「提前一天提醒我」。"
    return msg + f"\n是照「{used[0]['name']}」說的，請對一下。", cards, m["w"]
