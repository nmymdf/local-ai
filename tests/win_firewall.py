"""只在 Windows 自動測試機上跑：真的加防火牆規則，看外面是不是真的連不出去。"""
import os, shutil, subprocess, sys, tempfile, threading, http.server
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import firewall
subprocess.run(["netsh", "advfirewall", "set", "allprofiles", "state", "on"], check=True)
exe = str(Path(tempfile.mkdtemp()) / "probe.exe"); shutil.copy(r"C:\Windows\System32\curl.exe", exe)
srv = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler); threading.Thread(target=srv.serve_forever, daemon=True).start()
get = lambda u: subprocess.run([exe, "-s", "-m", "15", "-o", "NUL", u]).returncode
out, home = "https://example.com", f"http://127.0.0.1:{srv.server_port}/"
assert get(out) == 0, "還沒加規則時應該連得出去，不然這個測試沒有意義"
assert firewall.status([exe]) is False
for c in firewall.commands([exe]):
    x = subprocess.run(c, capture_output=True)
    print(x.returncode, subprocess.list2cmdline(c), x.stdout.decode("mbcs", "replace").strip(), x.stderr.decode("mbcs", "replace").strip())
assert firewall.status([exe]) is True
r = get(out); assert r != 0, "加了規則還連得出去！"
assert get(home) == 0, "本機反而被擋住了"
print("防火牆測試通過：外面連不出去（代碼", r, "），本機正常")
