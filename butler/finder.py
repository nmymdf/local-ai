"""用很隨便的話找照片、影片、檔案，問硬碟的狀況：「去年中秋拍的照片」「花蓮的照片跟影片」「京都拍了幾天」「硬碟快滿了怎麼辦」。
聽得懂才接，話裡有一個詞對不上就回 None，交給 AI。只看、不動任何檔案。"""
from __future__ import annotations
import datetime as dt
import os
import re
from . import scan, words
from .everyday import feast
from .db import like
from .sensitive import scrub
from .tools import human

_WHEN = "COALESCE(taken, datetime(mtime,'unixepoch','localtime'))"
_SAID = re.compile(r"小管家|請問|幫我|麻煩|給我看|我想看|想看|看一下|看看|找一下|找找|找出來?|找|有沒有|還有沒有|在哪裡|在哪邊|在哪|放哪裡?|哪裡有|哪些|有嗎|有哪些|全部|所有|那一?次|那時候?|那些|這些|拍攝|拍到|拍|照的|去玩|去|玩|時候|時|我們家?|我|以前|之前|的|了|嗎|呢|啊|有|是|在|和|跟|與|、|，|,|。|？|\?|！|!|\s")
_FEST = r"(?:農曆)?(?:過年|春節|除夕|大年初一|元宵|端午|七夕|中元|中秋|重陽|元旦|跨年|聖誕|母親節|父親節|國慶|雙十)節?"
_FILE = re.compile(r"權狀|契|證|照(?!片|相)|單|書|表|約|稿|檔|電影|影片|履歷|遺囑|說明|名片|報告|收據|發票|合約|保險|PDF|WORD|EXCEL", re.I)


def _rows(db, where, v, limit=1000000):
    return [dict(r) for r in db.q(f"SELECT * FROM files WHERE {where} ORDER BY {_WHEN} DESC,id LIMIT {limit}", v)]


def _hit(w):
    """一個詞對路徑的條件，相關字也算。"""
    g = [w, *words.related(w)][:40]
    return "(" + " OR ".join(["path LIKE ? ESCAPE '\\'"] * len(g)) + ")", [like(x) for x in g]


def _keys(db, s, kinds):
    """「媽媽生日」→ 整個找不到就拆成「媽媽」「生日」，每一個都要對得上；有一個對不上就回 None。"""
    k = f"kind IN({','.join('?' * len(kinds))})" if kinds else "1=1"
    every = "\n".join(r["path"] for r in db.q(f"SELECT path FROM files WHERE {k}", kinds)).lower()          # 幾十萬個檔案時，在一大串字裡找比一次一次問資料庫快得多
    def has(w):
        return any(x.lower() in every for x in (w, *words.related(w)[:39]))
    out = []
    for part in re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]+", s.lower()):
        i = 0
        while i < len(part):
            n = next((n for n in range(len(part) - i, 1, -1) if has(part[i:i + n])), 0)
            if not n:
                return None
            out.append(part[i:i + n])
            i += n
    return out


