"""出門的事：機票、飯店文件裡的日期和時間，由程式排好；幾點要出門由程式算。不靠 AI：小模型會等好幾分鐘，還會說「沒有記錄」。
文件內容只當資料：只拿日期、時間和那一小句話，指示先拿掉。"""
from __future__ import annotations
import datetime as dt
import os
import re
from . import inside, remind
from .letters import no_orders
from .sensitive import scrub
from .think import nice

_DAY = re.compile(r"(?:((?:19|20)\d\d)\s*[年/.\-]\s*)(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?")
_TIME = re.compile(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)")
_KIND = re.compile(r"機票|航班|班機|起飛|登機|高鐵|車票|火車|船票|訂房|飯店|旅館|民宿|入住|退房|行程|check-?in", re.I)
_SKIP = re.compile(r"大概|這趟|那趟|這次|下次|公司|醫院|銀行|學校|哪裡|哪邊")


def rows(db, place, today=None) -> tuple[list, list]:
    """（[(日期, 時間, 事情, 檔名)…], 用到的檔案）。只看檔名或內容寫到那個地方、而且是交通或住宿的文件。"""
    today = today or dt.date.today()
    if not inside.ready(db) or len(place) < 2:
        return [], []
    out, files = [], {}
    for r in db.q("SELECT p.file,p.text FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 400", (inside._phrase(place),)) if inside._phrase(place) else []:
        files[r["file"]] = None
    for r in db.q("SELECT id,name FROM files WHERE locked='' AND kind='文件'"):
        if place.lower() in r["name"].lower():
            files[r["id"]] = None
    used = {}
    for i in files:
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (i,))
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY id", (i,))))[0]
        if not f or not _KIND.search(f["name"] + t):
            continue
        for line in t.splitlines():
            day = None
            for s in re.split(r"[，,；;。]", line):
                m, h = _DAY.search(s), _TIME.search(s)
                if m:
                    try:
                        day = dt.date(int(m[1]), int(m[2]), int(m[3]))
                    except ValueError:
                        continue
                if not day or not (m or h) or day < today:
                    continue
                rest, c = _DAY.sub(" ", s), None
                if not h and (c := remind.clock(rest)):          # 「入住 下午 3 點後」
                    h = ("", str(c[0]), f"{c[1]:02d}")
                    rest = re.sub(r"(凌晨|清晨|早上|上午|中午|下午|傍晚|晚上)\s*$", "", rest[:rest.find(c[2])]) + " " + rest[rest.find(c[2]) + len(c[2]):] if c[2] in rest else rest
                what = re.sub(r"\s+", " ", re.sub(r"(?<=到)\s*\d+\s*張|\s\d+\s*張\s*$", "", _TIME.sub(" ", rest, count=1))).strip(" ：:、")
                if m and h and (x := re.fullmatch(r"(入住|退房|check-?in|check-?out|報到|登機) (以前|以後|之前|之後|前|後)", what, re.I)):
                    what = f"{x[2]}{x[1]}"                   # 「15:00 以後入住」，不是「15:00 入住 以後」
                if len(what) < 2:
                    continue
                out.append((day, f"{int(h[1]):02d}:{h[2]}" if h else "", scrub(what)[0][:40], f["name"]))
                used[i] = dict(f)
    # 沒寫時間的排在那天最前面；一樣的只留一次
    return sorted(dict.fromkeys(out)), list(used.values())


def _card(files):
    return {"type": "files", "title": "這些文件裡寫的", "total": len(files), "bytes": sum(f["size"] for f in files), "rows": files}


