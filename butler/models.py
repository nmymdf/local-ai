"""安裝 AI 模型。小管家自己不上網：請瀏覽器下載，下載好之後由這裡找到、核對、放好。
模型放在使用者資料夾，以後更新小管家不用重新下載。"""
from __future__ import annotations
import hashlib
import os
import re
import shutil
from pathlib import Path


class Problem(Exception):
    """給使用者看的說明，直接用白話。"""


def find(folder, m) -> tuple[Path | None, str]:
    """在「下載」裡找這個模型。回傳（檔案, 狀況）。"""
    folder = Path(folder)
    if not folder.is_dir():
        return None, "找不到「下載」資料夾"
    stem, ext = os.path.splitext(m.file)
    rx = re.compile(re.escape(stem) + r"( ?\(\d+\))?" + re.escape(ext) + "$", re.I)
    part = short = False
    for p in folder.iterdir():
        n = p.name.lower()
        if n.startswith(stem.lower()) and n.endswith((".crdownload", ".part", ".partial", ".download")):
            part = True
        elif rx.match(p.name) and p.is_file():
            if abs((p.stat().st_size >> 20) - m.mib) <= 1:
                return p, ""
            short = True
    if n_unconfirmed(folder) or part:
        return None, "還在下載，請等瀏覽器下載完再按一次"
    return None, "檔案不完整，請重新下載一次" if short else "在「下載」裡還沒看到這個檔案"


def n_unconfirmed(folder) -> bool:
    return any(p.name.lower().startswith(("unconfirmed", "未確認")) and p.suffix == ".crdownload" for p in Path(folder).iterdir())


def install(src: Path, m, home: Path, progress=lambda a, b: None, stop=lambda: False) -> Path:
    d = Path(home) / "models"
    d.mkdir(parents=True, exist_ok=True)
    size = src.stat().st_size
    if shutil.disk_usage(d).free < size + (2 << 30):
        raise Problem("放小管家資料的硬碟空間不夠，請先空出一些空間")
    tmp, dst = d / (m.file + ".installing"), d / m.file
    h, done = hashlib.sha256(), 0
    with open(src, "rb") as f, open(tmp, "wb") as g:
        while b := f.read(8 << 20):
            h.update(b)
            g.write(b)
            done += len(b)
            progress(done, size)
            if stop():
                raise Problem("已停止")
    if h.hexdigest() != m.sha256:
        raise Problem("檔案和官方的不一樣，可能下載時壞掉了。為了安全不使用，請重新下載")
    if not dst.exists():
        os.rename(tmp, dst)
    return dst


# ---------------------------------------------------------------- 和別的程式共用同一個模型檔（只讀，不複製、不搬）
def _sum(p, stop=lambda: False) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(8 << 20):
            if stop():
                return ""
            h.update(b)
    return h.hexdigest()


def genuine(db, p: Path, m, stop=lambda: False) -> bool:
    """是不是官方那一個檔。檔案很大，核對過就記住；大小或時間變了才重新核對。"""
    try:
        st = p.stat()
        if abs((st.st_size >> 20) - m.mib) > 1:
            return False
        key, mark = "model_ok:" + str(p), f"{st.st_size}|{st.st_mtime_ns}|{m.sha256}"
        if db.get(key) == mark:
            return True
        if _sum(p, stop) != m.sha256:
            return False
    except OSError:                                        # 外接硬碟沒插、沒有權限
        return False
    db.set(key, mark)
    return True


def shared(db, catalog, stop=lambda: False) -> list[Path]:
    """他說過的位置，加上掃描硬碟時看到的，找出已經有的模型檔，就不用再下載一次。"""
    out = []
    for m in catalog:
        at = [db.get("model_at")] if os.path.basename(db.get("model_at").replace("\\", "/")).lower() == m.file.lower() else []
        at += [r["path"] for r in db.q("SELECT path FROM files WHERE name=? COLLATE NOCASE ORDER BY id LIMIT 5", (m.file,))]
        if p := next((Path(x) for x in at if genuine(db, Path(x), m, stop)), None):
            out.append(p)
    return out


_AT = re.compile(r"(模型|大腦|gguf)", re.I)
_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\n「」\"<>|?*]*|\\\\[^\n「」\"<>|?*]+|(?<![\w/])/[^\n「」\"<>|?*]+")


def _there(p) -> bool:
    try:
        return p.is_file()
    except OSError:
        return False


def told(db, user, catalog) -> str:
    """「AI 模型在 D:\\模型\\gemma-4-26B_q4_0-it.gguf」：記住位置。說資料夾也可以。不是在說這件事就回傳空字串。"""
    g = _PATH.search(user)
    bare = bool(g) and re.fullmatch(r"[\s\"「」]*" + re.escape(g[0]) + r"[\s\"「」。]*", user) and g[0].strip().lower().endswith(".gguf")       # 只貼了檔案的位置
    if not bare and (not _AT.search(user) or not re.search(r"在|用|放|位置|路徑|共用", user)):
        return ""
    if not g:                                              # 「模型放在 E 槽」：只看那一層，不翻整顆硬碟
        d = re.search(r"(?<![A-Za-z])([A-Za-z])\s*(?:槽|碟|磁碟機?|硬碟|:|：)", user)
        if not d or not re.search(r"(AI|大腦|gguf|26B|Gemma).{0,12}(在|放|用)|模型.{0,6}(在|放在)", user, re.I) or re.search(r"照片|飛機|3D|車|[？?]|哪", user):
            return ""
        top = Path(f"{d[1].upper()}:\\")
        hit = next((x for x in (top / m.file for m in catalog) if _there(x)), None)
        if not hit:
            return (f"{d[1].upper()} 槽最外層沒有看到模型檔，我不會自己翻整顆硬碟。請告訴我完整的位置：\n在檔案總管找到「{catalog[-1].file}」，"
                    "按右鍵選「複製路徑」，貼到這裡送出就好。說一次就會記住。")
        g = re.match(r".+", str(hit))
    said = re.sub(r"(這裡|裡面|這個資料夾|資料夾|那裡|裡)?[，。！!、 ]*$", "", g[0]).strip()
    if m := re.search(r"\.gguf", said, re.I):
        said = said[:m.end()]
    if re.match(r"[\\/]{2}", said):                          # 去看一眼就等於連到那台電腦
        return "這是別台電腦上的位置，我不去連。請把模型檔放在這台電腦的硬碟裡，再告訴我位置。"
    return use(db, Path(said), catalog)


def use(db, p, catalog) -> str:
    """記住這個位置（檔案或資料夾）。只讀，不複製、不搬。"""
    names = {m.file.lower(): m for m in catalog}
    said = str(p)
    try:
        found = [x for x in (sorted(p.iterdir()) if p.is_dir() else [p]) if x.name.lower() in names and x.is_file()]
    except OSError:
        found = []
    if not found:
        return f"我在「{said}」沒有看到認得的模型檔。檔名要是「{catalog[-1].file}」，請再看一下位置對不對。"
    best = max(found, key=lambda x: names[x.name.lower()].smart)
    m = names[best.name.lower()]
    if abs((best.stat().st_size >> 20) - m.mib) > 1:
        return f"「{best.name}」的大小不對，可能沒有下載完，我先不用。"
    db.set("model_at", str(best))
    return f"記住了，以後就用這一個：「{best}」。我只會讀它，不會複製、也不會搬動。\n把小管家關掉再打開，核對過是官方的檔案就會開始用；第一次核對要等一下。"