def _time(s, today):
    """(開始, 結束, 說法, 剩下的字)；沒說時間就都是空的。"""
    y = None
    if m := re.search(r"(19\d\d|20\d\d)\s*年?|民國\s*(\d{2,3})\s*年|去年|今年|前年|大前年", s):
        y = int(m[1]) if m[1] else int(m[2]) + 1911 if m[2] else today.year - {"去年": 1, "今年": 0, "前年": 2, "大前年": 3}[m[0]]
        s = s.replace(m[0], " ", 1)
    if m := re.search(_FEST, s):
        got = feast(m[0], today, y) if y else None
        if not got:                                                  # 沒說哪一年，就是最近過去的那一次
            got = next((g for k in (today.year, today.year - 1) if (g := feast(m[0], today, k)) and g[1] <= today), None)
        if got:
            long = bool(re.search("過年|春節|除夕|初一", m[0]))
            return got[1] - dt.timedelta(days=1), got[1] + dt.timedelta(days=5 if long else 2), f"{got[1].year} 年{m[0]}（{got[1].month} 月 {got[1].day} 日）前後", s.replace(m[0], " ", 1)
    end = lambda y, m: dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)
    if m := re.search(r"(?<!\d)(1[0-2]|[1-9])\s*月(?:份)?|(十[一二]?|[一二三四五六七八九])月(?:份)?", s):
        n = int(m[1]) if m[1] else "一二三四五六七八九十".index(m[2]) + 1 if len(m[2]) == 1 else 10 + "一二".index(m[2][1]) + 1
        yy = y or (today.year if n <= today.month else today.year - 1)
        return dt.date(yy, n, 1), end(yy, n), f"{yy} 年 {n} 月", s.replace(m[0], " ", 1)
    if m := re.search(r"(春天|夏天|暑假|秋天|冬天)", s) if y else None:
        a, b = {"春天": (3, 5), "夏天": (6, 8), "暑假": (7, 8), "秋天": (9, 11), "冬天": (12, 12)}[m[0]]
        return dt.date(y, a, 1), end(y, b), f"{y} 年{m[0]}", s.replace(m[0], " ", 1)
    if y:
        return dt.date(y, 1, 1), dt.date(y, 12, 31), f"{y} 年", s
    first = today.replace(day=1)
    mon = today - dt.timedelta(days=today.weekday())
    D = dt.timedelta
    for rx, a, b, say in ((r"上個?月", (first - D(1)).replace(day=1), first - D(1), "上個月"), (r"這個?月", first, today, "這個月"), (r"上個?(?:禮拜|星期|週)", mon - D(7), mon - D(1), "上個禮拜"), (r"這個?(?:禮拜|星期|週)", mon, today, "這個禮拜"),
                          (r"前幾天|這幾天", today - D(7), today, "這一個禮拜"), (r"昨天", today - D(1), today - D(1), "昨天"), (r"今天", today, today, "今天"), (r"最近|近期|最新", today - D(90), today, "最近三個月")):
        if m := re.search(rx, s):
            return a, b, say, s.replace(m[0], " ", 1)
    return None, None, "", s


def _place(r):
    """放在哪裡：從掃描的那個位置算起，只留最後兩層，才分得出是哪一個「新增資料夾」。"""
    try:
        p = os.path.relpath(r["folder"], r["root"]) if r.get("root") else r["folder"]
    except ValueError:
        p = r["folder"]
    p = r["folder"] if p == "." else "/".join(re.split(r"[\\/]", p)[-2:])
    return scrub(p)[0]


def _day(r):
    try:
        return dt.date.fromisoformat((r["taken"] or "")[:10])
    except ValueError:
        return dt.date.fromtimestamp(r["mtime"])


def _span(ds):
    a, b = min(ds), max(ds)
    f = lambda d, y=True: (f"{d.year} 年 " if y else "") + f"{d.month} 月 {d.day} 日"
    return f(a) if a == b else f"{f(a)}到 {f(b, a.year != b.year)}"


def _card(rows):
    return {"type": "files", "total": len(rows), "bytes": sum(r["size"] for r in rows), "rows": rows[:200]}


def _tell(rows, head):
    """放在哪幾個資料夾、哪幾天拍的。"""
    by = {}
    for r in rows:
        by.setdefault(r["folder"], []).append(r)
    unit = lambda n, rs: f"{n:,} {'張' if all(r['kind'] in ('照片', '截圖') for r in rs) else '個'}"
    out = f"{head}有 {unit(len(rows), rows)}，" + ("在這裡：" if len(by) == 1 else f"分在 {len(by)} 個資料夾：")
    top = sorted(by.values(), key=lambda x: -len(x))
    out += "".join(f"\n・「{_place(x[0])}」{unit(len(x), x)}，{_span([_day(r) for r in x])}" for x in top[:5]) + (f"\n・還有 {len(by) - 5} 個資料夾" if len(by) > 5 else "")
    if any(not r["taken"] or "推測" in (r["date_source"] or "") for r in rows):
        out += "\n（有些檔案裡沒有拍攝日，日期是照檔名或檔案推測的，不一定準。）"
    return out + "\n都列在上面，點一下就能看。"


