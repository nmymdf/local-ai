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
