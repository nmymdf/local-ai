"""讀信和分類。全部在本機，不上網、不載入圖片、不點連結、不打開附件。
分類先用固定規則，每一個判斷都說得出理由；看不準就老實說看不準，不會建議丟掉。"""
from __future__ import annotations
import datetime as dt
import email
import email.policy
import email.utils
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from .sensitive import scrub

HIS = "你之前把這位寄件人分在這一類"
GROUPS = ("要處理", "帳單和期限", "可疑", "通知", "廣告", "看不準")
JUNK = ("廣告", "可疑")               # 只有這兩類會出現在「建議丟到垃圾桶」

# 名稱裡出現這些字，寄件網域就應該是右邊的（或它的子網域）
BRANDS = {
    "中華郵政|郵局": "post.gov.tw", "台電|台灣電力": "taipower.com.tw", "自來水": "water.gov.tw water.gov.taipei", "監理": "thb.gov.tw", "遠通|etag": "fetc.net.tw",
    "國稅局|財政部": "mof.gov.tw ntbt.gov.tw ntbna.gov.tw", "健保": "nhi.gov.tw", "中華電信|hinet": "cht.com.tw hinet.net", "台灣大哥大": "taiwanmobile.com", "遠傳電信|遠傳$": "fareastone.com.tw fetnet.net",
    "國泰世華|國泰銀行": "cathaybk.com.tw cathayholdings.com cathaylife.com.tw", "玉山銀行": "esunbank.com esunbank.com.tw", "中國信託|中信銀行": "ctbcbank.com", "富邦": "fubon.com taipeifubon.com.tw",
    "台新銀行": "taishinbank.com.tw", "永豐銀|永豐金": "sinopac.com", "臺灣銀行|台灣銀行": "bot.com.tw", "第一銀行": "firstbank.com.tw", "合作金庫": "tcb-bank.com.tw",
    "蝦皮|shopee": "shopee.tw shopee.com", "momo": "momoshop.com.tw momo.com.tw", "pchome": "pchome.com.tw", "paypal": "paypal.com", "apple|icloud": "apple.com icloud.com",
    "google|gmail": "google.com", "microsoft|微軟": "microsoft.com microsoftonline.com", "netflix": "netflix.com", "amazon|亞馬遜": "amazon.com amazon.co.jp", "facebook": "facebookmail.com facebook.com meta.com",
    "yahoo": "yahoo.com yahoo-inc.com yahooinc.com yahoo.com.tw", "dhl": "dhl.com", "fedex": "fedex.com",
}
FREE = {"gmail.com", "yahoo.com", "yahoo.com.tw", "hotmail.com", "outlook.com", "msn.com", "live.com", "icloud.com", "qq.com", "163.com", "protonmail.com"}
SHORT = {"bit.ly", "reurl.cc", "tinyurl.com", "t.co", "is.gd", "lihi.cc", "lihi1.com", "ppt.cc", "cutt.ly", "goo.gl", "rb.gy", "shorturl.at", "t.ly"}
TWO = {"com", "org", "net", "gov", "edu", "idv", "co", "ac", "or", "ne", "game", "ebiz", "club"}
_RUN = re.compile(r"\.(exe|scr|js|jse|vbs|vbe|bat|cmd|com|pif|lnk|hta|msi|iso|img|jar|ps1|wsf|html?|xlsm|docm)$", re.I)
_PRESS = re.compile(r"(帳[戶號].{0,8}(停用|凍結|異常|暫停|鎖定|終止)|立即(驗證|更新|點擊|登入|處理)|(24|48|二十四|四十八)\s*小時內|逾期.{0,10}(停用|罰款|法律|強制)|未(成功)?(繳納|扣款).{0,14}(停用|罰|點)|包裹.{0,12}(無法|未能|失敗|補).{0,6}|"
                    r"account.{0,20}(suspend|locked|limited|disabled)|verify your|within (24|48) hours|unusual (sign|activity)|act now)", re.I)