def media(db, t, today):
    """找照片、影片。"""
    if not re.search(r"照片|相片|影片|錄影", t) or len(t) > 30 or re.search(r"整理|歸類|分類|搬|刪|改名|縮|轉|傳|寄|印|修|怎麼|為什麼|幾張|多少|最多|最大|重複|一樣|備份|掃描|youtube|網路|電腦裡的照片|照片上|寫", t, re.I):
        return None
    kinds = tuple(k for k, rx in (("照片", "照片|相片"), ("影片", "影片|錄影")) if re.search(rx, t))
    s = re.sub(r"照片|相片|影片|錄影", " ", t)
    a, b, say, s = _time(s, today)
    s = _SAID.sub(" ", s).strip()
    ws = _keys(db, s, kinds) if s else []
    if ws is None or not ws and not a or ws and any(len(w) < 2 for w in ws):
        return None
    where, v = f"kind IN({','.join('?' * len(kinds))})", list(kinds)
    for w in ws:
        c, x = _hit(w)
        where, v = f"{where} AND {c}", v + x
    what = "和".join(kinds)
    name = "".join(ws)
    if a:
        rows = _rows(db, where + f" AND substr({_WHEN},1,10) BETWEEN ? AND ?", (*v, a.isoformat(), b.isoformat()))
        if not rows and say == "最近三個月":
            rows = _rows(db, where, v, 30)
            if rows:
                return f"最近三個月沒有拍{what}。最後一次拍的是 {_span([_day(rows[0])])}，最新的 {len(rows)} 個列在上面。", [_card(rows)]
        if not rows:
            return f"{say}沒有找到{'「' + name + '」的' if name else ''}{what}。" + ("照片上沒有寫日期的話會找不到，跟我說資料夾大概叫什麼，我再找。" if "照片" in kinds else ""), []
    else:
        rows = _rows(db, where, v)
        if not rows:
            return None
    return _tell(rows, f"{say}{'「' + name + '」的' if name else ''}{what}"), [_card(rows)]


def trips(db, t, today):
    """「我去過哪些地方玩」：看照片資料夾的名字和拍攝日。"""
    if not re.fullmatch(r"(小管家|你知道|幫我看)?[，, ]*我(們)?(這幾年|以前|之前|最近幾年|總共)?(去過|玩過|去了)(哪些|什麼|哪幾個)(地方|國家)?(玩|旅遊|旅行)?(過)?[？?。 ]*", t):
        return None
    names = {x for k, v in words.PLACES.items() for x in (k, *v.split())}
    got = {}
    for r in db.q("SELECT folder,MIN(taken) a,MAX(taken) b,COUNT(*) n FROM files WHERE kind='照片' AND locked='' AND taken IS NOT NULL AND date_source NOT LIKE '%推測%' GROUP BY folder"):
        f = os.path.basename(r["folder"].rstrip("\\/"))
        if any(n in f.lower() for n in names) or re.search(r"旅遊|旅行|之旅|遊記|自由行|環島", f):
            got[r["folder"]] = [dt.date.fromisoformat(r["a"][:10]), dt.date.fromisoformat(r["b"][:10]), r["n"]]
    if not got:
        return None
    rows = sorted(got.items(), key=lambda x: x[1][1], reverse=True)
    return f"照照片資料夾的名字和拍攝日期看，有 {len(rows)} 次：\n" + "\n".join(f"・{scrub(os.path.basename(f.rstrip(chr(92) + '/')))[0]}　{_span(ds[:2])}，{ds[2]:,} 張" for f, ds in rows[:20]) + (f"\n・還有 {len(rows) - 20} 次" if len(rows) > 20 else "") + "\n沒拍照、或資料夾名字看不出地點的，我就不知道。", []


