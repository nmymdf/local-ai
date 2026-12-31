"""填表格：把範本（Word、Excel、文字檔）的空格填好，一列做一份，另存新檔。範本本身不動。
AI 只幫忙看「聯絡方式」是不是「電話」那一欄；填進去的字一律從表裡照抄。號碼遮過的不填，留給他本人寫。"""
from __future__ import annotations
import io
import json
import os
import re
from . import guard, hands, sheet
from .sheet import Stuck

_MARK = re.compile(r"\{\{\s*([^{}\n]{1,20}?)\s*\}\}|〔\s*([^〔〕\n]{1,20}?)\s*〕|【\s*([^【】\n]{1,20}?)\s*】|<<\s*([^<>\n]{1,20}?)\s*>>|«\s*([^«»\n]{1,20}?)\s*»")
_LINE = re.compile(r"([\u4e00-\u9fffA-Za-z（）()]{1,16}?)\s*([：:])?\s*([_＿]{2,}|(?<=[：:])[ \u3000]{3,}|(?<=[：:])\s*$|(?<=[：:])[ \u3000]+(?=[\u4e00-\u9fff]{1,8}[：:]))")
_k = lambda s: re.sub(r"[\W_]|[（(].*?[）)]", "", str(s)).lower()


def spots(text) -> list[tuple[int, int, str]]:
    """一段字裡的空格：（從哪裡, 到哪裡, 叫什麼）。"""
    out = [(m.start(), m.end(), next(g for g in m.groups() if g)) for m in _MARK.finditer(text)]
    for m in _LINE.finditer(text):
        if not any(a < m.end() and m.start() < b for a, b, _ in out):
            out.append((m.start(3), m.end(3), re.sub(r"^(我的|您的|本人|此致|親愛的)(?=..)", "", m[1])))
    return sorted(out)


def _swap(par, a, b, v):
    """把段落裡第 a 到 b 個字換成 v，其他字的格式都不動。"""
    pos, done = 0, False
    runs = par.runs
    if not runs:
        par.add_run(v)
        return
    for i, r in enumerate(runs):
        t, s, e = r.text, pos, pos + len(r.text)
        pos = e
        if e < a or s > b or (e == a and i < len(runs) - 1 and a != b):
            continue
        x, y = max(0, a - s), min(len(t), b - s)
        if not done:
            r.text = t[:x] + v + t[max(x, y):]
            done = True
        else:
            r.text = t[max(0, y):] if y > 0 else t


def _pars(doc):
    seen = set()
    for p in doc.paragraphs:
        yield p, None
    for t in doc.tables:
        for row in t.rows:
            cells = []
            for c in row.cells:
                if c._tc not in seen:
                    seen.add(c._tc)
                    cells.append(c)
            for i, c in enumerate(cells):
                for p in c.paragraphs:
                    yield p, (cells[i + 1] if i + 1 < len(cells) and len(c.paragraphs) == 1 else None)


class _Docx:
    ext = "docx"

    def __init__(self, path):
        from .reader import _safe_zip
        _safe_zip(path)
        self.raw = open(path, "rb").read()

    def go(self, give):
        import docx
        d = docx.Document(io.BytesIO(self.raw))
        for p, right in _pars(d):
            sp = spots(p.text)
            if right is not None and not right.text.strip() and p.text.strip() and len(p.text.strip()) <= 16 and (not sp or sp[-1][1] - sp[-1][0] == 0):
                if (v := give(p.text.strip(" ：:"), bool(sp))) is not None:         # 表格：左邊是名稱，右邊空著
                    right.paragraphs[0].add_run(v)
                continue
            for a, b, name in reversed(sp):
                if (v := give(name, True)) is not None:
                    _swap(p, a, b, v)
        out = io.BytesIO()
        d.save(out)
        return out.getvalue()


class _Xlsx:
    ext = "xlsx"

    def __init__(self, path):
        from .reader import _safe_zip
        _safe_zip(path)
        self.raw = open(path, "rb").read()

    def go(self, give):
        import openpyxl
        b = openpyxl.load_workbook(io.BytesIO(self.raw))
        for s in b.worksheets:
            for row in s.iter_rows(max_row=300, max_col=40):
                for c in row:
                    if not isinstance(c.value, str) or c.value.startswith("="):
                        continue
                    t, sp = c.value, spots(c.value)
                    right = s.cell(c.row, c.column + 1)
                    for m in s.merged_cells.ranges:                    # 名稱那格是合併的，右邊要從合併的外面算
                        if c.coordinate in m:
                            right = s.cell(c.row, m.max_col + 1)
                    if (not sp or sp[-1][1] == sp[-1][0]) and right.value is None and type(right).__name__ != "MergedCell" and len(t.strip()) <= 16:
                        if (v := give(t.strip(" ：:"), bool(sp))) is not None:
                            n = sheet.num(v)
                            right.value = n if n is not None and not re.search("電話|編號|號", t) else v
                            if isinstance(right.value, str):
                                right.data_type = "s"
                        continue
                    for a, e, name in reversed(sp):
                        if (v := give(name, True)) is not None:
                            t = t[:a] + v + t[e:]
                    c.value = t
        out = io.BytesIO()
        b.save(out)
        return out.getvalue()


class _Txt:
    ext = "txt"

    def __init__(self, path):
        from .reader import _text
        self.t = _text(path)

    def go(self, give):
        out = []
        for ln in self.t.splitlines():
            for a, b, name in reversed(spots(ln)):
                if (v := give(name, True)) is not None:
                    ln = ln[:a] + v + ln[b:]
            out.append(ln)
        return b"\xef\xbb\xbf" + "\r\n".join(out).encode()


