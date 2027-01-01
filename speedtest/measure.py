"""量模型在這台電腦的速度。引擎、開法、考題都和 12/30 量千問那三次一樣，才能比較。"""
from __future__ import annotations
import http.client
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from butler import hardware
from butler.llm import Engine, LLMError
from . import AUTHOR, VERSION

STEPS = ["載入模型", "問一句短的，等第一個字", "寫一段文章，看每秒幾個字", "附一長段資料，等第一個字"]
SHORT = "你好，今天天氣很好，你覺得適合做什麼？"
WRITE = "請寫一篇大約三百字的短文，題目是「秋天的山」。直接寫內容，不用標題。"
_WHAT = ["買菜", "停車", "水電", "午餐", "藥局", "加油", "書店", "電話費", "修腳踏車", "水果", "早餐", "洗衣"]
_WHERE = ["市場", "車站旁邊", "巷口", "學校對面", "河邊", "公園旁", "郵局隔壁"]


def long_text(lines=110) -> str:
    """一長段編出來的帳目，大約兩千多個字詞，和小管家平常一次要讀的量差不多。"""
    rows = [f"{1 + i // 28}月{1 + i % 28}日，{_WHERE[i * 5 % 7]}，{_WHAT[i * 7 % 12]}，{35 + i * 37 % 960}元，第{i + 1}筆。" for i in range(lines)]
    return "下面是一份帳目：\n" + "\n".join(rows) + "\n\n請用一句話說這份帳目在記什麼。"


# 千問 9B 在 Archie 電腦第三次量的結果（12/30，v1.0.1）。第一次的短句 16.5 秒是顯示卡第一次啟動，不拿來比
OLD_NAME = "千問 9B（上次）"
OLD = ["9.9 秒", "1.4 秒", "32.6 秒", "7.1 個字", "42.3 秒", "3,663 MB"]
LABELS = ["載入模型", "第一個字（問一句短的）", "第一個字（附一長段資料）", "寫字速度，每秒", "寫 300 個字", "顯示卡記憶體"]


class Stopped(Exception):
    pass


@dataclass
class PC:
    gpu: str = ""
    vram: int = 0
    cpu: str = ""
    ram: int = 0
    free: int = 0
    driver: str = ""


@dataclass
class Result:
    pc: PC
    load: float = 0
    wake: float = 0                # 載入後的第一題：含顯示卡第一次啟動，另外記
    first_short: float = 0
    first_long: float = 0
    long_tokens: int = 0
    chars: int = 0
    text: str = ""
    rate: float = 0                # 每秒幾個字
    tokens: float = 0              # 每秒幾個 token（給 Claude 看的）
    read: float = 0                # 讀長資料每秒幾個 token
    vram_used: int = 0             # 整張卡用掉多少（含 Windows 自己用的）
    vram_model: int = 0            # 其中模型用掉多少
    layers: str = ""
    ram: int = 0                   # 至少要用多少記憶體（MB）
    ram_raw: tuple = (0, 0)        # Windows 說的（自己佔用、含模型檔暫存）最高值
    engine: str = ""
    on_gpu: bool = False
    note: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 看這台電腦
def _run(cmd, wait=10) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=wait, creationflags=0x08000000 if os.name == "nt" else 0)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_smi(text) -> list[dict]:
    out = []
    for line in text.splitlines():
        c = [x.strip() for x in line.split(",")]
        if len(c) == 4 and c[1].isdigit() and c[2].isdigit():
            out.append(dict(name=c[0], total=int(c[1]), used=int(c[2]), driver=c[3]))
    return out


def smi(name="") -> dict | None:
    """問 NVIDIA 驅動程式：整張卡現在用了多少。不是 NVIDIA 就回傳 None。"""
    rows = parse_smi(_run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits"]))
    return next((r for r in rows if r["name"] in name or name in r["name"]), None) if rows else None


def cpu_name() -> str:
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return re.sub(r"\s+", " ", re.sub(r"\((R|TM)\)|CPU|@.*", "", winreg.QueryValueEx(k, "ProcessorNameString")[0], flags=re.I)).strip()
        except OSError:
            return ""
    try:
        m = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        return m[1].strip() if m else ""
    except OSError:
        return ""


def free_ram() -> int:
    if os.name == "nt":
        import ctypes
        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(x, ctypes.c_ulonglong) for x in "abcdefg"]]
        m = M()
        m.n = ctypes.sizeof(M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.b >> 20
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_AVPHYS_PAGES") >> 20


def peak_ram(proc) -> tuple[int, int]:
    """引擎最多佔了多少（MB）：（自己的，讓不出來；連同模型檔暫存，暫存的部分別的程式要用時會讓出來）。"""
    if os.name != "nt" or proc is None:
        return 0, 0
    import ctypes
    class C(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong), *[(x, ctypes.c_size_t) for x in ("peak", "now", "a", "b", "c", "d", "page", "peakpage")]]
    c = C()
    c.cb = ctypes.sizeof(C)
    ok = ctypes.windll.kernel32.K32GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)), ctypes.byref(c), c.cb)
    return (c.peakpage >> 20, c.peak >> 20) if ok else (0, 0)


