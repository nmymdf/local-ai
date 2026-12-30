"""小管家這邊的信件：叫收信員拿信、分類後存進加密資料庫、把使用者同意丟的信請收信員搬到垃圾桶。
這裡碰不到密碼，也不連網路。丟信一定要有畫面按鈕產生的 Approval，AI 沒有辦法自己丟。"""
from __future__ import annotations
import base64
import datetime as dt
import json
import re
import secrets
import subprocess
import threading
from dataclasses import dataclass
from . import letters

SCHEMA = """
CREATE TABLE IF NOT EXISTS boxes(user TEXT PRIMARY KEY, kind TEXT, last INTEGER NOT NULL DEFAULT 0, validity INTEGER NOT NULL DEFAULT 0, checked TEXT NOT NULL DEFAULT '', more INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS mails(id INTEGER PRIMARY KEY, user TEXT NOT NULL, uid INTEGER NOT NULL, validity INTEGER NOT NULL, mid TEXT NOT NULL, name TEXT, addr TEXT, subject TEXT,
  day TEXT, text TEXT, files TEXT, links TEXT, grp TEXT NOT NULL, why TEXT NOT NULL, due TEXT NOT NULL DEFAULT '', reply INTEGER NOT NULL DEFAULT 0, cut INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'in', mine TEXT NOT NULL DEFAULT '', answered INTEGER NOT NULL DEFAULT 0, UNIQUE(user, validity, uid));
CREATE INDEX IF NOT EXISTS i_mail ON mails(state, grp, day);
CREATE TABLE IF NOT EXISTS senders(addr TEXT PRIMARY KEY, grp TEXT NOT NULL);
"""


class MailError(Exception):
    pass


class Mailman:
    """另一支程式（收信員）的遙控器。一次做一件事。"""
    def __init__(self, cmd, popen=subprocess.Popen, flags=0):
        self.p = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
        self.lock, self.halted = threading.Lock(), False

    def ask(self, each=lambda d: None, stop=lambda: False, **d) -> dict:
        with self.lock:
            try:
                self.p.stdin.write(json.dumps(d).encode() + b"\n")
                self.p.stdin.flush()
                while line := self.p.stdout.readline():
                    r = json.loads(line)
                    if r.get("error"):
                        raise MailError(r["error"])
                    if r.get("end"):
                        return r
                    each(r)
                    if stop():
                        self.halt()
                        break
            except (OSError, ValueError) as e:
                if not self.halted:
                    raise MailError("收信員沒有回應，請再試一次") from e
        raise MailError("已停止，收到的都有留著" if self.halted else "收信員停了，請再試一次")

    def halt(self):
        """停下來就整支關掉（信箱沒有回應時也停得掉），下次從斷掉的地方接著拿。"""
        self.halted = True
        self.p.kill()

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(5)
        except Exception:
            self.p.kill()


def known(db) -> dict:
    """他自己分過類的寄件人：{地址: 分類}。"""
    return {r["addr"]: r["grp"] for r in db.q("SELECT addr,grp FROM senders")}


def _read(raw, senders, today):
    """一封讀不懂的信，不可以擋住後面所有的信。"""
    try:
        if not raw:
            raise ValueError
        x = letters.read(raw)
        return x, letters.judge(x, senders, today)
    except Exception:
        return letters.Letter(subject="（這封信的格式壞了，讀不出來）"), letters.Verdict("看不準", ["請到信箱看原本的信"])


def sync(db, names):
    """收信員那邊有哪些信箱。已經中斷連接的，連同存在這裡的信一起拿掉（信箱裡的信不受影響）。"""
    have = {n["user"] for n in names}
    for r in db.q("SELECT user FROM boxes"):
        if r["user"] not in have:
            db.run("DELETE FROM mails WHERE user=?", (r["user"],))
            db.run("DELETE FROM boxes WHERE user=?", (r["user"],))
    for n in names:
        db.run("INSERT OR IGNORE INTO boxes(user,kind) VALUES(?,?)", (n["user"], n["kind"]))


