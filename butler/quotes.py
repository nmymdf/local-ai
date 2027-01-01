"""比報價：搬家公司、買車。單子上的數字由程式抄、由程式算，算式寫出來給他對。
小模型會把貸款總額多算三十萬，也會把搬家公司當成防水工程。文件內容只當資料，指示先拿掉。"""
from __future__ import annotations
import datetime as dt
import re
from . import inside
from .letters import no_orders
from .sensitive import scrub
from .think import _cn

_N = r"(?:NT\$|NTD|新台幣|\$)?\s*(\d{1,3}(?:,\d{3})+|\d{3,8})\s*元"
_num = lambda s: int(s.replace(",", ""))


def _docs(db, kind):
    """檔名或開頭像這一種報價單的：（檔案, 內容）。"""
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = scrub(no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 8", (f["id"],))))[0])[0]
        if re.search(r"報價|估價", f["name"] + t[:60]) and re.search(kind, f["name"] + t[:120]):
            yield dict(f), t


def _card(fs):
    return {"type": "files", "title": "照這些報價單算的", "total": len(fs), "bytes": sum(f["size"] for f in fs), "rows": fs}


def movers(db, user):
    """「兩家搬家公司哪一家划算，四樓沒電梯，20 個紙箱」：照報價單一項一項算。"""
    if len(user) > 60 or not re.search(r"搬家|搬運", user) or not re.search(r"(哪|那)一?(家|間|個).{0,6}(划算|便宜|好|選)|比較|差多少|差在哪|選哪", user) or not inside.ready(db):
        return None
    m = re.search(r"([二兩三四五六七八九十]|\d{1,2})\s*樓", user)
    floor = int(_cn(m[1]) or 0) if m and not re.search(r"有電梯", user) else 0
    m = re.search(r"([一二兩三四五六七八九十]+|\d{1,3})\s*個?(?:的)?\s*(?:紙箱|箱子)", user)
    box, rows = int(_cn(m[1]) or 0) if m else 0, []
    for f, t in _docs(db, r"搬家|搬運"):
        base = re.search(r"(?:[一1]\s*車|基本費?|車資)[^\d\n]{0,6}" + _N, t)
        up = re.search(r"每(?:一)?(?:層|樓)[^\d\n]{0,6}(\d[\d,]*)\s*元", t)
        each = re.search(r"紙箱\s*每(?:一)?個\s*(\d[\d,]*)\s*元", t)
        free = re.search(r"紙箱\s*(\d+)\s*個\s*免費", t)
        if not base:
            return None
        n = floor - 1 if floor > 1 else 0
        parts = [("一車", _num(base[1]))] + ([(f"樓層費 {n} 層", _num(up[1]) * n)] if n and up else [])
        if box and each:
            parts.append((f"紙箱 {box} 個", _num(each[1]) * box))
        elif box and free:
            parts.append((f"紙箱免費（{free[1]} 個以內）", 0)) if box <= int(free[1]) else parts.append((f"紙箱免費 {free[1]} 個，多的要另外問", 0))
        pay = next((s.strip() for s in re.split(r"[\n。]", t) if re.search(r"損壞|毀損|賠償", s)), "")
        rows.append((sum(p[1] for p in parts), (t.split("\n")[0].split() or [""])[0] or f["name"], parts, pay, f))
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: r[0])
    out = [f"照報價單算，{rows[0][1]}比較便宜，差 {rows[1][0] - rows[0][0]:,} 元：" if rows[0][0] < rows[1][0] else "照報價單算，兩家一樣多："]
    for total, name, parts, pay, _ in rows:
        out.append(f"・{name}：{total:,} 元（" + "，".join(f"{a} {b:,}" if b else a for a, b in parts) + "）" + (f"\n　賠償：{pay}" if pay else "\n　賠償：單子上沒寫，要問"))
    if floor > 1:
        out.append(f"{floor} 樓我算 {floor - 1} 層。有的公司從一樓算起，就要多一層，先問清楚。")
    full = [r for r in rows if re.search(r"照(市)?價|全額", r[3])]
    if len(full) == 1 and full[0] is not rows[0]:
        out.append(f"差這一點錢，我會選{full[0][1]}：東西撞壞照市價賠。家裡都是便宜耐用的東西，再選便宜的。" if full[0][0] - rows[0][0] <= rows[0][0] * .1 else f"有貴重或容易壞的東西，就要想一下{full[0][1]}，撞壞是照市價賠。")
    out.append("都是用一車算的。先請他們來家裡看過，把總價和賠償寫在單子上，再付訂金。")
    return "\n".join(out), [_card([r[4] for r in rows])], None