def must(own, seen, file) -> int:
    """至少要留多少：自己佔用的，或模型檔本身留在記憶體的部分，看哪個大。兩份重複的不算兩次。"""
    return max(own, min(seen, file))


def look(base: Path) -> tuple[PC, hardware.Choice]:
    """顯示卡、處理器、記憶體，和要用的引擎。模型由 finder 另外找。"""
    c = hardware.choose([(k, e, hardware._ask(e)) for k, e in hardware.engines(base)], hardware.ram_mib(), [])
    pc = PC(cpu=cpu_name(), ram=c.ram, free=free_ram())
    if c.gpu:
        pc.gpu, pc.vram = c.gpu.name, c.gpu.total
        if s := smi(c.gpu.name):
            pc.vram, pc.driver = s["total"], s["driver"]
    return pc, c


def forget(path):
    """請 Windows 忘掉剛才讀過的模型內容，載入時間才是真的從硬碟讀。做不到也沒關係。"""
    if os.name == "nt":
        import ctypes
        f = ctypes.windll.kernel32.CreateFileW
        f.restype = ctypes.c_void_p
        h = f(str(path), 0x80000000, 7, None, 3, 0x20000000, None)          # 只讀，不經過快取
        if h and h != ctypes.c_void_p(-1).value:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))


# ---------------------------------------------------------------- 引擎
class Meter(Engine):
    """小管家的引擎，多留一份完整紀錄，問問題時記下每個字到的時間。"""
    def _drain(self):
        for line in self.proc.stdout:
            self.log.append(line.decode("utf-8", "replace").rstrip())
            del self.log[:-5000]

    def ask(self, text, max_tokens, on_text=lambda t: None, stop=lambda: False):
        """回傳（第一個字幾秒, 全文, 寫字花幾秒, 引擎自己的統計）。"""
        body = {"model": "local", "messages": [{"role": "user", "content": text}], "stream": True, "temperature": 0.3, "seed": 1,
                "max_tokens": max_tokens, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1800)
        out, first, last, info = "", 0.0, 0.0, {}
        t0 = time.perf_counter()
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body, ensure_ascii=False).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            r = c.getresponse()
            if r.status != 200:
                raise LLMError(f"AI 引擎回報錯誤 {r.status}：{r.read(300).decode('utf-8', 'replace')}")
            for raw in r:
                if stop():
                    raise Stopped
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                d = json.loads(line[5:])
                info = d.get("timings") or info
                for ch in d.get("choices") or []:
                    if t := (ch.get("delta") or {}).get("content"):
                        last = time.perf_counter()
                        first = first or last
                        out += t
                        on_text(out)
        except (OSError, http.client.HTTPException) as e:
            if stop():
                raise Stopped from e
            raise LLMError("AI 引擎中途停掉了，可能是記憶體不夠。關掉一些程式再試一次") from e
        finally:
            c.close()
        if stop():
            raise Stopped
        if not first:
            raise LLMError("AI 引擎沒有寫出任何字")
        return first - t0, out, last - first, info


def from_log(log, dev) -> tuple[int, str]:
    """引擎自己說：放了多少在顯示卡、放了幾層。"""
    kinds, layers = {}, ""
    for x in log:
        if m := re.search(rf"\b{re.escape(dev)}\s+(\w+) buffer size\s*=\s*([\d.]+) MiB", x):
            kinds[m[1]] = float(m[2])
        if m := re.search(r"offloaded (\d+)/(\d+) layers to GPU", x):
            layers = f"{m[1]}/{m[2]}"
    return round(sum(kinds.values())), layers


class _Watch:
    """量的時候每秒看一次顯示卡，記最多用到多少。"""
    def __init__(self, name):
        self.name, self.top, self.end = name, 0, threading.Event()
        self.t = threading.Thread(target=self.go, daemon=True)

    def go(self):
        while not self.end.is_set() and (s := smi(self.name)):
            self.top = max(self.top, s["used"])
            self.end.wait(1)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.end.set()
        self.t.join(12)