def fetch(db, man, user, progress=lambda n: None, today=None, stop=lambda: False) -> int:
    """拿一個信箱的新信。每一封存好才往下，中途斷掉下次從斷掉的地方接著拿。"""
    b = db.one("SELECT * FROM boxes WHERE user=?", (user,))
    if not b:
        raise MailError("還沒有連接這個信箱")
    friends, now, n = known(db), {"v": b["validity"]}, [0]

    def got(r):
        if "validity" in r:
            if r["validity"] != now["v"]:                       # 信箱重編號，舊編號不能再用
                db.run("UPDATE boxes SET validity=?,last=0 WHERE user=?", (r["validity"], user))
            now["v"] = r["validity"]
            return
        m = r["mail"]
        x, v = _read(base64.b64decode(m["raw"]), friends, today)
        when = min(x.when or dt.datetime.now(), dt.datetime.now())          # 寄件人可以亂寫未來的日期，想一直排在最上面
        old = db.one("SELECT mine,state FROM mails WHERE user=? AND mid=? AND mid<>'' ORDER BY mine DESC", (user, x.mid))       # 重新拿到同一封，保留他改過的分類
        db.run("INSERT OR IGNORE INTO mails(user,uid,validity,mid,name,addr,subject,day,text,files,links,grp,why,due,reply,cut,mine) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (user, m["uid"], now["v"], x.mid, x.name, x.addr, x.subject, when.isoformat(" ", "seconds"), x.text, json.dumps(x.files, ensure_ascii=False),
                json.dumps(x.links[:40], ensure_ascii=False), v.group, json.dumps(v.why, ensure_ascii=False), v.due, int(v.reply), int(m["cut"]), old["mine"] if old else ""))
        if old:
            # 只取代「搬回來的」和「信箱重編號前的」。同編號的兩封都留著，免得有人仿冒信件編號，把真的信蓋掉
            db.run("UPDATE mails SET state='old' WHERE user=? AND mid=? AND (state='back' OR (state='in' AND validity<>?))", (user, x.mid, now["v"]))
        db.run("UPDATE boxes SET last=MAX(last,?) WHERE user=?", (m["uid"], user))
        n[0] += 1
        progress(n[0])
    first = db.one("SELECT MIN(uid) u FROM mails WHERE user=? AND validity=? AND state IN ('in','gone')", (user, b["validity"]))["u"] or 0
    end = man.ask(got, stop, do="new", user=user, last=b["last"], validity=b["validity"], first=first)
    if end.get("here") is not None:                          # 他在別的地方刪掉、搬走、回過的，這裡跟著改
        here, answered = set(end["here"]), set(end["answered"])
        for r in db.q("SELECT id,uid,answered,state FROM mails WHERE user=? AND validity=? AND state IN ('in','gone')", (user, now["v"])):
            if (r["uid"] in here) != (r["state"] == "in"):
                db.run("UPDATE mails SET state=? WHERE id=?", ("in" if r["uid"] in here else "gone", r["id"]))
            if r["uid"] in answered and not r["answered"]:
                db.run("UPDATE mails SET answered=1 WHERE id=?", (r["id"],))
    db.run("UPDATE boxes SET more=? WHERE user=?", (end.get("more", 0), user))
    db.run("UPDATE boxes SET checked=? WHERE user=?", (dt.datetime.now().isoformat(" ", "minutes"), user))
    return n[0]


def mentioned(db, question) -> list[str]:
    """問題裡有哪些詞，信裡真的寫過（寄件人、主旨、內容）。只回傳使用者自己說的詞。"""
    from . import inside
    from .db import like
    total = db.one("SELECT COUNT(*) n FROM mails WHERE state='in'")["n"]
    return inside.mentioned(db, question, lambda w: db.one("SELECT COUNT(*) n FROM mails WHERE state='in' AND (name LIKE ?1 ESCAPE '\\' OR subject LIKE ?1 ESCAPE '\\' OR text LIKE ?1 ESCAPE '\\')", (like(w),))["n"], total)


