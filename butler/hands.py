"""真的動手做的事，由寫死、測過的程式做，不讓小模型自己動。
這裡只有兩種「不會弄壞東西」的事：打開現有的檔案、把內容存成新檔案。
一定只建新檔（檔名重複就加編號），不改、不蓋、不刪任何原本的檔案。"""
from __future__ import annotations
import datetime as dt
import io
import os
import re
from pathlib import Path
from . import dates, guard, stay
from .sensitive import scrub

# ---------------------------------------------------------------- 存成新檔案
_KIND = (("pdf", r"pdf"), ("xlsx", r"excel|試算表|xlsx|表格檔"), ("docx", r"word|docx|文書檔|文件檔"), ("txt", r"文字檔|記事本|txt|純文字"))
_SAVE = re.compile(r"[，,。；;、\s]*(然後|再|並且?|順便|請|麻煩)?\s*(幫我|替我)?\s*(把|將)?\s*(?P<what>[^，,。；;]{0,24}?)\s*(存|另存|儲存|做|弄|轉|變|匯出|輸出|寫)(成|到|進|為|在)?\s*(一?[個份張])?\s*(新的)?\s*(?P<kind>excel|word|試算表|文字檔|記事本|文件檔|表格檔|文書檔|docx|xlsx|txt|純文字|pdf)\s*(檔案?|表格?|文件)?(給我|裡面?|就好|下來|存檔|吧|好嗎|可以嗎|嗎)?[。！!？?\s]*$", re.I)
_REF = re.compile(r"^(剛剛?|剛才|上面|前面|這|那|它|以上|你(剛剛?|剛才)?(說|寫|列|講)|回答|內容|清單|結果|全部|都)?(剛剛?|剛才|上面|你|說|寫|列|講|出來|的|這|那|些|個|段|封|份|篇|張|內容|清單|結果|回答|東西|話|信|文章|表|全部|都|找到|查到|檔案|照片|行程|信件|名單)*$")


def wants_file(user):
    """「…，存成 Word」。回傳（種類, 去掉這句之後他還要什麼, 是不是要存剛才的東西）；不是的話回傳 None。"""
    m = _SAVE.search(user)
    if not m:
        return None
    kind = next(k for k, rx in _KIND if re.search(rx, m["kind"], re.I))
    rest, what = user[:m.start()].strip(), re.sub(r"(幫我|替我)$", "", m["what"]).strip()
    if rest:                                   # 「幫我寫一封信給女兒，存成 Word」
        return kind, rest + ("" if _REF.match(what) else "，" + what), False
    if _REF.match(what):                       # 「把剛才的存成 Word」
        return kind, "", True
    return kind, what, False                   # 「把首爾的照片清單存成 Excel」


def _documents() -> Path:
    """Windows 的「文件」可能被搬到別的硬碟或 OneDrive，要問系統才準。"""
    if os.name == "nt":
        import ctypes
        import uuid
        out, want = ctypes.c_wchar_p(), uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}").bytes_le
        if ctypes.windll.shell32.SHGetKnownFolderPath(want, 0, None, ctypes.byref(out)) == 0:
            p = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            return p
    p = Path.home()
    return next((p / x for x in ("Documents", "文件") if (p / x).is_dir()), p)


def folder() -> Path:
    """新檔案都放在「文件＼小管家」，好找；文件資料夾會上傳雲端的話，改放只在這台電腦的地方。"""
    return stay.out_folder(_documents())


def place(where=None) -> str:
    """跟他說放在哪裡（接在句子中間用）。"""
    w = Path(where or folder())
    return "放在「文件」的「小管家」資料夾" if w.name == "小管家" else f"放在「{w}」"


def why_there(where=None) -> str:
    """改放別處的原因；放在平常的地方就不用說。"""
    return "" if Path(where or folder()).name == "小管家" else "\n（你的「文件」資料夾會自動傳到雲端，所以我改放在只有這台電腦才有的地方。）"


def _put(where: Path, title, ext, data: bytes) -> Path:
    where = stay.local(where)
    where.mkdir(parents=True, exist_ok=True)
    stem = guard.safe_name(re.sub(r"\s+", " ", title))[:60].rstrip(". ") or "新檔案"
    for i in range(1, 1000):
        p = where / f"{stem}{f' ({i})' if i > 1 else ''}.{ext}"
        try:
            f = open(p, "xb")                    # 已經有同名的就換下一個，絕不蓋掉
        except FileExistsError:
            continue
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if p.read_bytes() != data:
            raise OSError("寫進去的跟原本的不一樣，硬碟可能有問題")
        return p
    raise OSError("同名的檔案太多了")


