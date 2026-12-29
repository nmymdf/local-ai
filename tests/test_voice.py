"""語音：沒有模型的機器只跑文字處理；有模型就讓它自己講、自己聽。"""
import os, sys, tarfile, io, hashlib, time
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import voice as v
from butler.models import Problem
HOME = Path(os.environ.get("BUTLER_VOICE_HOME", "/home/claude/vhome"))
real = pytest.mark.skipif(bool(v.missing(HOME)), reason="沒有語音模型")


@pytest.mark.parametrize("t,want", [("2026-12-30 14:00 開會", "12月30日 14点 开会"), ("請打 165 或 1925", "请打 一六五 或 一九二五"), ("1. 先休息\n・再喝水", "先休息 再喝水"), ("「看計畫」", "看计划"), ("Meet at 9:30, OK?", "Meet at 9:30, OK?")])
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


@real
def test_hears_itself():
    import numpy as np
    m, e = v.Mouth(HOME), v.Ear(HOME)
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
    assert run(quiet(10)) == [] and run(quiet(16))[-1][0] == "nobody"


@real
def test_stop_means_silence():
    out = []; m = v.Mouth(HOME, play=lambda a, r: out.append(len(a)))
    m.say("第一句話在這裡。第二句話在這裡。第三句話在這裡。第四句話在這裡。")
    while not out: time.sleep(.02)
    m.stop(); n = len(out); assert m.idle.wait(20); assert len(out) <= n
    m.say("換新的一句話。"); assert m.idle.wait(20) and len(out) == n + 1
