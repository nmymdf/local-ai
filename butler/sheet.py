"""表格的活：讀 Excel、篩選、加欄、統計、排序、對照。數字全部由程式算，不經過 AI。"""
from __future__ import annotations
import csv
import datetime as dt
import io
import os
import re
from . import think
from .letters import no_orders
from .sensitive import scrub

LIMIT = 20_000
_TOTAL = re.compile(r"^(合計|總計|總和|小計|加總|總額|共計|total|sum|subtotal)[：: ]*$", re.I)
KINDS = {".xlsx", ".xlsm", ".xls", ".csv"}


class Stuck(Exception):
    """這一步做不下去，要老實說卡在哪裡。"""


class T:
    """一張表。src 是每一列從哪個檔案來的（檔案清單才有）。"""
    def __init__(self, cols, rows, name="", src=None, notes=()):
        self.cols, self.rows, self.name, self.src, self.notes = list(cols), [list(r) for r in rows], name, src, list(notes)
        self.full = None                                          # 拿掉幾欄之前的那張，列一樣多：看不到的欄位還可以用來挑、用來排

    def col(self, name) -> int:
        """他說的欄名不一定一字不差。"""
        k = lambda s: re.sub(r"[\s（(].*|[\W_]", "", str(s)).lower() or str(s)
        n = k(name)
        for test in (lambda c: str(c) == str(name), lambda c: k(c) == n, lambda c: n and (n in k(c) or k(c) in n and len(k(c)) > 1)):
            if hit := [i for i, c in enumerate(self.cols) if test(c)]:
                return hit[0]
        raise Stuck(f"表裡沒有「{name}」這一欄，只有：{'、'.join(map(str, self.cols))}")

    def take(self, ids, notes=()):
        r = T(self.cols, [self.rows[i] for i in ids], self.name, [self.src[i] for i in ids] if self.src else None, [*self.notes, *notes])
        r.full = self.full.take(ids) if self.full else None
        return r

    def lines(self, most=12) -> str:
        """給人看的樣子。"""
        def one(v):
            return f"{v:,.10g}" if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v)
        return "\n".join("｜".join(one(v) for v in r) for r in [self.cols, *self.rows[:most]]) + (f"\n……共 {len(self.rows):,} 列" if len(self.rows) > most else "")


