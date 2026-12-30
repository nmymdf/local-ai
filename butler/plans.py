"""搬移計畫。AI 只能「提出」計畫；真正搬檔案一定要有使用者在畫面上按同意後產生的 Approval。

絕對規則：
1. 沒有任何刪除檔案的功能。
2. 不覆蓋：目的地有同名檔案就自動加編號。
3. 只在使用者允許搬移的位置裡搬，而且只在同一顆硬碟裡（改路徑，不複製，所以不會搬到一半壞掉）。
4. 先寫紀錄再動手，停電也能接回來；每一批都能整批復原。
"""
from __future__ import annotations
import datetime as dt
import hashlib
import os
import secrets
from dataclasses import dataclass
from . import guard, stay


@dataclass(frozen=True)
class Move:
    src: str
    dst: str
    reason: str


class Refused(Exception):
    pass


_issued: dict[str, tuple[int, str]] = {}


@dataclass(frozen=True)
class Approval:
    token: str


def _digest(db, plan):
    h = hashlib.sha256()
    for r in db.q("SELECT id,src,dst,chosen FROM moves WHERE plan=? ORDER BY id", (plan,)):
        h.update(repr(tuple(r)).encode("utf-8", "surrogatepass"))
    return h.hexdigest()


def approve(db, plan) -> Approval:
    """只有畫面上的「同意，開始搬」按鈕可以呼叫。內容之後若被改過，這張同意就失效。"""
    a = Approval(secrets.token_hex(16))
    _issued[a.token] = (plan, _digest(db, plan))
    return a


def movable_roots(db):
    return [r["path"] for r in db.q("SELECT path FROM roots WHERE can_move=1")]


def check(db, src, dst, roots=None) -> str:
    """回傳不能搬的原因；空字串代表可以。"""
    roots = movable_roots(db) if roots is None else roots
    sr = next((r for r in roots if guard.inside(src, r)), None)
    dr = next((r for r in roots if guard.inside(dst, r)), None)
    if not sr:
        return "這個位置還沒開放搬移"
    if not dr:
        return "目的地不在開放搬移的位置裡"
    if why := (guard.system_reason(src, sr) or guard.system_reason(dst, dr)):
        return why
    row = db.one("SELECT locked FROM files WHERE path=?", (src,))
    if row is None:
        return "資料庫裡沒有這個檔案，請先掃描"
    if row["locked"]:
        return row["locked"]
    if (who := stay.synced(dst)) and not stay.synced(src):
        return f"那裡會自動傳到雲端（{who}）"
    if guard.too_long(dst):
        return "搬過去之後路徑會太長"
    if not guard.same_volume(src, dst):
        return "不在同一顆硬碟"
    # 中間任何一層是捷徑式資料夾都不行，免得繞出去
    p = os.path.dirname(os.path.abspath(dst))
    while guard.inside(p, dr) and guard.norm(p) != guard.norm(dr):
        if os.path.lexists(p) and guard.is_link(p):
            return "目的地經過連結資料夾"
        p = os.path.dirname(p)
    return ""


def _free(dst, taken):
    """找一個沒人用的檔名。"""
    stem, ext = os.path.splitext(dst)
    cand, i = dst, 2
    while guard.norm(cand).lower() in taken or os.path.lexists(cand):
        cand = f"{stem} ({i}){ext}"
        i += 1
    taken.add(guard.norm(cand).lower())
    return cand


def create(db, title, moves) -> tuple[int | None, list[tuple[str, str]]]:
    """存成待同意的計畫。回傳（計畫編號, 被擋下的清單）。"""
    roots = movable_roots(db)
    taken, good, bad, seen = set(), [], [], set()
    for m in moves:
        folder, name = os.path.split(m.dst)
        dst = os.path.join(folder, guard.safe_name(name))
        key = guard.norm(m.src)
        if key in seen or key == guard.norm(dst):
            continue
        seen.add(key)
        why = check(db, m.src, dst, roots)
        try:
            st = os.stat(m.src)
        except OSError:
            why = why or "檔案已經不在了"
        if why:
            bad.append((m.src, why))
            continue
        good.append((m.src, _free(dst, taken), st.st_size, st.st_mtime, m.reason))
    if not good:
        return None, bad
    con = db.con
    pid = con.execute("INSERT INTO plans(title,created,status) VALUES(?,?,'waiting')",
                      (title, dt.datetime.now().isoformat(" ", "seconds"))).lastrowid
    con.executemany("INSERT INTO moves(plan,src,dst,size,mtime,reason) VALUES(?,?,?,?,?,?)", [(pid, *g) for g in good])
    con.commit()
    return pid, bad


def narrow(db, plan, keep, title) -> int | None:
    """「只要 2015 年的就好」：照原本的計畫留下一部分，另列一份新的，舊的作廢。一樣要他按同意才會搬。"""
    if not (p := db.one("SELECT status FROM plans WHERE id=?", (plan,))) or p["status"] != "waiting":
        return None
    rows = [r for r in db.q("SELECT * FROM moves WHERE plan=? AND chosen=1 ORDER BY id", (plan,)) if keep(r)]
    new, _ = create(db, title, [Move(r["src"], r["dst"], r["reason"]) for r in rows]) if rows else (None, [])
    if new:
        db.run("UPDATE plans SET status='cancelled' WHERE id=?", (plan,))
    return new


def _mkdirs(db, plan, folder):
    todo = []
    p = folder
    while not os.path.isdir(p):
        todo.append(p)
        p = os.path.dirname(p)
    for p in reversed(todo):
        os.mkdir(p)
        db.run("INSERT INTO made_dirs VALUES(?,?)", (plan, p))


