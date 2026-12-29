"""照片、影片的真正日期。每個日期都記錄「怎麼知道的」，猜的就老實說是猜的。"""
from __future__ import annotations
import datetime as dt
import os
import re
import struct

_D = re.compile(r"(?<!\d)(19[89]\d|20[0-4]\d)([-_.年]?)(0[1-9]|1[0-2])([-_.月]?)(0[1-9]|[12]\d|3[01])(?=\D|$|\d{6}(?:\d{3})?(?!\d))")
_T = re.compile(r"^[日_\-\sT.]*([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d)")
_ROC = re.compile(r"(?:民國|民国)\s*(\d{2,3})\s*年?\s*[-./]?\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})")


def _ok(y, m, d, hh=0, mm=0, ss=0):
    try:
        t = dt.datetime(int(y), int(m), int(d), int(hh), int(mm), int(ss))
    except ValueError:
        return None
    return t if dt.datetime(1985, 1, 1) <= t <= dt.datetime.now() + dt.timedelta(days=2) else None


def from_name(name: str):
    m = _ROC.search(name)
    if m:
        return _ok(int(m[1]) + 1911, m[2], m[3])
    for m in _D.finditer(name):
        if bool(m[2]) != bool(m[4]):
            continue
        tm = _T.match(name[m.end():])
        t = _ok(m[1], m[3], m[5], *(tm.groups() if tm else ()))
        if t:
            return t
    return None


def _exif(path):
    from PIL import Image
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(path) as im:
        ex = im.getexif()
    sub = ex.get_ifd(0x8769)
    when = None
    for v in (sub.get(0x9003), sub.get(0x9004), ex.get(0x0132)):
        m = re.match(r"\s*(\d{4})[:\-/](\d\d)[:\-/](\d\d)[ T](\d\d):(\d\d):(\d\d)", str(v or ""))
        if m and (when := _ok(*m.groups())):
            break
    lat = lon = None
    try:
        g = ex.get_ifd(0x8825)
        def deg(v, ref, neg):
            d = float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
            return round(-d if ref == neg else d, 5)
        if 2 in g and 4 in g:
            lat, lon = deg(g[2], g.get(1), "S"), deg(g[4], g.get(3), "W")
            if not (abs(lat) <= 90 and abs(lon) <= 180) or (lat == 0 and lon == 0):
                lat = lon = None
    except (KeyError, TypeError, ValueError, ZeroDivisionError, IndexError):
        lat = lon = None
    return when, lat, lon


def _mp4(path):
    """讀 MP4 / MOV 的 mvhd。裡面存的是世界標準時間，換成這台電腦的時區。"""
    with open(path, "rb") as f:
        end = os.path.getsize(path)
        def walk(stop, depth):
            while f.tell() + 8 <= stop:
                at = f.tell()
                size, typ = struct.unpack(">I4s", f.read(8))
                head = 8
                if size == 1:
                    size = struct.unpack(">Q", f.read(8))[0]
                    head = 16
                elif size == 0:
                    size = stop - at
                if size < head:
                    return None
                if typ == b"moov" and depth == 0:
                    r = walk(at + size, 1)
                    if r is not None:
                        return r
                elif typ == b"mvhd":
                    ver = f.read(4)[0]
                    return struct.unpack(">Q" if ver else ">I", f.read(8 if ver else 4))[0]
                f.seek(at + size)
            return None
        sec = walk(end, 0)
    if not sec:
        return None
    t = dt.datetime(1904, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=sec)
    t = t.astimezone().replace(tzinfo=None)
    return _ok(t.year, t.month, t.day, t.hour, t.minute, t.second)


def day(mtime) -> str:
    """檔案的修改日。舊硬碟上會有 1601 年、2100 年這種壞日期，Windows 換算時會出錯。"""
    try:
        t = dt.datetime.fromtimestamp(mtime)
        return t.strftime("%Y-%m-%d") if 1980 <= t.year <= dt.date.today().year + 1 else "不詳"
    except (OSError, OverflowError, ValueError):
        return "不詳"


def best_date(path, kind, mtime):
    """回傳 (日期文字, 來源, 緯度, 經度)。"""
    lat = lon = when = None
    src = ""
    try:
        if kind in ("照片", "截圖"):
            when, lat, lon = _exif(path)
            src = "相機紀錄"
        elif kind == "影片" and str(path).lower().endswith((".mp4", ".mov", ".m4v", ".3gp", ".insv")):
            when = _mp4(path)
            src = "影片紀錄"
    except Exception:      # 壞掉的圖檔很多種，讀不到就改用檔名
        when = None
    if when is None and (when := from_name(os.path.basename(path))):
        src = "檔名"
    if when is None:
        if day(mtime) == "不詳":
            return None, "", lat, lon
        when, src = dt.datetime.fromtimestamp(mtime), "檔案修改日（推測）"
    return when.strftime("%Y-%m-%d %H:%M:%S"), src, lat, lon
