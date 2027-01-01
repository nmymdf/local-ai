"""認得這台電腦的顯示卡和記憶體，自動挑引擎和模型。每次開啟都重看一次，換了顯示卡會自己發現。"""
from __future__ import annotations
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

GB = 1024                          # 以下大小都用 MiB


@dataclass
class GPU:
    dev: str                       # 引擎裡的代號，例如 CUDA0、Vulkan0
    name: str
    total: int
    free: int


@dataclass
class Model:
    file: str
    title: str
    mib: int                       # 檔案大小
    smart: int                     # 越大越聰明
    moe: bool = False              # 這種模型大部分放記憶體也還算快
    url: str = ""
    sha256: str = ""


_HF = "https://huggingface.co/google/{}/resolve/main/{}"
# 都用 Google 官方的 Gemma 4（Apache-2.0），大小和指紋抄自官方頁面（2027-01-01 查）。Archie 不要用千問，不要加回來
CATALOG = [
    Model("gemma-4-E4B_q4_0-it.gguf", "輕便（Gemma 4 E4B）", 4916, 2, url=_HF.format("gemma-4-E4B-it-qat-q4_0-gguf", "gemma-4-E4B_q4_0-it.gguf"),
          sha256="676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee"),
    Model("gemma-4-12b-it-qat-q4_0.gguf", "中等（Gemma 4 12B）", 6652, 3, url=_HF.format("gemma-4-12B-it-qat-q4_0-gguf", "gemma-4-12b-it-qat-q4_0.gguf"),
          sha256="93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b"),
    Model("gemma-4-26B_q4_0-it.gguf", "標準（Gemma 4 26B）", 13770, 4, True, _HF.format("gemma-4-26B-A4B-it-qat-q4_0-gguf", "gemma-4-26B_q4_0-it.gguf"),
          "3eca3b8f6d7baf218a7dd6bba5fb59a56ee25fe2d567b6f5f589b4f697eca51d"),
]
# Archie 2027-01-01 定案：和紫微斗數、影音工坊共用這一個。記憶體放得下就用它，慢就老實說，不自己換小的
STANDARD = CATALOG[-1].file
LIGHT = 5 * GB                     # 這麼小的模型，沒有顯示卡也還順
_DEV = re.compile(r"^\s*(\w+): (.+?) \((\d+) MiB, (\d+) MiB free\)", re.M)


