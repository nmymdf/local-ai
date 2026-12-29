"""小管家這邊的信件：叫收信員拿信、分類後存進加密資料庫、把使用者同意丟的信請收信員搬到垃圾桶。
這裡碰不到密碼，也不連網路。丟信一定要有畫面按鈕產生的 Approval，AI 沒有辦法自己丟。"""
from __future__ import annotations
import base64
import datetime as dt
import json
import secrets
import subprocess
import threading
from dataclasses import dataclass
from . import letters

SCHEMA = """
CREATE TABLE IF NOT EXISTS boxes(user TEXT PRIMARY KEY, kind TEXT, last INTEGER NOT NULL DEFAULT 0, validity INTEGER NOT NULL DEFAULT 0, checked TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS mails(id INTEGER PRIMARY KEY, user TEXT NOT NULL, uid INTEGER NOT NULL, validity INTEGER NOT NULL, mid TEXT NOT NULL, name TEXT, addr TEXT, subject TEXT,
  day TEXT, text TEXT, files TEXT, links TEXT, grp TEXT NOT NULL, why TEXT NOT NULL, due TEXT NOT NULL DEFAULT '', reply INTEGER NOT NULL DEFAULT 0, cut INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'in', mine TEXT NOT NULL DEFAULT '', UNIQUE(user, validity, uid));
CREATE INDEX IF NOT EXISTS i_mail ON mails(state, grp, day);
CREATE TABLE IF NOT EXISTS friends(addr TEXT PRIMARY KEY);
"""


class MailError(Exception):
    pass


class Mailman:
    """另一支程式（收信員）的遙控器。一次做一件事。"""
    def __init__(self, cmd, popen=subprocess.Popen, flags=0):
        self.p = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
        self.lock = threading.Lock()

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
                    if stop():                    # 停下來就整支關掉，下次從斷掉的地方接著拿
                        self.p.kill()
                        raise MailError("已停止，收到一半的都有留著")
            except (OSError, ValueError) as e:
                raise MailError("收信員沒有回應") from e
        raise MailError("收信員停了，請再試一次")

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(5)
        except Exception:
            self.p.kill()


def known(db) -> frozenset:
    return frozenset(r["addr"] for r in db.q("SELECT addr FROM friends"))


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
        x = letters.read(base64.b64decode(m["raw"]))
        v = letters.judge(x, friends, today)
        old = db.one("SELECT mine,state FROM mails WHERE user=? AND mid=? AND mid<>''", (user, x.mid))       # 重新拿到同一封，保留他改過的分類
        db.run("INSERT OR IGNORE INTO mails(user,uid,validity,mid,name,addr,subject,day,text,files,links,grp,why,due,reply,cut,mine) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (user, m["uid"], now["v"], x.mid, x.name, x.addr, x.subject, (x.when or dt.datetime.now()).isoformat(" ", "seconds"), x.text, json.dumps(x.files, ensure_ascii=False),
                json.dumps(x.links[:40], ensure_ascii=False), v.group, json.dumps(v.why, ensure_ascii=False), v.due, int(v.reply), int(m["cut"]), old["mine"] if old else ""))
        if old:
            # 只取代「搬回來的」和「信箱重編號前的」。同編號的兩封都留著，免得有人仿冒信件編號，把真的信蓋掉
            db.run("UPDATE mails SET state='old' WHERE user=? AND mid=? AND (state='back' OR (state='in' AND validity<>?))", (user, x.mid, now["v"]))
        db.run("UPDATE boxes SET last=MAX(last,?) WHERE user=?", (m["uid"], user))
        n[0] += 1
        progress(n[0])
    man.ask(got, stop, do="new", user=user, last=b["last"], validity=b["validity"])
    db.run("UPDATE boxes SET checked=? WHERE user=?", (dt.datetime.now().isoformat(" ", "minutes"), user))
    return n[0]


def group(r) -> str:
    return r["mine"] or r["grp"]


def listing(db, grp=None, most=300):
    return [r for r in db.q("SELECT * FROM mails WHERE state='in' ORDER BY CASE WHEN due<>'' THEN 0 ELSE 1 END, day DESC") if grp is None or group(r) == grp][:most]


def regroup(db, ids, grp):
    """他自己改分類。改成「要處理」就記住這位寄件人是認識的。"""
    if grp not in letters.GROUPS:
        raise MailError("沒有這個分類")
    for i in ids:
        db.run("UPDATE mails SET mine=? WHERE id=?", (grp, i))
        if grp == "要處理":
            db.run("INSERT OR IGNORE INTO friends SELECT addr FROM mails WHERE id=? AND addr<>''", (i,))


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
        ok = set(man.ask(do="trash", user=user, validity=val, items=[(r["uid"], r["mid"]) for r in part])["done"])
        for r in part:
            if r["mid"] in ok:
                db.run("UPDATE mails SET state='trash' WHERE id=?", (r["id"],))
                done += 1
    return {"done": done, "left": len(ids) - done}


def back(db, man, ids) -> dict:
    """從垃圾桶搬回來。搬回來後編號會變，下次收信會重新拿到。"""
    rows, done = [r for i in ids if (r := db.one("SELECT * FROM mails WHERE id=? AND state='trash'", (int(i),)))], 0
    for user in sorted({r["user"] for r in rows}):
        part = [r for r in rows if r["user"] == user]
        ok = set(man.ask(do="back", user=user, mids=[r["mid"] for r in part])["done"])
        for r in part:
            if r["mid"] in ok:
                db.run("UPDATE mails SET state='back' WHERE id=?", (r["id"],))
                done += 1
    return {"done": done, "left": len(ids) - done}
