"""離線語音：聽（SenseVoice）、判斷講完沒（silero）、說中文（Qwen3-TTS，見 speak.py）、說英文（ZONOS3，見 Teacher）。聲音只在記憶體裡，不存檔、不上網。
這個檔案不碰畫面，也不碰麥克風和喇叭本身，所以可以自動測試。"""
from __future__ import annotations
import hashlib
import json
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import threading
from dataclasses import dataclass
from pathlib import Path
from .models import Problem

ASSETS = Path(__file__).parent / "assets"


@dataclass(frozen=True)
class Pack:
    file: str
    title: str
    mib: int
    sha256: str
    url: str
    folder: str
    need: tuple


_R = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
HEAR = Pack("sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2", "聽你說話", 155,
            "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
            _R + "asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2", "hear", ("model.int8.onnx", "tokens.txt"))
_Q = "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice/resolve/85e237c12c027371202489a0ec509ded67b5e4b5/"
SPEAK = Pack("model.safetensors", "開口說話（一）", 1727, "bc3c7e785eb961179c25450d1acff03f839e0002f2f3a5aeb67b5735c0fa2adb",
             _Q + "model.safetensors?download=true", "speak", ("model.safetensors",))
SOUND = Pack("model.safetensors", "開口說話（二）", 650, "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258",
             _Q + "speech_tokenizer/model.safetensors?download=true", "speak/speech_tokenizer", ("model.safetensors",))
_Z = "https://huggingface.co/ggml-org/ZONOS3-Mini-GGUF/resolve/932e429e3c75b5eda8325bf9c21f6c3d2b3059e2/"
TEACH = Pack("ZONOS3-Mini-Q8_0.gguf", "說英文（一）", 816, "60568efc88e2f9231f4f5c061e246421f575986642d72ab9ae68f77d6cf76be4",
             _Z + "ZONOS3-Mini-Q8_0.gguf?download=true", "english", ("ZONOS3-Mini-Q8_0.gguf",))
TEACH2 = Pack("mmproj-ZONOS3-Mini-F32.gguf", "說英文（二）", 1090, "aeeb92325b4b6927bef656390b78e1246148065f947d8b59c2663557a809414d",
              _Z + "mmproj-ZONOS3-Mini-F32.gguf?download=true", "english", ("mmproj-ZONOS3-Mini-F32.gguf",))
PACKS = (HEAR, SPEAK, SOUND, TEACH, TEACH2)


def where(home, p: Pack) -> Path:
    return Path(home) / "voice" / p.folder


def missing(home) -> list[Pack]:
    return [p for p in PACKS if not all((where(home, p) / n).exists() for n in p.need)]


