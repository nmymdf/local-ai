"""匯入 .ics 行事曆檔（Google、Outlook、手機都能匯出這種檔）。只讀那個檔案、只加到行事曆，不上網、不訂閱。
檔案是別人給的資料：裡面的文字只當成標題，不會照著做任何事。"""
from __future__ import annotations
import calendar
import datetime as dt
import os
import re
from .letters import no_orders
from .sensitive import scrub

MOST, BIG = 5000, 20 << 20            # 一次最多幾件、檔案最大多少
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_ASK = re.compile(r"^\s*(小管家)?[，, ]*(請|麻煩)?(你)?(幫我|替我)?\s*(把|將)?\s*(?P<a>.*?)\s*(匯入|導入|加進|加到|放進)(到)?\s*(?P<b>.*?)[。！! ]*$")
_BACK = re.compile(r"^\s*(小管家)?[，, ]*(請)?(幫我)?(把)?(剛才|剛剛|上次)匯入的?(行事曆|行程|東西|那些)?(都|全部)?(拿掉|取消|刪掉|刪除|不要了?|復原|清掉)[。！! ]*$|^\s*(取消|復原|拿掉|刪掉)(剛才|剛剛|上次)的?匯入[。！! ]*$")


def _text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp950"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def _when(params, v):
    """(日期, "HH:MM" 或 "")；時區換成這台電腦的時間。"""
    if not (m := re.fullmatch(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)?(Z)?)?", v.strip())):
        raise ValueError(v)
    day = dt.date(int(m[1]), int(m[2]), int(m[3]))
    if m[4] is None:
        return day, ""
    t = dt.datetime.combine(day, dt.time(int(m[4]), int(m[5])))
    if m[7]:
        t = t.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
    elif z := params.get("TZID", "").strip('"'):
        try:
            from zoneinfo import ZoneInfo
            t = t.replace(tzinfo=ZoneInfo(z)).astimezone().replace(tzinfo=None)
        except Exception:                                    # 認不得的時區名稱：照寫的時間記
            pass
    return t.date(), t.strftime("%H:%M")


def _add_months(d, n):
    y, m = d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1
    return dt.date(y, m, d.day) if d.day <= calendar.monthrange(y, m)[1] else None


