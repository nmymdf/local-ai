"""測打包好的收信員：在有中文的資料夾裡，用管線問它；真的連 Gmail 主機（假帳號一定登不進去）；連接視窗打得開。"""
import os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import post
from mailman.keep import Keep
exe = str(Path(sys.argv[1]).resolve()); home = Path(tempfile.mkdtemp()) / "王小明 的電腦"; home.mkdir()
cmd = [exe] if exe.endswith(".exe") else [sys.executable, exe]
m = post.Mailman([*cmd, "--serve", str(home)], flags=0x08000000 if os.name == "nt" else 0); assert m.ask(do="names")["names"] == []; print("收信員有回應")
k = Keep(home); k.put("Gmail", "nobody.local.butler.test@gmail.com", "abcdefghijklmnop"); raw = (home / "mailman.json").read_text(encoding="utf-8"); assert "abcdefghijklmnop" not in raw; assert k.get("nobody.local.butler.test@gmail.com")[1] == "abcdefghijklmnop"
assert m.ask(do="names")["names"][0]["kind"] == "Gmail"
try: m.ask(do="new", user="nobody.local.butler.test@gmail.com"); raise SystemExit("不可能登得進去")
except post.MailError as e: print("真的連 Gmail 主機，假帳號被拒絕：", e); why = str(e)
assert os.environ.get("GITHUB_ACTIONS") is None or "登入沒有成功" in why, why
m.close(); assert m.p.poll() is not None
p = subprocess.Popen([*cmd, "--setup", str(home)]); time.sleep(8); assert p.poll() is None, "連接視窗自己關掉了"; print("連接視窗打得開")
if os.name == "nt":
    from PIL import ImageGrab
    ImageGrab.grab().save(str(Path(sys.argv[2]) / "33_收信員視窗.png"))
p.kill()