def table(text) -> list[list[str]]:
    """回答裡的表格：｜或 | 隔開的行；沒有的話，每一行算一列。"""
    rows = []
    for s in text.splitlines():
        s = s.strip()
        if re.search(r"[｜|\t]", s):
            c = [x.strip() for x in re.split(r"[｜|\t]", s.strip("｜|"))]
            if not all(re.fullmatch(r"[-:： ]*", x) for x in c):
                rows.append(c)
    rows = [r for i, r in enumerate(rows) if r not in rows[:i]]          # 一模一樣的列只留一次
    n = {}
    for r in rows:
        n[r[0]] = n.get(r[0], 0) + 1
    if rows and not re.search(r"日|時|天|人|誰|類|分|地", rows[0][0]):            # 同一樣東西列三次以上，是小模型在打轉，只留第一次
        rows = [r for i, r in enumerate(rows) if n[r[0]] < 3 or r[0] not in [x[0] for x in rows[:i]]]
    if len(rows) >= 2:
        return rows
    return [[re.sub(r"^\s*(?:[・•\-*]|\d+[.、)])\s*", "", s)] for s in text.splitlines() if s.strip()]


def _cell(s):
    """看得出是數字的存成數字，Excel 才能加總。電話、日期、編號（0 開頭）不動。"""
    t = s.replace(",", "").replace("，", "")
    m = re.fullmatch(r"(?:NT\$|\$|＄)?\s*(-?\d+(?:\.\d+)?)\s*(?:元|塊)?", t)
    if m and not re.match(r"-?0\d", m[1]) and len(m[1]) < 15:
        return float(m[1]) if "." in m[1] else int(m[1])
    return s


def blocks(text) -> list:
    """文章裡夾著表格：一段字、一張表、一段字，照原來的順序。只抓表格的話，前後的說明會整個不見。"""
    out = []
    for s in text.strip().split("\n"):
        r = [x.strip() for x in re.split(r"[｜|\t]", s.strip().strip("｜|"))] if re.search(r"[｜|]", s) else None
        if r and all(re.fullmatch(r"[-:： ]*", x) for x in r) and any(r):
            continue
        if r and len(r) > 1:
            if not out or out[-1][0] != "table":
                out.append(("table", []))
            out[-1][1].append(r)
        else:
            out.append(("text", s.rstrip()))
    return out


def save(kind, title, text="", rows=None, where=None, big=False) -> Path:
    """先在記憶體裡做好、打開核對過，才寫成新檔案。寫完再讀一次，確定一模一樣。"""
    title, text = scrub(title)[0], scrub(text)[0]
    data = {"xlsx": _xlsx, "docx": _docx, "txt": _txt, "pdf": _pdf}[kind](title, text, rows, *([big] if kind in ("docx", "pdf") else []))
    _look(data, kind)
    return _put(Path(where) if where else folder(), title, kind, data)


