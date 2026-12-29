"""產生整理建議（只產生清單，不碰檔案）。原則：人取的資料夾名稱一律保留，不把有意義的分類打散。"""
from __future__ import annotations
import os
import re
from . import classify, scan
from .guard import safe_name
from .plans import Move

BASE = "整理好的資料"
CHECK = "待確認"
SIDE = {".aae", ".xmp", ".thm"}


def root_for(db, path):
    return db.one("SELECT root FROM files WHERE path=?", (path,))["root"]


def _event(folder, root):
    """離檔案最近、有意義的資料夾名稱。"""
    rel = os.path.relpath(folder, root).replace("\\", "/")
    parts = [] if rel == "." else rel.split("/")
    if parts and parts[0] in (BASE, CHECK):
        return None                       # 已經整理過的不再動
    for p in reversed(parts):
        if classify.meaningful_folder(p):
            return re.sub(r"^[\s._\-]*(19|20)\d\d[\s._\-年]*(?=\D*\S)", "", p).strip(" ._-") or p
    return ""


def media(db, root, kinds=("照片", "影片"), year=None, words=None):
    sql = f"SELECT * FROM files WHERE root=? AND locked='' AND kind IN({','.join('?' * len(kinds))})"
    a = [root, *kinds]
    if year:
        sql += " AND taken LIKE ?"
        a.append(f"{int(year)}%")
    out, sides = [], {}
    for r in db.q("SELECT path,folder,name,ext FROM files WHERE root=? AND locked='' AND ext IN('.aae','.xmp','.thm')", (root,)):
        sides.setdefault((r["folder"], os.path.splitext(r["name"])[0].lower()), []).append(r)
    from .db import like
    for w in words or []:
        sql += " AND path LIKE ? ESCAPE '\\'"
        a.append(like(w))
    for r in db.q(sql + " ORDER BY taken,path", a):
        ev = _event(r["folder"], root)
        if ev is None:
            continue
        guessed = "推測" in (r["date_source"] or "")
        top = "截圖" if r["kind"] == "截圖" else "照片與影片"
        if not r["taken"] or (guessed and not ev):
            sub = [top, "日期不確定"]
            why = "找不到拍攝日期"
        else:
            y, m = r["taken"][:4], r["taken"][5:7]
            sub = [top, y, safe_name(ev) if ev else f"{y}-{m}"]
            why = f"{r['date_source']}：{r['taken'][:10]}" + (f"，保留「{ev}」" if ev else "")
        folder = os.path.join(root, BASE, *sub)
        out.append(Move(r["path"], os.path.join(folder, r["name"]), why))
        for s in sides.get((r["folder"], os.path.splitext(r["name"])[0].lower()), []):
            out.append(Move(s["path"], os.path.join(folder, s["name"]), "跟著照片一起搬"))
    return out


def duplicates(db, root):
    """每一組留一個，其他的集中到「待確認」，不刪除。只處理同一個位置裡的重複。"""
    out = []
    for g in scan.duplicate_groups(db):
        mine = [r for r in g if r["root"] == root]
        if len(mine) < 2:
            continue
        keep = mine[0]
        for r in mine[1:]:
            rel = os.path.relpath(r["path"], root)
            if rel.replace("\\", "/").startswith(CHECK + "/"):
                continue
            out.append(Move(r["path"], os.path.join(root, CHECK, "重複檔案", rel), f"和「{os.path.relpath(keep['path'], root)}」一模一樣"))
    return out


def loose(db, root):
    """散落在桌面、下載、最外層的檔案，依種類收好。放在有意義資料夾裡的不動。"""
    place = {"文件": "文件", "試算表": "文件", "簡報": "文件", "PDF": "文件", "音樂": "音樂", "壓縮檔": "壓縮檔",
             "安裝程式": "安裝程式", "設計檔": "設計檔", "信件": "信件"}
    out = []
    for r in db.q("SELECT * FROM files WHERE root=? AND locked=''", (root,)):
        if r["kind"] not in place or _event(r["folder"], root) != "":
            continue
        sub = ["重要文件", r["important"]] if r["important"] else [place[r["kind"]]]
        if not r["important"] and place[r["kind"]] == "文件":
            sub.append({"試算表": "試算表", "簡報": "簡報", "PDF": "PDF"}.get(r["kind"], "文字文件"))
        out.append(Move(r["path"], os.path.join(root, BASE, *map(safe_name, sub), r["name"]),
                        f"散落的{r['kind']}" + (f"，看起來是{r['important']}" if r["important"] else "")))
    return out