def days(db, t, today):
    """「京都拍了幾天」「花蓮那次拍了幾張」。"""
    m = re.fullmatch(r"(?:小管家|請問)?[，, ]*(?:我們?)?(?:去)?(?P<w>[^，,。？?]{2,12}?)(?:那一?次|的照片)?(?:我們?)?(?:一共|總共)?(?:拍|玩|待|去)了?(?P<k>幾天|幾張|多少張|多久)(?:照片)?[？?。 ]*", t)
    if not m:
        return None
    a, b, say, s = _time(m["w"], today)
    ws = _keys(db, _SAID.sub(" ", s).strip(), ("照片",))
    if not ws:
        return None
    where, v = "kind='照片' AND taken IS NOT NULL", []
    for w in ws:
        c, x = _hit(w)
        where, v = f"{where} AND {c}", v + x
    rows = _rows(db, where + (f" AND substr({_WHEN},1,10) BETWEEN ? AND ?" if a else ""), (*v, a.isoformat(), b.isoformat()) if a else v)
    if not rows:
        return None
    by = {}
    for r in sorted(rows, key=_day):                      # 隔超過十天就是另外一次
        last = max(by, default=None)
        d = _day(r)
        key = last if last and (d - by[last][-1]).days <= 10 else d
        by.setdefault(key, []).append(d)
    line = lambda ds: f"{_span(ds)}，{len(set(ds))} 天有拍，共 {len(ds):,} 張"
    return (f"「{''.join(ws)}」" + (line(next(iter(by.values()))) if len(by) == 1 else f"有 {len(by)} 次：\n" + "\n".join("・" + line(x) for x in list(by.values())[-8:])) + "。" + ("\n這是照拍照的日子算的，沒拍照那天不算在裡面。" if m["k"] in ("幾天", "多久") else "")), [_card(rows)]


def where(db, t, today):
    """「房屋權狀在哪裡」：檔名對得上才接；鑰匙在哪裡這種不接。"""
    m = re.fullmatch(r"(?:小管家|請問|幫我找)?[，, ]*(?:我的?|那個|那份|那張|家裡的?)*(?P<w>[^，,。？?的]{2,14}?)(?:的?檔案|的?文件)?(?:是|被我)?(?:放|存|丟|收|跑)?(?:在|到)?(?:哪裡|哪邊|哪|什麼地方|哪個資料夾)(?:去)?(?:了|呢|啊)*[？?。 ]*", t)
    if not m or not _FILE.search(m["w"]) or re.search(r"買|辦|申請|領|看病|修|繳", m["w"]):
        return None
    w = m["w"]
    rows = _rows(db, "locked='' AND name LIKE ? ESCAPE '\\'", (like(w),), 30)
    if not rows:
        ws = _keys(db, w, ())
        if not ws:
            return None
        rows = _rows(db, "locked='' AND " + " AND ".join(["name LIKE ? ESCAPE '\\'"] * len(ws)), [like(x) for x in ws], 30)
    if not rows or len(rows) > 12:
        return None
    return ("找到了：" if len(rows) == 1 else f"名字對得上的有 {len(rows)} 個：") + "".join(f"\n・{scrub(r['name'])[0]}，在 {scrub(r['folder'])[0]}" for r in rows[:6]) + (f"\n・還有 {len(rows) - 6} 個，列在上面" if len(rows) > 6 else "") + "\n要打開的話，跟我說「打開」。", [_card(rows)]


def inside_folder(db, t, today):
    """「下載資料夾裡有什麼」。"""
    m = re.fullmatch(r"(?:小管家|請問|幫我看(?:一下)?|看一下)?[，, ]*(?:我的?|那個)?(?P<w>[^，,。？?的]{1,12}?)的?(?:這個|那個)?(?:資料夾|文件夾)(?:裡|裡面|裡頭)?(?:有|放|放了|有些|都放)+(?:什麼|哪些)(?:東西|檔案)?[？?。 ]*", t)
    if not m:
        return None
    alias = {"下載": ("下載", "downloads"), "桌面": ("桌面", "desktop"), "文件": ("文件", "documents"), "圖片": ("圖片", "pictures")}.get(m["w"], (m["w"].lower(),))
    fs = [r["folder"] for r in db.q("SELECT DISTINCT folder FROM files") if os.path.basename(r["folder"].rstrip("\\/")).lower() in alias]
    if not fs:
        return None
    out, rows = [], []
    for f in fs[:3]:
        x = [dict(r) for r in db.q("SELECT * FROM files WHERE folder=? OR substr(folder,1,?)=? ORDER BY size DESC", (f, len(f) + 1, f + ("\\" if "\\" in f else "/")))]
        rows += x
        ks = {}
        for r in x:
            ks[r["kind"]] = ks.get(r["kind"], 0) + 1
        out.append(f"「{scrub(f)[0]}」有 {len(x):,} 個檔案，{human(sum(r['size'] for r in x))}：" + "、".join(f"{k} {n:,}" for k, n in sorted(ks.items(), key=lambda y: -y[1])) + "。\n最大的是" + "、".join(f"{scrub(r['name'])[0]}（{human(r['size'])}）" for r in x[:3]) + "。")
    return "\n\n".join(out), [_card(rows)]


