"""找電腦裡已經有的 9B 模型。只看檔名和大小，不搬、不複製、不改。"""
from __future__ import annotations
import os
from pathlib import Path
from butler import models
from butler.hardware import CATALOG

MODEL = next(m for m in CATALOG if m.file == "Qwen3.5-9B-Q4_K_M.gguf")
SIZE = 5_680_522_464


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


def places(app: Path, downloads=None) -> list[Path]:
    """固定只看這幾個地方：程式旁邊、小管家放模型的地方、下載、桌面、文件。"""
    home, data = Path.home(), os.environ.get("LOCALAPPDATA")
    out = [app, app / "models", *([Path(data) / "LocalButler" / "models"] if data else []),
           *([Path(downloads)] if downloads else []), home / "Downloads", home / "Desktop", home / "Documents"]
    return list(dict.fromkeys(out))


def search(folders, size=None) -> Path | None:
    """只看這幾個資料夾裡面第一層的 .gguf，不往下翻，也不掃硬碟（Archie 12/30）。"""
    for d in folders:
        try:
            for p in sorted(Path(d).glob("*.gguf")):
                if not wrong(p, size):
                    return p
        except OSError:
            continue
    return None


def downloaded(folder) -> tuple[Path | None, str]:
    """按了「我下載好了」。回傳（檔案, 原因）。"""
    f, why = models.find(folder, MODEL)
    if f and (bad := wrong(f)):
        return None, bad
    return f, why
