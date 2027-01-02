"""每個月固定付的（手機、網路、第四台、健身房）：一年多少、提前解約划不划算。單子上的字由程式抄、數字由程式算。"""
import datetime as dt
import os
import re

from . import inside
from .letters import no_orders
from .remind import nice

_WHAT = r"手機|電話|行動|網路|寬頻|第四台|有線電視|電視|健身房|健身|串流|雲端|保全|停車|管理費|淨水器|飲水機|瓦斯"
_FEE = re.compile(r"(?:月租費?|月費|月繳|每個?月(?:月租|月費|費用|應繳|繳|付)?)\s*[:：]?\s*(?:NT\$|新台幣|\$)?\s*(\d{1,3}(?:,\d{3})+|\d{2,6})\s*元")
_END = re.compile(r"(?:合約|綁約|約)[^\n\d]{0,8}(?:到期|期滿|屆滿|結束|至|到)[^\n\d]{0,6}(20\d\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})")
_FINE = re.compile(r"違約金[^\n\d]{0,8}(\d{1,3}(?:,\d{3})+|\d{2,6})\s*元")
_ALIAS = {"電話": "手機", "行動": "手機", "寬頻": "網路", "有線電視": "第四台", "電視": "第四台", "健身": "健身房"}


def _n(x):
    return int(x.replace(",", ""))


def found(db) -> list[dict]:
    out = {}
    if not inside.ready(db):
        return []
    q = " OR ".join(inside._phrase(w) for w in ("月租", "月費", "每月", "每個月", "月繳"))
    for r in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 500", (q,)):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (r["file"],))
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 4", (r["file"],))))[0] if f else ""
        fee, kind = {_n(x) for x in _FEE.findall(t)}, re.search(_WHAT, os.path.splitext(f["name"])[0] + "\n" + t[:80]) if f else None
        if not f or len(fee) != 1 or not kind or re.search(r"租賃|房屋|保險單|薪", t[:80]):
            continue
        e, p = _END.search(t), _FINE.search(t)
        try:
            end = dt.date(int(e[1]), int(e[2]), int(e[3])) if e else None
        except ValueError:
            end = None
        k = _ALIAS.get(kind[0], kind[0])
        x = {"kind": k, "fee": fee.pop(), "end": end, "fine": _n(p[1]) if p else None, "file": dict(f), "more": bool(re.search(r"小額付款|代收|漫遊費?\s*[1-9]", t))}
        if k not in out or out[k]["file"]["mtime"] < f["mtime"]:       # 好幾期帳單，看最新的那張
            out[k] = x
    return list(out.values())


def hear(db, user, today=None):
    """「手機跟網路一年總共要花多少？網路現在解約划算嗎？」→（回答, 卡片）。"""
    today = today or dt.date.today()
    year = re.search(r"一年|整年|每年|全年", user) and re.search(r"多少|幾(元|塊)|總共|花", user)
    quit_ = re.search(r"解約|退租|停掉|退掉|不用了|違約金|跳槽|換(一)?家", user) and re.search(r"划算|多少|要不要|可以|好嗎|嗎|值得|[？?]", user)
    ks = [_ALIAS.get(x, x) for x in re.findall(_WHAT, user)]
    if len(user) > 50 or not ks or not (year or quit_) or re.search(r"幫我寫|怎麼寫|租約|房租|電費|水費|保險", user):
        return None
    ks = list(dict.fromkeys(ks))
    rows = {x["kind"]: x for x in found(db)}
    if not any(k in rows for k in ks):
        return None
    out, use = [], [rows[k] for k in ks if k in rows]
    if year:
        out.append("\n".join(f"・{x['kind']}：每個月 {x['fee']:,} 元，一年 {x['fee'] * 12:,} 元" for x in use))
        if len(use) > 1:
            out[0] = f"一年總共 {sum(x['fee'] for x in use) * 12:,} 元：\n" + out[0]
        if any(x["more"] for x in use):
            out.append("只算固定的月租費。帳單上的小額付款、漫遊這種不是每個月一樣的，沒有算進去。")
        if miss := [k for k in ks if k not in rows]:
            out.append(f"{'、'.join(miss)}的帳單或合約我沒看到，沒有算進去。")
    if quit_:
        part = re.split(r"[，,。？?；;]", user)
        want = [_ALIAS.get(x, x) for s in part if re.search(r"解約|退租|停掉|退掉|不用了|違約金|跳槽|換(一)?家", s) for x in re.findall(_WHAT, s)] or ks
        for x in (rows[k] for k in dict.fromkeys(want) if k in rows):
            if not x["end"] or x["end"] <= today:
                out.append(f"{x['kind']}的" + (f"合約 {nice(x['end'], today)}已經到期了，現在停掉通常不用付違約金，先打電話跟他們確認。" if x["end"] else "單子上沒寫合約到哪一天，我算不出來。打客服問「我的合約到什麼時候、現在解約要付多少」。"))
                continue
            left = (x["end"] - today).days
            m = left / 30.4
            stay = round(x["fee"] * m / 10) * 10
            s = f"{x['kind']}合約到 {nice(x['end'], today)}，大約還有 {m:.1f} 個月，付到約滿還要約 {stay:,} 元。"
            if x["fine"] is None:
                s += "\n單子上沒寫提前解約要賠多少，先打客服問，賠的比這個少才划算。"
            elif x["fine"] < stay:
                even = round((stay - x["fine"]) / m)
                s += f"\n現在解約要賠 {x['fine']:,} 元。\n・如果以後都不用了：解約比較省，大約省 {stay - x['fine']:,} 元。\n・如果還要用、只是想換一家：新的那家每個月要低於 {even:,} 元才划算，不然就等約滿再換。"
            else:
                s += f"\n現在解約要賠 {x['fine']:,} 元，比付到約滿還貴，不划算，等約滿再說。"
            out.append(s)
    return "\n\n".join(out) + "\n\n" + f"數字是照{'和'.join('「' + x['file']['name'] + '」' for x in use)}寫的。", [{"type": "files", "title": "照這些單子算的", "total": len(use), "bytes": sum(x["file"]["size"] for x in use), "rows": [x["file"] for x in use]}], None