def fresh(db, t, today):
    """「上個月新增了什麼檔案」：看檔案的日期。"""
    if not re.search(r"(新增|多了|多出|新的|存了|改過|下載)(了)?(什麼|哪些|多少)?(檔案|東西|文件)?", t) or not re.search(r"檔案|東西|文件", t) or not re.search(r"什麼|哪些|多少|有沒有", t) or len(t) > 22:
        return None
    a, b, say, s = _time(t, today)
    if not a or re.sub(r"新增|多了|多出來?|新的|存了|改過|下載|什麼|哪些|多少|檔案|東西|文件|電腦|硬碟|裡面?|過|個", "", _SAID.sub("", s)).strip():
        return None
    lo, hi = dt.datetime.combine(a, dt.time()).timestamp(), dt.datetime.combine(b + dt.timedelta(days=1), dt.time()).timestamp()
    rows = [dict(r) for r in db.q("SELECT * FROM files WHERE locked='' AND mtime>=? AND mtime<? ORDER BY mtime DESC", (lo, hi))]
    if not rows:
        return f"{say}沒有新增或改過的檔案。這是上次掃描時的情形。", []
    by = {}
    for r in rows:
        by.setdefault(r["folder"], []).append(r)
    top = sorted(by.values(), key=lambda x: -len(x))
    return f"{say}新增或改過的有 {len(rows):,} 個：" + "".join(f"\n・「{_place(x[0])}」{len(x):,} 個，像是 {scrub(x[0]['name'])[0]}" for x in top[:6]) + (f"\n・還有 {len(by) - 6} 個資料夾" if len(by) > 6 else "") + "\n照檔案上的日期看的，從別的地方複製過來的會是舊日期，不會算在裡面。", [_card(rows)]


def full(db, t, today):
    """「硬碟快滿了怎麼辦」「哪些要先備份」：拿他自己硬碟的數字說。"""
    if re.search(r"(硬碟|空間|電腦|[c-z]槽).{0,6}(快滿|滿了|不夠|不足|沒空間)", t, re.I) and len(t) < 24:
        big = [dict(r) for r in db.q("SELECT * FROM files WHERE locked='' ORDER BY size DESC LIMIT 30")]
        if not big:
            return None
        dup = scan.duplicate_total(db)
        down = db.one("SELECT COUNT(*) n,SUM(size) b FROM files WHERE locked='' AND (folder LIKE '%下載%' OR folder LIKE '%Downloads%')")
        out = ["先從這幾樣看，照掃描過的算："]
        out += [f"重複的檔案：多出來 {dup['count']:,} 個，占 {human(dup['bytes'])}。跟我說「整理重複檔案」，我列計畫給你看"] if dup["count"] else []
        out += ["最大的幾個：" + "、".join(f"{scrub(r['name'])[0]}（{human(r['size'])}）" for r in big[:3]) + "。看過不要的，或搬到外接硬碟"]
        out += [f"下載資料夾：{down['n']:,} 個，{human(down['b'])}。裝過的安裝檔通常不用留"] if down and down["n"] else []
        out += ["資源回收筒：清空才會真的多出空間，清之前看一眼裡面有沒有要的"]
        return out[0] + "\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(out[1:], 1)) + "\n照片和文件刪掉以前，先確定別的硬碟也有一份。我沒有刪除的功能，刪要你自己動手。", [_card(big)]
    if re.search(r"(哪些|什麼).{0,10}(重要|要緊).{0,10}備份|(哪些|什麼).{0,8}(要|該|得)?先?備份|備份.{0,6}(哪些|什麼)(東西|檔案|資料|比較|最|重要|要緊|先)", t) and len(t) < 28:
        imp = db.q("SELECT important i,COUNT(*) n FROM files WHERE important<>'' AND locked='' GROUP BY i ORDER BY n DESC")
        pic = {r["kind"]: (r["n"], r["b"]) for r in db.q("SELECT kind,COUNT(*) n,SUM(size) b FROM files WHERE kind IN('照片','影片') AND locked='' GROUP BY kind")}
        if not imp and not pic:
            return None
        rows = [dict(r) for r in db.q("SELECT * FROM files WHERE important<>'' AND locked='' ORDER BY important,name LIMIT 200")]
        out = ["弄丟了就找不回來的先備份，照這個順序："]
        out += ["重要文件：" + "、".join(f"{r['i']} {r['n']:,} 個" for r in imp[:8])] if imp else []
        out += ["自己拍的：" + "、".join(f"{k} {n:,} 個（{human(b)}）" for k, (n, b) in pic.items())] if pic else []
        out += ["自己寫的文件和表格", "程式、電影、安裝檔不用備份，要用再裝、再下載就有"]
        return out[0] + "\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(out[1:], 1)) + "\n至少放兩顆不同的硬碟，其中一顆平常不要插著。複製完跟我說「核對備份」，我看有沒有漏。", [_card(rows)] if rows else []
    return None