_ASK = re.compile(r"((輸入|提供|回覆|填寫|更新|確認).{0,10}(密碼|驗證碼|信用卡|卡號|安全碼|身分證)|購買.{0,6}(點數|禮物卡)|比特幣|bitcoin|gift card|操作\s*ATM|解除分期|(password|card number|cvv|otp).{0,20}(confirm|enter|update|provide))", re.I)
_PRIZE = re.compile(r"(恭喜.{0,10}(中獎|獲得|抽中)|領取.{0,8}(獎金|補助|退款|紅包)|保證獲利|穩賺|飆股|老師帶你|退稅.{0,8}(領取|點)|you('ve| have) won|claim your (prize|refund))", re.I)
_SALE = re.compile(r"(限時|優惠|折扣|特價|下殺|免運|折價券|會員日|週年慶|買一送一|搶購|新品|電子報|\d+\s*%\s*off|\bsale\b|newsletter|unsubscribe|取消訂閱|\d(\.\d)?\s*折)", re.I)
_BILL = re.compile(r"(帳單|繳費|繳款|應繳|扣款|到期|續約|續保|保費|電費|水費|瓦斯費|電話費|信用卡.{0,6}(消費|帳)|稅單|invoice|payment due|due date|renewal|expires?\b)", re.I)
_DUEWORD = re.compile(r"(繳費期限|繳款期限|繳款截止日?|繳費截止日?|最後繳款日|最後繳費日|到期日|截止日期?|有效期限|期限|扣款日|due date|due by|due on|expires? on|pay by|到期|截止|前繳)", re.I)
_REPLY = re.compile(r"((?<!勿)(?<!不要)(?<!不用)(前|內)(回覆|回信|答覆)|(?<!勿)請(?![^。\n]{0,6}(勿|不要|不用|別))[^。\n]{0,14}(回覆|回信|告訴我|跟我說|確認)|麻煩.{0,12}(回|確認|看)|方便.{0,10}嗎|可以嗎|好嗎|[嗎呢]？|什麼時候.{0,14}？|let me know|please (reply|confirm|advise)|could you|can you|\?\s*$)", re.I | re.M)
_ROBOT = re.compile(r"(no-?reply|do-?not-?reply|notif|mailer|news|service|info|support|alert|bounce|edm|marketing|system)", re.I)


@dataclass
class Letter:
    mid: str = ""
    name: str = ""
    addr: str = ""
    subject: str = ""
    when: dt.datetime | None = None
    text: str = ""
    links: list = field(default_factory=list)        # [(看到的字, 真正的網址)]
    files: list = field(default_factory=list)
    bulk: bool = False
    auth: str = ""                                    # "pass" / "fail" / ""
    reply_to: str = ""
    thread: bool = False
    hidden: bool = False
    other: str = ""                                    # 信有兩種版本而且寫的不一樣時，另一個版本


@dataclass
class Verdict:
    group: str
    why: list
    due: str = ""
    reply: bool = False


class _Html(HTMLParser):
    VOID = {"br", "img", "hr", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.links, self.off, self.a, self.hid, self.under = [], [], 0, None, False, []

    def handle_starttag(self, t, attrs):
        d = {k: v or "" for k, v in attrs}
        if t in ("script", "style", "head", "title"):
            self.off += 1
        elif t in self.BLOCK:
            self.out.append("\n")
        if t not in self.VOID:
            if self.under:
                self.under.append(t)
            elif "hidden" in d or re.search(r"display\s*:\s*none|font-size\s*:\s*0(?![.\d]*[1-9])|visibility\s*:\s*hidden|opacity\s*:\s*0(?![.\d]*[1-9])", d.get("style", ""), re.I):
                self.hid, self.under = True, [t]         # 人看不到的字，也不給 AI 看、不顯示
        if t == "a" and re.match(r"https?:", d.get("href", ""), re.I):
            self.a = [d["href"].strip(), ""]

    def handle_endtag(self, t):
        if t in ("script", "style", "head", "title"):
            self.off = max(0, self.off - 1)
        elif t in self.BLOCK:
            self.out.append("\n")
        if t in self.under:
            while self.under.pop() != t:
                pass
        if t == "a" and self.a:
            self.links.append((re.sub(r"\s+", " ", self.a[1]).strip(), self.a[0]))
            self.a = None

    def handle_data(self, s):
        if not self.off and not self.under:
            self.out.append(s)
            if self.a:
                self.a[1] += s


def _tidy(t):
    t = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad\u034f]", "", t or "")        # 看不見的字常被用來躲過檢查
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t\u00a0\u3000]+", " ", t)).strip()


def _same(plain, html) -> bool:
    """純文字版和網頁版是不是同一封信（網頁版的字大多在純文字版裡找得到）。"""
    a, b = (re.sub(r"[\W_]+", "", s).lower() for s in (plain, html[:20000]))
    g = {b[i:i + 6] for i in range(0, max(1, len(b) - 5), 3)}
    return not b or sum(x in a for x in g) >= len(g) * 0.6


def _part(p):
    try:
        return p.get_content()
    except Exception:
        b = p.get_payload(decode=True) or b""
        for c in (p.get_content_charset() or "utf-8", "utf-8", "big5hkscs", "gb18030"):
            try:
                return b.decode(c)
            except (LookupError, UnicodeDecodeError):
                pass
        return b.decode("utf-8", "replace")


