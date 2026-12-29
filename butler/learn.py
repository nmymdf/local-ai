"""觀察使用者的習慣。只用固定規則、只存本機；看到習慣先問，他說好才記。
健康、金錢、證件、密碼這類事情：不推測、不提議。"""
from __future__ import annotations
import datetime as dt
import re
from .sensitive import scrub

PRIVATE = re.compile(r"病|痛|藥|醫|癌|憂鬱|焦慮|健康|懷孕|治療|手術|薪水|薪資|存款|貸款|負債|股票|投資|帳戶|帳號|密碼|卡號|身分證|護照|信仰|宗教|政黨|投票|"
                     r"離婚|外遇|吵架|過世|死|自殺|罪|警察")
LIMIT = 20                       # 給 AI 看的筆記最多幾條


def on(db) -> bool:
    return db.get("learning", "1") == "1"


def _bump(db, key) -> tuple[int, int, str]:
    """記一次；回傳（總次數, 有幾天, 之前的回答）。"""
    today = dt.date.today().isoformat()
    r = db.one("SELECT * FROM signals WHERE key=?", (key,))
    days = sorted(set((r["days"].split(",") if r else []) + [today]))[-10:]
    n = (r["n"] if r else 0) + 1
    db.run("INSERT INTO signals(key,n,days) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET n=excluded.n,days=excluded.days", (key, n, ",".join(days)))
    return n, len(days), r["answer"] if r else ""


def _offer(db, key, text):
    """準備好要問的話。以前問過（不管答好或不要）就不再問。"""
    r = db.one("SELECT answer FROM signals WHERE key=?", (key,))
    if (r and r["answer"]) or PRIVATE.search(text) or scrub(text)[1]:
        return None
    return {"type": "learn", "key": key, "text": text}


_SHORT = re.compile(r"(太長|太囉嗦|太囉唆|講重點|說重點|簡短一?點|短一點|精簡一?點|不用講那麼多|不要講那麼多)")
_LONG = re.compile(r"(詳細一?點|講細一點|說詳細|多說一?點|多講一?點|太簡短|說清楚一點)")
_SELF = re.compile(r"^(?:其實|因為|對了|跟你說)?[，,]?\s*(我(?:比較|一直|平常|通常|從來|都|很|最)?(?:喜歡|不喜歡|討厭|習慣|不習慣|在意|重視|偏好|不吃|怕)[^，。！？,.!?\n]{2,28})")


def from_message(db, text):
    """聽他怎麼說話。一次最多提一件事。"""
    if not on(db) or len(text) > 200:
        return None
    if _SHORT.search(text):
        n, _, a = _bump(db, "len")
        if n >= 2:
            return _offer(db, "len", "回答要簡短、講重點")
    elif _LONG.search(text):
        n, _, a = _bump(db, "len+")
        if n >= 2:
            return _offer(db, "len+", "回答要詳細一點")
    m = _SELF.search(text.strip())
    if m and "嗎" not in text and "？" not in text and "?" not in text:
        s = m[1].strip()
        return _offer(db, "self:" + s, s)
    return None


def from_search(db, words, found):
    """同一個關鍵字，三次以上而且不是同一天，才算常找。"""
    if not on(db) or not found:
        return None
    for w in words:
        if len(w) < 2 or PRIVATE.search(w):
            continue
        n, days, _ = _bump(db, "find:" + w)
        if n >= 3 and days >= 2 and (o := _offer(db, "find:" + w, f"常常找「{w}」的東西")):
            return o
    return None


def from_plan(db, plan):
    """他把某個資料夾的檔案全部取消打勾，可能是不想動那個資料夾。"""
    if not on(db):
        return None
    import os
    rows = db.q("SELECT src,chosen FROM moves WHERE plan=?", (plan,))
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(os.path.dirname(r["src"]), []).append(r["chosen"])
    if not any(any(v) for v in by.values()):
        return None                     # 全部都不要，只是取消這次計畫
    off = [f for f, v in by.items() if not any(v)]
    if len(off) == 1:
        _bump(db, "keep:" + off[0])
        return _offer(db, "keep:" + off[0], f"整理時不要動「{os.path.basename(off[0])}」資料夾")
    return None


def answer(db, key, text, yes: bool):
    """只有畫面上的按鈕會呼叫。"""
    db.run("INSERT INTO signals(key,n,days,answer) VALUES(?,1,'',?) ON CONFLICT(key) DO UPDATE SET answer=excluded.answer", (key, "yes" if yes else "no"))
    if yes and not db.one("SELECT 1 FROM memory WHERE key=? AND key<>''", (key,)):
        db.run("INSERT INTO memory(text,created,key) VALUES(?,?,?)", (scrub(text)[0][:200], dt.datetime.now().isoformat(" ", "seconds"), key))


def forget(db, mid):
    """忘掉一條。學來的習慣忘掉後，就當他說不要，不會又跑回來。"""
    r = db.one("SELECT key FROM memory WHERE id=?", (mid,))
    db.run("DELETE FROM memory WHERE id=?", (mid,))
    if r and r["key"]:
        db.run("UPDATE signals SET answer='no' WHERE key=?", (r["key"],))


def forget_all(db):
    db.run("DELETE FROM memory")
    db.run("DELETE FROM signals")


def notes(db) -> list[str]:
    return [r["text"] for r in reversed(db.q("SELECT text FROM memory ORDER BY id DESC LIMIT ?", (LIMIT,)))]


def kept_folders(db) -> list[str]:
    return [r["key"][5:] for r in db.q("SELECT key FROM memory WHERE key LIKE 'keep:%'")]