def may_delete(db, t, last=()):
    """「那個電影可以刪嗎」：看有沒有另一份一模一樣的、是不是重要的，老實說；刪要他自己動手。"""
    m = re.fullmatch(r"(?:那|所以)?(?:這|那)?(?:個|份|張|部|支|些)?(?P<w>[^，,。？?]{0,14}?)(?:的?(?:檔案|東西))?(?:我)?(?:可以|能|可不可以|能不能|要不要)(?:刪|刪掉|刪除|丟掉|丟)(?:了|掉)?(?:嗎|呢)?[？?。 ]*", t)
    if not m:
        return None
    w = m["w"].strip("的 ")
    ids = [r["id"] for r in last if r.get("id")]
    rows = [dict(r) for i in ids if (r := db.one("SELECT * FROM files WHERE id=?", (i,)))]
    if w:
        rows = [r for r in rows if w.lower() in r["name"].lower()] or ([r for r in _rows(db, "name LIKE ? ESCAPE '\\'", (like(w),), 6)] if len(w) > 1 else [])
    if not 1 <= len(rows) <= 5:
        return None
    out = []
    for r in rows:
        twin = [dict(x) for x in db.q("SELECT * FROM files WHERE full=? AND full IS NOT NULL AND id<>? AND (hardlink IS NULL OR hardlink<>?) LIMIT 3", (r["full"], r["id"], r["hardlink"] or ""))] if r["full"] else []
        n = f"「{scrub(r['name'])[0]}」（{human(r['size'])}，在「{_place(r)}」）"
        if r["locked"]:
            out.append(f"{n}：不要刪，這是系統或程式的檔案。")
        elif twin:
            out.append(f"{n}：還有一份一模一樣的在「{_place(twin[0])}」，留一份就好，刪掉其中一份沒關係。")
        elif r["important"]:
            out.append(f"{n}：不要刪，這是重要文件（{r['important']}），我只看到這一份。")
        elif r["ext"] in (".exe", ".msi", ".iso") or "安裝" in r["kind"]:
            out.append(f"{n}：安裝檔，程式已經裝好的話通常不用留。")
        else:
            out.append(f"{n}：我只看到這一份，刪了就沒有了。先打開看一眼，" + ("自己拍的就留著，或先複製到別的硬碟。" if r["kind"] in ("照片", "影片") else "確定不要再刪。"))
    return "\n".join(out) + "\n我沒有刪除的功能，要刪你自己動手；刪掉會先到資源回收筒，發現刪錯還拿得回來。", [_card(rows)]


def hear(db, t, today=None, last=()):
    """（要說的話, 卡片）或 None。"""
    today = today or dt.date.today()
    if len(t) > 40 or not db.one("SELECT 1 FROM files LIMIT 1"):
        return None
    if got := may_delete(db, t.strip(), last):
        return got
    for f in (media, days, trips, where, inside_folder, fresh, full):
        if got := f(db, t.strip(), today):
            return got
    return None
