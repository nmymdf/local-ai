"""先把他說的話聽清楚：語音輸入常有簡體字、同音錯字、講到一半改口、一口氣交代好幾件。由程式整理好，後面才聽得懂。"""
import datetime as dt
import re

from .remind import ASK, clock, span, _day_words, _PART

# 語音輸入常聽錯的字。只放前後文能確定的，不確定的不動
_SOUND = [
    (r"(拿|領|吃|買|擦|換)要(?=$|[，,。！!？?了嗎吧])", r"\1藥"), (r"教(?=(電話|電|水|瓦斯|管理|健保|保|房|手機|停車|網路)費|帳單|房租|稅金)", "繳"),
    (r"(提|題)(行|型|性)(?=我)|題醒(?=我)", "提醒"), (r"健保咖", "健保卡"), (r"定村", "定存"), (r"(掛|卦)耗", "掛號"), (r"回整(?=$|[，,。！!？?是時的])", "回診"),
]
_OOPS = re.compile(r"^(?P<a>.{2,60}?)[，,、。 ]+(?:(?:欸|誒|哎|啊|呃|喔|噢|哦|嗯)[，, ]*)?(?:不是啦?|不對|說錯了?|講錯了?|更正|我是說|應該是)[，,、。 ]+(?P<b>[^？?]{1,80})$")


def traditional(t) -> str:
    """整句有簡體字才轉，而且看前後文轉（后天→後天、只有不動）。貼進來的長文章、講到「簡體」的不動。"""
    from .agent import tw, tw_all
    if len(t) > 200 or re.search(r"[簡简][體体]|[A-Za-z]:\\", t) or tw(t) == t:
        return t
    return tw_all(t)


def fix(t) -> str:
    t = traditional(t)
    if len(t) > 200:
        return t
    for a, b in _SOUND:
        t = re.sub(a, b, t)
    t = re.sub(r"^(?:小管家[，, ]*)?(?:(?:那個|就是|嗯+|呃+|欸|啊)[，, ]*){2,}(?=.{4,})", "", t)
    t = re.sub(r"^我?想(要)?問(一下|你)+(喔|哦|啊|，|,|就是|那個)*(?=.{4,})", "", t)
    return changed(t)


def _bare(t) -> str:
    """拿掉日期和時間，看還剩下什麼。"""
    c = clock(t)
    return re.sub(r"[，,。！!\s]|^(是|改|要|在)|(啦|喔|才對|吧)$", "", _PART.sub("", _day_words(t.replace(c[2], "") if c else t)))


def changed(t) -> str:
    """「明天早上提醒我，欸不是，後天早上八點，提醒我打電話給銀行」：只聽後面改過的。"""
    m = _OOPS.match(t)
    if not m:
        return t
    a, b = m["a"], m["b"].strip("。！! ")
    today = dt.date.today()
    ca, cb, sa, sb = clock(a), clock(b), span(a, today), span(b, today)
    if not (cb or sb) or not (ca or sa or ASK.search(a)):
        return t                                         # 改的不是時間，別亂動
    if _bare(b) and len(_bare(b)) > 1:                   # 後面自己就是完整的一句
        return b if ASK.search(b) or not ASK.search(a) and len(_bare(b)) >= 3 else t
    out = a
    if sb:
        new = _pick_day(b)
        old = _pick_day(a)
        out = out.replace(old, new, 1) if old else new + out
    if cb:
        new = _pick_clock(b, cb)
        out = out.replace(_pick_clock(a, ca), new, 1) if ca else (out.replace(_pick_day(out), _pick_day(out) + new, 1) if _pick_day(out) else new + out)
        if ca and not _PART.search(new) and _PART.search(_pick_clock(a, ca)):       # 「下午三點，不是，四點」：還是下午
            out = out.replace(new, _PART.search(_pick_clock(a, ca))[0] + new, 1)
    return out


def _pick_day(t) -> str:
    from .remind import _NUM
    m = re.search(rf"大後天|後天|明天|今天|今晚|明晚|明早|今早|(下下|下|這|本)?個?(週|周|星期|禮拜)[一二三四五六日天]|(\d{{4}}\s*年)?\s*{_NUM}\s*月\s*{_NUM}\s*[號日]?|\d{{1,2}}/\d{{1,2}}", t)
    return m[0] if m else ""


def _pick_clock(t, c) -> str:
    m = re.search(rf"(?:{_PART.pattern})?\s*{re.escape(c[2])}", t)
    return m[0] if m else c[2]


_ALONE = re.compile(r"提醒我|記(一下|起來|下來|住)|(跟|和)我說|告訴我|(多少|幾[天點號個歲]|什麼時候|哪一?[天個張家])")
_LATER = re.compile(r"^(存|寄|傳|把它|把這|把上面|轉成|做成|排|放|打開|印|列印|再?把)|給(我)?(太太|先生|老婆|老公|兒子|女兒|他|她|對方)|寫|整理|照(這|上)")


def apart(t) -> list[str]:
    """「十點提醒我打給民宿，然後幫我記一下王先生欠我五百塊」：兩件不相干的事，拆開一件一件做。後面那件要靠前面結果的，不拆。"""
    if len(t) > 120 or "\n" in t or "「" in t:
        return [t]
    p = [x.strip("，,。；; ") for x in re.split(r"[，,。；; ]*(?:然後|順便|另外|還有)(?:再|也|就)?[，, ]*", t)]
    p = [x for x in p if x]
    if not 2 <= len(p) <= 4 or not re.search(r"提醒|記|幫我|告訴|跟我說", p[0]) or any(len(x) < 4 or not _ALONE.search(x) or _LATER.search(x) for x in p[1:]) or re.search(r"寫|整理|轉成|做成", p[0]):
        return [t]
    if not (ASK.search(p[0]) or re.search(r"記(一下|起來|下來|住)", p[0])):
        return [t]
    day = lambda x: bool(_pick_day(x))
    if day(p[0]) and all(day(x) for x in p):             # 「明天去銀行，後天洗牙，都記下來」：行程那邊本來就會一起記
        return [t]
    return p
