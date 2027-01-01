"""要測的模型，和找電腦裡已經有的檔案。只看檔名和大小，不搬、不複製、不改。"""
from __future__ import annotations
import os
from pathlib import Path
from butler import models
from butler.hardware import Model



class Pick(Model):
    """一個可以測的模型。大小和指紋抄自 Google 在 Hugging Face 的官方頁面（2027-01-01 查），授權都是 Apache 2.0。"""
    def __init__(self, short, hint, about, size, repo, file, sha):
        super().__init__(file, short, size >> 20, 0, url=f"https://huggingface.co/google/{repo}/resolve/main/{file}", sha256=sha)
        self.short, self.hint, self.about, self.size = short, hint, about, size

    @property
    def gb(self):
        return f"{self.size / 1e9:.2f} GB"


MODELS = [
    Pick("Gemma 4 12B", "先測這個", "Google 出的，小管家想換的就是它", 6_975_879_296, "gemma-4-12B-it-qat-q4_0-gguf", "gemma-4-12b-it-qat-q4_0.gguf",
         "93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b"),
    Pick("Gemma 4 E4B", "可以不測", "比較小，應該比較快，但沒那麼聰明", 5_154_941_280, "gemma-4-E4B-it-qat-q4_0-gguf", "gemma-4-E4B_q4_0-it.gguf",
         "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee"),
    Pick("Gemma 4 26B", "可以不測", "最聰明，每次只動用一小部分，可能不會比 12B 慢", 14_439_363_584, "gemma-4-26B-A4B-it-qat-q4_0-gguf", "gemma-4-26B_q4_0-it.gguf",
         "3eca3b8f6d7baf218a7dd6bba5fb59a56ee25fe2d567b6f5f589b4f697eca51d"),
]


def wrong(p, size) -> str:
    """這個檔案能不能用。可以就回傳空字串，不行就回傳白話原因。"""
    p = Path(p)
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


def search(folders, size) -> Path | None:
    """只看這幾個資料夾裡面第一層的 .gguf，不往下翻，也不掃硬碟（Archie 12/30）。"""
    for d in folders:
        try:
            for p in sorted(Path(d).glob("*.gguf")):
                if not wrong(p, size):
                    return p
        except OSError:
            continue
    return None


def downloaded(folder, m) -> tuple[Path | None, str]:
    """按了「我下載好了」。回傳（檔案, 原因）。"""
    f, why = models.find(folder, m)
    if f and (bad := wrong(f, m.size)):
        return None, bad
    return f, why