def to_answer(db, user):
    """「幫我回信給陳大文，說我會去」：找出是要回哪一封。回傳（那封信, 他要說的話）；找不到就 None。"""
    m = re.search(r"(回信|回一?封信|回覆|回)(一下)?(給|跟)?(?P<who>[^，,。說]{0,20})[，,]?\s*(就)?(跟他|跟她|告訴他|告訴她)?(說|講)?(?P<say>.*)$", user)
    if not m or not re.search(r"回信|回覆|回一?封|回給|回[^，,。]{1,12}(的信|說|，)", user):
        return None
    for r in db.q("SELECT * FROM mails WHERE state='in' ORDER BY day DESC LIMIT 2000"):
        n = re.sub(r"\s+", "", r["name"])
        if group(r) not in ("可疑", "廣告") and len(n) >= 2 and (n in re.sub(r"\s+", "", user) or (len(n) == 3 and n[1:] in m["who"])):
            say = re.sub(r"[，,。\s]*(然後|再|並且?|直接|順便|幫我)*(直接)?(寄(出去?|過去|給他|給她)?|發(出去|送)|傳(給他|過去)?).*$", "", m["say"]).strip("，,。！! ")
            return r, re.sub(r"^的?(那封|這封)?信[，,\s]*(說|講)?", "", say)
    return None


_BAD = re.compile(r"(可疑|詐騙|釣魚|假|奇怪|騙人|有問題)的?.{0,3}(信|郵件|mail)|(信|郵件).{0,8}(可疑|詐騙|釣魚|是假的|騙人)", re.I)
_REPLY = re.compile(r"(信|郵件).{0,8}(要|該|得|需要|等).{0,4}(回|處理)|(要|該|得|需要|等)我?.{0,3}(回|處理)的?.{0,3}(信|郵件)", re.I)
_TOSS = re.compile(r"(把|將)?.{0,6}(廣告|垃圾|可疑|詐騙|沒用的?|不要的?)(信件?|郵件|mail).{0,6}(刪|丟|清)|(刪|丟|清)(掉|除|光|理|一下)?.{0,6}(廣告|垃圾|可疑|詐騙|沒用的?|不要的?)(信|郵件|mail)", re.I)


_REAL = re.compile(r"是真的(嗎|還是假的)|真的假的|是不是(真的|假的|詐騙|騙人)|(可以|能)(相)?信嗎|是詐騙(嗎|吧)|可疑嗎")


def real(db, user):
    """「國泰世華那封是真的嗎」：分在「可疑」的，直接說理由。看起來正常的不替它保證。"""
    if len(user) > 40 or not _REAL.search(user) or not re.search(r"信|郵件|mail|封", user, re.I) or not db.one("SELECT 1 FROM boxes"):
        return None
    ws = [w for w in mentioned(db, _REAL.sub("", user)) if len(w) > 1]
    rows = [r for r in listing(db, text=True) if any(w in f"{r['name']} {r['subject']}" for w in ws)]
    if not rows:
        return None
    bad = [r for r in rows if group(r) == "可疑"]
    card = [{"type": "mails", "total": len(rows), "rows": [{"who": r["name"] or r["addr"], "subject": r["subject"], "grp": group(r), "due": r["due"], "day": r["day"][:10]} for r in rows[:8]]}]
    who = lambda r: f"{letters.no_orders(r['name'])[0] or r['addr']}：{letters.no_orders(r['subject'])[0]}"
    if not bad:
        return f"「{who(rows[0])}」這封，我沒有看到詐騙信常見的樣子，不過我不能保證是真的。\n要付錢、給密碼或卡號的，先自己查官方電話打去確認，不要用信裡的連結和電話。", card
    x = bad[0]
    says = [letters.no_orders(w)[0] for w in why(x)]
    return f"不要相信，這封很可疑：「{who(x)}」。" + ("\n理由：\n" + "\n".join("・" + w for w in says if w) if any(says) else "") + "\n不要點連結、不要開附件、不要回。擔心帳戶的話，打提款卡背面印的那支電話去問，或打 165。", card


