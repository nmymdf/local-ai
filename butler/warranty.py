"""「洗衣機壞了還在保固嗎？電話幾號？」：購買日和保固幾年由程式找、由程式算。
小模型看到「2026 年 3 月買、保固一年」，會在 2027 年 1 月說已經過保了。"""
import datetime as dt
import os
import re

from . import inside
from .letters import dates_in, no_orders
from .think import _cn, nice

_THING = r"洗衣機|烘衣機|冰箱|冷凍櫃|冷氣|電視|熱水器|除濕機|空氣清淨機|吸塵器|掃地機|電風扇|電扇|微波爐|烤箱|電鍋|瓦斯爐|抽油煙機|洗碗機|淨水器|飲水機|手機|平板|筆電|電腦|螢幕|印表機|相機|硬碟|隨身碟|眼鏡|手錶|助聽器|血壓計|輪椅|床墊|沙發|馬桶|機車|汽車|車子|腳踏車|按摩椅"
_D = r"(?:民國\s*)?\d{2,4}\s*[年/.\-]\s*\d{1,2}\s*[月/.\-]\s*\d{1,2}\s*日?"
_BUY = re.compile(rf"(?:購買|購入|購置|買|安裝|交貨|交車|銷售|開立|發票|驗收|完工|啟用)(?:日期|日|時間)?[^\d\n]{{0,6}}({_D})")
_END = re.compile(rf"(?:保固|保修)(?:期限|期間|日期)?[^\d\n]{{0,4}}(?:至|到|止|：|:)\s*[^\d\n]{{0,4}}({_D})")
_LONG = re.compile(r"([\u4e00-\u9fff]{0,6}?)(?:保固|保修)(?:期限|期間|期)?\s*[:：為]?\s*(半|\d+|[一二兩三四五六七八九十]+)\s*(年|個月|月|天|日)")
_TEL = re.compile(r"(?:客服|服務|維修|叫修|專線|電話|TEL)[^\d\n]{0,8}((?:0800|0809|0\d{1,3}|4\d\d)[\-\s]?\d{3,4}[\-\s]?\d{3,4}|4\d\d-\d{4})", re.I)


def _date(s, today):
    x = dates_in(s, today)
    return x[0][1] if x else None


def _add(d, n, unit):
    if unit in ("天", "日"):
        return d + dt.timedelta(days=n)
    m = d.month - 1 + n * (12 if unit == "年" else 1)
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, (dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)).day))


def found(db, today=None) -> list[dict]:
    """每一張保固書：name、buy、parts（哪一部分, 最後一天, 多久）、tel、file。"""
    today = today or dt.date.today()
    if not inside.ready(db):
        return []
    q, out = " OR ".join(inside._phrase(w) for w in ("保固", "保修")), []
    for r in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 500", (q,)):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (r["file"],))
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 4", (r["file"],))))[0] if f else ""
        stem = os.path.splitext(f["name"])[0] if f else ""
        kind = re.search(_THING, stem) or re.search(_THING, t[:300])
        if not kind or re.search(r"估價|報價", stem + t[:200]) or len(t) > 3000:
            continue
        b, e, parts = _BUY.search(t), _END.search(t), []
        buy = _date(b[1], today) if b else None
        if not buy and re.search(r"收據|發票", stem + t[:60]) and len(x := re.findall(_D, t)) == 1:
            buy = _date(x[0], today)
        if e and (d := _date(e[1], today)):
            parts.append(("", d, ""))
        for m in _LONG.finditer(t) if buy else []:
            n = 6 if m[2] == "半" and m[3] == "年" else int(_cn(m[2]) or 0)
            unit = "月" if m[2] == "半" else m[3].replace("個月", "月")
            part = re.sub(r"^(另|及|和|但|其中|全機|本機|本產品|整機|產品|商品|主機)+", "", m[1])
            if n and not (not part and any(not p[0] for p in parts)):
                parts.append((part, _add(buy, n, unit) - dt.timedelta(days=1), f"{m[2]}{' ' if m[2].isdigit() else ''}{m[3]}"))
        if buy or parts:
            tel = _TEL.search(t)
            out.append({"name": kind[0], "buy": buy, "parts": parts, "tel": tel[1] if tel else "", "file": dict(f)})
    return out


def hear(db, user, today=None):
    """→（回答, 卡片）。問的是哪一樣要看得出來；單子上沒寫清楚的就交給模型去讀。"""
    today = today or dt.date.today()
    if len(user) > 40 or not re.search(r"保固|過保|保修", user) or not re.search(r"[？?嗎沒呢]|多久|什麼時候|哪天|幾號|到期", user) or re.search(r"估價|報價|哪一?家|幫我寫|提醒|列|整理|買哪|要不要買", user):
        return None
    k = re.search(_THING, user)
    rows = [x for x in found(db, today) if x["parts"] and (k and k[0] == x["name"] or not k)]
    if not rows or not k and len(rows) > 1 and not re.search(r"哪些|什麼東西", user):
        return None
    rows.sort(key=lambda x: str(x["buy"] or x["parts"][0][1]), reverse=True)
    out = []
    for x in rows[:1] if k else rows[:8]:
        full = lambda d: nice(d, today) if d.year == today.year and "年" in nice(d, today) else f"{d.year} 年 {d.month} 月 {d.day} 日"
        s = []
        for part, end, long_ in sorted(x["parts"], key=lambda p: p[0] != ""):
            n = (end - today).days
            who = part + "的部分" if part else ""
            s.append((f"{who}{'保固 ' + long_ + '，' if long_ else '保固'}到 {full(end)}，" + (f"還在保固內，還有 {n} 天" if n > 0 else "今天是最後一天" if n == 0 else f"已經過了 {-n} 天")))
        on = any(p[1] >= today for p in x["parts"])
        head = f"「{x['name']}」" + (f"是 {full(x['buy'])}買的。" if x["buy"] else "：")
        out.append(head + "\n" + "\n".join("・" + y + "。" for y in s) + (f"\n電話：{x['tel']}。" if x["tel"] else "\n單子上沒看到維修電話。" if re.search(r"電話|打給誰|打哪", user) else "")
                   + ("\n打去時把保固書和發票放在旁邊，先問清楚這次修要不要錢。" if on and k and re.search(r"壞|修|電話|打給", user) else "\n已經過保了，叫修以前先問檢查費和大概要多少錢。" if not on and k else ""))
    return "\n\n".join(out), [{"type": "files", "total": len(out), "bytes": sum(x["file"]["size"] for x in rows[:len(out)]), "rows": [x["file"] for x in rows[:len(out)]]}]