def when(db, user, today=None):
    """「我們去大阪是哪幾天？飛機幾點？」"""
    m = re.search(r"去(?P<p>[\u4e00-\u9fffA-Za-z]{2,8}?)(?:玩|旅行|旅遊)?(?:的)?(?:飛機|班機|高鐵|機票)?(?:是|要)?(?:哪幾天|哪一?天|幾號|幾月幾號|什麼時候|幾點)", user)
    if not m or len(user) > 32 or _SKIP.search(m["p"]) or re.search(r"建議|適合|比較好|該|想去|天氣|幫我|提醒", user):
        return None
    got, files = rows(db, m["p"], today)
    if not got:
        return None
    a, b = got[0][0], got[-1][0]
    fly = [x for x in got if re.search(r"去程|回程|起飛|出發|入住|退房|到達|發車", x[2])]
    if fly:
        a, b = fly[0][0], fly[-1][0]
    head = f"{m['p']}是 {nice(a, today)}" + (f"到 {nice(b, today)}，總共 {(b - a).days + 1} 天" if b > a else "") + "："
    return head + "\n" + "\n".join(f"・{d.month} 月 {d.day} 日 {t + ' ' if t else ''}{w}" for d, t, w, _ in got) + "\n都是從文件裡抓的，出發前對一下原本的票。", [_card(files)]


def sheet(db, user, today=None):
    """「把大阪行程排成一張表」→（表格文字, 卡片）。"""
    m = re.search(r"(?:把|將|幫我(?:把|將)?)?(?:去)?(?P<p>[\u4e00-\u9fffA-Za-z]{2,8}?)(?:的)?(?:旅行|旅遊)?行程(?:表)?.{0,6}(?:排|做|整理|列)(?:成|出|一)|(?:排|做|整理|列)(?:成|出|一).{0,4}(?P<q>[\u4e00-\u9fffA-Za-z]{2,8}?)(?:的)?行程", user)
    p = re.sub(r"^(幫我|把|將|我們?|的|去)+", "", (m["p"] or m["q"])) if m else ""
    if len(p) < 2 or _SKIP.search(p):
        return None
    got, files = rows(db, p, today)
    if len(got) < 2:
        return None
    return "日期｜時間｜事情｜寫在哪份文件\n" + "\n".join(f"{d.year}/{d.month}/{d.day}（{'一二三四五六日'[d.weekday()]}）｜{t}｜{w}｜{n}" for d, t, w, n in got), [_card(files)]


_MONEY = r"(?:NT\$|NTD|新台幣|\$)?\s*(\d{1,3}(?:,\d{3})+|\d{3,7})\s*元"


def _total(t) -> set:
    """單子上的總價；只寫一晚多少的，晚數由入住、退房算。"""
    num = lambda x: int(x.replace(",", ""))
    got = {num(x) for x in re.findall(r"(?:票價合計|總價|總金額|總計|合計|房價合計)[^\d\n，,]{0,6}" + _MONEY, t)}
    if not got and len(one := set(re.findall(r"(?:一晚|每晚|房價)[^\d\n，,]{0,6}" + _MONEY, t))) == 1:
        io = [dt.date(int(y), int(m), int(d)) for w in ("入住", "退房") if (k := re.search(w + r"\D{0,6}" + _DAY.pattern, t)) for y, m, d in [k.groups()]]
        if len(io) == 2 and 0 < (io[1] - io[0]).days < 60:
            got = {num(one.pop()) * (io[1] - io[0]).days}
    return got


