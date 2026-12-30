"""資料只留在這台電腦。小管家自己不上網（netguard、firewall），這裡管的是「別人幫忙傳出去」的路：
會自動同步的資料夾、雲端剪貼簿、當機回報、元件的使用統計；還有隨時核對真的沒有對外連線。"""
from __future__ import annotations
import functools
import ipaddress
import json
import os
import re
from pathlib import Path

# ---------------------------------------------------------------- 會自動傳到雲端的資料夾
_NAMES = re.compile(r"^(onedrive( ?- ?.+)?|skydrive|dropbox( \(.+\))?|google ?drive|googledrive|我的雲端硬碟|my drive|icloud ?drive|icloud ?photos|box( sync)?|mega(sync)?( downloads)?|nextcloud|owncloud|pcloud ?drive|synology ?drive|syncthing|creative cloud files.*|坚果云|堅果雲|我的坚果云|baidusyncdisk|百度网盘同步.*|amazon drive|sync\.com|sharepoint)$", re.I)


@functools.lru_cache(maxsize=1)
def _roots() -> tuple:
    """Windows 登記過、會自動同步的資料夾。改過設定的話，重開程式就會重新問。"""
    out = [os.environ.get(k) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")]
    for base in ("APPDATA", "LOCALAPPDATA"):
        try:
            d = json.loads((Path(os.environ[base]) / "Dropbox" / "info.json").read_text(encoding="utf-8"))
            out += [v.get("path") for v in d.values() if isinstance(v, dict)]
        except (KeyError, OSError, ValueError, AttributeError):
            pass
    if os.name == "nt":
        out += _registered()
    return tuple(dict.fromkeys(os.path.realpath(p) for p in out if p))


def _registered() -> list:
    import winreg as w
    out = []

    def each(root, key):
        try:
            with w.OpenKey(root, key) as k:
                return [w.EnumKey(k, i) for i in range(w.QueryInfoKey(k)[0])]
        except OSError:
            return []

    def values(root, key):
        try:
            with w.OpenKey(root, key) as k:
                return {n: v for n, v, _ in (w.EnumValue(k, i) for i in range(w.QueryInfoKey(k)[1]))}
        except OSError:
            return {}
    a = r"Software\Microsoft\OneDrive\Accounts"
    for n in each(w.HKEY_CURRENT_USER, a):
        out.append(values(w.HKEY_CURRENT_USER, a + "\\" + n).get("UserFolder"))
    b = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager"       # OneDrive、Dropbox、iCloud、Google 都登記在這裡
    for n in each(w.HKEY_LOCAL_MACHINE, b):
        out += [v for v in values(w.HKEY_LOCAL_MACHINE, f"{b}\\{n}\\UserSyncRoots").values() if isinstance(v, str)]
    return out


def _drive(p) -> str:
    """網路磁碟、Google 雲端硬碟那種假的磁碟機。"""
    if os.name != "nt":
        return ""
    import ctypes
    top = os.path.splitdrive(p)[0] + "\\"
    if top.startswith("\\\\") and not top.startswith(("\\\\?\\", "\\\\.\\")):
        return "網路上的位置"
    k = ctypes.windll.kernel32
    if k.GetDriveTypeW(top) == 4:
        return "網路磁碟"
    name = ctypes.create_unicode_buffer(261)
    if k.GetVolumeInformationW(top, name, 261, None, None, None, None, 0) and _NAMES.match(name.value):
        return name.value
    return ""


def synced(path) -> str:
    """這個位置放了東西，會不會自動傳出這台電腦？會的話回傳是誰傳的。"""
    p = os.path.realpath(str(path))
    if p.startswith("\\\\?\\") and p[4:7].lower() != "unc":
        p = p[4:]
    low = os.path.normcase(p)
    for r in _roots():
        r0 = os.path.normcase(r)
        if low == r0 or low.startswith(r0.rstrip("\\/") + os.sep):
            return next((x for x in re.split(r"[\\/]", r) if _NAMES.match(x)), "雲端同步")
    return next((x for x in re.split(r"[\\/]", p) if _NAMES.match(x)), "") or _drive(p)


class GoesToCloud(OSError):
    pass


def local(where) -> Path:
    """存新檔案前最後一關：會自動上傳的位置一律不寫。"""
    if who := synced(where):
        raise GoesToCloud(f"「{where}」會自動傳到雲端（{who}），為了保密，我沒有存。")
    return Path(where)


def out_folder(documents, home=None) -> Path:
    """新檔案放「文件＼小管家」；文件資料夾會上傳雲端的話，改放只在這台電腦的地方。"""
    home = Path(home or Path.home())
    away = Path(os.environ.get("LOCALAPPDATA") or home / ".local/share") / "LocalButler" / "小管家的檔案"
    for p in (Path(documents) / "小管家", home / "小管家的檔案", away):
        if not synced(p):
            return p
    raise GoesToCloud("找不到只留在這台電腦的資料夾，所以沒有存。")


# ---------------------------------------------------------------- 雲端剪貼簿
_MARK = 'application/x-qt-windows-mime;value="%s"'
NO_CLOUD = {_MARK % "CanUploadToCloudClipboard": b"\0\0\0\0", _MARK % "CanIncludeInClipboardHistory": b"\0\0\0\0", _MARK % "ExcludeClipboardContentFromMonitorProcessing": b"\0\0\0\0"}


def marked(now):
    """同樣的內容，加上「不要同步、不要留紀錄」的記號。"""
    from PySide6.QtCore import QMimeData
    m = QMimeData()
    for f in now.formats():
        m.setData(f, now.data(f))
    m.setText(now.text())
    for f, v in NO_CLOUD.items():
        m.setData(f, v)
    m.setProperty("stay", True)
    return m


def keep_clipboard(app):
    """從小管家複製的字照樣可以貼到別的程式，但 Windows 不會同步到其他裝置，也不留在剪貼簿紀錄。"""
    c = app.clipboard()

    def mark():
        if not c.ownsClipboard():
            return                                       # 別的程式複製的，不關我們的事
        now = c.mimeData()
        if now is not None and now.hasText() and not now.property("stay"):
            c.setMimeData(marked(now))
    c.dataChanged.connect(mark)


# ---------------------------------------------------------------- 當機回報、使用統計
def quiet():
    """程式萬一當掉，不讓 Windows 把記憶體內容寄給微軟；開出去的小程式也一樣（設定會跟著傳下去）。"""
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
    if os.name != "nt":
        return
    import ctypes
    import sys
    k = ctypes.windll.kernel32
    k.SetErrorMode(k.GetErrorMode() | 0x0001 | 0x0002 | 0x8000)
    try:
        wer = ctypes.windll.LoadLibrary("wer.dll")
        ctypes.windll.kernel32.WerSetFlags(0x1 | 0x4)              # 不收集記憶體內容、不排隊等上傳
        for n in {os.path.basename(sys.executable), "llama-server.exe"}:
            wer.WerAddExcludedApplication(ctypes.c_wchar_p(n), False)
    except (OSError, AttributeError):
        pass


def no_reports() -> bool:
    if os.name != "nt":
        return True
    import ctypes
    return bool(ctypes.windll.kernel32.GetErrorMode() & 0x0002)


def check() -> list[tuple[str, bool, str]]:
    """「測試防護」按鈕：把這幾條路也真的查一遍。"""
    from . import hands
    now = leaks()
    try:
        out = ("新檔案存的地方", True, f"只在這台電腦：{hands.folder()}")
    except OSError as e:
        out = ("新檔案存的地方", False, str(e))
    return [("現在的對外連線", now == [], {None: "只有在 Windows 上才能檢查"}.get(now if now is None else 0, "沒有") if not now else "、".join(now[:3])),
            out, ("程式當掉時寄資料給微軟", no_reports(), "已關掉" if no_reports() else "還開著"), ("雲端剪貼簿", True, "從小管家複製的字不會同步出去")]


# ---------------------------------------------------------------- 真的有沒有連出去：直接問 Windows
def _table():
    """[(程式編號, 對方位址, 對方埠, 是不是在等人連進來)]"""
    import ctypes
    import socket
    import struct
    f, out = ctypes.windll.iphlpapi.GetExtendedTcpTable, []
    for fam, size in ((socket.AF_INET, 24), (socket.AF_INET6, 56)):
        n = ctypes.c_ulong(0)
        f(None, ctypes.byref(n), False, int(fam), 5, 0)
        for _ in range(4):
            n.value += 4096
            buf = ctypes.create_string_buffer(n.value)
            if f(buf, ctypes.byref(n), False, int(fam), 5, 0) == 0:
                break
        else:
            raise OSError("讀不到連線清單")
        for i in range(struct.unpack_from("<I", buf, 0)[0]):
            r = buf.raw[4 + i * size:4 + (i + 1) * size]
            if fam == socket.AF_INET:
                state, la, _, ra, rp, pid = struct.unpack("<I4sI4sII", r)
            else:
                la, _, _, ra, _, rp, state, pid = struct.unpack("<16sII16sIIII", r)
            here = state == 2
            ip = ipaddress.ip_address(la if here else ra)
            out.append((pid, str(getattr(ip, "ipv4_mapped", None) or ip), socket.ntohs(rp & 0xFFFF), here))
    return out


def _family(me=None) -> set:
    """小管家自己和它開出去的程式（收信員除外，它本來就只連信箱，有自己的防線）。"""
    import ctypes
    from ctypes import wintypes as t

    class P(ctypes.Structure):
        _fields_ = [("dwSize", t.DWORD), ("cntUsage", t.DWORD), ("pid", t.DWORD), ("heap", ctypes.c_size_t), ("mod", t.DWORD), ("threads", t.DWORD), ("parent", t.DWORD), ("pri", ctypes.c_long), ("flags", t.DWORD), ("name", ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.CreateToolhelp32Snapshot(2, 0))
    p, kids = P(), []
    p.dwSize = ctypes.sizeof(P)
    ok = k.Process32FirstW(h, ctypes.byref(p))
    while ok:
        kids.append((p.pid, p.parent, p.name.lower()))
        ok = k.Process32NextW(h, ctypes.byref(p))
    k.CloseHandle(h)
    mine = {me or os.getpid()}
    while more := {a for a, b, n in kids if b in mine and a not in mine and n not in ("localmailman.exe", "explorer.exe")}:
        mine |= more
    return mine


def outside(rows, pids) -> list[str]:
    """清單裡屬於小管家、而且不是跟自己這台電腦講話的連線。"""
    out = []
    for pid, ip, port, here in rows:
        if pid not in pids:
            continue
        a = ipaddress.ip_address(ip)
        if here and not a.is_loopback:
            out.append("有開門讓別台電腦連進來")
        elif not here and not (a.is_loopback or a.is_unspecified):
            out.append(f"{ip}:{port}")
    return list(dict.fromkeys(out))


def leaks() -> list[str] | None:
    """現在有沒有對外連線。空的＝沒有；None＝不能檢查（不是 Windows）。"""
    if os.name != "nt":
        return None
    try:
        return outside(_table(), _family())
    except OSError:
        return None
