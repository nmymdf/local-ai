"""掃描硬碟。只讀不寫，隨時可以停，下次接著掃（沒變的檔案不重讀）。"""
from __future__ import annotations
import datetime as dt
import hashlib
import os
from . import classify, dates, guard

DATED = {"照片", "截圖", "影片"}


class Stopped(Exception):
    pass


def scan(db, root, progress=lambda n, b, p: None, stop=lambda: False):
    root = os.path.abspath(str(root))
    if not os.path.isdir(root):
        raise FileNotFoundError(f"找不到這個位置：{root}")
    con = db.con
    now = dt.datetime.now().isoformat(" ", "seconds")
    sid = con.execute("INSERT INTO scans(root,started) VALUES(?,?)", (root, now)).lastrowid
    con.execute("INSERT OR IGNORE INTO roots(path) VALUES(?)", (root,))
    con.commit()
    n = total = errors = locked_dirs = 0
    failed: list[str] = []
    stack = [(root, "")]
    try:
        while stack:
            folder, unit = stack.pop()
            if stop():
                raise Stopped()
            try:
                with os.scandir(folder) as it:
                    entries = list(it)
            except OSError:
                errors += 1
                failed.append(folder)
                continue
            if not unit and folder != root and guard.is_unit([e.name for e in entries], folder):
                unit = "程式或專案的一部分"
            for e in entries:
                try:
                    if e.is_symlink() or guard.is_link(e.path):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if guard.system_reason(e.path, root):
                            locked_dirs += 1
                            continue
                        stack.append((e.path, unit))
                        continue
                    if not e.is_file(follow_symlinks=False):
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    errors += 1
                    failed.append(e.path)
                    continue
                if e.name.lower() in guard.JUNK_FILES:
                    continue
                n += 1
                total += st.st_size
                _store(con, e, st, root, folder, unit, sid)
                if n % 500 == 0:
                    con.commit()
                    progress(n, total, folder)
                    if stop():
                        raise Stopped()
        # 掃完才清掉已經不在的檔案；讀不到的資料夾（例如權限或接觸不良）保留舊資料
        gone = con.execute("SELECT id,path FROM files WHERE root=? AND scan<>?", (root, sid)).fetchall()
        dead = [(r["id"],) for r in gone if not any(guard.inside(r["path"], f) for f in failed)]
        con.executemany("DELETE FROM files WHERE id=?", dead)
        con.execute("UPDATE scans SET finished=?,files=?,bytes=?,errors=?,locked_dirs=? WHERE id=?",
                    (dt.datetime.now().isoformat(" ", "seconds"), n, total, errors, locked_dirs, sid))
    finally:
        con.commit()
    progress(n, total, "")
    return {"files": n, "bytes": total, "errors": errors, "locked_dirs": locked_dirs}


def _store(con, e, st, root, folder, unit, sid):
    old = con.execute("SELECT id,size,mtime FROM files WHERE path=?", (e.path,)).fetchone()
    kind = classify.kind_of(e.name)
    imp = classify.importance(e.name, kind)
    locked = guard.system_reason(e.path, root) or unit or ("只存在雲端" if guard.cloud_only(st) else "")
    link = f"{st.st_dev}:{st.st_ino}" if st.st_nlink > 1 and st.st_ino else None
    if old and old["size"] == st.st_size and abs(old["mtime"] - st.st_mtime) < 0.001:
        con.execute("UPDATE files SET scan=?,root=?,kind=?,important=?,locked=?,hardlink=? WHERE id=?",
                    (sid, root, kind, imp, locked, link, old["id"]))
        return
    taken = src = lat = lon = None
    if kind in DATED and not locked:
        taken, src, lat, lon = dates.best_date(e.path, kind, st.st_mtime)
    con.execute(
        "INSERT INTO files(path,root,folder,name,ext,size,mtime,kind,important,locked,taken,date_source,lat,lon,hardlink,scan)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET root=excluded.root,size=excluded.size,"
        "mtime=excluded.mtime,kind=excluded.kind,important=excluded.important,locked=excluded.locked,taken=excluded.taken,"
        "date_source=excluded.date_source,lat=excluded.lat,lon=excluded.lon,hardlink=excluded.hardlink,scan=excluded.scan,"
        "quick=NULL,full=NULL",
        (e.path, root, folder, e.name, os.path.splitext(e.name)[1].lower(), st.st_size, st.st_mtime, kind, imp, locked,
         taken, src, lat, lon, link, sid))


