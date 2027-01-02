"""用打包好的程式，在有中文和空白的資料夾裡，真的講一句、再真的聽回來。用法：python tests/win_voice.py 程式.exe 模型資料夾 輸出資料夾 引擎"""
import os, re, shutil, sys, tempfile, time, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import numpy as np
from butler import voice as v
exe, src, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
home = Path(tempfile.mkdtemp()) / "王小明 的電腦"; shutil.copytree(src, home / "voice"); assert not v.missing(home), v.missing(home)
if exe.suffix == ".exe": sys.frozen = True; sys.executable = str(exe)
t = time.time(); m = v.Mouth(home, engine=str(Path(sys.argv[4]).resolve())); print("聲音載入", round(time.time() - t, 1), "秒"); e = v.Ear(home)
def hear(a, r):
    n = int(len(a) * v.RATE / r); return e.hear(np.interp(np.arange(n) * r / v.RATE, np.arange(len(a)), a).astype(np.float32))
for k, x, want in (("中文", "上個月你去首爾拍的照片，我幫你找到了，一共三百多張。要不要我陪你慢慢看？", "照片"), ("英文", "Good morning, Archie! How did you sleep last night?", "morning")):
    t = time.time(); a, r = m.make(x); s = time.time() - t; assert r, k + "做不出來"
    w = wave.open(str(out / f"{k}.wav"), "wb"); w.setparams((1, 2, r, 0, "NONE", "")); w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes()); w.close()
    got = hear(a, r); print(k, "聲音", round(len(a) / r, 2), "秒　花", round(s, 1), "秒　聽到：", got); assert want in got
m.say("這一句很長很長，講到一半我就會叫它停下來，看看它是不是真的馬上停。"); time.sleep(3); t = time.time(); m.stop(); assert m.idle.wait(20); print("叫它停，花", round(time.time() - t, 2), "秒")
m.close(); assert m.p.poll() is not None; print("說話的程式有關掉")