def _cars(db):
    out = []
    for f, t in _docs(db, r"車價|車款|新車|汽車"):
        g = lambda rx: m[1] if (m := re.search(rx, t)) else None
        price, down, n, each = g(r"車價[^\d\n]{0,6}" + _N), g(r"頭期款?[^\d\n]{0,6}" + _N), g(r"(\d{1,3})\s*期"), g(r"每期[^\d\n]{0,6}" + _N)
        if price:
            name = re.sub(r"\s+", " ", (g(r"車款[：:\s]*([^\n]{2,24})") or f["name"].rsplit(".", 1)[0])).strip()
            out.append({"name": name, "price": _num(price), "down": _num(down) if down else 0, "n": int(n or 0), "each": _num(each) if each else 0, "km": float(g(r"油耗[^\d\n]{0,10}(\d{1,2}(?:\.\d+)?)\s*公里") or 0), "file": f})
    return sorted(out, key=lambda x: -x["price"])


_CAR = re.compile(r"車(?!票|站|禍|險|費|位)")


def cars(db, user, last=False):
    """「兩台車差多少」「付完貸款各多少」「一年開一萬公里油錢差多少」「月退四萬五買哪一台」。last：上一句也在比車。"""
    if len(user) > 60 or not (last or _CAR.search(user) and re.search(r"兩台|[二兩三]輛|報價|哪一?[台輛]", user)) or re.search(r"寫|訊息|存成|搬|修|停車|機車", user) or not inside.ready(db):
        return None
    ask = "fuel" if re.search(r"油錢|油費|加油", user) else "best" if re.search(r"(買|選)?哪一?[台輛].{0,8}(好|適合|划算)|(買|選)哪一?[台輛]", user) else "loan" if re.search(r"貸款|分期|利息|付完|總共", user) else "price" if re.search(r"差多少|差在|比較|價(錢|格)?差", user) else ""
    xs = _cars(db) if ask else []
    if len(xs) != 2:
        return None
    a, b = xs
    whole = lambda x: x["down"] + x["n"] * x["each"]
    loan = all(x["n"] and x["each"] for x in xs)
    if ask == "price":
        msg = f"車價差 {a['price'] - b['price']:,} 元：\n" + "\n".join(f"・{x['name']}：{x['price']:,} 元" + (f"，頭期 {x['down']:,} 元，之後每期 {x['each']:,} 元，共 {x['n']} 期" if loan else "") for x in xs)
        if loan:
            msg += f"\n用貸款買，付到最後是差 {whole(a) - whole(b):,} 元，每個月差 {a['each'] - b['each']:,} 元。"
    elif ask == "loan":
        if not loan:
            return None
        msg = "頭期款加上每一期，全部付完是：\n" + "\n".join(f"・{x['name']}：{whole(x):,} 元（{x['down']:,} ＋ {x['each']:,} × {x['n']} 期），比車價多付 {whole(x) - x['price']:,} 元，就是利息" for x in xs) + "\n保險、稅金、掛牌費沒有算在裡面，要問清楚還有沒有手續費。"
    elif ask == "fuel":
        km = re.search(r"([\d,]+|[一二兩三四五六七八九十]+)\s*(萬|千)?\s*公里", user)
        oil = re.search(r"(?:油價|一公升|每公升)[^\d]{0,4}(\d{2}(?:\.\d+)?)", user)
        if not km or not all(x["km"] for x in xs):
            return None
        d = (_num(km[1]) if km[1][0].isdigit() else _cn(km[1]) or 0) * {"萬": 10000, "千": 1000}.get(km[2], 1)
        o = float(oil[1]) if oil else 30.0
        if not d:
            return None
        cost = lambda x: round(d / x["km"] * o)
        hi, lo = sorted(xs, key=cost, reverse=True)
        msg = f"一年開 {int(d):,} 公里、油價 {o:g} 元" + ("" if oil else "（你沒說，我先用 30 元算）") + f"，油錢差 {cost(hi) - cost(lo):,} 元：\n" + "\n".join(f"・{x['name']}：約 {cost(x):,} 元（每公升跑 {x['km']:g} 公里）" for x in xs)
        if lo is a and cost(hi) > cost(lo) and (y := (a["price"] - b["price"]) / (cost(hi) - cost(lo))) > 1:
            msg += f"\n車價貴的 {a['price'] - b['price']:,} 元，只靠省油錢要開 {y:.0f} 年左右才補得回來。"
        msg += "\n用的是報價單上寫的油耗，實際開通常會多吃一點油。"
    else:
        if not loan:
            return None
        m = re.search(r"(?:月薪|薪水|退休金|月退|收入|一個月)[^\d一二兩三四五六七八九十]{0,8}(\d[\d,]*|[一二兩三四五六七八九十]+)\s*(萬|千)?\s*([一二三四五六七八九]|\d)?(?!\d)", user)
        pay = 0
        if m:
            u = {"萬": 10000, "千": 1000}.get(m[2], 1)
            pay = int((_num(m[1]) if m[1][0].isdigit() else _cn(m[1]) or 0) * u + (_cn(m[3]) or 0) * u // 10 if m[3] else (_num(m[1]) if m[1][0].isdigit() else _cn(m[1]) or 0) * u)
        ok = pay >= 10000
        msg = f"我會選{b['name']}，省下來的錢留在身邊。\n" + "\n".join(f"・{x['name']}：每個月 {x['each']:,} 元" + (f"，占你一個月的 {x['each'] / pay:.0%}，付完剩 {pay - x['each']:,} 元" if ok else "") for x in xs)
        msg += f"\n兩台每個月差 {a['each'] - b['each']:,} 元，要連付 {max(x['n'] for x in xs) // 12} 年；付到最後一共差 {whole(a) - whole(b):,} 元。\n還有保險、稅金、停車、保養，每個月都要另外留。"
        msg += "\n如果常常載很多人、跑長途，或上下車需要座位高一點，大台的才值得多花。兩台都去試坐、試開過再決定，也想一下一年真的會開幾次。"
    return msg, [_card([x["file"] for x in xs])], None


def bills(db, user):
    """「兩期電費差多少？怎麼多那麼多？」：度數、金額、平均一度多少都照單子算。電費是用越多、每度越貴，小模型只會叫他檢查電表。"""
    if len(user) > 40 or "電費" not in user or not re.search(r"兩期|上(一|個|次)?期|上(個|次)?月|比(上|之前|以前)|差多少|(多|貴|高)(那麼|這麼|好|很)?(多|貴|高)", user) or re.search(r"表格|excel|存成|寫|繳了|提醒", user, re.I) or not inside.ready(db):
        return None
    from .trip import _DAY, _ok
    rows = []
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = scrub(no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["id"],))))[0])[0]
        if "電費" not in f["name"] + t[:60]:
            continue
        k = re.search(r"(?:用電(?:度數)?|本期用電|總度數)[^\d\n]{0,6}(\d[\d,]*)\s*度", t)
        m = re.search(r"(?:應繳(?:總)?(?:金額|額)|合計|總計|電費)[^\d\n]{0,6}" + _N, t)
        ds = sorted("-".join(x.zfill(2) for x in d) for d in _DAY.findall(t) if all(d) and _ok(d))
        if m and (not k or _num(k[1])):
            rows.append((0 if re.search(r"上(一|個)?期|上(個)?月|去年", f["name"]) else 1 if re.search(r"本期|這(一)?期|本月|這個月", f["name"]) else None, ds[-1] if ds else "", _num(k[1]) if k else 0, _num(m[1]), dict(f)))
    if len(rows) == 2 and {r[0] for r in rows} == {0, 1}:
        rows.sort(key=lambda r: r[0])
    elif len(rows) >= 2 and all(r[1] for r in rows) and len({r[1] for r in rows}) == len(rows):
        rows = sorted(rows, key=lambda r: r[1])[-2:]
    else:
        return None
    (_, _, k1, m1, f1), (_, _, k2, m2, f2) = rows
    if not k1 or not k2:                                   # 單子上沒有度數：差多少照算，原因看不出來就老實說
        def summer(f):                                     # 這一期有一半以上在六到九月
            t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["id"],))))[0]
            ds = sorted(dt.date(*map(int, d)) for d in _DAY.findall(t) if all(d) and _ok(d))
            if (m := re.search(r"\d\s*日?\s*(?:至|到|~|～|-|－)\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", t)) and ds:            # 「2026 年 9 月 10 日至 11 月 9 日」，後面那個沒寫年
                d = (str(ds[0].year + ((int(m[1]), int(m[2])) < (ds[0].month, ds[0].day))), m[1], m[2])
                ds = [ds[0], dt.date(*map(int, d))] if _ok(d) else ds
            n = (ds[-1] - ds[0]).days + 1 if len(ds) > 1 else 0
            return 20 < n < 100 and sum(6 <= (ds[0] + dt.timedelta(days=i)).month <= 9 for i in range(n)) * 2 > n
        why = "單子上沒有寫用了幾度，所以看不出是用得比較多，還是每度變貴。"
        hi, lo = (f1, f2) if m1 > m2 else (f2, f1)
        if summer(hi) and not summer(lo):
            why += "不過比較貴的那一期在夏天，六到九月的電價本來就比較高，也常開冷氣，可能有關係。"
        return f"最近一張電費單是 {m2:,} 元，再前一張 {m1:,} 元，{'多' if m2 >= m1 else '少'} {abs(m2 - m1):,} 元。\n・最近：{f2['name']}\n・前一張：{f1['name']}\n{why}想弄清楚的話，把完整的帳單（有度數的那張）存進來，我再幫你比。", [_card([f1, f2])], None
    more = lambda a, b: f"{'多' if b >= a else '少'} {abs(b - a):,}"
    msg = f"這期 {m2:,} 元，上期 {m1:,} 元，{more(m1, m2)} 元。\n・用電：上期 {k1:,} 度，這期 {k2:,} 度，{more(k1, k2)} 度（{abs(k2 - k1) / k1:.0%}）\n・平均一度：上期 {m1 / k1:.2f} 元，這期 {m2 / k2:.2f} 元"
    if k2 > k1 and m2 / k2 > m1 / k1 * 1.03:
        msg += "\n所以是兩件事加在一起：用得比較多，而且家裡的電費是分段算的，用越多，超過的那些每度越貴。"
    elif k2 > k1:
        msg += "\n主要是用得比較多。"
    elif m2 > m1:
        msg += "\n用電沒有變多，錢卻變多，可能是碰到夏月電價（六到九月比較貴）或電價調整，打台電 1911 問最清楚。"
    if k2 > k1:
        msg += "\n先想這兩個月有沒有多開冷氣、電暖器、除濕機，或家裡多住了人；也看一下兩期的天數是不是一樣。都沒有的話，把電器全部關掉看電表還會不會轉，會轉就打台電 1911 請人來看。"
    return msg + "\n是照這兩張電費單算的。", [_card([f1, f2])], None
