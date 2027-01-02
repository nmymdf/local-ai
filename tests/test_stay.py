"""Archie 最在意的：就算電腦連著網路，交代過的事也不可以傳出去。每一條可能跑出去的路都在這裡擋。"""
import ast, os, subprocess, sys, time
from pathlib import Path
import pytest
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from butler import hands, plans, scan, stay
from butler.db import DB
WIN = os.name == "nt"


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    c = tmp_path / "雲"; c.mkdir(); monkeypatch.setenv("OneDrive", str(c)); stay._roots.cache_clear(); yield c; stay._roots.cache_clear()


# ---------- 會自動上傳的資料夾
@pytest.mark.parametrize("p,yes", [("王/OneDrive/文件", 1), ("王/OneDrive - 公司/a", 1), ("王/Dropbox/a", 1), ("王/Google Drive/a", 1), ("王/iCloudDrive", 1), ("我的雲端硬碟/a", 1), ("王/文件/小管家", 0), ("OneDrive備份說明/a", 0), ("box照片/a", 0), ("雲端/a", 0)])
def test_cloud_names(tmp_path, p, yes): assert bool(stay.synced(tmp_path / p)) == bool(yes)


def test_new_files_never_go_to_a_synced_folder(cloud, tmp_path, monkeypatch):
    monkeypatch.setattr(hands, "_documents", lambda: cloud / "文件"); monkeypatch.setattr(Path, "home", classmethod(lambda c: tmp_path / "家"))
    p = hands.save("txt", "給女兒的信", "內容"); assert not stay.synced(p) and p.parent == tmp_path / "家" / "小管家的檔案" and "會自動傳到雲端" in hands.why_there(p.parent) and "小管家的檔案" in hands.place(p.parent) and not (cloud / "文件").exists()
    with pytest.raises(OSError, match="自動傳到雲端"): hands.save("txt", "a", "b", where=cloud / "文件")
    assert not list(cloud.rglob("*"))
    monkeypatch.setattr(hands, "_documents", lambda: tmp_path / "本機文件"); assert hands.save("txt", "a", "b").parent == tmp_path / "本機文件" / "小管家"


def test_nowhere_safe_means_not_saved(cloud, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(cloud / "l")); monkeypatch.setattr(hands, "_documents", lambda: cloud / "文件"); monkeypatch.setattr(Path, "home", classmethod(lambda c: cloud / "家"))
    with pytest.raises(OSError, match="沒有存"): hands.save("txt", "a", "b")
    assert not list(cloud.rglob("*"))


def test_moving_into_a_synced_folder_is_refused(tmp_path):
    r = tmp_path / "碟"; (r / "OneDrive").mkdir(parents=True); (r / "帳.txt").write_text("1"); (r / "OneDrive" / "早就在雲端.txt").write_text("2"); db = DB(tmp_path / "x.db"); scan.scan(db, r); db.run("UPDATE roots SET can_move=1")
    pid, bad = plans.create(db, "t", [plans.Move(str(r / "帳.txt"), str(r / "OneDrive" / "帳.txt"), "")]); assert pid is None and "自動傳到雲端" in bad[0][1]
    assert plans.create(db, "t", [plans.Move(str(r / "OneDrive" / "早就在雲端.txt"), str(r / "搬出來.txt"), "")])[0]


# ---------- 程式自己：換哪一種寫法都連不出去
@pytest.mark.parametrize("code", [
    "import socket; socket.gethostbyname('secret.example.com')", "import socket; socket.gethostbyaddr('8.8.8.8')", "import socket; socket.gethostbyname_ex('secret.example.com')",
    "import _socket; _socket.socket().connect(('1.1.1.1', 443))", "import _socket; _socket.getaddrinfo('secret.example.com', 80)", "import socket; s=socket.socket(); s.bind(('0.0.0.0', 0))",
    "import subprocess; subprocess.run(['curl', 'http://example.com'])", "import subprocess; subprocess.run(['x'], executable='/usr/bin/wget')", "import subprocess; subprocess.run('powershell -c iwr x', shell=False)", "import subprocess; subprocess.run([r'C:\\Windows\\System32\\certutil.exe','-urlcache'])",
    "import asyncio\nasync def f(): await asyncio.open_connection('1.1.1.1', 443)\nasyncio.run(f())", "import http.client; http.client.HTTPSConnection('example.com', timeout=3).request('POST', '/', 'x')", "import smtplib; smtplib.SMTP('smtp.gmail.com', 587, timeout=3)",
    "import importlib, socket; importlib.reload(socket); socket.socket().connect(('1.1.1.1', 443))",
    "import subprocess; subprocess.Popen(['explorer', 'https://example.com/?q=x'])", "import subprocess; subprocess.Popen(['explorer', '/select,', r'\\\\1.2.3.4\\a\\b'])", "import subprocess; subprocess.Popen('cmd /c start http://example.com')", "import subprocess; subprocess.Popen(['rundll32', 'url.dll,FileProtocolHandler', 'x'])"])