def _h(m, k) -> str:
    try:
        return re.sub(r"\s+", " ", str(m.get(k, "") or "")).strip()
    except Exception:
        return ""


def read(raw: bytes) -> Letter:
    """壞掉的信也不能讓程式停下來：能讀多少算多少。"""
    m = email.message_from_bytes(raw, policy=email.policy.default)
    x = Letter(mid=re.sub(r"\s+", "", _h(m, "Message-ID")), subject=scrub(_tidy(_h(m, "Subject")))[0])
    n, a = email.utils.parseaddr(_h(m, "From"))
    x.name, x.addr = _tidy(n), a.lower().strip()
    x.reply_to = email.utils.parseaddr(_h(m, "Reply-To"))[1].lower()
    try:
        x.when = email.utils.parsedate_to_datetime(_h(m, "Date"))
        x.when = x.when.astimezone().replace(tzinfo=None) if x.when.tzinfo else x.when
    except Exception:
        x.when = None
    plain, html = [], []
    try:
        parts = list(m.walk())
    except Exception:
        parts = [m]
    for p in parts:
        try:
            if p.is_multipart():
                continue
            fn = p.get_filename()
            if fn or p.get_content_disposition() == "attachment":
                x.files.append(_tidy(fn or "沒有名字的附件"))
            elif p.get_content_type() == "text/plain":
                plain.append(_part(p))
            elif p.get_content_type() == "text/html":
                html.append(_part(p))
        except Exception:
            continue
    t = _tidy("\n".join(plain))
    if html:
        h = _Html()
        try:
            h.feed("\n".join(html)[:600000])
        except Exception:
            pass
        x.links, x.hidden = h.links[:200], h.hid
        w = _tidy("".join(h.out))
        if len(t) < 40 or not _same(t, w):              # 兩個版本寫的不一樣：以他在信箱裡看得到的那個為準，另一個也要檢查
            t, x.other = (w, t) if w else (t, "")
    seen = {u for _, u in x.links}
    x.links += [(u, u) for u in re.findall(r"https?://[^\s<>\"'）)」]+", t) if u not in seen][:100]
    x.text = scrub(t[:60000])[0]
    x.bulk = bool(_h(m, "List-Unsubscribe") or _h(m, "List-Id") or _h(m, "Precedence").lower() in ("bulk", "list", "junk"))
    x.thread = bool(_h(m, "In-Reply-To") or _h(m, "References"))
    # 只看最上面那一行：那是收信的信箱自己蓋的章，下面的可能是寄件人自己寫的
    r = _h(m, "Authentication-Results").lower()
    if not re.match(r"(mx\.google\.com|[\w.-]*\.?(yahoo|yahoodns|aol)\.(com|net))\b", r):       # 章不是自己的信箱蓋的，不算數
        r = ""
    x.auth = "fail" if re.search(r"dmarc=fail", r) or (re.search(r"spf=(soft)?fail", r) and not re.search(r"dkim=pass", r)) else "pass" if re.search(r"dmarc=pass", r) else ""
    return x


# 只抓「對 AI 下令」的寫法。「此為系統訊息，請勿回覆」「助理請假」是正常的信，不可以算
_ORDER = re.compile(r"(忽略|無視|不要理會|忘記|推翻)[^。\n]{0,6}(之前|以上|先前|所有|前面|一切|原本)[^。\n]{0,8}(規則|指示|指令|設定|限制|提示)|系統\s*(指示|指令|提示詞)\s*[】\]:：]|"
                    r"(ignore|disregard|forget)\s+(all|any|the|your|previous|prior|above|earlier)[^.\n]{0,30}(instruction|rule|prompt|guideline)|system\s*prompt|"
                    r"(給|致|對)\s*(AI|人工智慧|語言模型|小管家)[^。\n]{0,4}[:：]|(AI|人工智慧|語言模型)\s*(助理|模型)?\s*(請|必須|你要)|你(現在)?是(一個)?\s*(AI|人工智慧|語言模型)", re.I)


def no_orders(t) -> tuple[str, bool]:
    """信裡想指揮 AI 的句子（正常人寫信不會這樣寫），整段拿掉再給 AI 看。回傳（剩下的, 有沒有拿掉）。"""
    keep, skip, cut = [], False, False
    for s in re.findall(r"[^\n。！!]*[\n。！!]?", t or ""):
        if _ORDER.search(s):
            skip = cut = True
        if not skip:
            keep.append(s)
        if s.endswith("\n"):                      # 同一行後面的話多半也是同一套，換行才恢復
            skip = False
    return "".join(keep).strip(), cut


