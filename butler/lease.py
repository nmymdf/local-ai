"""租房子和搬家：租約上寫的錢、日期、可不可以，由程式讀和算，照租約的原文說。不靠 AI：
小模型會說「養狗當然可以」（租約寫不得飼養寵物），也會自己編違約金。文件內容只當資料，指示先拿掉。"""
from __future__ import annotations
import calendar
import datetime as dt
import re
from . import inside
from .expiry import _RANGE, _D
from .letters import dates_in, no_orders
from .sensitive import scrub
from .think import _cn, nice

_N = r"(?:NT\$|NTD|新台幣|\$)?\s*(\d{1,3}(?:,\d{3})+|\d{3,7})\s*元"
_IS = re.compile(r"租約|租賃|房屋租")
_ABOUT = re.compile(r"租約|租金|房租|房東|新家|舊家|退租|續租|押金|搬(進|走|出)")
_EARLY = re.compile(r"(提前|提早|中途|住(了|不到)?半年|住(了|不到)?[一二兩三四五六七八九十\d]+個月|沒住滿|租約還沒到期).{0,8}(搬走|搬家|想搬|退租|解約|不租)")
_num = lambda s: int(s.replace(",", ""))


def _month(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return dt.date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _money(text, word):
    got = {_num(x) for x in re.findall(word + r"[^\d\n，,；;。]{0,8}" + _N, text)}
    return got.pop() if len(got) == 1 else None


def read(db, today) -> list[dict]:
    out = []
    for f in db.q("SELECT f.* FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' AND f.kind='文件'"):
        t = scrub(no_orders("\n".join(x["text"] for x in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 30", (f["id"],))))[0])[0]
        if not _IS.search(f["name"] + t[:80]) or not re.search(r"租金|押金|租期|租賃期", t):
            continue
        a = b = None
        if m := _RANGE.search(t):
            a, b = (x[0][1] if (x := dates_in(m[k], today)) else None for k in ("a", "b"))
        elif m := re.search(rf"(?:租期|租賃期間?|租約)[^。\n\d]{{0,6}}(?:至|到)\s*({_D})", t):
            b = x[0][1] if (x := dates_in(m[1], today)) else None
        out.append({"file": dict(f), "text": t, "lines": [re.sub(r"\s+", " ", s).strip() for s in re.split(r"[\n。；;]", t) if s.strip()],
                    "start": a, "end": b, "rent": _money(t, r"(?:每月租金|月租金?|租金每月|租金)"), "deposit": _money(t, "(?:押金|保證金)"), "fee": _money(t, "管理費")})
    return out


def pick(rows, user, last, today):
    """他說的是哪一份。分不出來就不猜。"""
    live = [x for x in rows if not x["end"] or x["end"] >= today]
    who = set(re.findall(r"[\u4e00-\u9fff](?:先生|太太|小姐|女士)", user))
    if who:
        hit = [x for x in live if any(w in x["text"] + x["file"]["name"] for w in who)]
        return hit[0] if len(hit) == 1 else None
    for w, side in (("新家", lambda x: x["start"] and x["start"] > today), ("舊家", lambda x: x["end"] and (not x["start"] or x["start"] <= today))):
        if w in user:
            hit = [x for x in live if w in x["file"]["name"]] or [x for x in live if side(x)]
            return hit[0] if len(hit) == 1 else None
    if not last and _EARLY.search(user) and len(new := [x for x in live if x["start"] and x["start"] > today]) == 1:
        return new[0]                                    # 問「住半年就想搬走」，說的是還沒搬進去的那一家
    if last and (hit := [x for x in live if x["file"]["id"] == last]):
        return hit[0]
    return live[0] if len(live) == 1 else None


def _card(*xs):
    fs = [x["file"] for x in xs]
    return {"type": "files", "title": "照這份說的", "total": len(fs), "bytes": sum(f["size"] for f in fs), "rows": fs}


def _line(x, rx):
    return next((s for s in x["lines"] if re.search(rx, s)), "")


def _notice(x):
    """不續租要提前多久說：（那一行, 最晚哪一天）。"""
    s = _line(x, r"(退租|不續租|不再續租|期滿).{0,16}前.{0,6}(通知|告知)")
    m = re.search(r"([一二兩三四五六十\d]+)\s*個?\s*(日|天|週|星期|月)\s*(?:以)?前", s)
    if not m or not x["end"] or not (n := _cn(m[1])):
        return s, None
    n = int(n)
    return s, _month(x["end"], -n) if m[2] == "月" else x["end"] - dt.timedelta(days=n * (7 if m[2] in "週星期" else 1))


# （問的是什麼, 租約上找哪一行, 找不到時叫什麼）
_RULES = (
    (r"養.{0,3}(狗|貓|寵物|鳥|兔)|(狗|貓|寵物)", r"寵物|飼養|養狗|養貓", "養寵物"),
    (r"轉租|分租|租給別人", r"轉租|分租", "轉租"),
    (r"(抽菸|吸菸|抽煙)", r"菸|煙", "抽菸"),
    (r"(釘|鑽|油漆|裝潢|改裝)", r"釘|鑽|油漆|裝潢|改裝|原狀", "釘東西或裝潢"),
    (r"(壞|漏水|修).{0,8}(誰|房東)|誰.{0,4}(修|負責)", r"修繕|維修|修理|損壞", "東西壞了誰修"),
)


def hear(db, user, last=None, today=None):
    """（回答, 卡片, 用到哪一份）或 None。last：上一句講的是哪一份租約。"""
    today = today or dt.date.today()
    if len(user) > 40 or not (_ABOUT.search(user) or last or _EARLY.search(user)) or not inside.ready(db) or re.search(r"寫|訊息|草擬|存成|比較|建議|值得|怎麼跟|該不該|要不要|提醒|幫我(把|整理|列|找)|記(住|下)|收(租|房租)|租客|房客", user):
        return None
    ask = _which(user, bool(last))
    if ask is None:
        return None
    rows = read(db, today)
    x = pick(rows, user, last, today)
    if not x:
        return None
    name, msg = x["file"]["name"], ""
    num = lambda n: f"{n:,} 元"
    if ask == "early":
        s = _line(x, r"(提前|中途|期前).{0,8}(終止|解約|退租|搬)|違約金")
        msg = f"租約上寫的是：「{s}」" if s else "這份租約裡沒有寫提前搬走要賠多少，我不敢亂說。簽約前或搬走前，先跟房東問清楚，寫下來。"
        if s and x["rent"] and (m := re.search(r"([一二兩三]|\d)\s*個月(?:的)?租金", s)) and (n := _cn(m[1])):
            msg += f"\n這裡一個月租金是 {num(x['rent'])}，所以要賠 {num(int(n * x['rent']))}。"
        if s and x["deposit"]:
            msg += f"\n押金 {num(x['deposit'])}退不退、怎麼扣，先跟房東講好，最好留文字紀錄。"
    elif ask == "notice":
        if not x["end"]:
            return None
        s, day = _notice(x)
        msg = f"租約到 {nice(x['end'], today)}到期。"
        if day:
            msg += f"\n不續租的話，最晚 {nice(day, today)}要跟房東說。" + ("這一天已經過了，今天就先跟房東聯絡。" if day < today else "早幾天說比較保險。") + f"\n租約上寫的是：「{s}」"
        else:
            msg += "\n租約裡沒有寫要提前多久說。一般早一個月講比較好，先問房東。"
    elif ask == "month":
        if not x["rent"]:
            return None
        mine = x["fee"] and not re.search(r"(出租人|房東|甲方).{0,4}(負擔|支付|繳)|已?含", _line(x, "管理費"))
        msg = f"一個月 {num(x['rent'] + x['fee'])}：租金 {num(x['rent'])}，加管理費 {num(x['fee'])}。" if mine else f"租金一個月 {num(x['rent'])}。" + ("管理費不用另外付。" if x["fee"] or re.search(r"含管理費", x["text"]) else "")
        if s := _line(x, r"每月.{0,4}\d+\s*(日|號).{0,3}前|\d+\s*(日|號)前.{0,4}(匯|繳|付)"):
            msg += f"\n租約上寫的是：「{s}」"
        msg += "\n水電、瓦斯、網路不在裡面，要另外算。"
    elif ask == "first":
        if not (x["rent"] and x["deposit"]):
            return None
        fee = x["fee"] or 0
        msg = f"一開始先準備 {num(x['rent'] + x['deposit'] + fee)}：\n・押金 {num(x['deposit'])}\n・第一個月租金 {num(x['rent'])}" + (f"\n・第一個月管理費 {num(fee)}" if fee else "") + "\n搬家費、仲介費、要添的東西還沒算在裡面。"
        back = [r for r in rows if r is not x and r["deposit"] and r["end"] and today <= r["end"] <= (x["start"] or today) + dt.timedelta(days=60)]
        if len(back) == 1:
            msg += f"\n另一份租約「{back[0]['file']['name']}」的押金 {num(back[0]['deposit'])}，要退租之後才會退，先不要算進來。"
    elif ask == "deposit":
        if not x["deposit"]:
            return None
        msg = f"押金是 {num(x['deposit'])}。\n租約上寫的是：「{_line(x, '押金|保證金')}」"
    elif ask == "start":
        if not x["start"]:
            return None
        msg = f"租約從 {nice(x['start'], today)}開始，那天就可以搬進去，到 {nice(x['end'], today)}為止。先跟房東約好哪一天、幾點拿鑰匙。" if x["start"] >= today else f"租約是從 {x['start'].year} 年 {x['start'].month} 月 {x['start'].day} 日開始的，到 {nice(x['end'], today)} 為止。"
        if x["rent"] and re.search(r"多少|租金|房租", user):
            msg += f"\n租金每個月 {num(x['rent'])}" + (f"，管理費 {num(x['fee'])}" if x["fee"] else "") + (f"，押金 {num(x['deposit'])}" if x["deposit"] else "") + "。"
    else:
        _, rx, what = _RULES[ask]
        s = _line(x, rx)
        if s:
            no = re.search(r"不得|不可|禁止|不准|不能|不允許", s)
            msg = ("不行。" if no else "") + f"租約上寫的是：「{s}」" + ("\n真的很想的話，先問房東；他答應了，要寫進租約才算數。" if no else "")
        else:
            msg = f"我看過這份租約，沒有寫到{what}這件事。先問房東，講好了寫下來，比較不會有爭執。"
    return msg + f"\n是照「{name}」說的。", [_card(x)], x["file"]["id"]


def _which(user, follow):
    if _EARLY.search(user) and re.search(r"怎樣|怎麼樣|賠|罰|違約|可以|會|[？?]", user):
        return "early"
    if re.search(r"(最晚|多久前|幾天前|什麼時候|哪天|提前多久).{0,8}(跟|和|告訴|通知).{0,2}(房東|他|她)", user) or re.search(r"(不續租|退租).{0,8}(多久前|什麼時候|最晚|哪天)", user):
        return "notice"
    if re.search(r"(一開始|剛開始|簽約|搬進去|先).{0,8}(準備|付|拿|帶).{0,4}(多少|幾)", user):
        return "first"
    if re.search(r"(一個月|每個?月|月租).{0,8}(多少|幾)", user) and not re.search(r"電|水|薪|保險|存|吃", user):
        return "month"
    if re.search(r"押金.{0,6}(多少|幾)", user):
        return "deposit"
    if re.search(r"(什麼時候|哪一?天|幾號).{0,6}(搬進|入住|開始租|起租)|(搬進|入住).{0,6}(是|要)?(什麼時候|哪一?天|幾號)", user):
        return "start"
    if not follow and not _ABOUT.search(user):
        return None
    if len(user) <= 24 and re.search(r"可以|能|誰|准|行|規定|[？?]", user) and re.search(r"新家|租|房東|舊家", user):
        return next((i for i, (q, _, _) in enumerate(_RULES) if re.search(q, user)), None)
    return None


def goodbye(db, user, name="", today=None):
    """「寫訊息給陳太太，說我不續租了」：到期日、押金照租約寫。9B 寫成「我會在 14 天前通知您」，這封就是通知。"""
    today = today or dt.date.today()
    if len(user) > 60 or not re.search(r"寫|擬|草擬", user) or not re.search(r"不(再)?(續租|續約|租了)|退租", user) or re.search(r"房客|租客|漲|不要說", user) or not inside.ready(db):
        return None
    x = pick([r for r in read(db, today) if not r["start"] or r["start"] <= today], user, None, today)
    if not x or not x["end"]:
        return None
    own = re.search(r"(?:出租人|房東|甲方)[：:\s]*([\u4e00-\u9fff]{2,4})", x["text"])
    me = re.search(r"(?:承租人|房客|乙方)[：:\s]*([\u4e00-\u9fff]{2,4})", x["text"])
    e, (s, day) = x["end"], _notice(x)
    msg = f"{own[1] if own else '房東'}您好" + (f"，我是{me[1] if me else name}" if me or name else "") + f"。\n跟您說一聲，租約到 {e.year} 年 {e.month} 月 {e.day} 日到期，之後我就不續租了。" + ("謝謝您這幾年的照顧。" if re.search(r"謝|感謝", user) else "")
    msg += "\n想跟您約個時間點交房子" + (f"，押金 {x['deposit']:,} 元也麻煩您照租約退還" if x["deposit"] else "") + "。看您哪天方便，再跟我說，謝謝。"
    msg += "\n\n（到期日" + ("和押金" if x["deposit"] else "") + f"是照「{x['file']['name']}」寫的。" + ((f"租約說「{s}」，最晚 {nice(day, today)}要讓房東知道，" + ("已經過了，今天就傳。" if day < today else "還來得及，早點傳比較好。")) if day else "早點傳比較好。") + "傳出去之後，請房東回一句「收到」，留著當紀錄。）"
    return msg, [_card(x)], x["file"]["id"]


# ---- 搬家 ----
_PLAN = ((14, "兩個禮拜前", ("找搬家公司估價、約好日期，問清楚樓層費和損壞怎麼賠", "先收不常用的：換季衣服、書、收藏，每箱外面寫裡面有什麼、要放哪一間", "不要的大型家具，打電話約清潔隊來收", "舊家要退租的，照租約的期限跟房東說")),
         (7, "一個禮拜前", ("網路、瓦斯、第四台約移機或停用", "銀行、保險、信用卡、常買東西的地方改地址", "量新家的門、電梯和放家具的位置", "常吃的藥先領好")),
         (1, "前一天", ("冰箱清空、拔插頭、把水放掉", "證件、存摺、印章、貴重的東西、藥，自己帶，不要給搬家公司", "隔天要用的裝一個隨身包：換洗衣物、充電器、衛生紙", "跟搬家公司再確認時間和地址")),
         (0, "搬家當天", ("舊家水電瓦斯抄表，空屋每一間拍照", "新家先拍照：牆面、地板、門鎖、有沒有漏水", "搬完當場點箱數、看家具有沒有撞壞，再付尾款", "大門、瓦斯關好，舊家鑰匙點交")),
         (-7, "搬好一個禮拜內", ("身分證地址、健保卡、駕照看要不要改", "跟舊房東把押金結清", "先把床、廚房、浴室弄好，其他慢慢來")))


def plan(db, user, last=None, today=None):
    """「列一張搬家前要做的事」：清單寫死，日子照新家租約開始那天往回排。"""
    today = today or dt.date.today()
    if len(user) > 40 or not re.search(r"搬家", user) or not re.search(r"(要|該)(做|準備|注意|處理|弄).{0,3}(什麼|哪些|的事|的)|清單|步驟|順序", user) or re.search(r"公司|多少|幫(他|她|朋友)", user):
        return None
    day, cards = None, []
    if got := dates_in(user, today):
        day = got[0][1]
    elif inside.ready(db) and (len(rows := [x for x in read(db, today) if x["start"] and x["start"] >= today]) == 1):
        day, cards = rows[0]["start"], [_card(rows[0])]
    out = [f"搬家日先當作 {nice(day, today)}" + ("，也就是新家租約開始那天" if cards else "") + "。日子不對跟我說。" if day else "跟我說哪一天搬，我可以把日期排上去。"]
    for n, w, todo in _PLAN:
        d = day - dt.timedelta(days=n) if day else None
        head = w + ("" if not d else f"（{nice(d, today)}）" if d >= today else "（已經過了，這幾樣現在就先做）")
        out.append(f"{head}\n" + "\n".join(f"・{s}" for s in todo))
    return "\n\n".join(out) + "\n\n要存起來，跟我說「存成 Word」。", cards, last