def install(src: Path, p: Pack, home, progress=lambda a, b: None, stop=lambda: False):
    """先核對指紋，對了才解開；只解開一般檔案，不准跑到別的資料夾。"""
    size, done, h = src.stat().st_size, 0, hashlib.sha256()
    with open(src, "rb") as f:
        while b := f.read(8 << 20):
            h.update(b)
            done += len(b)
            progress(done, size * 2)
            if stop():
                raise Problem("已停止")
    if h.hexdigest() != p.sha256:
        raise Problem("檔案和官方的不一樣，可能下載時壞掉了。為了安全不使用，請重新下載")
    out = where(home, p)
    if not p.file.endswith(".tar.bz2"):                # 單一檔案：放好就行
        out.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(out).free < size + (1 << 30):
            raise Problem("放小管家資料的硬碟空間不夠，請先空出一些空間")
        tmp, done = out / (p.need[0] + ".installing"), 0
        with open(src, "rb") as a, open(tmp, "wb") as b:
            while x := a.read(8 << 20):
                b.write(x)
                done += len(x)
                progress(size + done, size * 2)
                if stop():
                    raise Problem("已停止")
        if not (out / p.need[0]).exists():
            os.rename(tmp, out / p.need[0])
        return
    tmp = out.with_name(out.name + ".installing")
    tmp.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(tmp).free < size * 4:
        raise Problem("放小管家資料的硬碟空間不夠，請先空出一些空間")
    base = os.path.realpath(tmp)
    with tarfile.open(src, "r|bz2") as t:
        n = 0
        for m in t:
            parts = Path(m.name).parts[1:]
            if not m.isfile() or not parts or "test_wavs" in parts:
                continue
            dst = os.path.join(base, *parts)
            if not os.path.realpath(dst).startswith(base + os.sep):
                raise Problem("檔案內容不正常，為了安全不使用")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with t.extractfile(m) as a, open(dst, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)
            n += m.size
            progress(size + min(size, n // 2), size * 2)
            if stop():
                raise Problem("已停止")
    if not all((tmp / n).exists() for n in p.need):
        raise Problem("檔案不完整，請重新下載")
    if not out.exists():
        os.rename(tmp, out)


# ---------------------------------------------------------------- 聽
RATE = 16000


class Ear:
    """一直餵聲音進來，講完一段就吐出文字。講多久都可以，停頓夠久才算講完。"""

    def __init__(self, home, pause=1.3, patience=25.0):
        import sherpa_onnx as s
        d = where(home, HEAR)
        self.asr = s.OfflineRecognizer.from_sense_voice(model=str(d / "model.int8.onnx"), tokens=str(d / "tokens.txt"), num_threads=2, use_itn=True)
        c = s.VadModelConfig()
        c.silero_vad.model = str(ASSETS / "silero_vad.onnx")
        c.silero_vad.threshold = 0.5
        c.silero_vad.min_silence_duration = 0.45
        c.silero_vad.min_speech_duration = 0.2
        c.silero_vad.max_speech_duration = 18
        c.sample_rate = RATE
        self.vad = s.VoiceActivityDetector(c, buffer_size_in_seconds=60)
        self.pause, self.patience = pause, patience
        self.reset()

    def reset(self):
        import numpy as np
        self.vad.reset()
        self.text, self.quiet, self.talking = "", 0.0, False
        self.rest = np.zeros(0, dtype=np.float32)

    def feed(self, x):
        """x：16k 單聲道。回傳 None、("part", 目前聽到的)、("done", 全部)、("nobody", "")。"""
        import numpy as np
        self.rest = np.concatenate([self.rest, np.asarray(x, dtype=np.float32)])
        out = None
        while len(self.rest) >= 512:
            self.vad.accept_waveform(self.rest[:512])
            self.rest = self.rest[512:]
            self.talking = self.vad.is_speech_detected()
            self.quiet = 0.0 if self.talking else self.quiet + 512 / RATE
            while not self.vad.empty():
                seg = np.array(self.vad.front.samples, dtype=np.float32)
                self.vad.pop()
                t = self.hear(seg)
                if t:
                    self.text = join(self.text, t)
                    out = ("part", self.text)
            if self.text and self.quiet >= self.pause:
                return ("done", self._take())
            if not self.text and self.quiet >= self.patience:
                self.quiet = 0.0
                return ("nobody", "")
        return out

    def finish(self):
        """他按「講完了」：不用等停頓。"""
        import numpy as np
        self.vad.flush()
        while not self.vad.empty():
            self.text = join(self.text, self.hear(np.array(self.vad.front.samples, dtype=np.float32)))
            self.vad.pop()
        return self._take()

    def _take(self):
        t = self.text
        self.reset()
        return t

    def hear(self, samples, rate=RATE) -> str:
        st = self.asr.create_stream()
        st.accept_waveform(rate, samples)
        self.asr.decode_stream(st)
        t = st.result.text.strip()
        # 只有咳嗽、嗯啊、環境聲時，常會聽成一兩個語助詞，不算有講話
        return "" if re.fullmatch(r"[\W_]*(嗯+|啊+|呃+|哦+|喔+|唉+|um+|uh+|hmm+|oh|yeah|the|i)?[\W_]*", t, re.I) else t


def join(a, b):
    if not a or not b:
        return a or b
    return a + (" " if a[-1].isascii() and b[0].isascii() else "") + b


def english(t) -> bool:
    """這句話是不是英文（夾一兩個中文字也算中文）。"""
    words = re.findall(r"[A-Za-z']+", t)
    return bool(words) and not re.search(r"[\u4e00-\u9fff]", t)


# ---------------------------------------------------------------- 說
_DIGIT = dict(zip("0123456789", "零一二三四五六七八九"))


def spoken(t) -> str:
    """把畫面上的字變成適合唸出來的字。"""
    t = re.sub(r"(\d{4})-(\d\d)-(\d\d)", lambda m: f"{int(m[2])}月{int(m[3])}日", t)
    t = re.sub(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)", lambda m: f"{int(m[1])}點" + ("" if m[2] == "00" else f"{int(m[2])}分"), t) if not english(t) else t
    t = re.sub(r"(?<!\d)(110|119|165|1925|1995|1980)(?!\d)", lambda m: "".join(_DIGIT[c] for c in m[1]), t)      # 電話一個字一個字唸
    t = re.sub(r"(?m)^\s*(・|[-*•]|\d+[.、])\s*", "", t)
    t = re.sub(r"[「」『』《》〈〉“”\"（）()\[\]【】〔〕*_#`]", " ", t)
    t = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def sentences(t) -> list[str]:
    """切成一句一句，太短的併到下一句，唸起來才順。"""
    out, buf = [], ""
    for s in re.findall(r"[^。！？!?\n]*?(?:[。！？!?\n]+|\.(?=\s|$)|$)", t):
        if not s.strip():
            continue
        buf += s
        if len(buf.strip()) >= (12 if english(buf) else 5):
            out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


def stretch(a, rate, speed):
    """不改音高，只改快慢（找最像的地方接起來）。speed 是 1 就原封不動。"""
    import numpy as np
    if abs(speed - 1) < 0.02 or len(a) < rate // 5:
        return a
    n, seek = int(rate * 0.04) // 2 * 2, int(rate * 0.008)
    hop = n // 2
    win = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)
    x = np.concatenate([np.zeros(seek + n), np.asarray(a, dtype=np.float64), np.zeros(seek + 2 * n)])
    total = int(len(a) / speed)
    out, pos = np.zeros(total + 2 * n), seek + n
    for k in range(total // hop + 1):
        want = seek + n + int(k * hop * speed)
        if want + seek + n + hop >= len(x):
            break
        if k:
            next_ = x[pos + hop:pos + hop + hop]        # 接著原本該出現的聲音，附近找最像的
            area = x[want - seek:want + seek + hop]
            pos = want - seek + int(np.argmax(np.correlate(area, next_, "valid")))
        else:
            pos = want
        out[k * hop:k * hop + n] += x[pos:pos + n] * win
    return out[:total].astype(np.float32)


class Teacher:
    """說英文的 Savannah（ZONOS3-Mini）。用小管家自己的引擎開一個只做聲音的，只聽 127.0.0.1；第一次要說英文才開。
    只用處理器，不跟聊天的模型搶顯示卡。聲音、起始值都固定，同一句話每次都和 Archie 選的那段一樣。"""
    VOICE, SEED = "Savannah_en-American_F_1", 1

    def __init__(self, home, exe):
        self.home, self.exe, self.e, self.c = home, exe, None, None
        self.lock = threading.Lock()                # 開和關不可以同時做，免得關了又留下一個沒人管的引擎
        self.over = False

    def _open(self):
        from .llm import Engine
        with self.lock:
            if self.over or (self.e and self.e.proc and self.e.proc.poll() is None):
                return
            if not self.exe:
                raise Problem("找不到說英文要用的引擎")
            d = where(self.home, TEACH)
            self.e = Engine(self.exe, str(d / TEACH.file), extra=["-mm", str(d / TEACH2.file), "-ngl", "0", "--no-mmproj-offload"])
        self.e.start(stop=lambda: self.over)

    def make(self, text, still=lambda: True):
        """回傳（聲音, 取樣率）。still() 變成 False 就是中途被叫停，回傳（None, 0）。"""
        import http.client
        import io
        import wave
        import numpy as np
        self._open()
        if self.over or not still():
            return None, 0
        self.c = c = http.client.HTTPConnection("127.0.0.1", self.e.port, timeout=120)
        try:
            c.request("POST", "/tts", json.dumps({"input": text, "lang": "en", "voice": self.VOICE, "seed": self.SEED, "response_format": "wav"}).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + self.e.key})
            r = c.getresponse()
            data = r.read()
            if r.status != 200:
                raise Problem("說英文的引擎回報錯誤")
            with wave.open(io.BytesIO(data)) as w:
                return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768, w.getframerate()
        except Exception:
            if self.over or not still():
                return None, 0
            raise
        finally:
            c.close()

    def stop(self):
        """把連線切斷，引擎就不會再算下去。"""
        try:
            self.c.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass

    def close(self):
        self.over = True
        self.stop()
        with self.lock:
            if self.e:
                self.e.close()


class Mouth:
    """排隊說話。真正算聲音的是另一個行程（speak.py），它出錯或很慢都不會拖累畫面。
    stop() 之後，正在做的那一句會中斷，也不會播出來。"""

    def __init__(self, home, play=lambda samples, rate: None, speed=1.0, wait=240, engine=None):
        self.teacher = Teacher(home, engine)
        d = where(home, SPEAK)
        shutil.copytree(ASSETS / "speak", d, dirs_exist_ok=True)       # 設定小檔跟著程式走
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--speak", str(d)]
        else:
            cmd = [os.environ.get("BUTLER_SPEAK_PY", sys.executable), str(Path(__file__).parent.parent / "main.py"), "--speak", str(d)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08004000 if os.name == "nt" else 0)
        self.play, self.speed = play, speed
        self.q: queue.Queue = queue.Queue()
        self.back: queue.Queue = queue.Queue()
        self.lock, self.turn, self.n = threading.RLock(), 0, 0         # 每次閉嘴就換一輪，舊的全部作廢
        self.idle = threading.Event()
        self.idle.set()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            ok = self.back.get(timeout=wait)
        except queue.Empty:
            ok = None
        if not ok or ok[0] != -1:
            self.close()
            self.why = ok[2].decode("utf-8", "replace") if ok else ""
            raise Problem("說話的程式沒有啟動成功" + ("：" + self.why.strip().splitlines()[-1][:200] if self.why.strip() else ""))
        threading.Thread(target=self._loop, daemon=True).start()

    def _read(self):
        f = self.p.stdout
        while len(h := f.read(12)) == 12:
            n, r, size = struct.unpack("<iII", h)
            data = f.read(size)
            self.back.put((n, r, data))
        self.back.put(None)

    def _send(self, d):
        try:
            self.p.stdin.write(json.dumps(d).encode() + b"\n")
            self.p.stdin.flush()
        except OSError:
            pass

    def make(self, text, turn=None):
        """回傳（聲音, 取樣率）；做不出來是（None, 0）。"""
        import numpy as np
        turn = self.turn if turn is None else turn
        t = spoken(text)
        if not re.search(r"\w", t):
            return None, 0
        if english(t):
            a, r = self.teacher.make(t, lambda: turn == self.turn)
            return (stretch(a, r, self.speed), r) if r else (None, 0)
        with self.lock:
            self.n += 1
            n = self.n
            self._send({"n": n, "text": t, "lang": "zh"})
        while True:
            x = self.back.get()
            if x is None:
                self.back.put(None)
                raise Problem("說話的程式停了")
            if x[0] == n:
                return (stretch(np.frombuffer(x[2], dtype=np.float32), x[1], self.speed), x[1]) if x[1] else (None, 0)

    def say(self, text):
        for s in sentences(text):
            with self.lock:
                self.idle.clear()
                self.q.put((self.turn, s))

    def stop(self):
        with self.lock:
            self.turn += 1
            self._send({"stop": 1})
            self.teacher.stop()

    def close(self):
        self.turn += 1
        self.teacher.close()
        for f in (lambda: self.p.stdin.close(), lambda: self.p.wait(3)):
            try:
                f()
            except Exception:
                pass
        if self.p.poll() is None:
            self.p.kill()

    def _loop(self):
        while True:
            turn, s = self.q.get()
            if turn == self.turn:
                try:
                    a, r = self.make(s, turn)
                    if r and turn == self.turn:
                        self.play(a, r)
                except Exception:        # 某一句唸不出來就跳過，不要整個壞掉
                    pass
            with self.lock:
                if self.q.empty():
                    self.idle.set()