def owed(db, user):
    """「宜蘭的民宿錢付清了沒」「飯店還有多少沒付」：總價減掉訂金。有兩份對得上就不猜。"""
    m = re.search(r"(民宿|飯店|旅館|訂房|住宿|餐廳|訂位)", user)
    if not m or len(user) > 40 or not re.search(r"(付|繳)(清|完)|尾款|(沒|還要|還沒|還差).{0,4}(付|繳)|(付|繳)了(多少|沒|嗎)", user) or re.search(r"機票|車票|總共", user) or not inside.ready(db):
        return None
    hit = []
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["id"],))))[0]
        if re.search(r"訂房|入住|訂位|訂金", t) and re.search(m[1] if m[1] not in ("訂房", "住宿") else r"訂房|入住", f["name"] + t):
            hit.append((dict(f), t))
    stem = lambda f: re.sub(r"民宿|飯店|旅館|訂房|餐廳|訂位|確認單?|[^\u4e00-\u9fff]", "", os.path.splitext(f["name"])[0])
    if near := [x for x in hit if len(stem(x[0])) > 1 and stem(x[0]) in user]:
        hit = near
    if len(hit) != 1 or len(tot := _total(hit[0][1])) != 1:
        return None
    (f, t), n = hit[0], tot.pop()
    paid = [int(v.replace(",", "")) for v in re.findall(r"(?:已付|已繳|已刷)[^\d\n，,]{0,6}" + _MONEY, t)]
    if re.search(r"(已|全額)付清", t) or len(paid) == 1 and paid[0] >= n:
        say = f"付清了，總共 {n:,} 元。"
    elif len(paid) == 1:
        say = f"還沒付清。總共 {n:,} 元，已經付了 {paid[0]:,} 元，還差 {n - paid[0]:,} 元。"
    else:
        say = f"單子上寫總共 {n:,} 元，沒有寫付了多少。"
    return say + f"\n這是照「{f['name']}」寫的；之後如果又付過，單子上看不出來。", [_card([f])]


def cost(db, user, today=None):
    """「這趟機票加飯店總共多少？還要付飯店多少？」：各一份、各有一個總價時由程式加。有好幾份就不猜是哪一趟。"""
    today = today or dt.date.today()
    if len(user) > 40 or not re.search(r"(機票|車票).{0,3}(加|跟|和|與|、).{0,3}(飯店|旅館|民宿|住宿)|(飯店|旅館|民宿|住宿).{0,3}(加|跟|和|與|、).{0,3}(機票|車票)|這(一)?趟", user) or not re.search(r"(總共|一共|加起來|合計).{0,6}(多少|幾)", user) or not inside.ready(db):
        return None
    kinds = {"票": (r"機票|車票", []), "住": (r"訂房|飯店|旅館|民宿", [])}
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 12", (f["id"],))))[0]
        days = []
        for y, m, d in _DAY.findall(t):
            try:
                days.append(dt.date(int(y), int(m), int(d)))
            except ValueError:
                pass
        if not days or max(days) < today:
            continue
        for k, (pat, hits) in kinds.items():
            if re.search(pat, f["name"]) or re.search(pat, t[:60]):
                hits.append((dict(f), t))
                break
    a, b = kinds["票"][1], kinds["住"][1]
    if len(a) != 1 or len(b) != 1:
        return None
    num = lambda x: int(x.replace(",", ""))
    ta, tb = _total(a[0][1]), _total(b[0][1])
    if len(ta) != 1 or len(tb) != 1:
        return None
    x, y = ta.pop(), tb.pop()
    paid = [num(v) for v in re.findall(r"(?:已付|已繳|已刷)[^\d\n，,]{0,6}" + _MONEY, b[0][1])]
    say = f"{'車票' if re.search('車票|高鐵|台鐵', a[0][0]['name'] + a[0][1][:60]) else '機票'} {x:,} 元，加住宿 {y:,} 元，總共 {x + y:,} 元。"
    if len(paid) == 1 and paid[0] <= y:
        say += f"\n住宿已經付了 {paid[0]:,} 元，還要付 {y - paid[0]:,} 元。" if paid[0] < y else "\n住宿已經付清了。"
    return say + f"\n是從「{a[0][0]['name']}」和「{b[0][0]['name']}」看到的，" + ("吃飯和當地的花費沒有算在裡面。" if "這" in user else "刷卡手續費和當地的稅沒有算在裡面。"), [_card([a[0][0], b[0][0]])]


_JAPAN = re.compile(r"日本|大阪|東京|京都|沖繩|北海道|九州|福岡|名古屋|札幌|關西|成田|羽田")