def answer(db, user) -> tuple[str, list] | None:
    """「有沒有可疑的信」「哪些信要我回」「把廣告信刪掉」：照分類好的直接回答。小模型要想兩分鐘，還會把理由說錯。"""
    if len(user) > 26 or re.search(r"怎麼|如何|為什麼|是真的嗎|這封|那封|寫|擬|說我|說可以|記住|的內容", user) or not db.one("SELECT 1 FROM boxes"):
        return None
    toss = _TOSS.search(user)
    asks = re.search(r"哪|什麼|有沒有|有嗎|幾封|列|多少|看", user)
    if toss:
        g = "可疑" if re.search(r"可疑|詐騙", toss[0]) else "廣告"
    elif asks and _BAD.search(user):
        g = "可疑"
    elif asks and _REPLY.search(user):
        g = "要處理"
    else:
        return None
    rows = listing(db, g)
    if g == "要處理":
        rows += [r for r in listing(db) if r["reply"] and not r["answered"] and group(r) not in ("可疑", "廣告", "要處理")]
        today = dt.date.today().isoformat()                       # 有期限的帳單也是要處理的事
        rows += [r for r in listing(db, "帳單和期限") if r["due"] and r["due"] >= today and r["id"] not in {x["id"] for x in rows}] if re.search(r"處理", user) else []
    say = {"可疑": "可疑的信", "廣告": "廣告信", "要處理": "要你回或要處理的信"}[g]
    if not rows:
        return f"收進來的信裡，沒有{say}。" + ("不過我只是照特徵判斷，要你給密碼、卡號或匯款的，都不要理。" if g == "可疑" else ""), []
    who = lambda r: f"{letters.no_orders(r['name'])[0] or r['addr']}：{letters.no_orders(r['subject'])[0]}"
    card = [{"type": "mails", "total": len(rows), "rows": [{"who": r["name"] or r["addr"], "subject": r["subject"], "grp": group(r), "due": r["due"], "day": r["day"][:10]} for r in rows[:8]]}]
    if toss:
        return f"有 {len(rows)} 封{say}。我不能自己丟，要你來按：到左邊「信件」，選「{g}」，勾選要丟的，再按「丟到垃圾桶」。丟了還可以搬回來。\n" + "\n".join("・" + who(r) for r in rows[:8]) + (f"\n・還有 {len(rows) - 8} 封" if len(rows) > 8 else ""), card
    def one_(r):
        more = "，".join(map(str, why(r)[:2])) if g == "可疑" else (f"{int(r['due'][5:7])} 月 {int(r['due'][8:10])} 日前" if r["due"] else "")
        return "・" + who(r) + (f"\n　{more}" if more else "")
    out = f"有 {len(rows)} 封{say}：\n" + "\n".join(one_(r) for r in rows[:10]) + (f"\n・還有 {len(rows) - 10} 封" if len(rows) > 10 else "")
    out += "\n\n這些信不要點連結、不要開附件、不要回。真的擔心帳戶有事，自己查官方電話打去問，或打 165。" if g == "可疑" else "\n\n要我幫你擬回信的話，說「幫我回信給誰，說什麼」。"
    return out, card


def group(r) -> str:
    g = r["mine"] or r["grp"]
    return "通知" if g == "要處理" and r["answered"] else g          # 回過了，就不用再處理


def why(r) -> list:
    if r["answered"] and (r["mine"] or r["grp"]) == "要處理":
        return ["你已經回過了"]
    return [f"你把這封分到「{r['mine']}」"] if r["mine"] else json.loads(r["why"])


_COLS = "id,user,uid,validity,mid,name,addr,subject,day,files,grp,why,due,reply,cut,state,mine,answered"


def one(db, i):
    return db.one("SELECT * FROM mails WHERE id=?", (i,))


