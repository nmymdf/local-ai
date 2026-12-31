"""幫他找 YouTube 影片：小管家只把要搜尋的字列出來，他按下去，才由他自己的瀏覽器打開。
小管家不連網；送出去的只有畫面上看得到的那幾個字，全部從他剛才那句話來，不加別的、不帶任何記憶和檔案。"""
from __future__ import annotations
import re
from urllib.parse import quote
from .sensitive import scrub

SITE = "https://www.youtube.com/results?search_query="
_YT = re.compile(r"you\s*tube|\byt\b|油管|優兔", re.I)
_TEACH = re.compile(r"(教|學)[^，,。？?]{1,14}的(影片|教學)|(教學|示範|解說|紀錄|科普|音樂|唱歌|搞笑|旅遊介紹)(的)?(影片|頻道)")
_FILL = re.compile(r"小管家|請問|請|麻煩|可不可以|可以|能不能|能|幫我|替我|我想要?|我要|想要?|給我|一下|看看|搜尋|搜|尋找|找找|找|查|播放|播|放|打開|開|來聽|聽|來看|看|上面|上|裡面?|去|到|在|用|透過|有沒有|有什麼|有|關於|有關|一些|一個|一部|一支|幾個|幾部|的?影片|頻道|好嗎|謝謝|嗎|呢|吧|啊|要|適合|的時候", re.I)


def words(text) -> str:
    """從他的話裡留下要搜尋的字。"""
    q = re.search(r"[「『\"]([^」』\"]{1,50})[」』\"]", text)
    if q:
        return q[1].strip()
    t = _YT.sub(" ", text)
    if m := re.match(r"\s*(?:搜尋|找|看)?\s*[：:]\s*(.+)", t.strip()):        # 「YouTube 搜尋：太極拳」：他自己改好的字，一個都不動
        return re.sub(r"\s+", " ", m[1]).strip()[:60]
    t = re.sub(r"教([^，,。的]{1,14})的(影片)?", r"\1 教學 ", t)
    t = _FILL.sub(" ", t)
    t = re.sub(r"[，,。？?！!、；;：:]|(?<=\s)的|的(?=\s|$)|^的|是(?=\s|$)|(?<=[\u4e00-\u9fff])者?的(?=\s|$)", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:60]


def link(w) -> str:
    return SITE + quote(w[:60], safe="")


def hear(user, local=lambda w: False) -> tuple[str, list] | None:
    """「在 YouTube 找太極拳」。沒說 YouTube 的，要很明顯是找教學影片、而且電腦裡沒有，才算。"""
    s = user.strip()
    if len(s) > 80 or "\n" in s or re.search(r"怎麼(上傳|下載|訂閱|刪)|下載|上傳|安全嗎|帳號|會員|廣告|太多|沉迷|小孩.{0,4}看|不要|別|為什麼", s):
        return None
    yt = _YT.search(s)
    if yt and not re.search(r"找|搜|看|聽|播|放|查|開|有沒有|有什麼|[：:]|^\s*you\s*tube\s*\S+", s, re.I) or not yt and not (_TEACH.search(s) and re.search(r"找|搜|看|播|放|有沒有", s)):
        return None
    w, hidden = scrub(words(s))
    if hidden or "〔" in w:
        return "這句話裡有證件或帳號這類號碼，我不拿去搜尋。換幾個字再跟我說一次。", []
    if not w:
        return "想在 YouTube 找什麼？例如「YouTube 找太極拳教學」。", []
    if not yt and local(w):
        return None
    return f"我想好要搜尋的字了：「{w}」。按下面的按鈕，會用你的瀏覽器打開 YouTube。", [{"type": "tube", "words": w}]