def full_hash(path, stop=lambda: False) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(4 << 20):
            h.update(b)
            if stop():
                raise Stopped()
    return h.hexdigest()


def quick_hash(path, size) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for at in (0, max(0, size // 2 - 32768), max(0, size - 65536)):
            f.seek(at)
            h.update(f.read(65536))
    return h.hexdigest()


def hash_duplicates(db, progress=lambda i, n: None, stop=lambda: False):
    """三關找重複：大小一樣 → 頭中尾一樣 → 整個檔案一模一樣。三關都過才算重複。"""
    con = db.con
    base = "locked='' AND size>0"
    def work(col, rows, fn):
        for i, r in enumerate(rows):
            if stop():
                con.commit()
                raise Stopped()
            try:
                st = os.stat(r["path"])
                val = fn(r) if st.st_size == r["size"] and abs(st.st_mtime - r["mtime"]) < 0.001 else None
            except OSError:
                val = None
            if val:
                con.execute(f"UPDATE files SET {col}=? WHERE id=?", (val, r["id"]))
            if i % 100 == 0:
                con.commit()
                progress(i, len(rows))
        con.commit()
    rows = con.execute(f"SELECT id,path,size,mtime FROM files WHERE {base} AND quick IS NULL AND size IN "
                       f"(SELECT size FROM files WHERE {base} GROUP BY size HAVING COUNT(*)>1)").fetchall()
    work("quick", rows, lambda r: quick_hash(r["path"], r["size"]))
    rows = con.execute(f"SELECT id,path,size,mtime FROM files WHERE {base} AND full IS NULL AND (size,quick) IN "
                       f"(SELECT size,quick FROM files WHERE {base} AND quick IS NOT NULL GROUP BY size,quick HAVING COUNT(*)>1)").fetchall()
    work("full", rows, lambda r: full_hash(r["path"], stop))


def compare(db, src, dst, progress=lambda i, n: None, stop=lambda: False, content=True):
    """核對複製有沒有完整：src 裡的每個檔案，dst 同樣位置都要有而且一樣。只讀不寫。
    先各自掃描過才能比。content=True 會把兩邊整個讀一遍，最準但很久。"""
    def table(root):
        return {os.path.normcase(os.path.relpath(r["path"], root)): r for r in
                db.con.execute("SELECT path,size,mtime,locked FROM files WHERE root=?", (root,))}
    a, b = table(os.path.abspath(str(src))), table(os.path.abspath(str(dst)))
    out = {"same": 0, "missing": [], "different": [], "unread": [], "extra": len(b.keys() - a.keys()), "checked": content}
    for i, (rel, r) in enumerate(sorted(a.items())):
        if stop():
            raise Stopped()
        o = b.get(rel)
        if o is None:
            out["missing"].append(r["path"])
        elif o["size"] != r["size"]:
            out["different"].append(r["path"])
        elif content:
            try:
                same = r["locked"] != "只存在雲端" and full_hash(r["path"], stop) == full_hash(o["path"], stop)
                if same:
                    out["same"] += 1
                else:
                    out["different" if r["locked"] != "只存在雲端" else "unread"].append(r["path"])
            except OSError:
                out["unread"].append(r["path"])
        else:
            out["same"] += 1
        if i % 50 == 0:
            progress(i, len(a))
    return out


def duplicate_groups(db):
    rows = db.q("SELECT * FROM files WHERE locked='' AND full IS NOT NULL AND full IN "
                "(SELECT full FROM files WHERE locked='' AND full IS NOT NULL GROUP BY full HAVING COUNT(*)>1) ORDER BY size DESC, full")
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["full"], []).append(r)
    out = []
    for g in groups.values():
        seen, uniq = set(), []
        for r in g:                      # 同一個檔案的兩個名字（硬連結）不算重複，搬走也不會省空間
            if r["hardlink"] and r["hardlink"] in seen:
                continue
            seen.add(r["hardlink"])
            uniq.append(r)
        if len(uniq) > 1:
            out.append(sorted(uniq, key=_keep_order))
    return out


_COPY = ("copy", "複製", "副本", "(1)", "(2)", "(3)", "備份", "backup")


def _keep_order(r):
    """要留哪一個：先留在有意義資料夾裡的、檔名不像複製品的、路徑短的。"""
    parts = os.path.relpath(r["folder"], r["root"]).replace("\\", "/").split("/")
    good = sum(classify.meaningful_folder(p) for p in parts if p != ".")
    copyish = sum(w in (r["name"] + "/" + "/".join(parts)).lower() for w in _COPY)
    return (copyish, -good, len(r["path"]), r["path"])