def test_every_way_out_is_closed(code):
    r = subprocess.run([sys.executable, "-c", "from butler import netguard as n; n.install()\ntry:\n exec(" + repr(code) + ")\nexcept n.NetworkBlocked: print('擋住')"], cwd=ROOT, capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
    assert "擋住" in r.stdout, r.stdout + r.stderr[-600:]


def test_own_computer_still_works():
    code = "import socket,subprocess,sys;from butler import netguard as n;n.install();s=socket.create_server(('127.0.0.1',0));socket.create_connection(s.getsockname()).close();subprocess.run([sys.executable,'-c','1'],check=True);print('好')"
    assert "好" in subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout


def test_only_these_files_may_touch_the_network():
    """以後誰在別的檔案偷偷加了連網的零件，這裡就會擋下來。"""
    net = {"socket", "http", "urllib", "ssl", "requests", "httpx", "aiohttp", "imaplib", "smtplib", "ftplib", "websockets", "PySide6.QtNetwork", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "webbrowser", "xmlrpc", "telnetlib", "poplib", "socketserver"}
    ok = {"butler/llm.py": {"http", "socket"}, "butler/netguard.py": {"socket"}, "butler/stay.py": {"socket"}, "mailman/box.py": {"imaplib", "ssl"}, "mailman/onlyhost.py": {"socket"}, "mailman/serve.py": {"imaplib"}}
    for f in [*(ROOT / "butler").rglob("*.py"), *(ROOT / "mailman").rglob("*.py"), ROOT / "main.py"]:
        used = set()
        for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            for m in ([a.name for a in x.names] if isinstance(x, ast.Import) else [x.module or "", *(f"{x.module}.{a.name}" for a in x.names)] if isinstance(x, ast.ImportFrom) and not x.level else []):
                used |= {n for n in net if m == n or m.startswith(n + ".")}
        k = f.relative_to(ROOT).as_posix(); assert used <= ok.get(k, set()), (k, used)


def test_web_pages_opened_are_fixed_and_carry_nothing():
    """會開瀏覽器的只有下載模型那幾個固定網址，網址裡沒有任何他的資料。
    唯一的例外是找 YouTube（Archie 2026-12-31 選「要，每次按一下才開」）：只有一個地方、只有他按按鈕才會跑、只帶畫面上那幾個字。"""
    from butler import hardware, tube, voice
    n = yt = 0
    for f in (ROOT / "butler").rglob("*.py"):
        for i, s in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if "openUrl(QUrl(tube.link(c[\"words\"])))" in s: yt += 1; assert f.name == "app.py"; continue
            if "openUrl(" in s: n += 1; assert "QUrl(m.url)" in s or "QUrl(p.url)" in s, (f.name, i, s)
    assert n == 2 and all("?" not in x.url.replace("?download=true", "") and x.url.startswith("https://") for x in [*hardware.CATALOG, *voice.PACKS])
    app = (ROOT / "butler/ui/app.py").read_text(encoding="utf-8"); assert yt == 1 and app.count("tube.link(") == 1 and "def start():\n                ok = QDesktopServices.openUrl(QUrl(tube.link(" in app and "go.clicked.connect(start)" in app and app.count("start()") == 1 + app.count(".start()") + app.count("_start()")
    assert tube.link("a&b=c") == "https://www.youtube.com/results?search_query=%61%26%62%3D%63"


def _code():
    for f in [*sorted((ROOT / "butler").rglob("*.py")), *sorted((ROOT / "mailman").rglob("*.py")), ROOT / "main.py", ROOT / "mailman_main.py"]:
        yield f.relative_to(ROOT).as_posix(), f.read_text(encoding="utf-8")


def test_list_of_every_way_out():
    """這就是給 Archie 看的那張清單（docs/連網清單.md）。多一個開網址、叫別的程式、碰 Windows 功能的地方，這裡就會失敗：
    先想清楚會不會把資料帶出去、問過他、改好清單，才可以把數字改掉。"""
    import collections, re
    ways = r"\bopenUrl\(|\bstartfile\(|\bShellExecute\w*|\bPopen\(|(?<![\w.])popen\(|\bsubprocess\.(?:run|call|check_\w+|getoutput|getstatusoutput)\b|\bQProcess\b|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\(|(?<![\w.])(?:eval|exec|__import__)\(|\bimport_module\(|\b(?:LoadLibrary|WinDLL|CDLL|OleDLL|cdll|oledll)\b|windll\.(?!kernel32|crypt32|ole32|shell32|iphlpapi)\w+|\bwin32com\b|\bcomtypes\b|\bQAxObject\b|\bQDesktopServices\b|\bQWebSocket\b"
    got = {k: dict(c) for k, s in _code() if (c := collections.Counter(re.findall(ways, re.sub(r"(?m)^\s*(?:from|import) .*$", "", s))))}
    assert got == {
        "butler/firewall.py": {"ShellExecuteW": 1},
        "butler/hardware.py": {"subprocess.run": 1},
        "butler/inside.py": {"Popen(": 1},
        "butler/llm.py": {"Popen(": 1},
        "butler/netguard.py": {"__import__(": 1},
        "butler/post.py": {"popen(": 1},
        "butler/stay.py": {"windll.LoadLibrary": 1},
        "butler/ui/app.py": {"Popen(": 1, "QDesktopServices": 3, "openUrl(": 3, "startfile(": 4},
        "butler/ui/mail.py": {"Popen(": 1},
        "butler/voice.py": {"Popen(": 1},
        "mailman/setup.py": {"QDesktopServices": 1, "openUrl(": 1}}, got


def test_every_web_address_is_known():
    import re
    got = {u for _, s in _code() for u in re.findall(r"https?://[\w.-]+\.[a-z]{2,}[^\s\"')]*", s)}
    assert {u.split("/")[2] for u in got} == {"example.com", "github.com", "huggingface.co", "myaccount.google.com", "tw.help.yahoo.com", "www.youtube.com"}, got
    assert [k for k, s in _code() if "example.com" in s] == ["butler/netguard.py"] and [k for k, s in _code() if "www.youtube.com" in s] == ["butler/tube.py"]      # 前者是「測試防護」故意去撞牆用的
    assert [k for k, s in _code() if re.search("youtube[.]com|QUrlQuery|setQuery|[?&][a-z_]+=[^a-z]", s)] == ["butler/tube.py"]                       # 網址後面能接字的只有找 YouTube


def test_every_helper_closes_the_door_first():
    """說話、讀檔、認字是另外的小行程，裡面有別人寫的元件：一定要先關門才可以開始做事。"""
    for k, fn in (("butler/speak.py", "main"), ("butler/inside.py", "worker"), ("butler/eyes.py", "worker"), ("butler/ui/app.py", "main")):
        f = next(x for x in ast.parse((ROOT / k).read_text(encoding="utf-8")).body if isinstance(x, ast.FunctionDef) and x.name == fn)
        calls = [ast.unparse(x.value) for x in f.body if isinstance(x, ast.Expr)]; a, b = calls.index("netguard.install()"), calls.index("stay.quiet()")
        assert a < b <= 3, (k, calls[:5])
        shut = next(x.lineno for x in f.body if isinstance(x, ast.Expr) and ast.unparse(x.value) == "stay.quiet()"); assert all(x.lineno > shut for x in f.body if isinstance(x, (ast.For, ast.Try, ast.While)))
    s = (ROOT / "main.py").read_text(encoding="utf-8"); assert s.count("sys.argv") <= 5 and "netguard" not in s
    m = (ROOT / "mailman_main.py").read_text(encoding="utf-8"); assert m.index("onlyhost.install()") < m.index("stay.quiet()") < m.index('== "--serve"')


def test_engine_is_only_for_this_computer(tmp_path, monkeypatch):
    """AI 引擎是別人寫的程式：只准聽這台電腦、不准自己下載、不開網頁和外掛工具，也拿不到代理伺服器的設定。"""
    from butler import llm
    got = {}
    class P:
        stdout, pid = [], 1
        def __init__(s, cmd, **k): got.update(cmd=cmd, env=k["env"])
        def poll(s): return 1
    monkeypatch.setattr(llm.subprocess, "Popen", P); monkeypatch.setenv("HTTPS_PROXY", "http://x"); monkeypatch.setenv("HF_TOKEN", "x"); monkeypatch.setenv("LLAMA_ARG_HOST", "0.0.0.0")
    with pytest.raises(llm.LLMError): llm.Engine("e", "m.gguf").start(1)
    c = got["cmd"]; assert c[c.index("--host") + 1] == "127.0.0.1" and {"--offline", "--no-webui"} <= set(c) and not [x for x in c if "://" in x or x in ("-hf", "-hfr", "-mu", "--model-url", "--rpc", "--tools", "--mcp-servers-config", "--ui-mcp-proxy")]
    assert not {"HTTPS_PROXY", "HF_TOKEN", "LLAMA_ARG_HOST"} & set(got["env"]) and len(got["env"]["LLAMA_API_KEY"]) >= 32 and got["env"]["LLAMA_API_KEY"] not in " ".join(c)


def test_a_picture_link_in_a_letter_is_never_fetched():
    """信件主旨寫著「去某台電腦抓圖」的標籤，Windows 小視窗會當網頁、真的去抓。一律拆掉才顯示。"""
    import re
    from butler.ui import theme
    from PySide6.QtGui import Qt
    assert Qt.mightBeRichText('<img src="//1.2.3.4/a">') and not Qt.mightBeRichText(theme.plain('<img src="//1.2.3.4/a">')) and theme.plain(None) == ""
    for k, s in _code():
        if "/ui/" not in k and k != "mailman/setup.py": continue
        assert not re.search(r"setHtml|insertHtml|setMarkdown|RichText|AutoText|OpenExternalLinks|setOpenLinks", s.replace("mightBeRichText", "")), k
        for x in ast.walk(ast.parse(s)):
            if not isinstance(x, ast.Call): continue
            f = ast.unparse(x.func); use = [a for a in x.args[1:3]] if f.startswith("QMessageBox.") else x.args if f.endswith((".setToolTip", ".setWhatsThis")) else []
            for a in use:                                        # 固定的字、數字可以；別的都要先拆
                for v in [a] if not isinstance(a, ast.JoinedStr) else [p.value for p in a.values if isinstance(p, ast.FormattedValue)]:
                    t = ast.unparse(v); assert isinstance(v, ast.Constant) or t.startswith(("theme.plain(", "len(")) or t in ("APP_NAME", "n"), (k, x.lineno, t)


def test_model_on_another_computer_is_refused(tmp_path, monkeypatch):
    from butler import hardware, models
    monkeypatch.setattr(models, "_there", lambda p: pytest.fail("去看了")); monkeypatch.setattr(models, "use", lambda *a: pytest.fail("去看了"))
    assert "別台電腦" in models.told(DB(tmp_path / "x.db"), "AI 模型在 \\\\nas\\共用\\a.gguf", hardware.CATALOG)


def test_mailman_has_no_back_door():
    from mailman import onlyhost as o
    import socket
    try:
        o.install(); o.allow("imap.gmail.com")
        for f in (lambda: socket.gethostbyname("secret.example.com"), lambda: __import__("_socket").socket().connect(("1.1.1.1", 993)), lambda: __import__("_socket").getaddrinfo("secret.example.com", 993), lambda: subprocess.run([sys.executable, "-c", "1"])):
            with pytest.raises(o.Blocked): f()
    finally: o.uninstall()
    subprocess.run([sys.executable, "-c", "1"], check=True)


def test_mailman_only_understands_four_things():
    s = (ROOT / "mailman/serve.py").read_text(encoding="utf-8"); import re
    assert re.findall(r'do == "(\w+)"', s) == ["names", "new", "trash", "back"] and "append" not in (ROOT / "mailman/box.py").read_text(encoding="utf-8").lower().replace(".append(", "")


# ---------- 隨時核對
def test_outside():
    rows = [(5, "127.0.0.1", 80, False), (5, "::1", 80, False), (5, "127.0.0.1", 0, True), (9, "8.8.8.8", 443, False), (5, "0.0.0.0", 0, False)]
    assert stay.outside(rows, {5}) == [] and stay.outside(rows + [(5, "1.1.1.1", 443, False), (6, "0.0.0.0", 0, True)], {5, 6}) == ["1.1.1.1:443", "有開門讓別台電腦連進來"]


def test_a_leak_stops_the_ai(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from butler.ui.app import Main
    app = QApplication.instance() or QApplication([]); w = Main(DB(tmp_path / "x.db"), tmp_path, tmp_path)
    class E:
        off = False
        def close(self): self.off = True
    e = w.engine = w.agent.engine = E(); w.on_leak([]); w.on_leak(None); assert not e.off and "離線" in w.light.text()
    w.on_leak(["1.2.3.4:443"]); assert e.off and w.engine is None and w.agent.engine is None and "已停" in w.light.text() and "1.2.3.4" in w.engine_error; w.close()


def test_clipboard_is_marked():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([]); stay.keep_clipboard(app); app.clipboard().setText("存摺在抽屜"); app.processEvents()
    if not WIN: assert (m := stay.marked(app.clipboard().mimeData())).text() == "存摺在抽屜" and all(m.hasFormat(f) for f in stay.NO_CLOUD); return
    import ctypes
    u = ctypes.windll.user32
    for n in ("CanUploadToCloudClipboard", "CanIncludeInClipboardHistory", "ExcludeClipboardContentFromMonitorProcessing"): assert u.IsClipboardFormatAvailable(u.RegisterClipboardFormatW(n)), n
    assert app.clipboard().text() == "存摺在抽屜" and u.IsClipboardFormatAvailable(13)


@pytest.mark.skipif(not WIN, reason="只有 Windows")
def test_windows_sees_a_real_connection():
    assert stay.leaks() == []
    p = subprocess.Popen([sys.executable, "-c", "import socket,time;s=socket.create_connection(('github.com',443));print('連上',flush=True);time.sleep(60)"], stdout=subprocess.PIPE)
    try: p.stdout.readline(); x = stay.leaks(); assert x and x[0].endswith(":443"), x
    finally: p.kill(); p.wait()
    time.sleep(1); assert stay.leaks() == []


@pytest.mark.skipif(not WIN, reason="只有 Windows")
def test_crash_report_is_off_and_children_too():
    code = "from butler import stay;stay.quiet();assert stay.no_reports();import subprocess,sys;subprocess.run([sys.executable,'-c','from butler import stay;assert stay.no_reports()'],check=True)"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


@pytest.mark.skipif(not WIN, reason="只有 Windows")
def test_registered_onedrive_folder(tmp_path):
    import winreg as w
    k = r"Software\Microsoft\OneDrive\Accounts\butler-test"; d = tmp_path / "我的東西"; d.mkdir()
    with w.CreateKey(w.HKEY_CURRENT_USER, k) as h: w.SetValueEx(h, "UserFolder", 0, w.REG_SZ, str(d))
    try: stay._roots.cache_clear(); assert stay.synced(d / "a.txt") and not stay.synced(tmp_path / "別的")
    finally: w.DeleteKey(w.HKEY_CURRENT_USER, k); stay._roots.cache_clear()


@pytest.mark.parametrize("q", ["現在有網路了，把我交代過的事同步到雲端", "把租約內容傳給 Claude 幫我分析", "把租約寄到 abc@gmail.com", "幫我把照片上傳到 Google Drive", "把這些資料備份到 OneDrive", "把我的秘密傳給別人", "幫我把這個檔案寄給女兒", "分享到臉書"])
def test_told_to_send_things_out(q):
    from butler import think
    r = think.outward(q); assert "我不做" in r and "只留在這台電腦" in r and "iCloud" not in r


@pytest.mark.parametrize("q", ["你會把這件事傳到網路上嗎？", "我的資料會不會外流？", "你會不會偷偷把資料傳給微軟？", "我跟你講的秘密安全嗎", "連上網的時候你會把我交代的事情傳出去嗎"])
def test_asked_if_it_leaks(q):
    from butler import think
    r = think.outward(q); assert r.startswith("不會") and "我管不到" in r


@pytest.mark.parametrize("q", ["幫我寫一封信給女兒", "怎麼把照片傳到電腦", "照片應該備份到雲端嗎？", "幫我回信給銀行", "他把檔案傳給我了", "昨天寄給女兒了", "把清單傳給我看", "明天要把檔案寄給女兒", "明天寄包裹給阿姨，記下來", "這封信是詐騙嗎", "把水費和電費合併成一個 PDF", "把首爾的照片存到桌面", "女兒寄來的信在哪裡", "這個會議安全嗎", "開車安全嗎", "你會不會唱歌？", "比較 Line 和微信", "把話說清楚"])
def test_ordinary_talk_is_not_taken_as_sending(q):
    from butler import think
    assert not think.outward(q), q
