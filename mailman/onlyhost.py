"""收信員的網路防線：只准連到指定的信箱主機、993 加密連線。其他一律擋。"""
from __future__ import annotations
import ipaddress
import socket

PORT = 993
_ok_hosts: set[str] = set()
_ok_ips: set[str] = set()
_connect, _connect_ex, _getaddrinfo, _sendto = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo, socket.socket.sendto
_installed = False


class Blocked(OSError):
    pass


def allow(host: str):
    """換一個信箱就只剩那一個。"""
    _ok_hosts.clear()
    _ok_ips.clear()
    _ok_hosts.add(host.lower().rstrip("."))


def _info(host, port, *a, **k):
    h = host.decode("ascii", "ignore") if isinstance(host, bytes) else str(host or "")
    if h.lower().rstrip(".") not in _ok_hosts or int(port or 0) != PORT:
        raise Blocked(f"收信員不准連到：{h}:{port}")
    r = _getaddrinfo(host, port, *a, **k)
    for x in r:
        ip = x[4][0]
        if not ipaddress.ip_address(ip.split("%")[0]).is_global:          # 被導到內部網路也不連
            raise Blocked("信箱主機的位址不正常，為了安全不連")
        _ok_ips.add(ip)
    return r


def _check(addr):
    if not isinstance(addr, tuple) or addr[0] not in _ok_ips or addr[1] != PORT:
        raise Blocked(f"收信員不准連到：{addr}")


def install():
    global _installed
    if _installed:
        return
    _installed = True

    def connect(self, addr):
        _check(addr)
        return _connect(self, addr)

    def connect_ex(self, addr):
        _check(addr)
        return _connect_ex(self, addr)

    def sendto(self, *a):
        raise Blocked("收信員不准這樣傳資料")
    socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto = connect, connect_ex, sendto
    socket.getaddrinfo = _info


def uninstall():
    global _installed
    socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto, socket.getaddrinfo = _connect, _connect_ex, _sendto, _getaddrinfo
    _installed = False
