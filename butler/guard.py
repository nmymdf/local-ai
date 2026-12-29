"""路徑保護：決定哪些東西「絕對不能動」。這裡只用固定規則，不問 AI。"""
from __future__ import annotations
import os
import re
import stat
from pathlib import Path

SYSTEM_DIRS = {
    "windows", "windows.old", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "recovery", "boot", "efi", "perflogs",
    "msocache", "config.msi", "$windows.~bt", "$windows.~ws", "$winreagent", "$sysreset",
    "appdata", "documents and settings", "intel", "amd", "nvidia", "drivers", "onedrivetemp",
}
SYSTEM_FILES = {
    "pagefile.sys", "hiberfil.sys", "swapfile.sys", "bootmgr", "bootnxt", "ntldr",
    "ntuser.dat", "dumpstack.log", "dumpstack.log.tmp",
}
SYSTEM_EXT = {".sys", ".dll", ".drv", ".cat", ".mui", ".ocx", ".cpl", ".msc", ".efi"}
JUNK_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}
# 資料夾裡只要有這些，就是「一整組」，裡面的檔案不可以拆開搬
UNIT_MARKERS = {".git", ".svn", "node_modules", "package.json", "pyproject.toml", "pom.xml",
                "cmakelists.txt", ".vs", "unins000.exe"}
UNIT_SUFFIX = {".sln", ".vcxproj", ".csproj", ".avproj", ".aep", ".prproj", ".fcpbundle", ".lrcat", ".gradle"}
ALWAYS_LOCKED = {r"d:\claude"}      # Archie 的程式資料夾，由「同步新版」管理

RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def norm(p) -> str:
    """統一寫法後再比較：展開 ..、大小寫、斜線。"""
    return os.path.normcase(os.path.normpath(os.path.abspath(str(p))))


def inside(child, parent) -> bool:
    c, p = norm(child), norm(parent)
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def deep(p) -> str:
    """Windows 一般只認得 260 個字以內的路徑；更長的要加記號才讀得到。"""
    p = str(p)
    if os.name != "nt" or len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def too_long(p) -> bool:
    """太長的路徑很多程式打不開：現有的只看不動，也不准搬成這麼長。"""
    return len(str(p)) >= 259 or len(os.path.dirname(str(p))) >= 247


def is_link(p) -> bool:
    """捷徑式的資料夾（symlink / junction）不跟進去，免得繞到系統區。"""
    try:
        st = os.lstat(deep(p))
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    # 只有這兩種是「通到別處」；OneDrive 的雲端檔案也有特殊標記，但不是連結，不能漏掉
    return getattr(st, "st_reparse_tag", 0) in (0xA000000C, 0xA0000003)


def cloud_only(st) -> bool:
    """檔案內容只在雲端（OneDrive 等）。一讀就會觸發下載，所以只記名字，不碰內容。"""
    return bool(getattr(st, "st_file_attributes", 0) & (0x400000 | 0x40000 | 0x1000))


def system_reason(path, root=None) -> str:
    """回傳為什麼是系統檔；空字串代表不是。root 以上的資料夾名稱不列入判斷。"""
    p = Path(path)
    try:
        parts = p.relative_to(root).parts if root else p.parts
    except ValueError:
        parts = p.parts
    low = [x.lower() for x in parts]
    for x in low[:-1] if len(low) > 1 else low:
        if x in SYSTEM_DIRS:
            return f"在系統資料夾「{x}」裡"
    if low and low[-1] in SYSTEM_DIRS:
        return "系統資料夾"
    if low and (low[-1] in SYSTEM_FILES or low[-1].startswith("ntuser.")):
        return "Windows 系統檔"
    if p.suffix.lower() in SYSTEM_EXT:
        return "程式元件"
    for lock in ALWAYS_LOCKED:
        if os.name == "nt" and inside(p, lock):
            return "已鎖定的資料夾"
    return ""


LOOSE = {"downloads", "download", "下載", "desktop", "桌面", "documents", "文件", "temp", "tmp", "新增資料夾"}


def is_unit(names, folder="") -> bool:
    """看資料夾第一層的檔名，判斷是不是程式或專案（要整組保留）。
    下載、桌面這種雜物區剛好同時有 exe 和 dll 時，不能整區鎖住。"""
    if os.path.basename(str(folder)).lower() in LOOSE:
        return False
    low = {n.lower() for n in names}
    if low & UNIT_MARKERS:
        return True
    ext = {os.path.splitext(n)[1] for n in low}
    if ext & UNIT_SUFFIX:
        return True
    return ".exe" in ext and ".dll" in ext


def safe_name(name: str) -> str:
    """把名稱改成 Windows 能用的樣子。"""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    if not name:
        return "未命名"
    if name.split(".")[0].lower() in RESERVED:
        name = "_" + name
    if len(name) > 200:
        stem, ext = os.path.splitext(name)
        name = stem[:200 - len(ext)] + ext
    return name


def same_volume(a, b) -> bool:
    if os.name == "nt":
        return os.path.splitdrive(norm(a))[0] == os.path.splitdrive(norm(b))[0]
    def dev(p):
        p = Path(p)
        while not p.exists():
            p = p.parent
        return os.stat(p).st_dev
    return dev(a) == dev(b)
