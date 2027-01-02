"""語音：沒有模型的機器只跑文字處理；有模型就讓它自己講、自己聽。"""
import os, sys, tarfile, io, hashlib, time
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import voice as v
from butler.models import Problem
HOME = Path(os.environ.get("BUTLER_VOICE_HOME", "/home/claude/vhome"))
ENGINE = os.environ.get("BUTLER_ENGINE", "")
real = pytest.mark.skipif(bool(v.missing(HOME)), reason="沒有語音模型")
teach = pytest.mark.skipif(bool(v.missing(HOME)) or not ENGINE, reason="沒有語音模型或引擎")


@pytest.mark.parametrize("t,want", [("2026-12-30 14:00 開會", "12月30日 14點 開會"), ("請打 165 或 1925", "請打 一六五 或 一九二五"), ("1. 先休息\n・再喝水", "先休息 再喝水"), ("「看計畫」", "看計畫"), ("Meet at 9:30, OK?", "Meet at 9:30, OK?")])
def test_spoken(t, want): assert v.spoken(t) == want


def test_sentences():
    assert v.sentences("好。我找到了兩張照片。都在首爾那個資料夾！") == ["好。我找到了兩張照片。", "都在首爾那個資料夾！"]
    assert v.sentences("Sure! That sounds great. What size would you like?") == ["Sure! That sounds great.", "What size would you like?"]
    assert v.sentences("一杯 3.5 元的咖啡") == ["一杯 3.5 元的咖啡"] and v.sentences("  \n ") == []


def test_english(): assert v.english("Hello there") and not v.english("我想說 hello") and not v.english("123")


def _pack(tmp, names, evil=None):
    f = tmp / "p.tar.bz2"
    with tarfile.open(f, "w:bz2") as t:
        for n in names:
            i = tarfile.TarInfo("top/" + n); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
        if evil:
            i = tarfile.TarInfo(evil); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
    return f, v.Pack("p.tar.bz2", "x", 0, hashlib.sha256(f.read_bytes()).hexdigest(), "", "hear", ("a", "d/b"))


def test_install(tmp_path):
    f, p = _pack(tmp_path, ["a", "d/b", "test_wavs/z.wav"]); v.install(f, p, tmp_path / "h")
    assert (v.where(tmp_path / "h", p) / "d" / "b").read_bytes() == b"x" and not (v.where(tmp_path / "h", p) / "test_wavs").exists()
    f, p = _pack(tmp_path, ["a"]);
    with pytest.raises(Problem, match="不完整"): v.install(f, p, tmp_path / "h2")
    f, p = _pack(tmp_path, ["a", "d/b"], evil="top/../../../evil")
    with pytest.raises(Problem, match="不正常"): v.install(f, p, tmp_path / "h3")
    assert not (tmp_path / "evil").exists()
    bad = v.Pack(p.file, "", 0, "0" * 64, "", "hear", p.need)
    with pytest.raises(Problem, match="不一樣"): v.install(f, bad, tmp_path / "h4")


def to16(a, r):
    import numpy as np
    a = np.asarray(a, dtype=np.float32); n = int(len(a) * v.RATE / r)
    return np.interp(np.arange(n) * r / v.RATE, np.arange(len(a)), a).astype(np.float32)


@teach
def test_hears_itself():
    import numpy as np
    m, e = v.Mouth(HOME, engine=ENGINE), v.Ear(HOME)
    quiet = lambda s: np.random.default_rng(1).normal(0, .001, int(v.RATE * s)).astype(np.float32)
    talk = lambda t: to16(*m.make(t))
    def run(*parts):
        got = []
        for x in parts:
            for i in range(0, len(x), 1600):
                r = e.feed(x[i:i + 1600])
                if r: got.append(r)
        return got
    g = run(quiet(1), talk("明天下午三點幫我記一下要看牙醫。"), quiet(2)); assert g[-1][0] == "done" and "牙" in g[-1][1], g
    # 中間停一下還沒講完，不可以搶話
    g = run(talk("我想找照片。"), quiet(.8), talk("就是去年去日本玩的那些。"), quiet(2)); assert [x[0] for x in g].count("done") == 1 and "日本" in g[-1][1], g
    g = run(talk("I would like to order a cup of coffee, please."), quiet(2)); assert "coffee" in g[-1][1].lower() and v.english(g[-1][1]), g
    assert run(quiet(10)) == [] and run(quiet(16))[-1][0] == "nobody"; m.close()


@real
def test_stop_means_silence():
    out = []; m = v.Mouth(HOME, play=lambda a, r: out.append(len(a)))
    m.say("第一句話在這裡。第二句話在這裡。第三句話在這裡。第四句話在這裡。")
    while not out: time.sleep(.02)
    m.stop(); n = len(out); assert m.idle.wait(30); assert len(out) <= n
    m.say("換新的一句話。"); assert m.idle.wait(90) and len(out) == n + 1; m.close(); assert m.p.poll() is not None


def test_single_file_pack(tmp_path):
    f = tmp_path / "model.safetensors"; f.write_bytes(b"abc"); h = hashlib.sha256(b"abc").hexdigest()
    p = v.Pack("model.safetensors", "", 0, h, "", "speak", ("model.safetensors",)); v.install(f, p, tmp_path / "h")
    assert (v.where(tmp_path / "h", p) / "model.safetensors").read_bytes() == b"abc" and f.exists()
    with pytest.raises(Problem, match="不一樣"): v.install(f, v.Pack(p.file, "", 0, "0" * 64, "", "x", p.need), tmp_path / "h")


