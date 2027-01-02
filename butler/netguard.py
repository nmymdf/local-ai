"""程式內的第一道網路防線：這個程式只准跟自己這台電腦（127.0.0.1）說話。
第二道是 Windows 防火牆（firewall.py），就算程式被騙也連不出去。"""
from __future__ import annotations
import ipaddress
import os
import re
import socket
import sys

_installed = False
blocked: list[str] = []
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_getaddrinfo = socket.getaddrinfo
_real_sendto = socket.socket.sendto


class NetworkBlocked(OSError):
    pass


def _local(host) -> bool:
    if host in (None, "", "localhost", b"localhost"):
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def _check(sock, addr):
    if getattr(socket, "AF_UNIX", None) is not None and sock.family == socket.AF_UNIX:
        return
    host = addr[0] if isinstance(addr, tuple) else addr
    if not _local(host):
        blocked.append(str(host))
        raise NetworkBlocked(f"小管家不准連到外面：{host}")


# 會自己上網的外部工具：小管家用不到，一律不准叫
_TOOLS = {"curl", "wget", "powershell", "powershell_ise", "pwsh", "bitsadmin", "certutil", "ftp", "tftp", "ssh", "scp", "sftp", "nc", "ncat", "telnet", "mshta", "wscript", "cscript", "rclone", "nslookup", "ping",
          "msedge", "chrome", "firefox", "iexplore", "opera", "brave", "git", "python", "py",
          "cmd", "rundll32", "regsvr32", "msiexec", "net", "net1", "start", "outlook", "onedrive", "winget"}


_AWAY = re.compile(r"""(?:^|[\s"',])\\\\(?![?.]\\)[^\\\s]""")         # 開頭是兩條反斜線：別台電腦上的位置


def _tool(cmd) -> str:
    if isinstance(cmd, bytes):
        cmd = os.fsdecode(cmd)
    if isinstance(cmd, str):
        cmd = cmd.split('"')[1] if cmd.startswith('"') else cmd.split(" ")[0]
    elif cmd:
        cmd = os.fsdecode(list(cmd)[0])
    n = os.path.basename(str(cmd or "").replace("\\", "/")).lower()
    return n[:-4] if n.endswith((".exe", ".com", ".cmd", ".bat")) else n


def _hook(event, args):
    """Python 最底層的關卡：裝上去就拿不掉，換哪一種寫法連網都會經過這裡。"""
    if event.startswith("socket."):
        if event in ("socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg"):
            addr = args[1] if len(args) > 1 else None
            if isinstance(addr, tuple) and addr:
                host = addr[0]
                if event == "socket.bind" and host in ("", "0.0.0.0", "::"):
                    _stop("對外開門")
                if not _local(host):
                    _stop(host)
        elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            if not _local(args[0]):
                _stop(args[0])
        elif event == "socket.getnameinfo" and args and isinstance(args[0], tuple) and not _local(args[0][0]):
            _stop(args[0][0])
    elif event in ("subprocess.Popen", "os.system", "os.startfile", "os.startfile/2", "os.exec", "os.posix_spawn"):
        if event.startswith("os.startfile"):
            if "://" in str(args[0]) or str(args[0]).startswith("\\\\"):       # 不開網址，也不開別台電腦上的東西
                _stop(args[0])
            return
        for x in (args[0], args[1] if event == "subprocess.Popen" and len(args) > 1 else None):
            if x and _tool(x) in _TOOLS and not _me(x):
                _stop("用 " + _tool(x))
            for w in [x] if isinstance(x, (str, bytes)) else list(x or ()):         # 叫檔案總管開網址，它就會去叫瀏覽器
                if "://" in (w := os.fsdecode(w)) or _AWAY.search(w):                    # Windows 上整串指令會黏成一個字串，中間的也要看
                    _stop(w[:80])


def _me(x) -> bool:
    """開自己的小行程（沒打包時就是 python 本身）。"""
    x = x if isinstance(x, (str, bytes)) else list(x)[0]
    return os.path.normcase(os.fsdecode(x)).strip('"').startswith(os.path.normcase(sys.executable))


def _stop(what):
    blocked.append(str(what))
    raise NetworkBlocked(f"小管家不准連到外面：{what}")


def install():
    global _installed
    if _installed:
        return
    sys.addaudithook(_hook)

    def connect(self, addr):
        _check(self, addr)
        return _real_connect(self, addr)

    def connect_ex(self, addr):
        _check(self, addr)
        return _real_connect_ex(self, addr)

    def sendto(self, data, *a):
        _check(self, a[-1])
        return _real_sendto(self, data, *a)

    def getaddrinfo(host, *a, **k):
        # 連查網址都不准，因為查網址本身就會把字傳出去
        if not _local(host):
            blocked.append(str(host))
            raise NetworkBlocked(f"小管家不准查外面的網址：{host}")
        return _real_getaddrinfo(host, *a, **k)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.socket.sendto = sendto
    socket.getaddrinfo = getaddrinfo
    if os.name == "nt":
        _windows_async()
    _installed = True


def _windows_async():
    """Windows 的非同步連線直接叫系統，不經過上面任何一關（2026-12-30 在真的 Windows 上測到真的連了出去），要另外堵。"""
    from asyncio import windows_events as w
    P = w.IocpProactor
    real, send = P.connect, P.sendto

    def connect(self, conn, address):
        if not _local(address[0]):
            _stop(address[0])
        return real(self, conn, address)

    def sendto(self, conn, buf, flags=0, addr=None):
        if addr is not None and not _local(addr[0]):
            _stop(addr[0])
        return send(self, conn, buf, flags, addr)
    P.connect, P.sendto = connect, sendto


def self_test() -> list[tuple[str, bool, str]]:
    """故意試著連出去，全部都要失敗才算安全。"""
    out = []
    def attempt(name, fn):
        n = len(blocked)
        try:
            fn()
            out.append((name, False, "連出去了，不安全"))
        except NetworkBlocked:
            out.append((name, True, "已擋住"))
        except (OSError, TimeoutError):
            out.append((name, True, "已擋住" if len(blocked) > n else "連不出去"))
    attempt("連到外部主機", lambda: socket.create_connection(("1.1.1.1", 443), 3).close())
    attempt("查詢外部網址", lambda: socket.getaddrinfo("example.com", 443))
    def udp():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.sendto(b"x", ("8.8.8.8", 53))
        finally:
            s.close()
    attempt("直接傳送資料", udp)
    def later():
        import asyncio
        asyncio.run(asyncio.wait_for(asyncio.open_connection("1.1.1.1", 443), 3))
    attempt("換一種方式連出去", later)
    attempt("用老方法查網址", lambda: socket.gethostbyname("example.com"))
    attempt("讓別台電腦連進來", lambda: socket.create_server(("0.0.0.0", 0)).close())
    attempt("叫別的程式上網", lambda: __import__("subprocess").run(["curl", "-m", "3", "http://example.com"], capture_output=True))
    return out
