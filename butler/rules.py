"""沒有 AI 模型時的基本對話：用關鍵字判斷，聽不懂就老實說。"""
from __future__ import annotations
import datetime as dt
import re
from .tools import human

_KIND = [("截圖", "截圖"), ("相片|照片|圖片", "照片"), ("影片|錄影", "影片"), ("音樂|歌", "音樂"), ("pdf", "PDF"), ("excel|試算表", "試算表"),
         ("簡報|ppt", "簡報"), ("word|文件", "文件"), ("壓縮檔|zip", "壓縮檔"), ("信件|信箱|email|郵件", "信件")]
_STOP = re.compile(r"(請|幫我|幫忙|我要|我想|可以|找一下|找出|找|搜尋|查|在哪裡|在哪|哪裡|有沒有|有哪些|有多少|多少|幾張|幾個|所有|全部|那些|的|了|嗎|呢|吧|一下|"
                   r"去年|今年|前年|\d{4}\s*年?|\d{1,2}\s*月|民國|張|個|拍|時候|去|把|給我看|看看|看)")


def _year(t):
    now = dt.date.today().year
    for w, n in (("前年", 2), ("去年", 1), ("今年", 0)):
        if w in t:
            return now - n
    m = re.search(r"(19\d\d|20\d\d)", t)
    return int(m[1]) if m else None


def _day(t):
    today = dt.date.today()
    for w, n in (("大後天", 3), ("後天", 2), ("明天", 1), ("今天", 0)):
        if w in t:
            return today + dt.timedelta(days=n), w
    m = re.search(r"(下下|下|這)?(?:週|周|星期|禮拜)([一二三四五六日天])", t)
    if m:
        wk = {"下": 1, "下下": 2}.get(m[1], 0)
        d = today - dt.timedelta(days=today.weekday()) + dt.timedelta(days=7 * wk + "一二三四五六日".index(m[2].replace("天", "日")))
        return (d if d >= today or m[1] else d + dt.timedelta(days=7)), m[0]
    m = re.search(r"(?:(\d{4})[年/-])?(\d{1,2})[月/-](\d{1,2})[日號]?", t)
    if m:
        try:
            d = dt.date(int(m[1] or today.year), int(m[2]), int(m[3]))
        except ValueError:
            return None, ""
        return (d.replace(year=d.year + 1) if d < today and not m[1] else d), m[0]
    return None, ""


_NUM = {c: i for i, c in enumerate("零一二三四五六七八九十")} | {"十一": 11, "十二": 12, "兩": 2}


def _time(t):
    m = re.search(r"(早上|上午|中午|下午|晚上|凌晨)?\s*(\d{1,2}|十[一二]?|[一二兩三四五六七八九])\s*(?:點|:|：)\s*(半|\d{1,2})?分?", t)
    if not m:
        return "", ""
    h = int(m[2]) if m[2].isdigit() else _NUM[m[2]]
    if m[1] in ("下午", "晚上") and h < 12 or m[1] == "中午" and h < 3:
        h += 12
    mi = 30 if m[3] == "半" else int(m[3] or 0)
    return (f"{h:02d}:{mi:02d}", m[0]) if h < 24 and mi < 60 else ("", "")


def answer(tools, text, on_card, on_text):
    def use(name, **a):
        res, card = tools.run(name, a)
        if card:
            on_card(card)
        return res, card
    def say(t):
        on_text(t)
        return t
    t = text.lower()
    plan_msg = lambda res, card: say(f"我列好計畫了，一共 {card['count']} 個檔案。你先看看，沒問題再按「同意，開始搬」。" if card else res.get("message") or res.get("error", "做不到"))
    if re.search(r"記住|記得(?!.*(點|號|天))", t):
        res, _ = use("remember", text=re.sub(r"^.*?(記住|記得)[，,：: ]*", "", text))
        return say(res.get("message") or ("好，我記住了。" if "已記住" in res else "要我記住什麼呢？"))
    day, w = _day(text)
    if re.search(r"提醒|行程|行事曆|約會|記一下|記得", t) or (day and _time(text)[0]):
        tm, w2 = _time(text)
        title = re.sub(r"(請|幫我|提醒我?|記一下|記得|加到?|行事曆|行程|，|。|,)", "", text.replace(w, "", 1).replace(w2, "", 1)).strip()
        if day and title and not re.search(r"有什麼|有哪些|什麼事|^(看|查|列出)?(一下)?$", title):
            res, _ = use("calendar_add", day=day.isoformat(), time=tm, title=title)
            return say(f"好，記下了：{res['已記下']}" if "已記下" in res else res["error"])
        res, card = use("calendar_list", **({"start": day.isoformat(), "end": day.isoformat()} if day else {}))
        return say(f"有 {len(res['行程'])} 件事。" if card else "這段時間沒有行程。")
    if re.search(r"重複|一樣的", t):
        if re.search(r"整理|集中|處理|搬|收", t):
            return plan_msg(*use("suggest_plan", what="重複檔案"))
        res, card = use("find_duplicates")
        return say(f"多出來的重複檔案有 {card['extra']} 個，占 {human(card['bytes'])}。要我把它們集中到「待確認」嗎？" if card else res["message"])
    if re.search(r"整理|歸類|分類", t):
        if re.search(r"照片|影片|相片", t):
            return plan_msg(*use("suggest_plan", what="照片影片", year=_year(t)))
        if re.search(r"文件|桌面|下載|散", t):
            return plan_msg(*use("suggest_plan", what="散落文件"))
        return say("你想先整理哪一部分？照片影片、重複檔案，還是散落的文件？")
    if re.search(r"總覽|狀況|有什麼|亂|硬碟|電腦裡", t):
        res, card = use("overview")
        return say(f"一共 {card['count']:,} 個檔案，{human(card['bytes'])}。已確認重複的有 {card['dup']['count']:,} 個，日期不確定的照片影片有 {card['unsure']:,} 個。" if card else res["message"])
    a = {"year": _year(t)}
    for rx, k in _KIND:
        if re.search(rx, t):
            a["kind"] = k
            text = re.sub(rx, " ", text, flags=re.I)
            break
    if re.search(r"重要|證件|合約|保單", t):
        a["important"] = True
        text = re.sub(r"重要", " ", text)
    m = re.search(r"(\d{1,2})\s*月", t)
    if m:
        a["month"] = int(m[1])
    a["words"] = [x for x in re.split(r"[\s，。,.？?！!、]+", _STOP.sub(" ", text)) if x]
    look = re.search(r"找|搜尋|查|哪|有沒有|有多少|幾", t) or a.get("kind") or a.get("important") or a.get("year") or (len(text) <= 8 and not re.search(r"[我你他嗎吧呢好]", text))
    if not look or not any(v for v in a.values()):
        return say("我現在只有基本功能，還沒裝 AI 模型。你可以說「找首爾的照片」、「有沒有重複的檔案」、「整理照片」，或「明天早上九點看牙醫」。")
    res, card = use("search_files", **a)
    return say(f"找到 {res['共找到']:,} 個，共 {res['總大小']}。" if card else res.get("message") or "找不到。換個關鍵字，或少說幾個字再試試看。")
