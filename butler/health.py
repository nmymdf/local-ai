"""檢驗報告、血壓紀錄、疫苗第二劑：數字照單子抄，差多少、有沒有超過參考值、哪天打，都由程式算。
只照單子上寫的參考值對，不說是什麼病、不叫他吃藥停藥；要怎麼辦一律問醫生。"""
from __future__ import annotations
import datetime as dt
import os
import re
from . import inside
from .lease import _month
from .letters import dates_in, no_orders
from .sensitive import scrub
from .think import _cn, nice

_NUM = r"\d+(?:\.\d+)?"
_ITEM = re.compile(rf"^\s*(?P<n>[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9\-（）() ]{{1,24}}?)\s*[：:]?\s+(?P<v>{_NUM})\s*(?P<u>[A-Za-z%μ/]+(?:/[A-Za-z0-9]+)?)?\s*[HL*↑↓]*\s*[（(]?\s*(?:參考值|參考範圍|正常值|正常範圍|標準值?)?\s*[：:]?\s*"
                   rf"(?:(?P<a>{_NUM})\s*[-~～–至到]\s*(?P<b>{_NUM})|(?P<lt>[<＜≤]|小於|低於)\s*(?P<c>{_NUM})|(?P<gt>[>＞≥]|大於|高於)\s*(?P<d>{_NUM})|(?P<e>{_NUM})\s*(?P<ew>以下|以上))", re.M)


def _docs(db, rx, limit=6):
    """檔名對得上的文件，(檔案, 全文)，新的在前。"""
    out = []
    if not inside.ready(db):
        return out
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件' ORDER BY f.mtime DESC LIMIT 50000"):
        if re.search(rx, os.path.splitext(f["name"])[0]):
            t = "\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["id"],)))
            out.append((dict(f), scrub(no_orders(t)[0])[0]))
            if len(out) >= limit:
                break
    return out


def _range(m):
    if m["a"]:
        return float(m["a"]), float(m["b"]), f"{m['a']}-{m['b']}"
    if m["lt"]:
        return None, float(m["c"]), f"{m['c']} 以下"
    if m["gt"]:
        return float(m["d"]), None, f"{m['d']} 以上"
    return (None, float(m["e"]), f"{m['e']} 以下") if m["ew"] == "以下" else (float(m["e"]), None, f"{m['e']} 以上")


def _report(f, t, today):
    items = {}
    for m in _ITEM.finditer(t):
        lo, hi, say = _range(m)
        v = float(m["v"])
        items.setdefault(re.sub(r"\s+", "", m["n"]), (v, m["v"], m["u"] or "", say, "高" if hi is not None and v > hi else "低" if lo is not None and v < lo else ""))
    line = next((x for x in t.split("\n") if re.search(r"採檢|檢驗日|檢查日|報告日|日期", x) and dates_in(x, today)), "")
    d = dates_in(line, today)[0][1] if line and re.search(r"\d{2,4}\s*[年/.\-]", line) else None
    return {"file": f, "day": d, "items": items}