def _open(path):
    ext = os.path.splitext(path)[1].lower()
    kind = {".docx": _Docx, ".xlsx": _Xlsx, ".txt": _Txt, ".md": _Txt}.get(ext)
    if not kind:
        raise Stuck(f"「{os.path.basename(path)}」這種格式我還不會填" + ("，請先用 Word 或 Excel 另存成新格式（docx、xlsx）" if ext in (".doc", ".xls") else "，只會填 Word、Excel 和文字檔"))
    return kind(path)


def names(path) -> tuple[list[str], list[str]]:
    """範本有哪些空格：（一定是空格的, 看起來像的）。"""
    sure, maybe = [], []
    def give(n, real):
        (sure if real else maybe).append(n)
        return None
    _open(path).go(give)
    return list(dict.fromkeys(sure)), list(dict.fromkeys(maybe))


def _which(engine, holes, t, stop) -> dict[str, int]:
    """每一個空格要填哪一欄。名字對得上的由程式決定，剩下的才問 AI。"""
    out = {}
    for h in holes:
        hit = [i for i, c in enumerate(t.cols) if _k(c) == _k(h)] or [i for i, c in enumerate(t.cols) if len(_k(h)) > 1 and len(_k(c)) > 1 and (_k(h) in _k(c) or _k(c) in _k(h))]
        if hit:
            out[h] = hit[0]
    money = lambda x: re.search(r"金額|費用?$|款$|價|應繳", str(x))
    a, b = [h for h in holes if money(h)], [i for i, c in enumerate(t.cols) if money(c)]
    if len(a) == len(b) == 1 and a[0] not in out:                             # 「本期管理費 ____ 元」就是「金額」那一欄
        out[a[0]] = b[0]
    left = [h for h in holes if h not in out]
    free = [str(c) for i, c in enumerate(t.cols)]
    if left and free and engine:
        form = {"type": "object", "properties": {str(i): {"type": "string", "enum": [*free, "沒有"]} for i in range(1, len(left) + 1)}, "required": [str(i) for i in range(1, len(left) + 1)], "additionalProperties": False}
        r = engine.chat([{"role": "system", "content": "你負責看表格的空格要填哪一欄的資料。意思一樣才配，不確定就選「沒有」。"},
                         {"role": "user", "content": "資料的欄位（第一筆）：" + "；".join(f"{c}＝{str(v)[:20]}" for c, v in zip(t.cols, t.rows[0])) + "\n\n空格：\n" + "\n".join(f"{i}. {h}" for i, h in enumerate(left, 1))}],
                        stop=stop, temperature=0, max_tokens=20 * len(left) + 40, form=form)
        try:
            for i, c in json.loads(r["text"]).items():
                if c in free:
                    out[left[int(i) - 1]] = free.index(c)
        except (ValueError, IndexError, AttributeError):
            pass
    return out


def _say(v) -> str:
    return f"{v:,.10g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def fill(engine, path, t, stop=lambda: False) -> tuple[list, list[str]]:
    """回傳（做好的檔案, 沒有資料可以填的空格）。"""
    sure, maybe = names(path)
    if not sure and not maybe:
        raise Stuck(f"「{os.path.basename(path)}」裡找不到要填的空格")
    where = _which(engine, sure, t, stop)
    where |= {h: i for h, i in _which(None, maybe, t, stop).items()}        # 沒有冒號也沒有底線的，名字對得上才填
    if not where:
        raise Stuck(f"範本的空格是{'、'.join(sure[:8]) or '看不出名稱的'}，跟表裡的{'、'.join(map(str, t.cols))}都對不起來")
    stem, form, out, empty = os.path.splitext(os.path.basename(path))[0], _open(path), [], set()
    stem = re.sub(r"[_\- ]*(空白|範本|樣本|模板|template)[_\- ]*", "", stem, flags=re.I) or stem
    who = next((i for rx in (r"姓名|名字", r"名稱|住戶|客戶|收件|對象|人$", r"戶") for i, c in enumerate(t.cols) if re.search(rx, str(c))), 0)
    folder = hands.folder() / guard.safe_name(stem) if len(t.rows) > 1 else hands.folder()
    for r in t.rows:
        if stop():
            break
        want = []
        def give(name, real):
            if name not in where:
                return None
            v = _say(r[where[name]]).strip()
            if not v or re.search(r"〔.*(已遮|遮住|號).*〕", v):
                empty.add(name)
                return None
            want.append(v)
            return v
        data = form.go(give)
        p = hands._put(folder, f"{stem}_{_say(r[who])[:20]}" if len(t.rows) > 1 else f"{stem}_填好", form.ext, data)
        _check(p, want)
        out.append(p)
    blank = [h for h in maybe if h not in where] if any(h in where for h in maybe) else []       # 同一張表裡別的格子填了，這幾格還空著，要講
    return out, [h for h in [*sure, *blank] if h not in where] + sorted(empty)


def _check(p, want):
    """做好的再打開看一次，每一格都真的填進去了。"""
    from .reader import read
    x = read(str(p), 200_000)
    k = lambda s: re.sub(r"[\W_]", "", s)
    if not x["ok"] or [v for v in want if k(v) not in k(x["text"])]:
        raise Stuck(f"「{p.name}」填完核對時對不起來，請打開看一下")
