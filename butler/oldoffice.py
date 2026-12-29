"""讀舊格式的 Word / Excel / PowerPoint（97–2003）文字。只讀文字，不執行裡面的巨集。"""
from __future__ import annotations
import struct


def doc(path) -> str:
    import olefile
    with olefile.OleFileIO(path) as o:
        w = o.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", w, 0x0A)[0]
        if flags & 0x100:
            raise ValueError("有密碼")
        t = o.openstream("1Table" if flags & 0x200 else "0Table").read()
    ccp = struct.unpack_from("<i", w, 0x4C)[0]                 # 本文有幾個字
    fc, lcb = struct.unpack_from("<iI", w, 0x01A2)
    clx, i, out = t[fc:fc + lcb], 0, []
    while i < len(clx) and clx[i] == 1:                        # 跳過格式
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 2:
        raise ValueError("看不懂的格式")
    size = struct.unpack_from("<I", clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + size]
    n = (size - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
    for k in range(n):
        f = struct.unpack_from("<I", plc, 4 * (n + 1) + 8 * k + 2)[0]
        c = min(cps[k + 1], max(ccp, 0)) - cps[k]
        if c <= 0:
            break
        if f & 0x40000000:
            a = (f & 0x3FFFFFFF) // 2
            out.append(w[a:a + c].decode("cp1252", "replace"))
        else:
            a = f & 0x3FFFFFFF
            out.append(w[a:a + 2 * c].decode("utf-16-le", "replace"))
    return _clean("".join(out))


def _clean(s):
    """拿掉欄位代碼和控制字元。"""
    out, depth, keep = [], 0, True
    for ch in s:
        if ch == "\x13":
            depth, keep = depth + 1, False
        elif ch == "\x14":
            keep = True
        elif ch == "\x15":
            depth, keep = max(0, depth - 1), True
        elif keep:
            out.append({"\r": "\n", "\x0b": "\n", "\x0c": "\n", "\x07": " | "}.get(ch, ch if ch >= " " or ch in "\n\t" else ""))
    return "".join(out)


def ppt(path) -> str:
    import olefile
    with olefile.OleFileIO(path) as o:
        d = o.openstream("PowerPoint Document").read()
    out = []

    def walk(a, b, deep):
        while a + 8 <= b and deep < 12:
            ver, typ, n = struct.unpack_from("<HHI", d, a)
            e = min(a + 8 + n, b)
            if typ == 0x0FA0:
                out.append(d[a + 8:e].decode("utf-16-le", "replace"))
            elif typ == 0x0FA8:
                out.append(d[a + 8:e].decode("latin-1"))
            elif ver & 0xF == 0xF:
                walk(a + 8, e, deep + 1)
            a = e
    walk(0, len(d), 0)
    seen = dict.fromkeys(x.replace("\r", "\n").strip() for x in out)
    return "\n".join(x for x in seen if x and x != "*")


def xls(path) -> str:
    import xlrd
    out = []
    with xlrd.open_workbook(path, on_demand=True) as b:
        for s in b.sheets():
            out.append(f"【{s.name}】")
            for r in range(min(s.nrows, 200)):
                cells = []
                for c in s.row(r):
                    if c.ctype == xlrd.XL_CELL_DATE:
                        try:
                            cells.append(xlrd.xldate_as_datetime(c.value, b.datemode).strftime("%Y-%m-%d"))
                            continue
                        except (ValueError, OverflowError):
                            pass
                    cells.append(str(int(c.value)) if isinstance(c.value, float) and c.value.is_integer() else str(c.value))
                if any(cells):
                    out.append(" | ".join(cells))
    return "\n".join(out)