def labs(db, t, today=None):
    """「兩次檢驗報告差在哪裡？有沒有要注意的」：(要說的話, 用到的檔案)；單子讀不出參考值就回 None，交給 AI 讀。"""
    today = today or dt.date.today()
    if len(t) > 40 or not re.search(r"(檢驗|健檢|體檢|健康檢查|抽血|血液).{0,4}(報告|結果|單|數字|數值)?", t) or not re.search(r"差在?|比|變化|不一樣|注意|超標|紅字|正常|異常|問題|怎麼樣|如何|好不好", t) or re.search(r"費|錢|保險|什麼時候|哪一?天|掛號|預約|要不要做|準備|醫生說", t):
        return None
    rs = [r for r in (_report(f, x, today) for f, x in _docs(db, r"檢驗|健檢|體檢|健康檢查|抽血|血液")) if len(r["items"]) >= 2]
    if not rs:
        return None
    rs.sort(key=lambda r: (r["day"] or dt.date.fromtimestamp(r["file"]["mtime"])), reverse=True)
    new, old = rs[0], rs[1] if len(rs) > 1 else None
    both = [n for n in new["items"] if old and n in old["items"]]
    head = lambda r: f"「{os.path.splitext(r['file']['name'])[0]}」" + (f"（{r['day'].year} 年 {r['day'].month} 月 {r['day'].day} 日）" if r["day"] else "")
    bad = [n for n, x in new["items"].items() if x[4]]
    if re.search(r"差|比|變化|不一樣|兩次|上次", t):
        if not both:
            return None
        out = [f"{head(old)}和{head(new)}，照日期先後比："]
        for n in both:
            a, b = old["items"][n], new["items"][n]
            diff = round(b[0] - a[0], 4)
            way = "一樣" if not diff else f"{'多' if diff > 0 else '少'}了 {abs(diff):g}"
            state = f"現在偏{b[4]}" if b[4] else f"上次偏{a[4]}，這次正常了" if a[4] else "都在正常範圍"
            out.append(f"・{n}：{a[1]} → {b[1]}，{way}。{state}（參考值 {b[3]}）")
        only = [n for n in new["items"] if n not in both]
        out += [f"・只有這次有驗的：{'、'.join(only)}"] if only else []
    else:
        out = [f"照{head(new)}寫的，一共 {len(new['items'])} 項，" + (f"{len(bad)} 項不在參考值裡：" if bad else "都在參考值裡。")]
        out += [f"・{n}：{new['items'][n][1]} {new['items'][n][2]}，偏{new['items'][n][4]}（參考值 {new['items'][n][3]}）" for n in bad]
    if bad:
        up = [n for n in bad if n in both and (new["items"][n][0] > old["items"][n][0]) == (new["items"][n][4] == "高") and new["items"][n][0] != old["items"][n][0]]
        out.append(f"\n要注意的是{'、'.join(bad)}" + (f"，而且{'比上次更' + new['items'][up[0]][4] if len(bad) == 1 else '、'.join(up) + '比上次更偏'}" if up else "") + "。這只是照單子上的參考值對出來的，代表什麼、要不要處理，下次看診拿給醫生看。")
    elif re.search(r"差|比|變化|不一樣|兩次|上次", t):
        out.append("\n這次沒有超過參考值的。還是拿給醫生看過比較放心。")
    return "\n".join(out), [new["file"], *([old["file"]] if old and both else [])]


def pressure(db, t, today=None):
    """「我這幾天血壓怎麼樣」：他自己記在檔案裡的血壓，抄出來、算平均。"""
    today = today or dt.date.today()
    if len(t) > 30 or "血壓" not in t or not re.search(r"怎麼樣|如何|多少|正常|平均|高不高|會不會(太|很)?高|有沒有(太|偏)?高|記錄|紀錄|看看|整理", t) or re.search(r"藥|量血壓|血壓計|怎麼(量|降|控制)|標準|記一下|幫我記", t):
        return None
    if db.one("SELECT 1 FROM notes WHERE kind='血壓' LIMIT 1"):          # 他有在跟小管家說血壓：那本比檔案新，讓本子回答
        return None
    for f, x in _docs(db, r"血壓"):
        rows = []
        for line in x.split("\n"):
            m = re.search(r"(?<!\d)(\d{2,3})\s*[/／]\s*(\d{2,3})(?!\s*[/／\d])(?!\s*月)", re.sub(r"(\d{2,4})\s*[/／]\s*\d{1,2}\s*[/／]\s*\d{1,2}", "", line))
            ds = dates_in(re.sub(r"(?<!\d)\d{2,3}\s*[/／]\s*\d{2,3}(?!\d|\s*[/／])", "", line), today)
            if m and ds and 70 <= int(m[1]) <= 250 and 30 <= int(m[2]) <= 150 and int(m[1]) > int(m[2]):
                part = re.search(r"早上|早|中午|下午|晚上|晚|睡前", line)
                rows.append((ds[0][1], part[0] if part else "", int(m[1]), int(m[2])))
        rows = sorted((r for r in rows if r[0] <= today), key=lambda r: r[0])
        if not rows:
            continue
        n = 1 if re.search(r"今天|昨天", t) else 30 if re.search(r"這個?月|一個月", t) else 7
        use = [r for r in rows if r[0] >= today - dt.timedelta(days=n)] or rows[-7:]
        hi, lo = round(sum(r[2] for r in use) / len(use)), round(sum(r[3] for r in use) / len(use))
        over = [r for r in use if r[2] >= 130 or r[3] >= 80]
        out = ["你記的血壓：", *(f"・{nice(r[0], today)}{r[1]}　{r[2]}／{r[3]}" for r in use[-10:])]
        out.append(f"平均 {hi}／{lo}，{len(use)} 次裡有 {len(over)} 次在 130／80 以上。")
        if max(r[2] for r in use) >= 180 or max(r[3] for r in use) >= 120:
            out.append("有一次很高。坐著休息五分鐘再量，還是這麼高，或有胸痛、喘、頭很痛、手腳沒力、講話不清楚，馬上打 119。")
        elif over:
            out.append("在家量，一般是 130／80 以上算偏高；醫生替你定的目標可能不一樣，以他說的為準。把這幾天的拿給醫生看，藥不要自己加或停。")
        else:
            out.append("都不高，照平常的藥和作息就好。")
        return "\n".join(out), [f]
    return None


