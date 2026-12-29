"""離線語音：聽（SenseVoice）、判斷講完沒（silero）、說（Kokoro）。聲音只在記憶體裡，不存檔、不上網。
這個檔案不碰畫面，也不碰麥克風和喇叭本身，所以可以自動測試。"""
from __future__ import annotations
import hashlib
import os
import queue
import re
import shutil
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
SPEAK = Pack("kokoro-multi-lang-v1_1.tar.bz2", "開口說話", 347, "6875844c082121da6e448dcb1e7f22f579042589e48611907a7d4913e88bed62",
             _R + "tts-models/kokoro-multi-lang-v1_1.tar.bz2", "speak", ("model.onnx", "voices.bin", "tokens.txt", "lexicon-zh.txt", "lexicon-us-en.txt", "espeak-ng-data"))
PACKS = (HEAR, SPEAK)

ZH = {"1": 3, "2": 12, "3": 21, "4": 32, "5": 43, "6": 50}       # 都是女聲，編號和試聽檔一樣
EN = {"A": 0, "B": 1, "C": 2}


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
_cc = None
_DIGIT = dict(zip("0123456789", "零一二三四五六七八九"))


def spoken(t) -> str:
    """把畫面上的字變成適合唸出來的字。"""
    global _cc
    t = re.sub(r"(\d{4})-(\d\d)-(\d\d)", lambda m: f"{int(m[2])}月{int(m[3])}日", t)
    t = re.sub(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)", lambda m: f"{int(m[1])}點" + ("" if m[2] == "00" else f"{int(m[2])}分"), t) if not english(t) else t
    t = re.sub(r"(?<!\d)(110|119|165|1925|1995|1980)(?!\d)", lambda m: "".join(_DIGIT[c] for c in m[1]), t)      # 電話一個字一個字唸
    t = re.sub(r"(?m)^\s*(・|[-*•]|\d+[.、])\s*", "", t)
    t = re.sub(r"[「」『』《》〈〉“”\"（）()\[\]【】〔〕*_#`]", " ", t)
    t = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if _cc is None:
        try:
            from opencc import OpenCC
            _cc = OpenCC("tw2s")
        except ImportError:
            _cc = False
    return _cc.convert(t) if _cc and not english(t) else t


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


class Mouth:
    """排隊說話。每做好一句就交給 play；stop() 之後，正在做的那一句也不會播出來。"""

    def __init__(self, home, play=lambda samples, rate: None, zh="1", en="A", speed=1.0):
        import sherpa_onnx as s
        d = where(home, SPEAK)
        fst = ",".join(str(d / f"{n}-zh.fst") for n in ("date", "number", "phone") if (d / f"{n}-zh.fst").exists())
        k = s.OfflineTtsKokoroModelConfig(model=str(d / "model.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data"),
                                          dict_dir=str(d / "dict") if (d / "dict").exists() else "", lexicon=f"{d / 'lexicon-us-en.txt'},{d / 'lexicon-zh.txt'}")
        self.tts = s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(kokoro=k, num_threads=max(2, min(4, (os.cpu_count() or 4) // 2))), rule_fsts=fst, max_num_sentences=1))
        if self.tts.num_speakers < 50:
            raise Problem("聲音檔打不開")
        self.play, self.zh, self.en, self.speed = play, zh, en, speed
        self.q: queue.Queue = queue.Queue()
        self.turn = 0                    # 每次閉嘴就換一輪，舊的全部作廢
        self.idle = threading.Event()
        self.idle.set()
        threading.Thread(target=self._loop, daemon=True).start()

    def make(self, text):
        t = spoken(text)
        if not re.search(r"\w", t):
            return None, 0
        en = english(t)
        a = self.tts.generate(t, sid=(EN if en else ZH).get(self.en if en else self.zh, 0), speed=self.speed * (0.92 if en else 1.0))
        return a.samples, a.sample_rate

    def say(self, text):
        for s in sentences(text):
            self.idle.clear()
            self.q.put((self.turn, s))

    def stop(self):
        self.turn += 1

    def _loop(self):
        while True:
            turn, s = self.q.get()
            if turn == self.turn:
                try:
                    a, r = self.make(s)
                    if r and turn == self.turn:
                        self.play(a, r)
                except Exception:        # 某一句唸不出來就跳過，不要整個壞掉
                    pass
            if self.q.empty():
                self.idle.set()