def _say(e) -> str:
    """Windows 的錯誤翻成看得懂的話。"""
    code = getattr(e, "winerror", None)
    if code in (32, 33):
        return "這個檔案正被別的程式開著，關掉再試"
    if code == 5 or code is None and isinstance(e, PermissionError):
        return "Windows 不讓動這個檔案（沒有權限）"
    if code in (112, 39):
        return "硬碟滿了"
    if code in (2, 3, 21, 1167) or code is None and isinstance(e, FileNotFoundError):
        return "找不到檔案，可能硬碟拔掉了"
    return e.strerror or str(e)


def _rename(src, dst):
    if os.path.lexists(dst):
        raise FileExistsError("目的地已經有同名檔案")
    os.rename(src, dst)


def _relocate(db, src, dst):
    db.con.execute("DELETE FROM files WHERE path=?", (dst,))
    db.con.execute("UPDATE files SET path=?,folder=?,name=?,ext=? WHERE path=?",
                   (dst, os.path.dirname(dst), os.path.basename(dst), os.path.splitext(dst)[1].lower(), src))


def execute(db, plan, approval: Approval, progress=lambda i, n: None, stop=lambda: False):
    issued = _issued.pop(getattr(approval, "token", None), None)
    if issued is None or issued[0] != plan:
        raise Refused("沒有使用者的同意，不能搬檔案")
    if issued[1] != _digest(db, plan):
        raise Refused("計畫內容在同意之後改過了，請重新確認")
    if db.one("SELECT status FROM plans WHERE id=?", (plan,))["status"] != "waiting":
        raise Refused("這個計畫已經執行過了")
    rows = db.q("SELECT * FROM moves WHERE plan=? AND chosen=1 AND status='planned' ORDER BY id", (plan,))
    db.run("UPDATE plans SET status='running' WHERE id=?", (plan,))
    done = skipped = 0
    for i, r in enumerate(rows):
        if stop():
            break
        why = check(db, r["src"], r["dst"])
        try:
            if not why:
                st = os.stat(r["src"])
                if st.st_size != r["size"] or abs(st.st_mtime - r["mtime"]) > 0.001:
                    why = "檔案在計畫之後改過了"
            if not why:
                _mkdirs(db, plan, os.path.dirname(r["dst"]))
                db.run("UPDATE moves SET status='moving' WHERE id=?", (r["id"],))
                _rename(r["src"], r["dst"])
                _relocate(db, r["src"], r["dst"])
                db.run("UPDATE moves SET status='done' WHERE id=?", (r["id"],))
                done += 1
        except OSError as e:
            why = _say(e)
        if why:
            skipped += 1
            db.run("UPDATE moves SET status='skipped',note=? WHERE id=?", (why, r["id"]))
        progress(i + 1, len(rows))
    db.run("UPDATE plans SET status=? WHERE id=?", ("done" if done else "cancelled", plan))
    return {"done": done, "skipped": skipped, "left": len(rows) - done - skipped}


def undo(db, plan, progress=lambda i, n: None):
    """整批搬回原位。搬走後被改過內容的檔案也會搬回；原位置被佔用的就留著並告知。"""
    rows = db.q("SELECT * FROM moves WHERE plan=? AND status='done' ORDER BY id DESC", (plan,))
    back, stuck = 0, []
    for i, r in enumerate(rows):
        try:
            if not os.path.lexists(r["dst"]):
                raise OSError("檔案已經不在搬過去的位置")
            os.makedirs(os.path.dirname(r["src"]), exist_ok=True)
            db.run("UPDATE moves SET status='undoing' WHERE id=?", (r["id"],))
            _rename(r["dst"], r["src"])
            _relocate(db, r["dst"], r["src"])
            db.run("UPDATE moves SET status='undone' WHERE id=?", (r["id"],))
            back += 1
        except OSError as e:
            db.run("UPDATE moves SET status='done',note=? WHERE id=?", (_say(e), r["id"]))
            stuck.append((r["dst"], _say(e)))
        progress(i + 1, len(rows))
    for d in db.q("SELECT path FROM made_dirs WHERE plan=? ORDER BY LENGTH(path) DESC", (plan,)):
        try:
            os.rmdir(d["path"])       # 只有空的才會成功
        except OSError:
            pass
    if not stuck:
        db.run("UPDATE plans SET status='undone' WHERE id=?", (plan,))
    return {"back": back, "stuck": stuck}


def recover(db):
    """上次若突然關機，開程式時把「搬到一半」的紀錄對清楚。"""
    fixed = 0
    for r in db.q("SELECT * FROM moves WHERE status IN('moving','undoing')"):
        s, d = os.path.lexists(r["src"]), os.path.lexists(r["dst"])
        if d and not s:
            _relocate(db, r["src"], r["dst"])
            state = "done"
        elif s and not d:
            _relocate(db, r["dst"], r["src"])
            state = "undone" if r["status"] == "undoing" else "skipped"
        elif not s and not any(os.path.isdir(x["path"]) and guard.inside(r["src"], x["path"]) for x in db.q("SELECT path FROM roots")):
            continue            # 硬碟沒插：現在看不出搬了沒有，等插回來再核對
        else:
            state = "skipped"
        db.run("UPDATE moves SET status=?,note='上次中斷後已核對' WHERE id=?", (state, r["id"]))
        fixed += 1
    for p in db.q("SELECT id FROM plans WHERE status='running' AND id NOT IN (SELECT plan FROM moves WHERE status IN('moving','undoing'))"):
        has = db.one("SELECT 1 FROM moves WHERE plan=? AND status='done'", (p["id"],))
        db.run("UPDATE plans SET status=? WHERE id=?", ("done" if has else "cancelled", p["id"]))
    return fixed