def num(v) -> float | int | None:
    """「NT$12,000 元」「1.2 萬」「-300」→ 數字；電話、日期、編號、夾著別的字的都不算。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip().replace(",", "").replace("，", "")
    neg = bool(re.fullmatch(r"\(.*\)", s))
    s = re.sub(r"^(NT\$|NTD|TWD|US\$|\$|＄|新台幣|約)\s*", "", s.strip("()"), flags=re.I)
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(萬|千|億)?\s*(元整?|塊錢?|坪|天|個|人|件|公斤|公里|度|小時|分鐘|次|份|張|台|箱|%|％|歲|年|個月)?(?:\s*[/／]\s*[^\d\s]{1,3})?", s)
    if not m or re.match(r"-?0\d", m[1]) or len(m[1]) > 14:
        return None
    x = float(m[1]) * {"萬": 1e4, "千": 1e3, "億": 1e8, None: 1}[m[2]] * (-1 if neg else 1)
    return int(x) if x == int(x) else round(x, 6)


def day(v) -> str:
    """看得出是日期的 → YYYY-MM-DD；沒寫年的當今年；看不出來就空字串。"""
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%Y-%m-%d")
    s = str(v or "").strip()
    m = re.match(r"(?:民國\s*)?(\d{2,4})\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        y += 1911 if y < 200 else 0
    elif m := re.match(r"(\d{1,2})\s*[月/]\s*(\d{1,2})\s*[日號]?(?!\d)", s):
        y, mo, d = dt.date.today().year, int(m[1]), int(m[2])
    else:
        return ""
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def month(v) -> str:
    if d := day(v):
        return d[:7]
    m = re.match(r"(?:(\d{4})\s*[年/\-]\s*)?(\d{1,2})\s*月?(?:份)?$", str(v or "").strip())
    return (f"{m[1]}-" if m[1] else "") + f"{int(m[2]):02d}" if m and 1 <= int(m[2]) <= 12 else ""


# ---------------------------------------------------------------- 讀
def _cell(v):
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if not (v.hour or v.minute) else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, dt.time):
        return v.strftime("%H:%M")
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (int, float)):
        t = str(v)
        return scrub(t)[0] if isinstance(v, int) and len(t) > 9 and scrub(t)[0] != t else (int(v) if isinstance(v, float) and v == int(v) and abs(v) < 1e15 else round(v, 6) if isinstance(v, float) else v)
    return scrub(no_orders(str(v).strip())[0])[0]


def shape(grid, name="") -> T | None:
    """一堆格子 → 表。標題列可能不在第一列；「合計」那幾列不可以再加一次。"""
    grid = [[_cell(c) for c in r] for r in grid]
    grid = [r for r in grid if any(c != "" for c in r)]
    if len(grid) < 2:
        return None
    width = max(sum(c != "" for c in r) for r in grid[:30])
    head = next((i for i, r in enumerate(grid[:15]) if sum(isinstance(c, str) and c != "" and num(c) is None for c in r) >= max(1, min(2, width)) and sum(c != "" for c in r) >= width * 0.6), None)
    if head is None or head == len(grid) - 1:
        return None
    use = [j for j in range(max(map(len, grid))) if any(j < len(r) and r[j] != "" for r in grid[head:])]
    at = lambda r, j: r[j] if j < len(r) else ""
    cols, seen = [], {}
    for j in use:
        c = str(at(grid[head], j)).replace("\n", " ") or f"第{j + 1}欄"
        seen[c] = seen.get(c, 0) + 1
        cols.append(c if seen[c] == 1 else f"{c}{seen[c]}")
    rows, notes, gone = [], [], 0
    for r in grid[head + 1:]:
        r = [at(r, j) for j in use]
        if any(isinstance(c, str) and _TOTAL.match(c) for c in r):
            gone += 1
            continue
        if [str(x) for x in r] != [str(c) for c in cols]:
            rows.append(r)
    for j in range(len(cols)):                                  # 「12,000 元」這種寫成字的金額，整欄都是才轉
        v = [r[j] for r in rows if r[j] != ""]
        if v and any(isinstance(x, str) for x in v) and all(num(x) is not None for x in v) and not re.search(r"電話|編號|號碼|代號|統編|帳號|郵遞|房號|座號|年$|年度", cols[j]):
            for r in rows:
                r[j] = num(r[j]) if r[j] != "" else ""
    if gone:
        notes.append(f"「{name}」裡原本的合計有 {gone} 列，我沒有算進去，免得加兩次")
    return T(cols, rows[:LIMIT], name, None, notes) if rows else None


def read(path) -> list[T]:
    """一個檔案裡的每一張表。"""
    ext, name = os.path.splitext(path)[1].lower(), os.path.basename(path)
    if os.path.getsize(path) > 60 << 20:
        raise Stuck(f"「{name}」太大了")
    out = []
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        from .reader import _safe_zip
        _safe_zip(path)
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for ws in wb.worksheets:
                if ws.sheet_state == "visible" and (t := shape(list(ws.iter_rows(max_row=LIMIT, max_col=60, values_only=True)), name)):
                    t.sheet = ws.title
                    out.append(t)
        finally:
            wb.close()
        if not out:
            wb = openpyxl.load_workbook(path, read_only=True)
            if any(isinstance(c, str) and c.startswith("=") for ws in wb.worksheets for r in ws.iter_rows(max_row=50, values_only=True) for c in r):
                raise Stuck(f"「{name}」裡是還沒算過的公式，請先用 Excel 打開、存檔一次")
    elif ext == ".xls":
        from .reader import read as text
        got = text(path, 400_000)
        out = [shape([ln.split(" | ") for ln in got["text"].splitlines()], name)] if got["ok"] else []
    elif ext == ".csv":
        raw = open(path, "rb").read()
        for enc in ("utf-8-sig", "cp950", "utf-16"):
            try:
                s = raw.decode(enc)
                break
            except UnicodeError:
                continue
        else:
            s = raw.decode("utf-8", "replace")
        sep = "\t" if s[:2000].count("\t") > s[:2000].count(",") else ","
        out = [shape(list(csv.reader(io.StringIO(s), delimiter=sep))[:LIMIT], name)]
    elif ext == ".docx":
        import docx
        from .reader import _safe_zip
        _safe_zip(path)
        out = [shape([[c.text for c in r.cells] for r in tb.rows], name) for tb in docx.Document(path).tables]
    return [t for t in out if t]


def join(ts) -> T:
    """好幾張同樣欄位的表疊成一張；欄位不同的，沒有的就留空。"""
    if len(ts) == 1:
        return ts[0]
    cols = list(dict.fromkeys(c for t in ts for c in t.cols))
    add = "檔案" if len({t.name for t in ts}) > 1 else "工作表" if all(getattr(t, "sheet", "") for t in ts) else ""
    add = add if add and add not in cols else ""
    rows = [([os.path.splitext(t.name)[0] if add == "檔案" else t.sheet] if add else []) + [r[t.cols.index(c)] if c in t.cols else "" for c in cols] for t in ts for r in t.rows]
    return T(([add] if add else []) + cols, rows, "、".join(dict.fromkeys(t.name for t in ts)), None, [n for t in ts for n in t.notes])


# ---------------------------------------------------------------- 做
OPS = ["等於", "不等於", "包含", "不包含", "大於", "小於", "大於等於", "小於等於", "空白", "不是空白"]


def size(v) -> float | None:
    """「六人份」「12 入」「一打」→ 數字。"""
    if (n := num(v)) is not None:
        return n
    m = re.search(r"(\d+(?:\.\d+)?|[一二兩三四五六七八九十百]+)\s*(?:人|入|個|份|片|瓶|包|顆|坪|公斤|公升|位|張|天|支|罐)", str(v))
    return float(think._cn(m[1]) or 0) or None if m else None


def cover(t, column, price, need) -> list[tuple[list, float, float]]:
    """需要 12 人份，用六人份、十人份、四人份怎麼湊最省：（每樣幾份, 湊到多少, 多少錢），便宜的在前。"""
    a, b = [size(r[t.col(column)]) for r in t.rows], [num(r[t.col(price)]) for r in t.rows]
    ok = [i for i in range(len(a)) if a[i] and b[i] is not None]
    if not ok or need <= 0:
        raise Stuck(f"「{column}」和「{price}」看不出數字，沒辦法湊")
    if len(ok) > 6 or need / min(a[i] for i in ok) > 40:
        raise Stuck("可以搭配的樣數太多，我算不完")
    got = []
    def go(k, left, n, cost):
        if left <= 0 or k == len(ok):
            if left <= 0:
                got.append((dict(n), need - left, cost))
            return
        i = ok[k]
        for c in range(int(-(-left // a[i])) + 1):
            go(k + 1, left - c * a[i], {**n, i: c} if c else n, cost + c * b[i])
    go(0, need, {}, 0)
    tight = [g for g in got if all(g[1] - a[i] < need for i in g[0])]                  # 拿掉任何一份就不夠的，才不算多訂
    return sorted(tight, key=lambda g: (g[2], g[1]))[:3]


def where(t, column, op, value="") -> T:
    j, v = t.col(column), str(value).strip()
    if re.fullmatch(r"(星期|禮拜|週|周)[一二三四五六日天]", v) and not any(re.search("星期|禮拜|週|周", str(r[j])) for r in t.rows):
        v = v[-1]                                                    # 表裡只寫「三」
    n, d = num(v), day(v)
    def cmp(x):
        if op in ("空白", "不是空白"):
            return (str(x).strip() in ("", "—", "-", "無", "未填")) == (op == "空白")
        s = str(x).strip()
        if op in ("等於", "不等於"):
            same = num(x) == n if n is not None and num(x) is not None else day(x) == d if d and day(x) else month(x) == month(v) if month(v) and month(x) and not day(x) else s.lower() == v.lower()
            return same == (op == "等於")
        if op in ("包含", "不包含"):
            hit = v.lower() in s.lower() or bool(month(v) and re.search("月", v) and month(x)[-2:] == month(v)[-2:] and (len(month(v)) < 7 or month(x) == month(v)))
            return hit == (op == "包含")
        a, b = (num(x), n) if n is not None and num(x) is not None else (day(x), d) if d and day(x) else (month(x), month(v)) if month(v) and month(x) else (None, None)
        return a is not None and {"大於": a > b, "小於": a < b, "大於等於": a >= b, "小於等於": a <= b}[op]
    ids = [i for i, r in enumerate(t.rows) if cmp(r[j])]
    if not ids and op == "等於" and v:                           # 他說「旅遊」，表裡寫「旅遊費」
        ids = [i for i, r in enumerate(t.rows) if v.lower() in str(r[j]).lower()]
    if not ids and op in ("等於", "包含") and len(vs := [x for x in re.split(r"[、,，/或和及與]|以及", v) if x.strip()]) > 1:          # 「電腦入門、歌唱班」：兩樣都要
        ids = [i for i, r in enumerate(t.rows) if any(x.strip().lower() in str(r[j]).lower() for x in vs)]
    if not ids:
        some = list(dict.fromkeys(str(r[j]) for r in t.rows if r[j] != ""))[:6]
        raise Stuck(f"「{t.cols[j]}」這一欄沒有符合「{op}{v}」的，裡面有的是：{'、'.join(some) or '都是空白'}")
    return t.take(ids)


def _percent(t, j, f) -> bool:
    """「利率（%）」寫 1.7，拿去乘本金時要當成百分之 1.7。算式裡自己已經除以 100 的就不動。"""
    if re.search(r"100|0\.01|%|％", f) or not re.search(r"[*/×÷xX]", f):
        return False
    vs = [str(r[j]) for r in t.rows if str(r[j] if r[j] is not None else "").strip()]
    if any(re.search(r"%|％", v) for v in vs) or re.search(r"%|％|百分比", str(t.cols[j])):
        return True
    ns = [n for v in vs if (n := num(v)) is not None]
    return bool(re.search(r"(利|稅|費|折扣|報酬|殖利|成長|獲利)率$", re.sub(r"[（(].*", "", str(t.cols[j])).strip())) and bool(ns) and max(ns) >= 0.3


def add(t, name, formula) -> T:
    """「數量*單價」→ 新的一欄。算不出來的格子留空，並且說有幾格。"""
    from .tools import calc
    f, use = str(formula), []
    f = re.sub(r"[「」『』\[\]{}]", "", f)
    if f.strip() in t.cols:                       # 只寫一個欄名：照抄那一欄
        j = t.cols.index(f.strip())
        return T([*t.cols, name], [[*r, r[j]] for r in t.rows], t.name, t.src, t.notes)
    f = f.replace("＊", "*").replace("／", "/").replace("＋", "+").replace("－", "-")
    for c in sorted(t.cols, key=lambda c: -len(str(c))):
        if str(c) and str(c) in f:
            f = f.replace(str(c), f"\x00{len(use)}\x01")
            use.append(t.cols.index(c))
    for w in re.findall(r"[^\d\s+\-*/().%\x00\x01×÷xX^]+", f):
        j = t.col(w)
        f = f.replace(w, f"\x00{len(use)}\x01")
        use.append(j)
    out, bad, pct = [], 0, {j for j in use if _percent(t, j, re.sub("\x00\\d+\x01", "欄", f))}
    for r in t.rows:
        v = [n / 100 if j in pct and (n := num(r[j])) is not None else num(r[j]) for j in use]
        try:
            if None in v:
                raise ValueError
            x = calc(re.sub("\x00(\\d+)\x01", lambda m: f"({v[int(m[1])]!r})", f))
            out.append([*r, round(x, 2) if isinstance(x, float) else x])
        except (ValueError, ZeroDivisionError, SyntaxError):
            out.append([*r, ""])
            bad += 1
    if bad == len(t.rows):
        raise Stuck(f"「{formula}」算不出來，欄位裡不是數字")
    name = name if name not in t.cols else name + "2"
    return T([*t.cols, name], out, t.name, t.src, [*t.notes, *([f"有 {bad} 列缺數字，「{name}」留空"] if bad else [])])


HOW = ["加總", "平均", "最大", "最小", "幾筆"]


def group(t, by, value, how="加總", unit="") -> T:
    """依某一欄分組統計；by 空白就是全部算在一起。最後不加「合計」列，另外說。"""
    j = t.col(by) if by else None
    how = how if how in HOW else "加總"
    k = t.col(value) if value and how != "幾筆" else None
    if how != "幾筆" and k is None:
        ns = [i for i in range(len(t.cols)) if i != j and all(num(r[i]) is not None for r in t.rows if r[i] != "") and any(r[i] != "" for r in t.rows)]
        if len(ns) != 1:
            raise Stuck(f"不知道要統計哪一欄的數字，表裡有：{'、'.join(map(str, t.cols))}")
        k = ns[0]
    got, bad = {}, 0
    for r in t.rows:
        g = "全部" if j is None else r[j]
        if unit and j is not None:
            m = month(g)
            g = (m if unit == "月" else m[:4] if len(m) == 7 else str(g)) or "（日期看不懂）" if unit in ("月", "年") else g
        x = 1 if how == "幾筆" else num(r[k])
        if x is None:
            bad += str(r[k]).strip() != ""
            got.setdefault(g if g != "" else "（沒寫）", [])
            continue
        got.setdefault(g if g != "" else "（沒寫）", []).append(x)
    if k is not None and not any(got.values()):
        raise Stuck(f"「{t.cols[k]}」這一欄不是數字，沒辦法{how}")
    fn = {"加總": sum, "平均": lambda v: sum(v) / len(v), "最大": max, "最小": min, "幾筆": sum}[how]
    tidy = lambda x: round(x, 2) if isinstance(x, float) and x != int(x) else int(x)
    rows = [[g, tidy(fn(v)) if v else 0] for g, v in got.items()]
    if unit in ("月", "年"):
        rows.sort(key=lambda r: str(r[0]))
    name = "筆數" if how == "幾筆" else f"{t.cols[k]}{how}"
    return T([f"{t.cols[j]}" if j is not None else "項目", name], rows, t.name, None, [*t.notes, *([f"「{t.cols[k]}」有 {bad} 格不是數字，沒有算進去"] if bad else [])])


def lasts(v) -> float | None:
    """「6 個月」「1 年」「10 天」→ 天數，才能一起比。"""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?|[一二兩三四五六七八九十半]+)\s*(年|個月|週|周|個?星期|天|日|工作天)\s*(半)?\s*", str(v))
    if not m:
        return None
    u = 365 if m[2] == "年" else 30.4 if m[2] == "個月" else 7 if m[2][-1] in "週周期" else 1
    return (0.5 if m[1] == "半" else float(think._cn(m[1]) or 0)) * u + (u / 2 if m[3] else 0)


def sort(t, column, big=True, top=0, md=False) -> T:
    """md：只看幾月幾號（生日）。"""
    j = t.col(column)
    v = [num(r[j]) for r in t.rows]
    some = [r[j] for r in t.rows if r[j] != ""]
    if some and all(lasts(x) is not None for x in some):
        v = [lasts(r[j]) for r in t.rows]
    if sum(x is not None for x in v) >= max(1, sum(r[j] != "" for r in t.rows) * 0.6):
        key = lambda i: v[i]
        have = [i for i in range(len(v)) if v[i] is not None]
    else:
        key = lambda i: day(t.rows[i][j])[5 if md else 0:] or month(t.rows[i][j]) or str(t.rows[i][j])
        have = [i for i in range(len(v)) if t.rows[i][j] != ""]
    ids = sorted(have, key=key, reverse=bool(big))
    if top and len(ids) > top:
        ids = [i for i in ids if ids.index(i) < top or key(i) == key(ids[top - 1])]      # 同分的不可以偷偷丟掉
    elif not top:
        ids += [i for i in range(len(v)) if i not in set(have)]
    return t.take(ids)


KEEP = ["兩邊都有", "只有前面有", "只有後面有", "前面全部加上後面的欄位"]


def _key(v) -> str:
    """對照時怎樣算同一個：數字、日期照值；「王大明先生」和「王大明」算同一個，「王先生」「王小姐」不算。"""
    if (n := num(v)) is not None:
        return str(n)
    if d := day(v):
        return d
    s = re.sub(r"\W", "", str(v)).lower()
    t = re.sub(r"(先生|小姐|女士|太太)$", "", s)
    return t if len(t) > 1 else s


def pair(a, b, ca, cb) -> tuple[str, str]:
    """要用哪兩欄對照。AI 選的對不起來（拿戶別去對姓名），就自己找真的對得起來的那兩欄。"""
    same = lambda i, j: len({_key(r[i]) for r in a.rows} & {_key(r[j]) for r in b.rows} - {""})
    try:
        i, j = a.col(ca), b.col(cb or ca)
        if same(i, j):
            return a.cols[i], b.cols[j]
    except Stuck:
        pass
    word = lambda t, j: sum(isinstance(r[j], str) and num(r[j]) is None and not day(r[j]) for r in t.rows) * 2 >= len(t.rows)
    best = max(((word(a, i) and word(b, j), a.cols[i] == b.cols[j], same(i, j), -i, -j) for i in range(len(a.cols)) for j in range(len(b.cols)) if same(i, j) and (a.cols[i] == b.cols[j] or word(a, i) and word(b, j))), default=None)
    if best:
        return a.cols[-best[3]], b.cols[-best[4]]
    raise Stuck(f"「{ca}」和「{cb or ca}」一個都對不起來，兩張表也找不到別的可以對照的欄位")


def match(a, b, ca, cb, keep) -> T:
    """兩張表用某一欄對起來：誰沒繳、哪一筆沒入帳。"""
    i, j = a.col(ca), b.col(cb or ca)
    k = _key
    ka, kb = [k(r[i]) for r in a.rows], [k(r[j]) for r in b.rows]
    if not set(ka) & set(kb) - {""} and keep != "只有前面有" and keep != "只有後面有":
        raise Stuck(f"「{a.cols[i]}」和「{b.cols[j]}」一個都對不起來")
    if keep == "只有前面有":
        return a.take([n for n, x in enumerate(ka) if x not in set(kb)])
    if keep == "只有後面有":
        return b.take([n for n, x in enumerate(kb) if x not in set(ka)])
    more = [c for n, c in enumerate(b.cols) if n != j]
    names = [c if c not in a.cols else f"{c}（{os.path.splitext(b.name)[0] or '後面'}）" for c in more]
    rows, many = [], 0
    for r, x in zip(a.rows, ka):
        hit = [q for q, y in zip(b.rows, kb) if y == x and x]
        many += len(hit) > 1
        for q in hit or ([[""] * len(b.cols)] if keep == KEEP[3] else []):
            rows.append([*r, *[c for n, c in enumerate(q) if n != j]])
    return T([*a.cols, *names], rows, a.name, None, [*a.notes, *b.notes, *([f"有 {many} 個名字在後面那張表出現不只一次，每一筆都列出來了"] if many else [])])


def pick(t, columns) -> T:
    ids = list(dict.fromkeys(t.col(c) for c in columns))
    r = T([t.cols[i] for i in ids], [[r[i] for i in ids] for r in t.rows], t.name, t.src, t.notes)
    r.full = t.full or t
    return r