class Test:
    def __init__(self, base: Path, model: Path):
        self.base, self.model, self.halt, self.engine = Path(base), Path(model), False, None

    def stop(self):
        """按「停止」：馬上關掉引擎，不用等它想完。"""
        self.halt = True
        if e := self.engine:
            e.close()

    def run(self, step=lambda n, found: None, on_text=lambda t: None) -> Result:
        """step(第幾步, 上一步量到幾秒)；第一步是 0。"""
        stop = lambda: self.halt
        pc, c = look(self.base)
        if not c.exe:
            raise LLMError("少了 AI 引擎的檔案。請把下載的壓縮檔整個解開，再從裡面打開")
        r = Result(pc, engine=c.engine)
        before = (smi(pc.gpu) or {}).get("used", 0) if c.gpu else 0
        try:
            with _Watch(pc.gpu or "沒有顯示卡") as w:
                step(0, None)
                r.load = self._open(c, r, stop)
                step(1, r.load)
                r.wake = self.engine.ask(SHORT, 24, stop=stop)[0]
                r.first_short = self.engine.ask(SHORT, 24, stop=stop)[0]
                step(2, r.first_short)
                _, r.text, took, t = self.engine.ask(WRITE, 400, on_text, stop)
                r.chars = len(re.sub(r"\s", "", r.text))
                r.rate = r.chars / took if took > 0 else 0
                r.tokens = t.get("predicted_per_second") or 0
                step(3, r.rate)
                r.first_long, _, _, t = self.engine.ask(long_text(), 24, stop=stop)
                r.long_tokens, r.read = t.get("prompt_n") or 0, t.get("prompt_per_second") or 0
            r.ram_raw = peak_ram(self.engine.proc)
            r.ram = must(*r.ram_raw, self.model.stat().st_size >> 20)
            if r.on_gpu:
                r.vram_model, r.layers = from_log(self.engine.log, c.gpu.dev)
                if w.top:
                    r.vram_used, r.vram_model = w.top, max(w.top - before, 0) or r.vram_model
        except LLMError:
            if self.halt:
                raise Stopped from None
            raise
        finally:
            if self.engine:
                self.engine.close()
        if (pc.free << 20) < self.model.stat().st_size + (2 << 30):
            r.note.append("量的時候電腦空著的記憶體不多，關掉其他程式再量可能會快一點")
        return r

    def _open(self, c, r, stop) -> float:
        """先照小管家的方式開；顯示卡那條路開不起來，就退回只用處理器，並且老實說。"""
        ways = [(c.args, True), (["--device", "none"], False)] if c.gpu else [([], False)]
        for i, (extra, gpu) in enumerate(ways):
            forget(self.model)
            self.engine = Meter(c.exe, str(self.model), extra=[*extra, "-lv", "4"])
            t = time.perf_counter()
            try:
                if stop():
                    raise Stopped
                self.engine.start(wait=1200, stop=stop)
                r.on_gpu = gpu
                return time.perf_counter() - t
            except LLMError:
                self.engine.close()
                if stop():
                    raise Stopped from None
                if i == len(ways) - 1:
                    raise
                r.note.append("顯示卡沒有啟動成功，這次只用處理器量")
        raise LLMError("AI 引擎沒有啟動成功")


# ---------------------------------------------------------------- 給人看的字
def secs(x) -> str:
    return f"{x:,.1f} 秒" if x < 90 else f"{int(x) // 60:,} 分 {int(x) % 60} 秒"


def gb(mib) -> str:
    return f"{round(mib / 1024):,} GB"


def cells(r: Result) -> list[str]:
    """一個模型的那一欄，順序和 LABELS 一樣。"""
    v = "沒有用到" if not r.on_gpu else f"{r.vram_used:,} MB" if r.vram_used else f"約 {r.vram_model:,} MB" if r.vram_model else "量不到"
    return [secs(r.load), secs(r.first_short), secs(r.first_long), f"{r.rate:.1f} 個字", secs(300 / r.rate) if r.rate else "量不到", v]


def card(pc: PC) -> str:
    return f"{pc.gpu}，共 {pc.vram:,} MB" if pc.gpu else "沒有找到"


def ram_line(r: Result) -> str:
    return f"{r.ram / 1024:.1f} GB，電腦共 {gb(r.pc.ram)}" if r.ram else ""


def tight(free, size) -> str:
    """開始前的提醒：空著的記憶體放不放得下。"""
    return f"現在空著的記憶體只有 {gb(free)}，這個模型大約要 {size / 1e9:.0f} GB。請先關掉其他程式，不然會很慢或開不起來。" if (free << 20) < size + (2 << 30) else ""


def report(tests) -> str:
    """按「複製結果」複製的內容。tests：[(名稱, 檔名, 結果)]。不放資料夾位置，免得帶到名字。"""
    pc = tests[-1][2].pc
    out = [f"AI 測速結果　v{VERSION}　作者：{AUTHOR}", f"顯示卡：{card(pc)}" + (f"，驅動程式 {pc.driver}" if pc.driver else ""),
           f"處理器：{pc.cpu or '不明'}", f"記憶體：{gb(pc.ram)}"]
    for name, file, r in tests:
        out += ["", f"【{name}】{Path(file).name}", *(f"{a}：{b}" for a, b in zip(LABELS, cells(r)))]
        out.append(f"細項：載入後第一題 {r.wake:.1f} 秒，寫 {r.tokens:.2f} token/s，讀 {r.read:.1f} token/s，長資料 {r.long_tokens:,} token，寫了 {r.chars} 個字，"
                   f"開始時記憶體空著 {gb(r.pc.free)}" + (f"，放進顯示卡 {r.layers} 層" if r.layers else "") + (f"，其中模型用掉 {r.vram_model:,} MB" if r.vram_model else "") + f"，引擎 {r.engine}")
        out += [f"執行時至少要用的記憶體：{ram_line(r)}（自己佔用 {r.ram_raw[0]:,} MB，含暫存 {r.ram_raw[1]:,} MB）"] if r.ram else []
        out += r.note
    return "\n".join([*out, "", f"【{OLD_NAME}】", *(f"{a}：{b}" for a, b in zip(LABELS, OLD))])