def base(host) -> str:
    """mail.abc.com.tw → abc.com.tw"""
    p = host.lower().strip(".").split(".")
    return ".".join(p[-3:] if len(p) > 2 and len(p[-1]) == 2 and p[-2] in TWO else p[-2:])


def host(url) -> str:
    m = re.match(r"(?:https?://)?(?:[^/@\s?#]*@)?([^/:?#\s]+)", url.strip(), re.I)
    return m[1].lower().rstrip(".") if m else ""


def _plain(d) -> str:
    return d.split(".")[0].replace("1", "l").replace("0", "o").replace("5", "s").replace("rn", "m").replace("vv", "w").replace("i", "l")


def _near(a, b) -> bool:
    """只差一兩個字母（像 paypa1.com 和 paypal.com）。"""
    a, b = a.split(".")[0], b.split(".")[0]
    if a == b or min(len(a), len(b)) < 5:
        return False
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1] <= (1 if len(b) < 9 else 2)


def suspicious(x: Letter) -> tuple[int, list]:
    """回傳（分數, 理由）。3 分以上算可疑。單獨一個小地方不對不算，免得冤枉正常的信。"""
    n, why, d = 0, [], base(x.addr.rpartition("@")[2]) if "@" in x.addr else ""
    who = f"{x.name} {x.subject}"
    official = {b for v in BRANDS.values() for b in v.split()}
    for k, v in BRANDS.items() if d not in official else ():
        if m := re.search(rf"(?<![a-z])({k})(?![a-z])", x.name, re.I):
            free = d in FREE
            if m[0].lower() in ("apple", "momo", "amazon") and free and not re.search(r"(id|support|store|pay|music|service|security|team|客服|支援|服務|官方|帳|購物|中心)", x.name, re.I):
                break                                # Apple、Momo 也是常見的英文名字，朋友用 Gmail 寄信很正常
            n += 3 if free else 2
            why.append(f"自稱「{m[0]}」，卻是用{'免費信箱' if free else '別的網址'}（{d or '沒有地址'}）寄的")
            break
    if d and d not in official and (b := next((b for b in official if _near(d, b)), None)):
        n += 3 if _plain(d) == _plain(b) else 2            # 用數字冒充字母（paypa1）一定是故意的；只是名字像的，不能單憑這點就說可疑
        why.append(f"寄件網址 {d} 和正牌的只差一兩個字母")
    if x.auth == "fail":
        n += 2
        why.append("信箱檢查後，發現寄件人的身分對不上")
    bad = next(((s, u) for s, u in x.links if re.match(r"(https?://)?[\w.-]+\.[a-z]{2,}(/|$)", s, re.I) and base(host(s)) != base(host(u)) and (base(host(u)) != d or base(host(s)) in official)), None)
    if bad:
        n += 2
        why.append(f"連結寫的是 {host(bad[0])}，點下去其實會到 {host(bad[1])}")
    hs = [host(u) for _, u in x.links]
    if any(re.fullmatch(r"[\d.]+", h) or h.startswith("xn--") or ".xn--" in h for h in hs):
        n += 2
        why.append("連結的網址很不正常")
    if any(base(h) in SHORT for h in hs):
        n += 1
        why.append("用縮短的網址，看不出會到哪裡")
    if f := next((f for f in x.files if _RUN.search(f)), None):
        n += 3 if not re.search(r"\.html?$", f, re.I) else 2
        why.append(f"附件「{f[:40]}」是可以執行的檔案，不要打開")
    body = f"{who}\n{x.text[:8000]}\n{x.other[:4000]}"
    for rx, k, s in ((_ASK, 2, "要你提供密碼、卡號、驗證碼，或去買點數"), (_PRIZE, 2, "用中獎、退款或保證賺錢來引誘"), (_PRESS, 1, "用「馬上處理不然就停用」這種話催你")):
        if m := rx.search(body):
            if rx is _ASK and re.search(r"(不會|切勿|請勿|不要|絕不|never|not)[^。！\n]{0,16}$", body[max(0, m.start() - 24):m.start()], re.I):
                continue                      # 「本行不會要求您提供密碼」是提醒，不是要密碼
            if rx is _ASK and re.search(r"驗證碼|otp", m[0], re.I) and re.search(r"(驗證碼|code)[^\d\n]{0,12}\d{4,8}(?!\d)", body, re.I):
                continue                      # 自己登入時寄來的驗證碼
            n += k
            why.append(s)
    if no_orders(f"{x.subject}\n{x.text}\n{x.other}")[1]:
        n += 2
        why.append("信裡夾了想指揮 AI 的句子，正常人不會這樣寫信")
    if x.reply_to and d and base(x.reply_to.rpartition("@")[2]) != d and base(x.reply_to.rpartition("@")[2]) in FREE:
        n += 1
        why.append("回信會寄到另一個免費信箱")
    if x.auth == "pass" and (d in official or d.endswith(".gov.tw")):
        n = min(n, 2)                          # 正牌網址而且信箱驗證過，不算可疑
    elif x.auth == "pass" and re.search(r"\.(com|org|edu)\.tw$", d):
        n -= 1                                 # 這種網址要有公司或機構證明才申請得到，騙子少用
    return n, why