def dose(db, t, today=None):
    """「帶狀疱疹第二劑什麼時候要打」：單子上有第一劑的日期和間隔，就算得出哪天到哪天。"""
    today = today or dt.date.today()
    m = re.search(r"(?P<w>[\u4e00-\u9fff]{2,8}?)(?:疫苗)?的?(?:第)(?P<k>[二三兩23])[劑針]", t)
    if not m or len(t) > 30 or not re.search(r"什麼時候|哪一?天|何時|多久|幾月|幾號|可以打|要打", t):
        return None
    k = {"二": 2, "兩": 2, "2": 2}.get(m["k"], 3)
    before, w = "一1" if k == 2 else "二2", re.sub(r"^(我的?|請問|那)", "", m["w"])
    gap = r"(?:間隔|隔|後|滿)\s*(?P<a>\d{1,2}|[一二兩三四五六七八九十]{1,2})\s*(?:[-~～到至]\s*(?P<b>\d{1,2}|[一二兩三四五六七八九十]{1,2}))?\s*個?(?P<u>月|週|星期|天)"
    for f, x in _docs(db, r"疫苗|預防針|接種|黃卡"):
        ls = x.split("\n")
        at = next((i for i, s in enumerate(ls) if w[:3].replace("疱", "皰") in s.replace("疱", "皰")), None)
        if at is None:
            continue
        near = ls[at:at + 5]
        first = next((d[0][1] for s in near if (p := re.search(rf"第?[{before}]\s*[劑針]", s)) and (d := dates_in(s[p.end():], today))), None)
        g = next((g for s in near if (g := re.search(gap, s))), None)
        if not first or first > today or not g:
            continue
        add = lambda n: _month(first, n) if g["u"] == "月" else first + dt.timedelta(days=n * (1 if g["u"] == "天" else 7))
        a, b = add(int(_cn(g["a"]))), add(int(_cn(g["b"]))) if g["b"] else None
        say = lambda d: f"{d.year} 年 {d.month} 月 {d.day} 日"
        out = f"最早 {say(a)}" + (f"，最晚 {say(b)}" if b else "") + "。\n" + f"因為單子上寫{'第一' if k == 2 else '第二'}劑是 {say(first)}打的，{re.sub(r'^.*?(?=間隔|隔)', '', g[0])}。"
        out += "\n" + (f"離最早那天還有 {(a - today).days} 天。" if a > today else "已經可以打了。" if not b or today <= b else "已經超過最晚的日子，打電話問一下診所要不要照常打。")
        return out + "要記的話，跟我說「幫我記最早那天」。打之前先跟診所確認一下。", [f]
    return None


def hear(db, t, today=None):
    return labs(db, t, today) or pressure(db, t, today) or dose(db, t, today)