def passports(db, user, today=None):
    """「我跟太太的護照出國都還能用嗎」：到期日和回來那天由程式比。模型會叫人趕快換，下一句又說不用。"""
    from . import expiry
    today = today or dt.date.today()
    if len(user) > 40 or "護照" not in user or not re.search(r"能用|可以用|能不能用|過期|有效|有沒有問題|夠不夠|要不要換|需要換|該換|要換", user) or re.search(r"什麼時候|哪天|怎麼|哪裡|提醒", user):
        return None
    got = {}
    for x in expiry.found(db, today):                        # 同一本有好幾個日期就看最晚的
        if "護照" in x["name"] + x["top"]:
            got[x["file"]["id"]] = x
    if not got:
        return None
    back, place, files = None, "", []
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 12", (f["id"],))))[0]
        if not re.search(r"機票|航班|登機", f["name"] + t[:60]):
            continue
        days = [dt.date(*map(int, x)) for x in _DAY.findall(t) if _ok(x)]
        if days and max(days) >= today:
            files.append((dict(f), max(days), t))
    if len(files) == 1:                                      # 只有一趟才知道他說的是哪一趟
        back, place = files[0][1], files[0][0]["name"] + files[0][2]
    go = None if back else _going(user, today)
    out, bad, short, old = [], 0, 0, 0
    for x in sorted(got.values(), key=lambda x: x["day"]):
        if x["day"] < today:
            w, old = "已經過期，不能用。如果是換掉的舊護照，就不用管它", old + 1
        elif back and x["day"] < back:
            w, bad = f"你 {back.month} 月 {back.day} 日才回來，那時已經過期，要先換", bad + 1
        elif go and x["day"] <= go[1]:
            w, bad = f"你 {go[0].month} 月要去，" + ("那時已經過期" if x["day"] <= go[0] else "那個月中間就過期") + "，要先換", bad + 1
        elif go:
            w = f"{go[0].month} 月去還有效"
            if (x["day"] - go[1]).days < 183:
                w, short = w + "，但是剩不到半年", short + 1
        else:
            w = f"回來那天（{back.month} 月 {back.day} 日）還有效" if back else "還有效"
            if (x["day"] - (back or today)).days < 183:
                w, short = w + "，但是剩不到半年", short + 1
        out.append(f"・{x['name']}：到 {x['day'].year} 年 {x['day'].month} 月 {x['day'].day} 日，{w}")
    japan = bool(_JAPAN.search(user + place))
    head = "有護照不能用，要先去換。" if bad or old == len(got) else "有一本已經過期，先看是不是換掉的舊護照；其他的看下面。" if old else ("去日本都可以用。" if japan else "都還有效，不過有的剩不到半年，要看去哪一國。" if short else "都可以用。")
    if len(got) == 1:
        head = head.replace("都可以", "可以").replace("都還", "還").replace("有的", "")
    say = head + "\n" + "\n".join(out)
    if short:
        say += "\n" + ("日本沒有規定護照要剩半年，在有效期內回來就可以。" if japan and not bad and not old else "") + "很多別的國家要求剩半年以上，下次出國前記得先換。"
    if bad:
        say += "\n現在就可以去換：帶舊護照、身分證、最近半年內拍的照片兩張，到外交部領事事務局或中南東部辦事處，大約要兩個禮拜。換好再買機票，機票上要用新的護照號碼。"
    say += "\n我是離線的，規定可能會改，出發前問一下航空公司或看外交部領事事務局的網站。"
    return say, [_card([x["file"] for x in got.values()] + ([files[0][0]] if len(files) == 1 else []))]