def _txt(title, text, rows):
    if rows:
        text = "\n".join("\t".join(str(c) for c in r) for r in rows)
    return b"\xef\xbb\xbf" + (text.strip().replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n").encode()


def _pdf(title, text, rows, big=False):
    """用 Qt 內建的排版做 PDF，字型用電腦裡的正黑體。"""
    import html
    from PySide6.QtCore import QBuffer, QIODevice, QMarginsF
    from PySide6.QtGui import QFont, QGuiApplication, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    if QGuiApplication.instance() is None:
        raise ValueError("要開著小管家的畫面才能做 PDF")
    e = lambda s: html.escape(str(s))
    def grid(rows):
        n = max(map(len, rows))
        return '<table border="1" cellspacing="0" cellpadding="6" width="100%">' + "".join("<tr>" + "".join(f"<{'th' if i == 0 else 'td'}>{e(c)}</{'th' if i == 0 else 'td'}>" for c in [*r, *[""] * (n - len(r))]) + "</tr>" for i, r in enumerate(rows)) + "</table><p></p>"
    if rows and len(rows[0]) > 1:
        body = grid(rows)
    else:
        body = "".join(grid(x) if k == "table" else f"<p style='line-height:160%;margin:0 0 8px 0'>{e(x) or '&nbsp;'}</p>" for k, x in blocks(text))
    b = QBuffer()
    b.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(b)
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
    w.setTitle(title)
    d = QTextDocument()
    f = QFont()
    f.setFamilies(["Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC"])
    f.setPointSize(21 if big else 13)
    d.setDefaultFont(f)
    d.setHtml(f"<h2>{e(title)}</h2>{body}")
    d.print_(w)
    del w                                      # 收尾才會把檔案寫完整
    return bytes(b.data())


def _docx(title, text, rows, big=False):
    import docx
    from docx.oxml.ns import qn
    from docx.shared import Pt
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Microsoft JhengHei", Pt(22 if big else 14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft JhengHei")
    st.paragraph_format.space_after = Pt(8)
    h = d.add_paragraph()
    r = h.add_run(title)
    r.bold, r.font.size = True, Pt(30 if big else 20)
    def grid(rows):
        n = max(map(len, rows))
        t = d.add_table(rows=0, cols=n, style="Table Grid")
        for i, x in enumerate(rows):
            for c, v in zip(t.add_row().cells, [*x, *[""] * (n - len(x))]):
                c.text = str(v)
                if i == 0:
                    for q in c.paragraphs[0].runs:
                        q.bold = True
    if rows and len(rows[0]) > 1:
        grid(rows)
    else:
        for k, x in blocks(text):
            grid(x) if k == "table" else d.add_paragraph(x)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _xlsx(title, text, rows):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    rows = rows or table(text)
    b = openpyxl.Workbook()
    s = b.active
    s.title = re.sub(r"[\[\]:*?/\\]", " ", title)[:28] or "表格"
    head = len(rows) > 1 and len(rows[0]) > 1
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(r, 1):
            v = _cell(v) if isinstance(v, str) else v
            c = s.cell(i, j)
            c.value = v
            if isinstance(v, str):
                c.data_type = "s"              # 等號開頭的字也只當文字，不會變成公式去執行
            elif isinstance(v, (int, float)):
                c.number_format = '#,##0.##;[Red]-#,##0.##' if isinstance(v, float) else '#,##0;[Red]-#,##0'
            c.font = Font(name="Microsoft JhengHei", size=14, bold=head and i == 1)
            c.alignment = Alignment(vertical="center", wrap_text=isinstance(v, str) and len(v) > 24)
            if head and i == 1:
                c.fill = PatternFill("solid", fgColor="E8DCC0")
    for j in range(1, max(map(len, rows)) + 1):
        w = max((sum(2 if ch > "\u2e80" else 1 for ch in str(r[j - 1])) for r in rows if len(r) >= j), default=8)
        s.column_dimensions[get_column_letter(j)].width = min(60, max(10, w * 1.35 + 3))
    if head:
        s.freeze_panes = "A2"
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def _look(data, kind):
    """寫進硬碟以前先打開看一次，確定不是壞的。"""
    if len(data) < 6:
        raise ValueError("沒有內容可以存")
    if kind == "docx":
        import docx
        docx.Document(io.BytesIO(data))
    elif kind == "pdf":
        from pypdf import PdfReader
        if not PdfReader(io.BytesIO(data)).pages:
            raise ValueError("PDF 沒有內容")
    elif kind == "xlsx":
        import openpyxl
        openpyxl.load_workbook(io.BytesIO(data), read_only=True).close()


def body(text) -> str:
    """要存的只有內容：拿掉「好的，這是…」和程式加的說明。"""
    t = re.sub(r"\n*(存好了：「|沒有存成功：|（只存了前 ).*", "", text)
    t = "\n".join(x for x in t.split("\n") if not re.match(r"^\s*（.*(我不能寄信|說明一下|離線記得|一般觀念|對不到|草稿|用藥和身體).*）\s*$", x))
    t = re.sub(r"^\s*(好的?|沒問題|當然)?[，,！!。 ]*(這是|這封信|以下是|我幫你|幫你|可以這樣寫)[^\n]{0,40}[：:]\s*\n", "", t)
    t = re.sub(r"\n\s*[（(](請|你可以|記得|可以)[^\n]{0,60}[）)]\s*$", "", t.rstrip())
    t = re.sub(r"(\n\s*[^\n]{0,40}(要不要|需要|要|還要|是否)[^\n]{0,40}(存|改|調整|幫你|修改|其他)[^\n]{0,30}[嗎呢][？?]\s*)+$", "", t.rstrip())      # 「需要我幫你存檔嗎？」不可以存進信裡
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def from_card(c) -> list[list] | None:
    """畫面卡片上的清單（檔案、行程、信件）直接變成表格，不經過 AI，一筆都不會錯。"""
    k = c.get("type")
    if k == "files":
        return [["檔名", "資料夾", "種類", "大小（位元組）", "日期"]] + [[scrub(r["name"])[0], r["folder"], r["kind"], r["size"], (r["taken"] or dates.day(r["mtime"]))[:10]] for r in c["rows"]]
    if k == "events":
        return [["日期", "時間", "事情"]] + [[r["day"], r["time"] or "", r["title"]] for r in c["rows"]]
    if k == "mails":
        return [["寄件人", "主旨", "分類", "期限", "日期"]] + [[r["who"], r["subject"], r["grp"], r["due"], r["day"]] for r in c["rows"]]
    return None


