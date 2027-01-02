"""語音對話的流程：聽 → 想 → 說 → 再聽。說話時不聽，所以不會聽到自己的聲音。
麥克風只有在使用者按下「用講的」之後才打開，結束就關掉；聲音不存檔。"""
from __future__ import annotations
import queue
import threading
from PySide6.QtCore import QObject, QTimer, Signal
from .. import voice


class Mic:
    def __init__(self, push):
        import sounddevice as sd
        self.s = sd.InputStream(samplerate=voice.RATE, channels=1, dtype="float32", blocksize=1600, callback=lambda x, n, t, st: push(x[:, 0].copy()))
        self.s.start()

    def close(self):
        self.s.stop()
        self.s.close()


class Speaker:
    def __init__(self):
        self.lock, self.buf, self.s, self.rate = threading.Lock(), None, None, 0

    def play(self, samples, rate):
        import numpy as np
        import sounddevice as sd
        a = np.asarray(samples, dtype=np.float32)
        peak = float(np.abs(a).max()) if len(a) else 0
        if peak > 0:
            a = a * min(3.0, 0.8 / peak)          # 每個聲音大小不一，調到差不多
        with self.lock:
            self.buf = a if self.buf is None or not len(self.buf) else np.concatenate([self.buf, a])
        if self.s is None:
            self.rate = rate
            self.s = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", callback=self._pull)
            self.s.start()

    def _pull(self, out, n, t, st):
        with self.lock:
            b = self.buf
            k = 0 if b is None else min(n, len(b))
            if k:
                out[:k, 0] = b[:k]
                self.buf = b[k:]
        out[k:, 0] = 0

    def empty(self):
        with self.lock:
            return self.buf is None or not len(self.buf)

    def stop(self):
        with self.lock:
            self.buf = None

    def close(self):
        self.stop()
        if self.s is not None:
            self.s.stop()
            self.s.close()
            self.s = None


class Talk(QObject):
    """狀態：off、listen、think、speak"""
    state = Signal(str)
    part = Signal(str)
    heard = Signal(str)
    ended = Signal(str)
    _r = Signal(object)

    def __init__(self, home, speed=1.0, mic=Mic, speaker=Speaker, engine=None):
        super().__init__()
        self.ear = voice.Ear(home)
        self.out = speaker()
        self.mouth = voice.Mouth(home, self._play, speed, engine=engine)
        self.new_mic, self.mic, self.now = mic, None, "off"
        self.q: queue.Queue = queue.Queue()
        self.alive, self.said, self.more, self.round = True, "", False, 0
        self._r.connect(self._result)
        self.timer, self.ears = None, threading.Thread(target=self._listen, daemon=True)
        self.ears.start()

    def begin(self):
        """要在主執行緒呼叫一次，之後才會動。"""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(60)

    def _set(self, s):
        if s != self.now:
            self.now = s
            self.state.emit(s)

    def _play(self, a, r):
        try:
            self.out.play(a, r)
        except Exception as e:
            self._r.emit(("speaker", str(e)))

    # ---------- 聽
    def start(self):
        """按「用講的」。打不開麥克風就丟出錯誤。"""
        if self.mic is None:
            self.mic = self.new_mic(self.q.put)
        self.listen()

    def listen(self):
        self.round += 1
        while not self.q.empty():
            self.q.get_nowait()
        self.q.put(("reset", self.round))
        self._set("listen")

    def finish(self):
        if self.now == "listen":
            self.q.put(("finish", self.round))

    def _listen(self):
        rnd = 0
        while self.alive:
            x = self.q.get()
            if x is None:
                return
            if isinstance(x, tuple):
                if x[0] == "reset":
                    self.ear.reset()
                    rnd = x[1]
                elif x[1] == rnd:
                    self._r.emit(("done", self.ear.finish(), rnd))
                continue
            if self.now != "listen":
                continue
            try:
                r = self.ear.feed(x)
            except Exception as e:
                r = ("nobody", str(e))
            if r:
                self._r.emit((*r, rnd))

    def _result(self, r):
        if r[0] == "speaker":
            self.close_mic()
            self._set("off")
            self.ended.emit("喇叭打不開，請看看喇叭或耳機有沒有接好。")
            return
        if self.now != "listen" or r[2] != self.round:
            return
        if r[0] == "part":
            self.part.emit(r[1])
        elif r[0] == "nobody":
            self.end("好一陣子沒聽到聲音，麥克風先關了。")
        elif r[1]:
            self._set("think")
            self.heard.emit(r[1])

    # ---------- 說
    def reply(self):
        """開始一段新的回答。"""
        self.said, self.more = "", True
        if self.now != "off":
            self._set("think")

    def feed(self, text):
        """回答一邊出來就一邊唸，不等整段想完。"""
        if self.more and text.startswith(self.said):
            new = text[len(self.said):]
            if len(new.strip()) >= 5:
                self._say(new)
                self.said = text

    def done(self, text):
        if not self.more:
            return
        if text.startswith(self.said):
            self._say(text[len(self.said):])
        else:                                   # 最後把關時改過內容：只補沒唸過的
            old = set(voice.sentences(self.said))
            self._say("\n".join(s for s in voice.sentences(text) if s not in old))
        self.more = False

    def _say(self, t):
        if t.strip():
            self.mouth.say(t)
            if self.now != "off":
                self._set("speak")

    def hush(self):
        """點一下就閉嘴，馬上改成聽你說。"""
        self.more = False
        self.mouth.stop()
        self.out.stop()
        if self.now in ("speak", "think"):
            self.listen()

    def sample(self, text):
        self.mouth.stop()
        self.out.stop()
        self.mouth.say(text)

    def _tick(self):
        if self.now in ("speak", "think") and not self.more and self.mouth.idle.is_set() and self.out.empty() and self.said is not None:
            if self.mic is not None:
                self.listen()
            else:
                self._set("off")

    def close_mic(self):
        if self.mic is not None:
            m, self.mic = self.mic, None
            try:
                m.close()
            except Exception:
                pass

    def end(self, why=""):
        self.round += 1
        self.more = False
        self.mouth.stop()
        self.out.stop()
        self.close_mic()
        self._set("off")
        self.ended.emit(why)

    def shutdown(self):
        self.end()
        self.alive = False
        if self.timer:
            self.timer.stop()
        self.q.put(None)
        self.ears.join(5)                 # 等聽的那條執行緒走完，畫面的東西才不會在別的執行緒裡被收掉
        self.mouth.close()
        self.out.close()