def dearer(db, user, before=""):
    """「上次去韓國花多少？」「跟日本那次比哪次貴？」：兩趟各找單子、各加起來；一趟只有機票、一趟只有住宿，就老實說不能比。"""
    from .words import PLACES
    if len(user) > 40 or not re.search(r"比", user) or not re.search(r"貴|便宜|花(得|的)?(比較)?(多|少)|省|差多少", user) or not re.search(r"次|趟|那回|旅行|旅遊|玩", user) or not inside.ready(db):
        return None
    ps = list(dict.fromkeys(p for p in PLACES if p in user)) or []
    ps += [p for p in PLACES if p in before and p not in ps and not any(p in PLACES[q].split() or q in PLACES[p].split() for q in ps)][:max(0, 2 - len(ps))]
    if len(ps) != 2:
        return None
    got, files = {p: {} for p in ps}, []
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["id"],))))[0]
        k = next((k for k, pat in (("機票車票", r"機票|車票|航班|船票"), ("住宿", r"住宿|訂房|飯店|旅館|民宿|入住")) if re.search(pat, f["name"]) or re.search(pat, t[:80])), "")
        where = [p for p in ps if any(w in f["path"] + t for w in (p, *PLACES[p].split()))]
        money = _total(t) or {int(x.replace(",", "")) for x in re.findall(_MONEY, t)}
        if k and len(where) == 1 and len(money) == 1 and _DAY.search(t):
            y = _DAY.search(t)[1]
            got[where[0]].setdefault(k, []).append((money.pop(), y, re.search(r"([兩二三四五六\d])\s*(個?人|位|張)", t)))
            files.append(dict(f))
    if not any(got.values()):
        return None
    out = []
    for p in ps:
        g = got[p]
        out.append(f"・{p}：" + ("、".join(f"{k} {sum(x[0] for x in v):,} 元" + (f"（{v[0][2][0]}）" if v[0][2] else "") for k, v in g.items()) + f"（{next(iter(g.values()))[0][1]} 年）" if g else "電腦裡沒有找到花多少錢的單子"))
    a, b = (got[p] for p in ps)
    same = [k for k in a if k in b]
    if a and set(a) == set(b):
        x, y = (sum(v[0] for vs in g.values() for v in vs) for g in (a, b))
        head = f"{ps[0] if x > y else ps[1]}那次比較貴，多 {abs(x - y):,} 元。" if x != y else "兩次花的一樣多。"
    elif same:
        x, y = (sum(v[0] for v in g[same[0]]) for g in (a, b))
        head = f"只有{same[0]}兩次都有單子：{ps[0] if x > y else ps[1]}那次比較貴，多 {abs(x - y):,} 元。"
    else:
        head = "沒辦法直接比，兩次留下來的單子不一樣。"
    return head + "\n" + "\n".join(out) + "\n吃飯、買東西的錢單子上沒有，沒算進去。" + ("" if a and set(a) == set(b) else "你如果記得另外那幾筆大概多少，跟我說，我幫你加。"), [_card(files)] if files else []


def _going(user, today):
    """「六月想去日本」→（那個月第一天, 最後一天）。沒說就是 None。"""
    from .think import _cn
    m = re.search(r"(明年|後年)?\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*月(?!前|以前)", user)
    n = int(_cn(m[2]) or 0) if m else 0
    if not 1 <= n <= 12 or not re.search(r"去|出發|出國|玩|飛|到", user):
        return None
    y = today.year + ({"明年": 1, "後年": 2}[m[1]] if m[1] else 1 if n < today.month else 0)
    return dt.date(y, n, 1), dt.date(y + n // 12, n % 12 + 1, 1) - dt.timedelta(days=1)


def _ok(x) -> bool:
    try:
        dt.date(*map(int, x))
        return True
    except ValueError:
        return False


def _clock(s):
    m = re.search(r"(早上|上午|凌晨|清晨|中午|下午|晚上)?\s*([01]?\d|2[0-3]|十[一二]?|[一二兩三四五六七八九])\s*(?:[點:：])\s*(半|[0-5]\d|[一二三四五]?十[一二三四五六七八九]?)?", s)
    if not m:
        return None
    cn = lambda x: int(x) if x.isdigit() else sum(({"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}.get(a or "一", 0) * 10 + ({"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}.get(b, 0))) for a, b in re.findall(r"(.?)十(.?)", x)) or {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}[x]
    h, n = cn(m[2]), 30 if m[3] == "半" else cn(m[3]) if m[3] else 0
    return dt.time(h + 12 if m[1] in ("下午", "晚上") and h < 12 else h, n) if h < 24 and n < 60 else None