# ---------------------------------------------------------------- 打開
SAFE = {".txt", ".md", ".csv", ".pdf", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".pps", ".ppsx", ".odp", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".heif",
        ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".wmv", ".mpg", ".mpeg", ".3gp", ".mts", ".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac", ".wma"}
APPS = {"記事本": "notepad.exe", "小算盤": "calc.exe", "計算機": "calc.exe", "小畫家": "mspaint.exe", "檔案總管": "explorer.exe", "word": "winword.exe", "excel": "excel.exe", "powerpoint": "powerpnt.exe"}
PLACES = {"下載": "Downloads", "桌面": "Desktop", "文件": "Documents", "圖片": "Pictures", "照片": "Pictures", "影片": "Videos", "音樂": "Music"}
_OPEN = re.compile(r"^(小管家)?[，, ]*(請|麻煩)?(你)?(幫我|替我)?\s*(把|將)?\s*(?P<what>.{1,40}?)\s*(打開|開啟|開起來|叫出來)(來)?(給我看|看看|一下|好嗎|可以嗎|吧|嗎)?[。！!？? ]*$|^(小管家)?[，, ]*(請|麻煩)?(你)?(幫我|替我)?\s*(打開|開啟|開一下|開)\s*(一下)?\s*(?P<w2>.{1,40}?)\s*(給我看|看看|一下|好嗎|可以嗎|吧|嗎)?[。！!？? ]*$")


def wants_open(user) -> str:
    if re.fullmatch(r"(好|那)?[，, ]*(幫我)?(打開|開啟|開|播放|放來看|開來看|開起來|打開來看)(看看|來看|一下|給我看)*(吧)?[。！! ]*", user.strip()):
        return "那個"                                          # 剛列出來的那一個
    m = _OPEN.match(user.strip())
    w = (m["what"] or m["w2"] or "").strip() if m else ""
    return "" if re.search(r"幾點|什麼時候|誰|哪|就|會|了|怎麼|如何|為什麼|不要|別|不能|沒辦法|打不|冷氣|電視|電燈|燈$|窗|門$|車|會議|刀|玩笑|藥|視訊|始|心|發票|帳戶|信$|郵件|連結|網", w) else w


def target(db, what) -> dict:
    """找出要打開的是哪一個。{"app"|"path"|"many"|"none"|"no"}"""
    w = re.sub(r"^(那個|這個|我的|我那個|那份|這份|一個)|的?(檔案|程式|軟體)$|(這|那)?(份|個|張)$", "", what).strip()
    low = w.lower()
    for k, exe in APPS.items():
        if low == k or low == k + "程式":
            return {"app": exe, "name": k}
    m = re.fullmatch(r"(.+?)(資料夾|目錄|檔案夾)(裡面?)?", w)
    if m and m[1] in PLACES:
        return {"folder": PLACES[m[1]], "name": m[1]}
    from .tools import query
    if m:
        rows = db.q("SELECT DISTINCT folder FROM files WHERE locked='' ")
        hit = [r["folder"] for r in rows if os.path.basename(r["folder"]).lower() == m[1].lower()]
        return {"path": hit[0], "dir": True, "name": m[1]} if len(hit) == 1 else {"none": True}
    ws = [x for x in re.split(r"[\s,，、]+|的", w) if x]
    kind = next((k for k in ("照片", "影片", "音樂") if ws and ws[-1] == k), None)       # 「首爾的照片」：首爾是名字，照片是種類
    ws = [x for x in ws if x != kind]
    for related in (False, True):
        sql, v, by = query(db, {"words": ws, "kind": kind}, related=related)
        if not kind and "path LIKE" not in sql:
            return {"none": True}
        rows = db.q(f"SELECT * {sql} AND locked='' ORDER BY {by},id LIMIT 60", v)
        # 檔名就有這些字的優先；檔名一模一樣的最優先
        same = [r for r in rows if os.path.splitext(r["name"])[0].lower() == low or r["name"].lower() == low]
        named = [r for r in rows if all(x.lower() in r["name"].lower() for x in ws)]
        rows = same or named or rows
        if rows:
            break
    if not rows:
        return {"none": True}
    if len(rows) == 1 or len({r["full"] or r["id"] for r in rows}) == 1:
        r = rows[0]
        return {"path": r["path"], "root": r["root"], "row": r, "name": r["name"]} if r["ext"] in SAFE else {"no": r["ext"] or "沒有副檔名", "row": r, "name": r["name"]}
    return {"many": rows}


def can_open(path, root=None) -> bool:
    """最後一關（畫面真的去開之前再看一次）：只開看得懂的文件、照片、影音；程式、腳本、捷徑、有巨集的一律不開。"""
    return os.path.isfile(path) and not guard.is_link(path) and os.path.splitext(path)[1].lower() in SAFE and not guard.system_reason(path, root)
