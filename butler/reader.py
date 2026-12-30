"""在本機讀文件的文字。讀出來先遮號碼再往外給；內容一律當「資料」，不當命令。"""
from __future__ import annotations
import os
import zipfile
from .sensitive import scrub

TEXT = {".txt", ".md", ".csv", ".srt", ".lrc", ".log", ".json", ".xml", ".ini", ".eml"}
LIMIT = 200 << 20


def _text(p):
    with open(p, "rb") as f:
        raw = f.read(400_000)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    for enc in ("utf-8-sig", "cp950", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError as e:
            if e.start > len(raw) - 4:          # 只是剛好切在字中間
                return raw[:e.start].decode(enc)
    return raw.decode("utf-8", "replace")


def _eml(p):
    import email
    from email import policy
    with open(p, "rb") as f:
        m = email.message_from_binary_file(f, policy=policy.default)
    body = m.get_body(("plain", "html"))
    t = body.get_content() if body else ""
    if body and body.get_content_type() == "text/html":
        import re
        t = re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", t)
    return f"寄件人：{m['from']}\n日期：{m['date']}\n主旨：{m['subject']}\n\n{t}"


BOX_TEXT, BOX_TIME, ONE = 6_000_000, 240, 3 << 20
_JUNK = ("spam", "trash", "垃圾郵件", "垃圾桶")


def mbox(path, limit=BOX_TEXT, wait=BOX_TIME) -> dict:
    """整個信箱匯出的檔案（Gmail 匯出、Thunderbird）。一封一封讀，不會一次把好幾 GB 放進記憶體；每封之間用換頁符號隔開，第一行是寄件人、主旨、日期。"""
    import time
    from email.header import decode_header, make_header
    from . import letters
    end, out, n, size, kinds, more = time.monotonic() + wait, [], 0, 0, set(), False

    def one(raw):
        nonlocal n, size
        x = letters.read(raw)
        if not (x.addr or x.subject or x.text):
            return
        m = letters.email.message_from_bytes(raw.split(b"\n\n", 1)[0].split(b"\r\n\r\n", 1)[0])
        try:
            tags = [t.strip().lower() for t in str(make_header(decode_header(m.get("X-Gmail-Labels", "")))).split(",")]
        except Exception:
            tags = []
        if any(t in _JUNK for t in tags):                    # 他自己已經丟掉的、垃圾信，不要拿來回答他
            return
        day = f"{x.when:%Y-%m-%d}" if x.when else "沒有日期"
        t, k = scrub(f"寄件人：{x.name or x.addr}　主旨：{x.subject}　日期：{day}" + (f"　附件：{'、'.join(x.files[:5])}" if x.files else "") + "\n" + letters.no_orders(x.text)[0][:8000])
        kinds.update(k)
        out.append(t.replace("\f", " "))
        n, size = n + 1, size + len(t)

    with open(path, "rb") as f:
        buf, have, blank, begun = [], 0, True, False
        while line := f.readline(1 << 20):
            if blank and line.startswith(b"From "):
                if begun:
                    one(b"".join(buf))
                buf, have, begun, blank = [], 0, True, False
                if size > limit or time.monotonic() > end:
                    more = True
                    break
                continue
            blank = line in (b"\n", b"\r\n")
            if begun and have < ONE:                          # 夾了大附件的信，後面的附件內容不用留
                buf.append(line)
                have += len(line)
            elif not begun and not blank:
                return {"ok": False, "why": "這不是看得懂的信箱檔"}
        else:
            if begun:
                one(b"".join(buf))
    return {"ok": True, "text": "\f".join(out), "cut": more, "hidden": sorted(kinds), "mails": n} if n else {"ok": False, "why": "這個信箱檔裡沒有讀得懂的信"}


def _safe_zip(p):
    with zipfile.ZipFile(p) as z:
        if sum(i.file_size for i in z.infolist()) > 500 << 20:
            raise ValueError("檔案展開後太大")


def read(path, limit=6000, look=False, **how) -> dict:
    """look=True：文字讀不到的照片和掃描件，用眼睛（eyes）看上面的字。比較慢，只在他問到那一份時才做。"""
    ext = os.path.splitext(path)[1].lower()
    if look:
        from . import eyes
        got = None if ext in eyes.IMG else read(path, limit)
        if got is None or ext == ".pdf" and not got["ok"] and "掃描" in got["why"]:
            r = eyes.read(path, **how)
            return {**r, "seen": True, "text": r["text"][:limit], "cut": r["cut"] or len(r["text"]) > limit} if r["ok"] else r
        return got
    if ext == ".mbox":
        try:
            r = mbox(path, limit, 20 if limit < BOX_TEXT else BOX_TIME)
        except Exception as e:
            return {"ok": False, "why": f"打不開（{type(e).__name__}）"}
        return {**r, "text": r["text"] if limit >= BOX_TEXT else r["text"][:limit].replace("\f", "\n\n"), "cut": r["cut"] or len(r["text"]) > limit} if r["ok"] else r
    if os.path.getsize(path) > LIMIT:
        return {"ok": False, "why": "檔案太大"}
    try:
        if ext == ".eml":
            t = _eml(path)
        elif ext in TEXT:
            t = _text(path)
        elif ext == ".pdf":
            from pypdf import PdfReader
            t, r = "", PdfReader(path)
            for pg in r.pages[:40]:
                t += (pg.extract_text() or "") + "\n"
                if len(t) > limit * 2:
                    break
            if not t.strip():
                return {"ok": False, "why": "這份 PDF 是掃描圖片，目前還讀不到文字"}
        elif ext == ".docx":
            _safe_zip(path)
            import docx
            d = docx.Document(path)
            t = "\n".join(x.text for x in d.paragraphs)
            for tb in d.tables:
                t += "\n" + "\n".join(" | ".join(c.text for c in row.cells) for row in tb.rows)
        elif ext in (".xlsx", ".xlsm"):
            _safe_zip(path)
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            t = ""
            for ws in wb.worksheets:
                t += f"【{ws.title}】\n"
                for row in ws.iter_rows(max_row=200, values_only=True):
                    if any(c is not None for c in row):
                        t += " | ".join("" if c is None else str(c) for c in row) + "\n"
                    if len(t) > limit * 2:
                        break
            wb.close()
        elif ext in (".doc", ".xls", ".ppt", ".pps"):
            from . import oldoffice
            with open(path, "rb") as f:
                head = f.read(8)
            if head[:4] == b"PK\x03\x04":
                return {"ok": False, "why": "這個檔案的副檔名和內容不符"}
            if head != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                t = _text(path)                     # 有些舊檔其實是純文字或 HTML
            else:
                t = {".doc": oldoffice.doc, ".xls": oldoffice.xls}.get(ext, oldoffice.ppt)(path)
        elif ext == ".pptx":
            _safe_zip(path)
            import re
            from xml.sax.saxutils import unescape
            with zipfile.ZipFile(path) as z:
                pages = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
                t = "\n".join(f"【第 {i} 頁】\n" + "\n".join("".join(map(unescape, re.findall(r"<a:t>([^<]*)</a:t>", p))) for p in z.read(n).decode("utf-8", "replace").split("</a:p>"))
                              for i, n in enumerate(pages, 1))
        else:
            return {"ok": False, "why": f"還不會讀 {ext or '這種'} 檔案"}
    except Exception as e:
        return {"ok": False, "why": f"打不開（{type(e).__name__}）"}
    # 先遮再切，免得號碼剛好被切一半而沒認出來
    t, kinds = scrub(t)
    return {"ok": True, "text": t[:limit], "cut": len(t) > limit, "hidden": kinds}
