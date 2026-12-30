"""說話的小程式：自己一個行程，用 Qwen3-TTS 官方程式把文字變成聲音。只從 stdin 收文字、從 stdout 交回聲音，不上網。
中文是 Archie 選定的 Serena，英文是 Claire；起始值固定，同一句話每次都一樣。
要改這裡之前先看 docs/TODO.md「聲音」：任何改動都要和他選的錄音對照。"""
from __future__ import annotations
import json
import os
import struct
import sys
import threading
import types
from pathlib import Path

SEED = 1
CLAIRE = 3070
WHO = {"zh": ("serena", "Chinese"), "en": ("claire", "English")}


class Cancel(Exception):
    pass


def _slim():
    """官方套件會順便載入一堆我們用不到的東西（網頁、錄音、另一種編碼器）。換成空的，安裝檔小很多，聲音不變。"""
    class Any(types.ModuleType):
        __path__: list = []

        def __getattr__(self, n):
            if n.startswith("__"):
                raise AttributeError(n)
            return lambda *a, **k: None
    import transformers  # noqa: F401  先讓它自己檢查完有哪些套件，再換成空的
    from importlib.machinery import ModuleSpec
    for n in ("sox", "onnxruntime", "torchaudio", "torchaudio.compliance", "torchaudio.compliance.kaldi", "librosa", "librosa.filters", "soundfile", "gradio"):
        sys.modules[n] = Any(n)
        sys.modules[n].__spec__ = ModuleSpec(n, None)
        up, _, me = n.rpartition(".")
        if up:
            setattr(sys.modules[up], me, sys.modules[n])


class Voice:
    def __init__(self, folder):
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        _slim()
        import numpy as np
        import torch
        from qwen_tts import Qwen3TTSModel
        self.t = torch
        torch.set_num_threads(max(1, min(6, (os.cpu_count() or 4) // 2)))
        self.m = Qwen3TTSModel.from_pretrained(str(folder), device_map="cpu", dtype=torch.float32)
        tk = self.m.model.talker
        w = tk.model.codec_embedding.weight
        with torch.no_grad():
            w[CLAIRE] = torch.from_numpy(np.load(Path(__file__).parent / "assets" / "speak" / "claire.npy")).to(w.dtype)
        self.halt = False
        step = tk.code_predictor.generate

        def gen(*a, **k):
            if self.halt:
                raise Cancel
            return step(*a, **k)
        tk.code_predictor.generate = gen

    def make(self, text, lang):
        who, language = WHO[lang]
        self.halt = False
        self.t.manual_seed(SEED)
        # 每個字最多給 0.6 秒，再加 3 秒；免得偶爾停不下來
        most = int((len(text) * (0.6 if lang == "zh" else 0.15) + 3) * 12.5)
        with self.t.inference_mode():
            w, sr = self.m.generate_custom_voice(text=text, language=language, speaker=who, max_new_tokens=most)
        return w[0].astype("float32"), sr


def _pipes():
    """打包後沒有主控台，Python 不會自動接上管線，要自己接。"""
    if sys.stdin is not None and sys.stdout is not None:
        return sys.stdin.buffer, sys.stdout.buffer
    import ctypes
    import msvcrt
    k = ctypes.windll.kernel32
    k.GetStdHandle.restype = ctypes.c_void_p
    f = [os.fdopen(msvcrt.open_osfhandle(k.GetStdHandle(ctypes.c_uint32(-n & 0xFFFFFFFF)), os.O_BINARY), m) for n, m in ((10, "rb"), (11, "wb"))]
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
    return f


def main(folder):
    inp, out = _pipes()
    sys.stdout = sys.stderr                       # 套件自己印的字不可以混進聲音裡
    from . import netguard, stay
    netguard.install()
    stay.quiet()

    def send(n, rate=0, data=b""):
        out.write(struct.pack("<iII", n, rate, len(data)) + data)
        out.flush()
    try:
        v = Voice(folder)
    except Exception:
        import traceback
        send(-2, 0, traceback.format_exc()[-1500:].encode())
        return 1
    jobs, cv, live = [], threading.Condition(), [0]

    def read():
        for line in inp:
            d = json.loads(line)
            with cv:
                if d.get("stop"):
                    jobs.clear()
                    v.halt = True
                    live[0] += 1
                else:
                    jobs.append((live[0], d))
                cv.notify()
        os._exit(0)                               # 小管家關了，這裡也跟著結束
    threading.Thread(target=read, daemon=True).start()
    send(-1)
    while True:
        with cv:
            while not jobs:
                cv.wait()
            turn, d = jobs.pop(0)
        try:
            a, r = v.make(d["text"], d["lang"])
            send(d["n"], r if turn == live[0] else 0, a.tobytes() if turn == live[0] else b"")
        except Exception:
            send(d["n"])
