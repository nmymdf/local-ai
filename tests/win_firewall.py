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
assert firewall.status([]) is False, "沒有檢查任何程式，不可以說安全"
moved = str(Path(tempfile.mkdtemp()) / "小管家 新版"); os.mkdir(moved); moved += r"\probe.exe"; shutil.copy(exe, moved)
assert firewall.status([moved]) is False, "程式換了位置，舊規則擋不到，不可以說安全"
r = get(out); assert r != 0, "加了規則還連得出去！"
assert get(home) == 0, "本機反而被擋住了"
subprocess.run(["cmd.exe", "/c", firewall.write_script([moved], os.path.dirname(moved))], check=False)      # 跟按「設定防火牆」跑的是同一份
print(firewall._read())
assert firewall.status([moved]) is True, "中文、有空白的資料夾也要認得"
assert subprocess.run([moved, "-s", "-m", "15", "-o", "NUL", out]).returncode != 0
subprocess.run(["netsh", "advfirewall", "set", "publicprofile", "state", "off"], check=True)
assert firewall.status([moved]) is False, "防火牆整個關掉時，不可以說安全"
subprocess.run(["netsh", "advfirewall", "set", "publicprofile", "state", "on"], check=True)
print("防火牆測試通過：外面連不出去（代碼", r, "），本機正常")
