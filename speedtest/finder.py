"""找電腦裡已經有的 9B 模型。只看檔名和大小，不搬、不複製、不改。"""
from __future__ import annotations
import os
from collections import deque
from pathlib import Path
from butler import models
from butler.hardware import CATALOG

MODEL = next(m for m in CATALOG if m.file == "Qwen3.5-9B-Q4_K_M.gguf")
SIZE = 5_680_522_464
_SKIP = {"windows", "$recycle.bin", "system volume information", "$windows.~bt", "$windows.~ws", "windows.old", "winsxs", "node_modules", "proc", "sys", "dev"}


def wrong(p, size=None) -> str:
    """這個檔案能不能用。可以就回傳空字串，不行就回傳白話原因。"""
    p, size = Path(p), size or SIZE
    try:
        st = p.stat()
        if not p.is_file() or p.suffix.lower() != ".gguf":
            return "這不是模型檔，檔名最後要是 .gguf"
        if getattr(st, "st_file_attributes", 0) & 0x401000:      # 只在雲端、還沒抓下來的檔案，一打開就會開始下載
            return "這個檔案還在雲端，沒有真的在電腦裡"
        if st.st_size != size:
            return "檔案大小不對，可能沒有下載完，或不是同一個模型"
        with open(p, "rb") as f:
            return "" if f.read(4) == b"GGUF" else "檔案內容壞掉了，請重新下載"
    except OSError:
        return "這個檔案打不開"


def fixed_drives() -> list[Path]:
    if os.name != "nt":
        return []
    import ctypes
    k = ctypes.windll.kernel32
    bits = k.GetLogicalDrives()
    return [Path(f"{chr(65 + i)}:\\") for i in range(26) if bits >> i & 1 and k.GetDriveTypeW(f"{chr(65 + i)}:\\") == 3]


def places(app: Path, downloads=None) -> list[Path]:
    """最可能的地方先看，馬上就有答案。"""
    home, data = Path.home(), os.environ.get("LOCALAPPDATA")
    out = [app, app / "models", *([Path(data) / "LocalButler" / "models"] if data else []),
           *([Path(downloads)] if downloads else []), home / "Downloads", home / "Desktop", home / "Documents"]
    return list(dict.fromkeys(out))


def search(first, roots, seen=lambda d: None, stop=lambda: False, size=None) -> Path | None:
    """先看 first 這幾個資料夾（不往下找），再從 roots 一層一層往下找整顆硬碟。"""
    def look(d):
        """回傳（找到的檔, 下一層資料夾）。"""
        hit, sub = None, []
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            # 捷徑型資料夾不跟進去，免得繞圈圈
                            if e.name.lower() not in _SKIP and not getattr(e.stat(follow_symlinks=False), "st_reparse_tag", 0) == 0xA0000003:
                                sub.append(e.path)
                        elif hit is None and e.name.lower().endswith(".gguf") and not wrong(e.path, size):
                            hit = Path(e.path)
                    except OSError:
                        continue
        except OSError:
            pass
        return hit, sub
    for d in first:
        if stop():
            return None
        if hit := look(d)[0]:
            return hit
    q = deque(str(r) for r in roots)
    while q:
        if stop():
            return None
        d = q.popleft()
        seen(d)
        hit, sub = look(d)
        if hit:
            return hit
        q.extend(sub)
    return None


def downloaded(folder) -> tuple[Path | None, str]:
    """按了「我下載好了」。回傳（檔案, 原因）。"""
    f, why = models.find(folder, MODEL)
    if f and (bad := wrong(f)):
        return None, bad
    return f, why
