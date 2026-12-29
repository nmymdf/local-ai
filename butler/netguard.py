"""程式內的第一道網路防線：這個程式只准跟自己這台電腦（127.0.0.1）說話。
第二道是 Windows 防火牆（firewall.py），就算程式被騙也連不出去。"""
from __future__ import annotations
import ipaddress
import socket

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


def install():
    global _installed
    if _installed:
        return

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
    _installed = True


def self_test() -> list[tuple[str, bool, str]]:
    """故意試著連出去，全部都要失敗才算安全。"""
    out = []
    def attempt(name, fn):
        try:
            fn()
            out.append((name, False, "連出去了，不安全"))
        except NetworkBlocked:
            out.append((name, True, "已擋住"))
        except OSError as e:
            out.append((name, True, f"連不出去（{type(e).__name__}）"))
    attempt("連到外部主機", lambda: socket.create_connection(("1.1.1.1", 443), 3).close())
    attempt("查詢外部網址", lambda: socket.getaddrinfo("example.com", 443))
    def udp():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.sendto(b"x", ("8.8.8.8", 53))
        finally:
            s.close()
    attempt("直接傳送資料", udp)
    return out