def ram_mib() -> int:
    if os.name == "nt":
        import ctypes
        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(x, ctypes.c_ulonglong) for x in "abcdefg"]]
        m = M()
        m.n = ctypes.sizeof(M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.a >> 20
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") >> 20


def parse_devices(text) -> list[GPU]:
    return [GPU(d, n.strip(), int(t), int(f)) for d, n, t, f in _DEV.findall(text) if int(t) > 0]


def _ask(exe) -> list[GPU]:
    try:
        r = subprocess.run([exe, "--list-devices"], capture_output=True, timeout=40, creationflags=0x08000000 if os.name == "nt" else 0)
        return parse_devices((r.stdout + r.stderr).decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError):
        return []


# NVIDIA 專用版最快；10 系列（Pascal）和更早的卡，新的 CUDA 13 不支援，會自動改用 12 版；AMD、Intel 用 Vulkan 版
ORDER = ("cuda13", "cuda12", "vulkan", "cpu")


def _exe(folder: Path):
    """只認執行檔本身；旁邊還有 llama-server-impl.dll 這種零件，不能拿錯。"""
    return next((str(folder / n) for n in ("llama-server.exe", "llama-server") if (folder / n).is_file()), None)


def engines(base: Path) -> list[tuple[str, str]]:
    out = []
    for kind in ORDER:
        if exe := _exe(base / "engine" / kind):
            out.append((kind, exe))
    if exe := _exe(base / "engine"):
        out.append(("single", exe))
    return out


@dataclass
class Choice:
    engine: str = ""
    exe: str | None = None
    gpu: GPU | None = None
    ram: int = 0
    model: str | None = None
    mode: str = ""                 # 全部在顯示卡／一部分在顯示卡／只用處理器
    args: list[str] = field(default_factory=list)
    better: Model | None = None    # 這台跑得動、但還沒下載的更聰明模型
    slow: bool = False             # better 裝了跑得動，但會慢
    speed: str = ""


def need(mib) -> int:
    """整個放進顯示卡要多少：模型＋對話空間＋運算空間。"""
    return int(mib * 1.03) + 700


def rate(mib, moe, gpu, ram) -> tuple[int, str]:
    """回傳（順不順：3 很順、2 可以、1 很慢只適合晚上、0 跑不動, 說明）。"""
    v = gpu.free if gpu else 0
    if need(mib) <= v:
        return 3, "全部在顯示卡"
    if mib + 4 * GB > ram + v * 0.8:        # 要留 4GB 給 Windows
        return 0, "記憶體不夠"
    if gpu and v * 0.85 >= need(mib) * 0.5:
        return 2, "一部分在顯示卡"
    if moe or mib < LIGHT:
        return 2 if mib < LIGHT else 1, "一部分在顯示卡" if gpu else "只用處理器"
    return 1, "大部分用處理器"


def choose(gpus_by_engine, ram, models: list[Path], prefer="") -> Choice:
    """gpus_by_engine：[(種類, 執行檔, [GPU])]，依優先順序。"""
    c = Choice(ram=ram)
    usable = [(k, e, max(g, key=lambda x: x.free)) for k, e, g in gpus_by_engine if g]
    if usable:
        # 同一張卡選排在前面的引擎；有兩張卡時選記憶體大的
        best = max(x[2].total for x in usable)
        c.engine, c.exe, c.gpu = next(x for x in usable if x[2].total >= best * 0.95)
    elif gpus_by_engine:
        c.engine, c.exe, _ = gpus_by_engine[-1]
    size = lambda p: p.stat().st_size >> 20

    def fine(name, mib, moe):
        """幾分順。標準模型每次只動用一小部分，只要放得下就算「可以」。"""
        lv = rate(mib, moe, c.gpu, ram)[0]
        return 2 if lv == 1 and name.lower() == STANDARD.lower() else lv
    known = {m.file.lower(): m for m in CATALOG}
    def score(p):
        m = known.get(p.name.lower())
        lv = fine(p.name, size(p), bool(m and m.moe))
        # 聊天要順：先看順不順（到「可以」就夠），再看聰明
        return (min(lv, 2), (m.smart if m else 2), size(p))
    ok = [p for p in models if score(p)[0] > 0]
    pick = next((p for p in ok if p.name == prefer), None) or (max(ok, key=score) if ok else None)
    if pick:
        m = known.get(pick.name.lower())
        lv, c.mode = rate(size(pick), bool(m and m.moe), c.gpu, ram)
        c.speed = {3: "很順", 2: "可以", 1: "聊天可以，看長資料要等一下" if pick.name.lower() == STANDARD.lower() else "很慢，適合晚上慢慢跑"}[lv]
        c.model = str(pick)
    have = {p.name.lower() for p in models}
    now = known.get(Path(c.model).name.lower()).smart if c.model and Path(c.model).name.lower() in known else 0
    up = [m for m in CATALOG if m.file.lower() not in have and m.smart > now]
    up = [m for m in up if fine(m.file, m.mib, m.moe) >= 2]          # 只推薦跑得順的，和標準模型
    c.better = max(up, key=lambda m: m.smart) if up else None
    c.slow = bool(c.better) and rate(c.better.mib, c.better.moe, c.gpu, ram)[0] < 2
    if c.gpu:
        # 讓引擎自己把顯示卡塞滿，剩下放記憶體；小卡少留一點空間，才不會浪費
        c.args = ["--device", c.gpu.dev, "--fit", "on", "--fit-target", str(512 if c.gpu.total < 6 * GB else 1024)]
    return c


def too_small(c: Choice) -> str:
    """記憶體不夠時老實說：差多少、還能做什麼。"""
    least = min(m.mib for m in CATALOG) + 4 * GB
    return (f"這台電腦的記憶體是 {c.ram / GB:.0f} GB，跑 AI 模型至少要 {-(-least // GB)} GB，所以不能跟我聊天、請我寫東西。"
            "找檔案、找重複、整理照片、行事曆、提醒這些不用 AI 的，都照樣可以用。")


def detect(base: Path, prefer="", home: Path | None = None, shared=()) -> Choice:
    """shared：放在別的地方、和其他程式共用的模型檔（models.shared 找到並核對過的）。"""
    models = [p for d in (base / "models", *([Path(home) / "models"] if home else [])) if d.is_dir()
              for p in d.glob("*.gguf") if "mmproj" not in p.name.lower() and not p.name.lower().startswith("qwen")]           # 以前裝過的千問留在原地，不用也不動
    here = {p.name.lower() for p in models}
    models += [p for p in map(Path, shared) if p.name.lower() not in here and p.is_file()]
    return choose([(k, e, _ask(e)) for k, e in engines(base)], ram_mib(), models, prefer)


def signature(c: Choice) -> str:
    return f"{c.gpu.name}|{c.gpu.total}" if c.gpu else "沒有顯示卡"