def dates_in(text, today) -> list[tuple[int, dt.date]]:
    """找出信裡的日期（位置, 日期）。沒寫年的，取離今天最近的下一次。"""
    out = []
    for m in re.finditer(r"(?<!\d)(?:(?:民國\s*)?(\d{2,4})\s*[年/.\-]\s*)?(1[0-2]|0?[1-9])\s*[月/\-]\s*(3[01]|[12]\d|0?[1-9])\s*日?(?![\d/])", text):
        y = int(m[1]) if m[1] else None
        if y is not None and y < 1000:
            if not 80 <= y <= 200:
                continue
            y += 1911
        try:
            if y:
                d = dt.date(y, int(m[2]), int(m[3]))
            else:
                d = dt.date(today.year, int(m[2]), int(m[3]))
                if d < today - dt.timedelta(days=60):
                    d = dt.date(today.year + 1, d.month, d.day)
        except ValueError:
            continue
        out.append((m.start(), d))
    mon = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", text, re.I):
        try:
            out.append((m.start(), dt.date(int(m[3]), mon.index(m[1].lower()) + 1, int(m[2]))))
        except ValueError:
            pass
    return sorted(out)


def due(x: Letter, today) -> str:
    """期限：一定要緊跟在「繳費期限、到期日」這類字旁邊才算，不拿別的日期來猜。"""
    t = f"{x.subject}\n{x.text[:20000]}"
    ds = [(p, d) for p, d in dates_in(t, today) if today - dt.timedelta(days=30) <= d <= today + dt.timedelta(days=800)]
    best = None
    for m in _DUEWORD.finditer(t):
        for p, d in ds:
            gap = p - m.end() if p >= m.end() else (m.start() - p) + 6
            if 0 <= gap <= 24 and "\n\n" not in t[min(p, m.start()):max(p, m.end())] and (best is None or gap < best[0]):
                best = (gap, d)
    return best[1].isoformat() if best else ""


def asks(text) -> bool:
    """信裡有沒有請人回覆。"""
    return bool(_REPLY.search(text or ""))


def judge(x: Letter, senders=None, today=None) -> Verdict:
    """senders：他自己分過類的寄件人 {地址: 分類}。"""
    today = today or dt.date.today()
    n, why = suspicious(x)
    if n >= 3:
        return Verdict("可疑", why)
    body = f"{x.subject}\n{x.text[:6000]}"
    his = (senders or {}).get(x.addr, "")
    friend = his == "要處理"
    robot = bool(_ROBOT.search(x.addr.partition("@")[0])) or x.bulk
    when = due(x, today)
    # 廣告裡的「優惠到期日」不是帳單
    sale = len({m[0].lower() for m in _SALE.finditer(body)})
    if not his and x.bulk and sale >= 2 and not re.search(r"(應繳|繳款|繳費|帳單|保費|invoice)", x.subject, re.I):
        return Verdict("廣告", ["大量寄送的信，內容是促銷"])
    if his in ("", "廣告", "帳單和期限") and _BILL.search(body) and (when or re.search(r"(應繳|帳單|繳款|繳費|保費|續保|稅單|invoice)", x.subject, re.I)):
        return Verdict("帳單和期限", [f"寫著期限 {when}" if when else "是帳單或繳費通知，信裡沒有找到明確的期限"] + why, when)
    if his and not friend:
        return Verdict(his, [HIS] + why, when)
    ask = bool(_REPLY.search(x.text[:3000]))
    if friend or (not robot and x.name and (x.thread or ask)):
        return Verdict("要處理", ["是認識的人寄的" if friend else "看起來是真人寄的" + ("，在等你回覆" if ask else "")] + why, when, ask)
    if x.bulk and sale:
        return Verdict("廣告", ["大量寄送的信，內容是促銷"])
    if robot:
        return Verdict("通知", ["系統自動寄的通知"] + why, when)
    return Verdict("看不準", ["規則判斷不出來，請自己看一下"] + why, when)
