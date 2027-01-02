"""繳過的單子：他說「水費繳了」，之後問「還有什麼要繳」就不再算它。單子本身不動，只記「這張繳了」。"""
from __future__ import annotations
import datetime as dt
import os
import re
from . import expiry, words
from .remind import F
from .think import nice

SCHEMA = "CREATE TABLE IF NOT EXISTS paid(path TEXT NOT NULL, due TEXT NOT NULL, what TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(path,due));"
_B = r"(?P<w>[\u4e00-\u9fffA-Za-z]{1,10}?(?:費|稅|帳單|信用卡|卡費|房租|租金|貸款|房貸|車貸|保費|罰單|單子))"
_DONE = re.compile(rf"(?:小管家|好了|喔|嗯|對了)?[，, ]*(?:跟你說|告訴你)?[，, ]*(?:我)?(?:今天|剛剛|剛才|昨天|已經|早就|都|有|去)*(?:把|將)?(?:這期|本期|這個月)?的?{_B}(?:我)?(?:已經|都|剛剛|剛才|昨天|今天|有|去)*(?:繳|付|刷)(?:掉|完|清|過|好)*了(?:喔|啦|哦)?(?:[，,。 ]*(?:幫我|你)?(?:記一下|記下來|記起來|記著|註記一下|不用提醒了?|不用再提醒我?了?))?[。！! ]*")
_DONE2 = re.compile(rf"(?:我)?(?:今天|剛剛|剛才|昨天|已經)*(?:去)?(?:繳|付)(?:掉|完|清|過|好)*了?(?:這期|本期)?的?{_B}了?(?:喔|啦)?(?:[，,。 ]*(?:幫我)?(?:記一下|記下來|記起來))?[。！! ]*")
_ASK = re.compile(rf"(?:我)?(?:這期|本期|今年|這個月)?的?{_B}(?:我)?(?:到底|已經|有沒有|是不是|有|要)*(?:繳|付|交)(?:掉|完|清|過)*(?:了沒有?|了嗎|過嗎|沒有?|沒|了)[？?啊呢 ]*")
_UNDO = re.compile(rf"(?:不對|不是|記錯了|搞錯了|說錯了|我記錯了)?[，, ]*(?:{_B})?(?:其實|根本|好像)?(?:還沒|沒有?)(?:有)?(?:繳|付)(?:啦|喔|掉|完)?[。！! ]*")


def is_paid(db, path, due) -> bool:
    return bool(db.one("SELECT 1 FROM paid WHERE path=? AND due=?", (path, due if isinstance(due, str) else due.isoformat())))


def _bills(db, w, today):
    """名字對得上的單子，離今天最近的排前面。"""
    w0 = re.sub(r"^(這|那)(張|個|期)|的$|^.*的(?=.{2})", "", w)
    keys = {w0, re.sub(r"(費|稅|帳單|單子)$", "", w0), *(x for x in words.related(w0) if len(x) > 1 and x not in ("帳單", "繳費", "應繳", "電話"))}
    keys = {k.lower() for k in keys if len(k) > 1 or k in "水電"}
    got = [x for x in expiry.found(db, today) if re.search(r"繳|付款|應付", x["line"]) and any(k in (os.path.splitext(x["file"]["name"])[0] + x["top"][:20]).lower() for k in keys)]
    got = [x for x in got if (today - x["day"]).days <= 120]
    return sorted(got, key=lambda x: (abs((x["day"] - today).days), x["name"]))


def _amount(db, x) -> int:
    t = "\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 4", (x["file"]["id"],)))
    got = {int(v.replace(",", "")) for v in re.findall(r"(?<!最低)(?:應繳總?[金稅]?額|應納稅額|應付總?金額|合計|總計|總金額)[^\d\n，,]{0,6}(\d{1,3}(?:,\d{3})+|\d+)\s*元", t)}
    return got.pop() if len(got) == 1 else 0