def leave(user):
    """「早上八點半的飛機，我幾點要出門？從台北去」：往回推，把每一段都講出來，他自己可以調。"""
    if not re.search(r"飛機|班機|航班", user) or not re.search(r"幾點.{0,4}(出門|出發|起床|到機場|去機場)", user) or len(user) > 45:
        return None
    at = _clock(re.sub(r"幾點", "", user))
    if not at:
        return None
    home = bool(re.search(r"國內|馬公|澎湖|金門|馬祖|台東|臺東|花蓮|蘭嶼|綠島|松山飛|飛高雄|飛台中", user))
    base = dt.datetime.combine(dt.date(2000, 1, 2), at)
    there = base - dt.timedelta(minutes=60 if home else 180)
    near = re.search(r"從\s*(台北|臺北|新北|桃園|新竹|台中|臺中|彰化|嘉義|台南|臺南|高雄|宜蘭|基隆)", user)
    road = {"桃園": 40, "台北": 60, "臺北": 60, "新北": 60, "基隆": 75, "新竹": 60, "宜蘭": 100, "台中": 130, "臺中": 130, "彰化": 150}.get(near[1] if near else "", 0)
    say = lambda x: ("凌晨" if x.hour < 5 else "早上" if x.hour < 12 else "下午" if x.hour < 18 else "晚上") + f" {x.hour if x.hour <= 12 else x.hour - 12} 點" + (f" {x.minute} 分" if x.minute else "") + ("（前一天）" if x.day < base.day else "")
    out = [f"{'國內' if home else '國際'}線抓起飛前 {1 if home else 3} 小時到機場：{say(there)}。"]
    if road and not home:
        go = there - dt.timedelta(minutes=road + 20)
        go -= dt.timedelta(minutes=go.minute % 10)
        out.insert(0, f"大約{say(go)}要出門。")
        out.append(f"從{near[1]}到桃園機場，車程抓 {road} 分鐘，再多留 20 分鐘。這是照平常不塞車估的；不是從桃園飛，就要另外算。")
        if go.hour < 6 and go.day == base.day:
            out.append("那個時間捷運還沒開或班次很少，前一天先約好車，或住機場附近一晚。")
    else:
        out.append("再往前推家裡到機場的時間，多留半小時。跟我說你從哪裡出發，我可以抓得更準。" if not road else "再往前推家裡到機場的時間，多留半小時。")
    out.append("報到和行李截止的時間每家航空公司不一樣，出發前看一下機票上寫的。")
    return "\n".join(out)


def rise(user, before=()) -> str:
    """「那天幾點要起床？我家到車站四十分鐘」：要到的時間他說了，或剛剛才說過（before 新的在前），往回減。26B 只減了車程，起床沒說。"""
    from .think import _cn
    if len(user) > 50 or re.search(r"飛機|班機|航班", user) or not (q := re.search(r"幾點.{0,5}(起床|起來|出門|出發)", user)):
        return ""
    h = re.search(r"(\d+|[一二兩三四五六七八九十]+)\s*個?(半)?(?:小時|鐘頭)", user)
    n = re.search(r"(\d+|[一二三四五六七八九十]+)\s*分鐘?", re.sub(r"[點:：]\s*(\d+|[一二三四五六七八九十]+)\s*分", "", user))
    num = lambda x: int(_cn(x.replace("兩", "二")) or 0)
    half = not h and re.search(r"半個?(小時|鐘頭)", user)
    road = (num(h[1]) * 60 + 30 * bool(h[2]) if h else 30 if half else 0) + (num(n[1]) if n else 0)
    if not 1 <= road <= 300:
        return ""
    at = _clock(re.sub(r"幾點", "", user))
    if at and 1 <= at.hour <= 5 and not re.search(r"早上|上午|凌晨|清晨|半夜|起", user):          # 「三點二十到高鐵站」是下午
        at = at.replace(hour=at.hour + 12)
    for a in () if at else before[:3]:
        line = next((x for x in a.splitlines() if re.search(r"集合|看診|開會|上課|報到|門診|開始|聚餐|開車|發車|要到", x)), "")
        if line and (at := _clock(line)):
            break
    if not at:
        return ""
    base = dt.datetime.combine(dt.date(2000, 1, 2), at)
    go = base - dt.timedelta(minutes=road + 10)
    up = go - dt.timedelta(minutes=50)
    say = lambda x: ("凌晨" if x.hour < 5 else "早上" if x.hour < 11 else "中午" if x.hour < 13 else "下午" if x.hour < 18 else "晚上") + f" {x.hour if x.hour <= 12 else x.hour - 12} 點" + (f" {x.minute} 分" if x.minute else "")
    return (f"{say(up)}起床，{say(go)}出門。" if re.search(r"起", q[1]) else f"{say(go)}出門。") + f"\n{say(base)}要到，路上 {road} 分鐘，多留 10 分鐘" + ("，出門前抓 50 分鐘梳洗、吃早餐。你平常比較快或比較慢，自己加減一下。" if re.search(r"起", q[1]) else "。") + ("\n要叫你的話，手機鬧鐘也設一個，不要只靠我。" if up.hour < 7 and re.search(r"起", q[1]) else "")