def thrown(db):
    return db.q(f"SELECT {_COLS} FROM mails WHERE state='trash' ORDER BY day DESC")


def listing(db, grp=None, most=None, text=False):
    """清單。內容很占記憶體，要用到（text=True）才拿。"""
    today = dt.date.today().isoformat()                       # 還沒過的期限排前面，越快到的越前面
    return [r for r in db.q(f"SELECT {'*' if text else _COLS} FROM mails WHERE state='in' ORDER BY CASE WHEN due>=? THEN due ELSE '9999' END, day DESC", (today,)) if grp is None or group(r) == grp][:most]


def regroup(db, ids, grp):
    """他自己改分類。以後同一位寄件人寄來的，也照這樣分（真的可疑的除外）。改成可疑，只管這一封。"""
    if grp not in letters.GROUPS:
        raise MailError("沒有這個分類")
    for i in ids:
        db.run("UPDATE mails SET mine=? WHERE id=?", (grp, i))
        a = db.one("SELECT addr FROM mails WHERE id=?", (i,))["addr"]
        if not a:
            continue
        if grp == "可疑":
            db.run("DELETE FROM senders WHERE addr=?", (a,))
        else:
            db.run("INSERT INTO senders VALUES(?,?) ON CONFLICT(addr) DO UPDATE SET grp=excluded.grp", (a, grp))
            keep = "'可疑','帳單和期限'" if grp == "廣告" else "'可疑'"        # 同一家也會寄帳單，不可以跟著變成廣告被丟掉
            db.run(f"UPDATE mails SET grp=?,why=? WHERE addr=? AND state='in' AND mine='' AND grp NOT IN ({keep})", (grp, json.dumps([letters.HIS], ensure_ascii=False), a))


# ---------------------------------------------------------------- 丟到垃圾桶
@dataclass(frozen=True)
class Approval:
    token: str


_issued: dict[str, tuple] = {}


def approve(ids) -> Approval:
    """只有畫面上「丟到垃圾桶」按下去、又按了確定，才可以呼叫。一張同意只能用一次，也只管這幾封。"""
    a = Approval(secrets.token_hex(16))
    _issued[a.token] = tuple(sorted(set(map(int, ids))))
    return a


def to_trash(db, man, ids, approval) -> dict:
    if not isinstance(approval, Approval) or _issued.pop(approval.token, None) != tuple(sorted(set(map(int, ids)))):
        raise MailError("沒有你的同意，不能丟信")
    rows = [r for i in ids if (r := db.one("SELECT * FROM mails WHERE id=? AND state='in'", (int(i),)))]
    done = 0
    for user, val in sorted({(r["user"], r["validity"]) for r in rows}):
        part = [r for r in rows if (r["user"], r["validity"]) == (user, val) and r["mid"]]
        by = {r["uid"]: r["id"] for r in part}

        def moved(d):                                        # 搬一封記一封，中途斷線也不會記錯
            nonlocal done
            db.run("UPDATE mails SET state='trash' WHERE id=?", (by[d["done"]],))
            done += 1
        for i in range(0, len(part), 200):
            man.ask(moved, do="trash", user=user, validity=val, items=[(r["uid"], r["mid"]) for r in part[i:i + 200]])
    return {"done": done, "left": len(ids) - done}


def back(db, man, ids) -> dict:
    """從垃圾桶搬回來。搬回來後編號會變，下次收信會重新拿到。"""
    rows, done = [r for i in ids if (r := db.one("SELECT * FROM mails WHERE id=? AND state='trash'", (int(i),)))], 0
    for user in sorted({r["user"] for r in rows}):
        part = [r for r in rows if r["user"] == user]
        by = {r["mid"]: r["id"] for r in part}

        def moved(d):
            nonlocal done
            db.run("UPDATE mails SET state='back' WHERE id=?", (by[d["done"]],))
            done += 1
        for i in range(0, len(by), 200):
            man.ask(moved, do="back", user=user, mids=list(by)[i:i + 200])
    return {"done": done, "left": len(ids) - done}