def hear(db, t, now=None, last=()) -> tuple[str, list] | None:
    """（要說的話, 卡片）；不是在說繳費就回 None。"""
    now = now or dt.datetime.now()
    today = now.date()
    if len(t) > 32:
        return None
    if len(last) == 1 and re.fullmatch(r"(我)?(已經|剛剛|都)?(繳|付)(好|完|掉|清|過)?了(喔|啦)?[。！! ]*", t):          # 剛講完停車費那張，說「繳好了」
        x = next((x for x in expiry.found(db, today) if x["file"]["id"] == last[0].get("id") and re.search(r"繳|付款|應付", x["line"])), None)
        if x:
            return _paid(db, x, [], x["name"], now)
    card = lambda x: [{"type": "files", "total": 1, "bytes": x["file"]["size"], "rows": [x["file"]]}]
    if m := _ASK.fullmatch(t) if re.search(r"沒|嗎|[？?]", t) else None:
        got = _bills(db, m["w"], today)
        if not got:
            return None
        x = next((x for x in got if x["day"] >= today), got[0])
        old = db.one("SELECT at FROM paid WHERE path=? AND due=?", (x["file"]["path"], x["day"].isoformat()))
        if old:
            return f"繳了。你 {nice(dt.datetime.strptime(old['at'], F).date(), today)}跟我說過「{x['name']}」繳了。", card(x)
        n = (x["day"] - today).days
        when = f"還有 {n} 天" if n > 0 else "就是今天" if not n else f"已經過了 {-n} 天"
        return f"我沒有看到繳過的紀錄，你也還沒跟我說繳了。\n「{x['name']}」最晚 {nice(x['day'], today)}要繳，{when}。" + \
            ("先找一下收據，或看存摺、信用卡有沒有扣款；真的沒繳就趕快補，晚了可能要多付錢。" if n < 0 else "") + "\n繳過了的話，跟我說「" + m["w"] + "繳了」，我就記起來。", card(x)
    if m := _UNDO.fullmatch(t):
        last = db.one("SELECT rowid r,* FROM paid ORDER BY at DESC,rowid DESC LIMIT 1") if not m["w"] else next(
            (r for x in _bills(db, m["w"], today) if (r := db.one("SELECT rowid r,* FROM paid WHERE path=? AND due=?", (x["file"]["path"], x["day"].isoformat())))), None)
        if not last or not m["w"] and not re.match(r"不對|不是|記錯|搞錯|說錯|我記錯", t):
            return None
        db.run("DELETE FROM paid WHERE rowid=?", (last["r"],))
        return f"好，「{last['what']}」改回還沒繳，最晚 {nice(dt.date.fromisoformat(last['due']), today)}。", []
    m = None if re.search(r"[？?嗎沒]|還要|如果|應該", t) else _DONE.fullmatch(t) or _DONE2.fullmatch(t)
    if not m:
        return None
    w = m["w"]
    got = [x for x in _bills(db, w, today) if not is_paid(db, x["file"]["path"], x["day"])]
    evs = [e for e in db.q("SELECT * FROM events WHERE every='' AND day>=? AND title NOT LIKE '%（已繳）'", ((today - dt.timedelta(days=30)).isoformat(),))
           if re.search(r"繳|付", e["title"]) and (w in e["title"] or got and got[0]["name"] and re.sub(r"[\s　]|帳單|單$", "", got[0]["name"]) in re.sub(r"\s", "", e["title"]))]
    if not got and not evs:
        return None
    return _paid(db, got[0] if got else None, evs, w, now)


def _paid(db, x, evs, w, now):
    today, out, n = now.date(), [], 0
    card = lambda x: [{"type": "files", "total": 1, "bytes": x["file"]["size"], "rows": [x["file"]]}]
    got = [x] if x else []
    if got:
        x, n = got[0], _amount(db, got[0])
        db.run("INSERT OR REPLACE INTO paid(path,due,what,at) VALUES(?,?,?,?)", (x["file"]["path"], x["day"].isoformat(), x["name"], now.strftime(F)))
        out.append(f"好，記起來了：「{x['name']}」" + (f"{n:,} 元" if n else "") + f"，{nice(today, today)}繳的。之後問我還有什麼要繳，就不會再算它。")
    for e in evs[:1]:
        db.run("UPDATE events SET title=title||'（已繳）',remind='',later='' WHERE id=?", (e["id"],))
        out.append(f"行事曆上的「{e['title']}」也標成已繳，不會再提醒。")
    for r in db.q("SELECT * FROM notes WHERE kind='待辦' AND done='' AND title LIKE '%繳%'"):
        if w in r["title"]:
            db.run("UPDATE notes SET done=? WHERE id=?", (today.isoformat(), r["id"]))
            out.append(f"待辦清單的「{r['title']}」也畫掉了。")
    if got and n:
        out.append(f"要記到帳裡的話，跟我說「記帳 {w} {n}」。")
    return "\n".join(out), card(got[0]) if got else []