def gap(db, user, today=None) -> str:
    """「到了宜蘭離可以入住還有多久」「退房到上車中間幾個小時」：兩個時間由程式減。"""
    today = today or dt.date.today()
    if len(user) > 60 or not re.search(r"多久|幾個?(小時|鐘頭)|多少時間", user):
        return ""
    part = next(s for s in re.split(r"[？?。]", user) if re.search(r"多久|幾個?(小時|鐘頭)|多少時間", s))
    kinds = {"入住": r"入住", "退房": r"退房", "上車": r"上車|開車|發車|搭車|坐車|火車|高鐵|回程", "起飛": r"起飛|飛機|登機|班機", "到": r"到了|抵達|下車|下飛機|到達"}
    said = sorted((m.start(), k) for k, rx in kinds.items() if (m := re.search(rx, part)))
    if len(said) != 2 or not inside.ready(db):
        return ""
    got, files = [], {}
    for r in db.q("SELECT p.file,p.text FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 400", (" OR ".join(inside._phrase(w) for w in ("入住", "退房", "車票", "機票", "起飛")),)):
        files[r["file"]] = r["text"]
    for t in files.values():
        day = None
        for line in no_orders(t)[0].splitlines():
            for s in re.split(r"[，,；;。]", line):
                if m := _DAY.search(s):
                    try:
                        day = dt.date(int(m[1]), int(m[2]), int(m[3]))
                    except ValueError:
                        day = None
                rest = _DAY.sub(" ", s)
                if day and day >= today and (c := remind.clock(rest)):
                    w = "入住" if "入住" in s else "退房" if "退房" in s else "起飛" if "起飛" in s else "到" if re.search(r"到\s*(\d+\s*張)?\s*$|抵達|到達", rest) else "上車" if re.search(r"開\s*(\d+\s*張)?\s*$|發車|出發", rest) else ""
                    if w:
                        got.append((dt.datetime.combine(day, dt.time(c[0], c[1])), w))
    got = sorted(set(got))
    if sum(w == "入住" for _, w in got) != 1:                 # 有兩趟以上就不猜
        return ""
    a, b = said[0][1], said[1][1]
    for t0, w0 in got:
        if w0 == a and (nxt := next((t for t, w in got if w == b and t0 < t < t0 + dt.timedelta(hours=18)), None)):
            n = int((nxt - t0).total_seconds() // 60)
            say = lambda k, t: {"到": "到站是", "入住": "可以入住是", "退房": "最晚退房是", "上車": "車子開是", "起飛": "飛機起飛是"}[k] + remind._say(t.time())
            return f"{nice(t0.date(), today)}，{say(a, t0)}，{say(b, nxt)}，中間有 " + (f"{n // 60} 個小時" if n >= 60 else "") + (f" {n % 60} 分鐘" if n % 60 else "") + "。"
    return ""