def _repeat(day, rule, skip, today):
    """(重複的寫法, [日期])。行事曆會的重複（每天、每週……）直接用；其他的展開成一次一次，最多到一年後。看不懂就回傳 None。"""
    r = dict(x.split("=", 1) for x in rule.upper().split(";") if "=" in x)
    f, by = r.get("FREQ"), [x for x in r.get("BYDAY", "").split(",") if x]
    step = int(r.get("INTERVAL") or 1)
    if f not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or step < 1 or any(k in r for k in ("BYSETPOS", "BYWEEKNO", "BYYEARDAY", "BYHOUR")) or any(x not in DAYS for x in by) or by and f in ("MONTHLY", "YEARLY"):
        return None
    if r.get("BYMONTHDAY", str(day.day)) != str(day.day) or r.get("BYMONTH", str(day.month)) != str(day.month) and f == "YEARLY" or f in ("DAILY", "WEEKLY") and "BYMONTH" in r:
        return None
    work = sorted(by) == sorted(DAYS[:5])
    if step == 1 and not skip and "UNTIL" not in r and "COUNT" not in r:
        if f == "DAILY" and not by:
            return "day", [day]
        if work and f in ("DAILY", "WEEKLY"):
            return "work", [day]
        if f == "WEEKLY" and (not by or by == [DAYS[day.weekday()]]):
            return "week", [day]
        if f in ("MONTHLY", "YEARLY"):
            return {"MONTHLY": "month", "YEARLY": "year"}[f], [day]
    end = today + dt.timedelta(days=366)
    if u := re.match(r"\d{8}", r.get("UNTIL", "")):
        end = min(end, dt.datetime.strptime(u[0], "%Y%m%d").date())
    left, out, i = int(r.get("COUNT") or 10 ** 6), [], 0
    want = {DAYS.index(x) for x in by} or ({day.weekday()} if f == "WEEKLY" else set(range(7)))
    mon = day - dt.timedelta(days=day.weekday())
    while i < 20000 and left > 0:
        if f in ("MONTHLY", "YEARLY"):
            d = _add_months(day, i * step * (12 if f == "YEARLY" else 1))
        else:
            d = day + dt.timedelta(days=i)
        i += 1
        if d is None:
            continue
        if d > end:
            break
        if f == "DAILY" and ((d - day).days % step or d.weekday() not in want) or f == "WEEKLY" and (d.weekday() not in want or ((d - mon).days // 7) % step):
            continue
        left -= 1
        if d not in skip:
            out.append(d)
    return "", out


def parse(text, today=None) -> tuple[list[dict], dict]:
    """（[{day,time,title,every}], {"壞掉": n, "看不懂重複": n, "取消": n}）"""
    today = today or dt.date.today()
    lines, out, odd = [], [], {"壞掉": 0, "看不懂重複": 0, "取消": 0}
    for s in re.split(r"\r\n|\n|\r", text):                  # 太長的行會折行，下一行開頭是空白
        if s[:1] in (" ", "\t") and lines:
            lines[-1] += s[1:]
        else:
            lines.append(s)
    ev, deep = None, 0
    for s in lines:
        u = s.strip().upper()
        if u == "BEGIN:VEVENT":
            ev, deep = {"skip": []}, 0
        elif ev is None:
            continue
        elif u.startswith("BEGIN:"):                          # 裡面的鬧鐘（VALARM）也有自己的欄位，不要混進來
            deep += 1
        elif u == "END:VEVENT":
            try:
                if ev.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
                    odd["取消"] += 1
                else:
                    day, tm = _when(*ev["DTSTART"])
                    raw = re.sub(r"\\([nN,;\\])", lambda m: " " if m[1] in "nN" else m[1], ev.get("SUMMARY", ({}, ""))[1])
                    title = scrub(re.sub(r"\s+", " ", no_orders(raw)[0]).strip())[0][:60] or "（沒有寫名稱）"
                    every, days = "", [day]
                    if "RRULE" in ev:
                        got = _repeat(day, ev["RRULE"][1], {_when(p, x)[0] for p, v in ev["skip"] for x in v.split(",")}, today)
                        if got:
                            every, days = got
                        else:
                            odd["看不懂重複"] += 1
                    out += [{"day": d.isoformat(), "time": tm, "title": title, "every": every} for d in days]
            except (KeyError, ValueError, OverflowError):
                odd["壞掉"] += 1
            ev = None
        elif u.startswith("END:"):
            deep -= 1
        elif not deep and (m := re.match(r"([A-Za-z\-]+)((?:;[^:;=]+=(?:\"[^\"]*\"|[^:;]*))*):(.*)$", s)):
            k, params = m[1].upper(), {a.upper(): b for a, b in re.findall(r";([^=;]+)=(\"[^\"]*\"|[^;:]*)", m[2])}
            if k == "EXDATE":
                ev["skip"].append((params, m[3]))
            elif k not in ev:
                ev[k] = (params, m[3])
    return out, odd


def load(db, path, now=None) -> tuple[list[int], int, int, dict]:
    """（新加的編號, 本來就有的, 太久以前的, 狀況）。一年以前、不重複的不加，免得把行事曆塞滿。"""
    now = now or dt.datetime.now()
    if os.path.getsize(path) > BIG:
        raise ValueError("這個檔案太大了")
    with open(path, "rb") as f:
        text = _text(f.read())
    if "BEGIN:VCALENDAR" not in text.upper():
        raise ValueError("這不像行事曆檔")
    rows, odd = parse(text, now.date())
    limit, new, had, old = (now.date() - dt.timedelta(days=365)).isoformat(), [], 0, 0
    name = os.path.basename(path)
    for r in rows:
        if not r["every"] and r["day"] < limit:
            old += 1
        elif db.one("SELECT 1 FROM events WHERE day=? AND time=? AND title=? AND every=?", (r["day"], r["time"], r["title"], r["every"])):
            had += 1
        elif len(new) < MOST:
            new.append(db.run("INSERT INTO events(day,time,title,note,every,made) VALUES(?,?,?,?,?,?)", (r["day"], r["time"], r["title"], f"從「{name[:40]}」匯入", r["every"], now.strftime("%Y-%m-%d %H:%M"))).lastrowid)
        else:
            odd["太多"] = odd.get("太多", 0) + 1
    return new, had, old, odd


def hear(db, user, now=None) -> tuple[str, list] | None:
    """「把 行程.ics 匯入行事曆」「匯入行事曆」「把剛才匯入的拿掉」。不是在說這件事就回傳 None。"""
    if _BACK.match(user):
        ids = [int(x) for x in db.get("ics_last").split(",") if x]
        if not ids:
            return "最近沒有匯入過行事曆檔。", []
        n = sum(db.run("DELETE FROM events WHERE id=? AND note LIKE '從「%」匯入'", (i,)).rowcount for i in ids)
        db.set("ics_last", "")
        return f"好，剛才匯入的 {n} 件都從行事曆拿掉了。原本的檔案沒有動。", []
    m = _ASK.match(user)
    if not m or len(user) > 200 or re.search(r"怎麼|如何|什麼|為何|可不可以|能不能|不要|別|[嗎？?]", user) or not re.search(r"\.ics|行事曆|日曆", user, re.I) or not re.search(r"\.ics|匯入|導入", user, re.I):
        return None
    path = re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\n\"<>|?*]*?\.ics|(?<![\w/])/[^\n\"<>|?*]*?\.ics", user, re.I)
    if path:                                                 # 他自己指名的 .ics，只讀不動
        found = [path[0]] if os.path.isfile(path[0]) else []
    else:
        rows = [r for r in db.q("SELECT path,name FROM files WHERE ext='.ics' AND locked='' ORDER BY mtime DESC") if os.path.isfile(r["path"])]
        name = re.search(r"([^\s「」『』，,\\/]+)\.ics", user, re.I)
        found = [r["path"] for r in rows if not name or inside_name(name[1], r["name"])]
    if not found:
        return "我找不到這個行事曆檔（.ics）。先在 Google 日曆或 Outlook 匯出，存到電腦裡，再到「我的硬碟」重新看一次那個資料夾，或直接告訴我完整的位置。", []
    if len(found) > 1:
        return f"電腦裡有 {len(found)} 個行事曆檔，你要匯入哪一個？跟我說檔名：\n" + "\n".join("・" + scrub(os.path.basename(p))[0] for p in found[:8]), []
    p = found[0]
    show = scrub(os.path.basename(p))[0]
    try:
        new, had, old, odd = load(db, p, now)
    except (OSError, ValueError) as e:
        return f"「{show}」沒有匯入：{e if isinstance(e, ValueError) else '讀不到這個檔案'}。", []
    say = [f"從「{show}」加了 {len(new):,} 件到行事曆。" if new else f"「{show}」裡沒有新的事情可以加。"]
    if had:
        say.append(f"有 {had:,} 件本來就有，沒有重複加。")
    if old:
        say.append(f"有 {old:,} 件是一年以前的，沒有加。")
    if odd["看不懂重複"]:
        say.append(f"有 {odd['看不懂重複']} 件的重複方式比較特別，我只記了第一次，請自己看一下。")
    if odd["壞掉"]:
        say.append(f"有 {odd['壞掉']} 件的日期讀不懂，沒有加。")
    if odd.get("太多"):
        say.append(f"一次最多加 {MOST:,} 件，還有 {odd['太多']:,} 件沒有加。")
    if not new:
        return "\n".join(say), []
    db.set("ics_last", ",".join(map(str, new)))
    say.append("這些只是記在行事曆，沒有設提醒。加錯的話，跟我說「把剛才匯入的拿掉」。")
    rows = [dict(r) for i in new[:400] if (r := db.one("SELECT * FROM events WHERE id=?", (i,)))]
    today = (now or dt.datetime.now()).date().isoformat()
    rows = sorted([r for r in rows if r["every"] or r["day"] >= today] or rows, key=lambda r: (r["day"], r["time"]))[:8]
    return "\n".join(say), [{"type": "events", "rows": rows, "added": True}]


def inside_name(said, name) -> bool:
    a, b = said.lower(), os.path.splitext(name)[0].lower()
    return a == b or a.endswith(b) or b in a