@pytest.mark.parametrize("k", [0.8, 0.9, 1.15])
def test_stretch_keeps_pitch(k):
    np = pytest.importorskip("numpy"); r = 24000; a = (np.sin(2 * np.pi * 220 * np.arange(r * 2) / r) * .5).astype(np.float32)
    b = v.stretch(a, r, k); assert abs(len(b) / len(a) - 1 / k) < .02
    f = np.abs(np.fft.rfft(b)); assert abs(np.argmax(f) * r / len(b) - 220) < 3 and np.abs(b).max() < .75
    assert v.stretch(a, r, 1.0) is a


@real
def test_exactly_the_voice_he_chose():
    """Archie 選的「第三個」錄音：要一模一樣，不可以只是很像。"""
    import wave, numpy as np
    m = v.Mouth(HOME)
    for i, x in enumerate(["Archie，早安。今天想先整理照片，還是先聊聊天？", "上個月你去首爾拍的照片，我幫你找到了，一共三百多張。要不要我陪你慢慢看？"]):
        w = wave.open(str(Path(__file__).parent / "data" / "voice" / f"o1_{i}.wav")); o = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        a, r = m.make(x); assert len(a) == len(o) and np.abs(a - o).max() < 1e-4
    m.close()


ENGLISH = ["Good morning! It is nice to see you again. How did you sleep last night?", "You said, I go to Japan last year. Try this instead: I went to Japan last year.",
           "That was much better. Now, could you tell me about your favorite trip?"]


@teach
def test_exactly_the_english_voice_he_chose():
    """Archie 2027-01-02 選的第 5 個（Savannah）：要一模一樣，不可以只是很像。"""
    import wave, numpy as np
    t = v.Teacher(HOME, ENGINE)
    for i, x in enumerate(ENGLISH):
        w = wave.open(str(Path(__file__).parent / "data" / "voice" / f"savannah_{i}.wav")); o = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        a, r = t.make(x); assert r == w.getframerate() and len(a) == len(o) and np.abs(a - o).max() < 1e-4
    p = t.e.proc; t.close(); assert p.poll() is not None
    assert t.make(ENGLISH[0]) == (None, 0) and t.e.proc is None, "關掉以後不可以又自己開起來"


def _fake(monkeypatch, tmp_path, slow=0.0):
    """假的說話行程和假的英文引擎：只看誰被叫去說、叫停有沒有用。"""
    import http.server, io, json, threading, wave
    from butler import llm
    got, d = [], tmp_path / "voice" / "speak"; d.mkdir(parents=True)
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); got.append((b, self.headers["Authorization"])); time.sleep(slow)
            f = io.BytesIO(); w = wave.open(f, "wb"); w.setparams((1, 2, 44100, 0, "NONE", "")); w.writeframes(b"\1\0" * 4410); w.close()
            try: self.send_response(200); self.end_headers(); self.wfile.write(f.getvalue())
            except OSError: pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
    class P:
        def poll(self): return None
    opened = []
    class E(llm.Engine):
        def __init__(self, exe, model, extra=()): super().__init__(port=s.server_address[1], key="k"); opened.append((exe, model, list(extra)))
        def start(self, wait=0, stop=None): self.proc = P()
        def close(self): self.proc = None
    monkeypatch.setattr(llm, "Engine", E)
    child = tmp_path / "child.py"
    child.write_text("import sys,json,struct\no=sys.stdout.buffer\ndef s(n,r,d=b''): o.write(struct.pack('<iII',n,r,len(d))+d); o.flush()\ns(-1,0)\nfor l in sys.stdin.buffer:\n    d=json.loads(l)\n    if 'n' in d: assert d['lang']=='zh'; s(d['n'],24000,struct.pack('<f',.5)*2400)\n")
    popen = v.subprocess.Popen
    monkeypatch.setattr(v.subprocess, "Popen", lambda c, **k: popen([sys.executable, str(child)], **k))
    return got, opened, s


def test_english_goes_to_savannah_chinese_to_serena(monkeypatch, tmp_path):
    got, opened, s = _fake(monkeypatch, tmp_path); m = v.Mouth(tmp_path, engine="eng")
    a, r = m.make("大哥，早安。"); assert r == 24000 and not opened, "沒說英文以前不要開英文的引擎"
    a, r = m.make("Good morning!"); assert r == 44100 and len(a) == 4410
    m.make("How are you?"); assert len(opened) == 1 and [b["voice"] for b, _ in got] == ["Savannah_en-American_F_1"] * 2 and got[0][1] == "Bearer k"
    x = opened[0][2]; assert x[x.index("-ngl") + 1] == "0" and "--no-mmproj-offload" in x, "不可以跟聊天的模型搶顯示卡"
    m.close(); s.shutdown(); assert m.teacher.e.proc is None and m.p.poll() is not None


def test_stop_while_speaking_english(monkeypatch, tmp_path):
    got, _, s = _fake(monkeypatch, tmp_path, slow=3); out = []; m = v.Mouth(tmp_path, play=lambda a, r: out.append(r), engine="eng")
    m.say("This is the first sentence. This is the second sentence, and it is long."); t = time.time()
    while not got and time.time() - t < 5: time.sleep(.01)
    m.stop(); t = time.time(); assert m.idle.wait(5) and time.time() - t < 1.5 and not out and len(got) == 1, "叫停要馬上停，後面的也不念"
    m.say("你好，我們換成中文。"); assert m.idle.wait(5) and out == [24000]; m.close(); s.shutdown()


def test_english_engine_missing_is_skipped(monkeypatch, tmp_path):
    _, _, s = _fake(monkeypatch, tmp_path); out = []; m = v.Mouth(tmp_path, play=lambda a, r: out.append(r))
    m.say("Hello there, my friend. 我們說中文好了。"); assert m.idle.wait(5) and out == [24000]; m.close(); s.shutdown()
