"""每天會問的小算數：分數、單位、幾天後、農曆、每個月可以存多少。都由程式算，不靠 AI：
小模型會把農曆說成國曆，也會算錯幾個月。只接問得很清楚的，其他的照舊交給它聊。"""
from __future__ import annotations
import datetime as dt
import math
import re
from fractions import Fraction
from .think import _cn, nice

# 農曆 1930～2098 年：每一年一個數字（正月初一是那年第幾天、閏幾月、每個月是 30 天還是 29 天）。用兩套公開的曆法程式對過，每個月都一樣
_FROM = 1930
_TABLE = [int(x, 16) for x in (
    "3acc96 5e1a94 481d4a 32ada9 580b5a 44056c 2e726e 52125c 3cf92d 62192a 4c1a94 34db4a 5a16aa 460ad4 30955b 5604ba 40125a "
    "2a592b 50152a 38f695 5e0d94 4816aa 34aab5 5809b4 4214b6 2e6a57 540a56 3d152a 601d2a 4c0d54 36d5aa 5a156a 46096c 3094ae "
    "5614ae 400a4c 287d26 4e1b2a 3aeb55 5e0ad4 4812da 34a95d 5a095a 42149a 2c9a4d 521a4a 3d1aa5 6016a8 4a16d4 36d2da 5c12b6 "
    "460936 309497 561496 41564b 640d4a 4e0da8 38d5b4 5e156c 4812ae 34a92f 5a092e 440c96 2c6d4a 501d4a 3d0d65 620b58 4a156c "
    "36b26d 5c125c 46192c 2e9a95 541a94 3e1b4a 2a4b55 4e0ad4 38f55b 6004ba 4a125a 32b92b 58152a 421694 2c96aa 5015aa 3d2ab5 "
    "620974 4c14b6 36ca57 5c0a56 461526 308e95 540d54 3e15aa 2a49b5 50096c 38d4ae 5e149c 481a4c 32bd26 561aa6 420b54 2c6d6a "
    "5212da 3d695d 62095a 4c149a 36da4b 5a1a4a 441aa4 2ebb54 5416b4 3e0ada 2a495b 500936 3af497 5e1496 48154a 32b6a5 580da4 "
    "4015b4 2c6ab6 52126e 3f092f 62092e 4c0c96 36cd4a 5a1d4a 440d54 2e956c 54155c 40125c 28792e 4e192c 38fa95 5e1a94 461b4a "
    "32ab55 580ad4 4214da 2c8a5d 520a5a 3d152b 62152a 4a1694 34d6aa 5a15aa 460ab4 2e94ba 5414b6 400a56 2a7527 4e0d26 38ee53 "
    "5e0d54 4815aa 32a9b5 58096c 4214ae 2e8a4e 501a2c 3b1d26 601aa4 4a1b54 34cd6a 5a0ada 46095c 30949d 54145a 3e1a2a "
).split()]
_MON = "正二三四五六七八九十"
_FEAST = {"過年": (1, 1), "春節": (1, 1), "大年初一": (1, 1), "農曆新年": (1, 1), "農曆年": (1, 1), "元宵": (1, 15), "端午": (5, 5), "七夕": (7, 7), "中元": (7, 15), "中秋": (8, 15), "重陽": (9, 9)}


def _months(y):
    """農曆 y 年的每一個月：(月, 是不是閏月, 初一是哪天, 幾天)。"""
    v = _TABLE[y - _FROM]
    d, leap = dt.date(y, 1, 1) + dt.timedelta(days=v >> 17), v >> 13 & 15
    ms = [(m, False) for m in range(1, 13)]
    if leap:
        ms.insert(leap, (leap, True))
    out = []
    for i, (m, lp) in enumerate(ms):
        n = 29 + (v >> 12 - i & 1)
        out.append((m, lp, d, n))
        d += dt.timedelta(days=n)
    return out


def lunar(d):
    """國曆 → (農曆年, 月, 日, 閏月)。"""
    for y in (d.year, d.year - 1):
        if 0 <= y - _FROM < len(_TABLE):
            for m, lp, a, n in _months(y):
                if a <= d < a + dt.timedelta(days=n):
                    return y, m, (d - a).days + 1, lp
    return None


def solar(y, m, d):
    """農曆 → 國曆。那個月沒有那一天就回傳 None。"""
    if not 0 <= y - _FROM < len(_TABLE):
        return None
    return next((a + dt.timedelta(days=d - 1) for k, lp, a, n in _months(y) if k == m and not lp and 1 <= d <= n), None)


def say_lunar(m, d, leap=False):
    day = "初十" if d == 10 else "二十" if d == 20 else "三十" if d == 30 else "初十廿"[d // 10] + "一二三四五六七八九"[d % 10 - 1]
    return ("閏" if leap else "") + (_MON[m - 1] if m <= 10 else ("十一", "十二")[m - 11]) + "月" + day


def _calendar(user, today):
    if re.search(r"(今天|現在|今日)(是)?(農曆|舊曆|陰曆)|(農曆|舊曆|陰曆).{0,4}(今天)", user) and re.search(r"幾|多少|哪|什麼|[？?嗎]", user) and len(user) < 20:
        x = lunar(today)
        return f"今天是農曆{say_lunar(*x[1:])}。國曆是 {today.month} 月 {today.day} 日，星期{'一二三四五六日'[today.weekday()]}。" if x else None
    q = re.search(r"哪一?天|什麼時候|幾月幾[號日]|幾[號日]|星期幾|國曆", user)
    if not q or len(user) > 26 or re.search(r"提醒|記得|放假|連假|出國|去|回|要|想", user):
        return None
    y = today.year + (2 if "後年" in user else 1 if "明年" in user else 0)
    fixed = re.search(r"今年|明年|後年", user)
    if m := re.search(r"(?:農曆|舊曆|陰曆)\s*(正|十[一二]?|[一二三四五六七八九臘]|\d{1,2})\s*月\s*(初[一二三四五六七八九十]|廿[一二三四五六七八九]?|[二三]?十[一二三四五六七八九]?|\d{1,2})", user):
        mon = 1 if m[1] == "正" else 12 if m[1] == "臘" else int(_cn(m[1]) or 0)
        day = int(_cn(m[2].replace("初", "").replace("廿", "二十")) or 0)
        name = "農曆" + (say_lunar(mon, day) if 1 <= mon <= 12 and 1 <= day <= 30 else "")
        find = lambda y: solar(y, mon, day)
    elif "除夕" in user:
        name, find = "除夕", lambda y: (solar(y, 1, 1) or dt.date.max) - dt.timedelta(days=1)
    elif w := next((w for w in _FEAST if w in user), None):
        name, find = {"過年": "大年初一"}.get(w, w), lambda y: solar(y, *_FEAST[w])
    else:
        return None
    d = find(y) if fixed else next((x for k in (today.year - 1, today.year, today.year + 1) if (x := find(k)) and x >= today), None)
    if not d or d.year > 2099:
        return None
    n = (d - today).days
    return f"{d.year} 年的{name}是國曆 {d.year} 年 {d.month} 月 {d.day} 日，星期{'一二三四五六日'[d.weekday()]}" + (f"，還有 {n:,} 天。" if n > 0 else "，就是今天。" if n == 0 else "，已經過了。")


def _later(user, today):
    m = re.search(r"(?:從)?(?:今天|現在)?(?:開始)?(?:算起|起算|起|算)?[，, ]*(?:再過|再|過)?\s*(\d{1,5}|[一二兩三四五六七八九十百千]+)\s*個?\s*(天|日|週|星期|禮拜|月)\s*(後|之後|以後|前|以前|之前)\s*(?:是|會是)\s*(?:哪一?天|幾月幾[號日]|幾[號日]|星期幾|禮拜幾|什麼日子)", user)
    if not m or len(user) > 32 or not (n := int(_cn(m[1]) or 0)):
        return None
    n = -n if "前" in m[3] else n
    try:
        if m[2] == "月":
            from .lease import _month
            d = _month(today, n)
        else:
            d = today + dt.timedelta(days=n * (1 if m[2] in "天日" else 7))
    except (ValueError, OverflowError):
        return None
    return f"{m[1]}{' ' if m[1][0].isdigit() else ''}{'個' if m[2] in ('月', '星期', '禮拜') else ''}{m[2]}{'前' if n < 0 else '後'}是 {d.year} 年 {d.month} 月 {d.day} 日，星期{'一二三四五六日'[d.weekday()]}。" + ("\n今天不算，從明天開始數第 1 天。" if n > 0 and m[2] in "天日" else "")


_UNIT = {"面積": {"公頃": 10000, "坪": 400 / 121, "甲": 9699.17, "分地": 969.917, "平方公尺": 1, "平方米": 1, "平方公里": 1e6, "英畝": 4046.8564},
         "重量": {"公斤": 1000, "台斤": 600, "斤": 600, "兩": 37.5, "公克": 1, "克": 1, "磅": 453.59237, "盎司": 28.349523, "公噸": 1e6},
         "長度": {"公里": 1000, "公尺": 1, "公分": .01, "台尺": 10 / 33, "英吋": .0254, "吋": .0254, "英尺": .3048, "英里": 1609.344, "英哩": 1609.344, "碼": .9144},
         "容量": {"公升": 1000, "毫升": 1, "cc": 1, "加侖": 3785.4118, "大匙": 15, "小匙": 5, "茶匙": 5}}
_ALL = {u: (k, v) for k, us in _UNIT.items() for u, v in us.items()}
_US = "|".join(sorted(_ALL, key=len, reverse=True))


def _show(x):
    return f"{x:,.0f}" if abs(x - round(x)) < 1e-6 or abs(x) >= 1000 else f"{x:,.2f}".rstrip("0").rstrip(".") if abs(x) >= .1 else f"{x:.3g}"


def _units(user):
    m = re.fullmatch(rf"[，, ]*(?:請問|那)?\s*(?P<n>\d[\d,]*(?:\.\d+)?|半|[一二兩三四五六七八九十百千]+)\s*(?P<a>{_US})\s*(?:等於|是|有|換成|換算成|大概|約|大約)*\s*(?:幾|多少)\s*(?P<b>{_US})(?:呢|啊)?[？?。 ]*", user, re.I)
    if m:
        a, b = m["a"].lower(), m["b"].lower()
        (ka, va), (kb, vb) = _ALL[a], _ALL[b]
        n = .5 if m["n"] == "半" else _cn(m["n"])
        if ka != kb or n is None:
            return None
        say = f"{m['n']}{' ' if m['n'][0].isdigit() else ''}{a}是 {_show(n * va / vb)} {b}。"
        if {a, b} == {"公頃", "坪"} or {a, b} == {"平方公尺", "坪"}:
            say += "\n1 坪大約是 3.3 平方公尺，差不多兩張榻榻米大。" + ("1 公頃是 10,000 平方公尺，也就是一百公尺見方。" if "公頃" in (a, b) else "")
        return say
    if (m := re.fullmatch(r"(?:請問)?(華氏|攝氏)\s*(-?\d+(?:\.\d+)?)\s*度(?:是|等於)?(?:幾|多少)度?[？?。 ]*", user)):          # 沒說換成哪一種：就是另一種
        return _units(f"{m[1]}{m[2]}度是{'攝氏' if m[1] == '華氏' else '華氏'}幾度")
    if m := re.fullmatch(r"[，, ]*(?:請問)?\s*(華氏|攝氏)?\s*(-?\d+(?:\.\d+)?)\s*(?:度)?\s*(?:°?([FC]))?\s*(?:是|等於)\s*(攝氏|華氏)\s*(?:幾|多少)\s*度?[？?。 ]*", user, re.I):
        x, to = float(m[2]), m[4]
        y = (x - 32) * 5 / 9 if to == "攝氏" else x * 9 / 5 + 32
        return f"{'華氏' if to == '攝氏' else '攝氏'} {m[2]} 度是{to} {_show(round(y, 1))} 度。"
    return None


_FR = r"([一二兩三四五六七八九十\d]+)\s*分之\s*([一二兩三四五六七八九十\d]+)"


def _fractions(user):
    m = re.search(_FR + r"\s*(加上?|減掉?|減去|乘以?|除以|\+|-|×|÷)\s*" + _FR, user)
    if not m or len(user) > 34:
        return None
    a, b, c, d = (int(_cn(m[i]) or 0) for i in (2, 1, 5, 4))
    if not (a and b and c and d) or max(a, b, c, d) > 999:
        return None
    x, y, op = Fraction(a, b), Fraction(c, d), {"加": "+", "減": "-", "乘": "×", "除": "÷"}.get(m[3][0], m[3][0])
    r = {"+": x + y, "-": x - y, "×": x * y, "÷": x / y}[op]
    f = lambda z: f"{z.numerator}/{z.denominator}" if z.denominator > 1 else str(z.numerator)
    say = f"{a}/{b} {op} {c}/{d} ＝ {f(r)}"
    whole = "" if r.denominator == 1 or abs(r) < 1 else f"（也就是 {int(r)} 又 {f(abs(r) - int(abs(r)))}）"
    if op in "+-":
        k = b * d // math.gcd(b, d)
        a2, c2 = a * k // b, c * k // d
        t, word = (a2 + c2, "加") if op == "+" else (a2 - c2, "減")
        say += whole + "\n" + (f"教的時候這樣說：\n1. {'分母一樣，直接算。' if b == d else f'分母不一樣，不能直接{word}。先找 {b} 和 {d} 都能整除的數，最小的是 {k}。'}\n"
                                + (f"2. {'，'.join(f'{p}/{q} 換成 {r2}/{k}' for p, q, r2 in ((a, b, a2), (c, d, c2)) if q != k)}，大小沒有變。\n3. " if b != d else "2. ") + f"上面的數字{'加' if op == '+' else '減'}起來：{a2} {op} {c2} ＝ {t}，所以是 {t}/{k}" + (f"，再約成 {f(r)}" if f(r) != f"{t}/{k}" else "") + "。"
                                + (f"\n可以真的畫一條長方形，切成 {k} 格，先塗 {a2} 格，再{'塗' if op == '+' else '擦掉'} {c2} 格給他看。" if k <= 24 and 0 <= t <= k else ""))
    else:
        say += whole + "\n" + ("教的時候這樣說：上面乘上面，下面乘下面，最後再約分。" if op == "×" else f"教的時候這樣說：除以 {c}/{d}，就是乘以倒過來的 {d}/{c}，再上面乘上面、下面乘下面。")
    return say


_AMT = r"(\d[\d,]*(?:\.\d+)?|[一二兩三四五六七八九十]+)\s*(萬|千|百)?\s*(\d(?!\d)|[一二兩三四五六七八九](?![十百千萬]))?\s*(千|百)?"


def _amount(m):
    n = _cn(m[1])
    if n is None:
        return 0
    u = {"萬": 10000, "千": 1000, "百": 100}.get(m[2], 1)
    n *= u
    if m[3] and u > 1:
        n += (_cn(m[3]) or 0) * ({"千": 1000, "百": 100}[m[4]] if m[4] else u // 10)
    return int(n)


_KIN = r"外孫女?|孫子女?|孫女|孫|外甥女?|姪子|姪女|侄子|侄女|兒子|女兒|媳婦|女婿|小孩|孩子|晚輩|長輩|爸媽|兄弟|姐妹|姊妹|員工|同事|鄰居小孩|朋友|親戚|大人|老人家?"
_N = r"\d{1,3}|[一二兩三四五六七八九十]{1,3}"


class Gifts:
    """「孫子三個、外甥兩個，一個人包一千二，要準備多少？」「孫子改包兩千」：幾個人乘多少錢，接著改也算得對。"""
    def __init__(self):
        self.rows = []

    def hear(self, user):
        rows, self.rows = self.rows, []
        if len(user) > 70:
            return None
        if rows and (m := re.search(rf"({_KIN})(?:的)?(?:都|就)?(?:改|換)?(?:成|為)?(?:每人|一個人|各)?(?:改)?(?:包|給|發|送|成)\s*" + _AMT, user)) and len(user) < 24:
            n, hit = _amount((m[0], *m.groups()[1:])), [r for r in rows if r[0][:1] == m[1][:1]]
            if n >= 50 and hit:
                return self._say([(w, k, n if (w, k, e) in hit else e) for w, k, e in rows])
        if rows and (m := re.search(rf"({_KIN})(?:是|改成|有|變成|其實)*\s*({_N})\s*(?:個|位)", user)) and len(user) < 20 and any(r[0][:1] == m[1][:1] for r in rows):
            return self._say([(w, int(_cn(m[2])) if w[:1] == m[1][:1] else k, e) for w, k, e in rows])
        who = [(a or d, int(_cn(b or c) or 0)) for a, b, c, d in re.findall(rf"({_KIN})(?:有|是)?\s*({_N})\s*(?:個|位)|({_N})\s*(?:個|位)({_KIN})", user)]
        each = re.search(r"(?:一個人|每個人|每人|一人|每個|每位|各|一個)(?:都)?(?:要)?(?:包|給|發|送)?\s*" + _AMT, user)
        if not who or not each or not all(k for _, k in who) or not re.search(r"包|給|發|送|紅包", user) or not re.search(r"多少|總共|一共|準備", user) or (n := _amount((each[0], *each.groups()))) < 50:
            return None
        return self._say([(w, k, n) for w, k in who])

    def _say(self, rows):
        self.rows = rows
        t = sum(k * e for _, k, e in rows)
        one = f"{sum(k for _, k, _ in rows)} 個人，每人 {rows[0][2]:,} 元" if len({e for *_, e in rows}) == 1 else "；".join(f"{w} {k} 個，每人 {e:,} 元，共 {k * e:,} 元" for w, k, e in rows)
        return f"總共要準備 {t:,} 元。\n{one}。" + ("\n過年前銀行換新鈔要排隊，早點去換。" if t >= 1000 else "")


class Budget:
    """「薪水三萬八，房租一萬二，吃飯八千，還可以存多少？」「存到三十萬要多久？」"""
    def __init__(self):
        self.left = 0

    def hear(self, user, today=None):
        today, left, self.left = today or dt.date.today(), self.left, 0
        if len(user) > 90 or re.search(r"利率|利息|報酬|投資|定存|貸款", user):
            return None
        if left > 0 and (m := re.search(r"(?:存到?|存夠|要存)\s*" + _AMT + r"\s*(?:元|塊)?", user)) and re.search(r"多久|幾個?月|幾年|什麼時候", user) and len(user) < 24:
            goal = _amount(m)
            if goal < 1000:
                return None
            n = math.ceil(goal / left)
            from .lease import _month
            d = _month(today, n)
            self.left = left
            return f"每個月都存 {left:,} 元的話，要 {n} 個月" + (f"，差不多 {n // 12} 年" + (f"又 {n % 12} 個月" if n % 12 else "") if n >= 12 else "") + f"，大概 {d.year} 年 {d.month} 月存到 {goal:,} 元。\n這是每個月一毛都沒有多花才算得到。留一點給臨時要用的錢，一個月存八成（{int(left * .8):,} 元）的話，要 {math.ceil(goal / (left * .8))} 個月。"
        if not re.search(r"(還|可以|能)?.{0,3}(存|剩下?|餘)(下)?.{0,3}(多少|幾)|夠不夠|夠用嗎|夠嗎", user):
            return None
        inc, out = 0, []
        for s in re.split(r"[，,、。；;？?\n](?!\d{3})", user):
            m = re.search(r"(?P<w>[\u4e00-\u9fff]{1,8}?)(?:是|要|花|給|有|大概|大約|約|每個?月|一個月)*\s*" + _AMT + r"\s*(?:元|塊錢?)?$", s.strip())
            if not m or re.search(r"存|剩", s):
                continue
            n = _amount((m[0], *m.groups()[1:]))
            if n < 100:
                return None
            w = re.sub(r"^(我|我們|我家)?(一個月|每個?月)?(的)?", "", m["w"]) or m["w"]
            if re.search(r"薪|收入|退休金|月退|年金", w):
                inc += n
            else:
                out.append((w, n))
        if not inc or not out:
            return None
        self.left = inc - sum(n for _, n in out)
        say = f"{inc:,} 減掉" + "、".join(f"{w} {n:,}" for w, n in out) + (f"，還剩 {self.left:,} 元。" if self.left >= 0 else f"，不夠，還差 {-self.left:,} 元。")
        if self.left <= 0:
            return say + "\n先看哪一項可以少一點，固定要付的（房租、保險）先留，其他的再分。"
        if self.left < inc * .1:
            return say + "\n剩得很少，水電、電話、看病還沒扣，這樣會很緊。先看哪一項可以少一點，不要急著存。"
        return say + f"\n這是最多可以存的。水電、電話、保險、看病、紅白包你沒說到，記得扣掉。實際一點，領到錢當天先轉 {round(self.left * .7, -2):,.0f} 元到另一個戶頭，剩下的當零用，比較存得住。"


def _now(user):
    if not re.fullmatch(r"(小管家)?[，, ]*(請問|欸|那)?(現在|目前)(是)?(幾點|什麼時間)(了|啊|呢|幾分)*[？?。 ]*", user.strip()):
        return None
    t = dt.datetime.now()
    w = "半夜" if t.hour < 5 else "早上" if t.hour < 12 else "中午" if t.hour < 13 else "下午" if t.hour < 18 else "晚上"
    return f"現在是{w} {t.hour % 12 or 12} 點 {t.minute} 分。"


def _festival(user, today):
    """「距離過年還有幾天」「中秋節是哪一天」。"""
    if len(user) > 24 or not re.search(r"幾天|多久|哪一?天|幾號|什麼時候|幾月", user) or re.search(r"放假|連假|放幾天|車票|訂|買|吃|去", user):
        return None
    got = feast(user, today)
    if not got:
        return None
    name, d = got
    n = (d - today).days
    return f"今天就是{name}。" if not n else f"{name}是 {d.year} 年 {d.month} 月 {d.day} 日（週{'一二三四五六日'[d.weekday()]}），還有 {n} 天。"


def feast(user, today, year=None):
    """句子裡說的節日，下一次是哪一天：(名稱, 日期)。year：指定哪一年的。"""
    y = today.year
    sunday = lambda y: dt.date(y, 5, 1) + dt.timedelta(days=(6 - dt.date(y, 5, 1).weekday()) % 7 + 7)
    for rx, name, f in ((r"除夕", "除夕", lambda y: solar(y, 1, 1) - dt.timedelta(days=1)), (r"過年|春節|大年初一|農曆年", "農曆新年（大年初一）", lambda y: solar(y, 1, 1)), (r"元宵", "元宵節", lambda y: solar(y, 1, 15)), (r"端午", "端午節", lambda y: solar(y, 5, 5)),
                        (r"七夕", "七夕", lambda y: solar(y, 7, 7)), (r"中元", "中元節", lambda y: solar(y, 7, 15)), (r"中秋", "中秋節", lambda y: solar(y, 8, 15)), (r"重陽", "重陽節", lambda y: solar(y, 9, 9)), (r"元旦|跨年", "元旦", lambda y: dt.date(y, 1, 1)),
                        (r"聖誕", "聖誕節", lambda y: dt.date(y, 12, 25)), (r"母親節", "母親節", sunday), (r"父親節", "父親節", lambda y: dt.date(y, 8, 8)), (r"(?<![\d])(國慶|雙十)", "國慶日", lambda y: dt.date(y, 10, 10))):
        if re.search(rx, user):
            d = f(year) if year else next((x for k in (y - 1, y, y + 1, y + 2) if (x := f(k)) and x >= today), None)
            return (name, d) if d else None
    return None


def _big(s) -> float | None:
    """「三百五」「一萬二千」「十二萬」→ 數字。"""
    a, k, b = s.partition("萬")
    x = _cn(a) if a else None
    if not k:
        return x
    y = _cn(b) if b else 0
    return None if x is None or y is None else x * 10000 + (y * 1000 if len(b) == 1 and b not in "零" else y)


_OPS = {"加": "+", "減": "-", "減掉": "-", "扣掉": "-", "乘": "*", "乘以": "*", "乘上": "*", "除以": "/", "+": "+", "-": "-", "*": "*", "x": "*", "X": "*", "×": "*", "÷": "/", "/": "/"}
_NUMS = r"(?:\d[\d,]*(?:\.\d+)?[萬千百]?|[零一二兩三四五六七八九十百千萬]+)"
_SUM = re.compile(rf"(?:請問|幫我算|算一下|幫我算一下|那)?[，, ]*({_NUMS}(?:\s*(?:減掉|扣掉|乘以|乘上|除以|[加減乘+\-*xX×÷/])\s*{_NUMS})+)\s*(?:等於|是|總共|=)*(?:多少|幾)?(?:錢|元)?(?:呢|啊)?[？?。= ]*")


def sums(user) -> str | None:
    """「三百五乘以十二是多少」：程式算，不用等。"""
    m = _SUM.fullmatch(user.strip())
    if not m or not re.search(r"[加減乘除]|多少|[=？?×÷*+]", user) or re.fullmatch(r"[\d/\- ]+[？?]?", user.strip()):
        return None
    from .tools import calc
    def num(s):
        k = {"萬": 10000, "千": 1000, "百": 100}.get(s[-1]) if s[0].isdigit() else None
        return float(s[:-1].replace(",", "")) * k if k else _big(s)
    parts = re.split(rf"({_NUMS})", m[1].replace(" ", ""))
    ns = [num(x) for x in parts[1::2]]
    ops = [_OPS.get(x) for x in parts[2:-1:2]]
    if None in ns or None in ops:
        return None
    show = lambda v: f"{v:,.0f}" if v == int(v) else f"{v:,}"
    try:
        r = calc("".join(f"{v:.10g}{o}" for v, o in zip(ns, [*ops, ""])))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
        return "0 不能當除數，這題沒有答案。" if "/" in ops and 0 in ns[1:] else None
    say = {"+": "＋", "-": "－", "*": "×", "/": "÷"}
    return show(ns[0]) + "".join(f" {say[o]} {show(v)}" for o, v in zip(ops, ns[1:])) + (" ＝ " if abs(r * 100 - round(r * 100)) < 1e-6 else " 大約是 ") + (f"{r:,.0f}" if abs(r - round(r)) < 1e-9 else f"{r:,.2f}".rstrip("0").rstrip(".")) + "。"


_DAYOF = r"(?:星期|禮拜|週|周)幾"


def _say_day(d, today) -> str:
    n = (d - today).days
    return f"{d.year} 年 {d.month} 月 {d.day} 日，星期{'一二三四五六日'[d.weekday()]}，" + (f"還有 {n:,} 天。" if n > 0 else f"{-n:,} 天前。" if n else "就是今天。")


def weekday(user, today) -> str | None:
    """「下個月五號禮拜幾」「3 月 8 日是星期幾」。"""
    m = re.fullmatch(rf"(?:請問|那)?(?P<y>(?:19|20)\d\d\s*年|今年|明年|去年|後年)?的?(?:(?P<k>這個?月|下個?月|下下個?月|上個?月)|(?P<m>\d{{1,2}}|[一二三四五六七八九十]{{1,2}})\s*月)?\s*的?(?P<d>\d{{1,2}}|[一二三四五六七八九十廿]{{1,3}})\s*[號日]\s*(?:那天)?(?:是|會是)?(?:{_DAYOF})(?:呢|啊)?[？?。 ]*", user.strip())
    if not m:
        return None
    y, mo, d = today.year, today.month, int(_cn(m["d"].replace("廿", "二十")) or 0)
    if m["y"]:
        y = int(m["y"][:4]) if m["y"][0].isdigit() else y + {"今": 0, "明": 1, "去": -1, "後": 2}[m["y"][0]]
    if m["m"]:
        mo = int(_cn(m["m"]) or 0)
    elif m["k"]:
        k = mo - 1 + (2 if m["k"].startswith("下下") else 1 if m["k"][0] == "下" else -1 if m["k"][0] == "上" else 0)
        y, mo = y + k // 12, k % 12 + 1
    try:
        x = dt.date(y, mo, d)
    except ValueError:
        return f"{mo} 月沒有 {d} 日。" if 1 <= mo <= 12 and d <= 31 else None
    if m["m"] and not m["y"] and (today - x).days > 60:          # 只說幾月幾號，過很久了就是明年的
        x = x.replace(year=y + 1) if not (mo == 2 and d == 29) else x
    return _say_day(x, today)


def shift(user, before, today=None) -> str | None:
    """「那往後推三天呢」：從剛剛說的那一天算。before 是上一個回答。"""
    today = today or dt.date.today()
    m = re.fullmatch(r"(?:那|如果|要是|再|從那天)*(?P<a>往後|延後|往前|提前|提早|晚|早|過|加|減)(?:推|延|移|算)?(?:再)?\s*(?P<n>\d{1,3}|[一二兩三四五六七八九十]{1,3})\s*個?\s*(?P<u>天|日|週|周|星期|禮拜|月)(?:後)?(?:是|呢|的話|哪一?天|幾月幾號|幾號|(?:星期|禮拜|週)幾)*[？?。 ]*", user.strip())
    if not m:
        return None
    ds = {dt.date(int(a), int(b), int(c)) for a, b, c in re.findall(r"((?:19|20)\d\d) 年 (\d{1,2}) 月 (\d{1,2}) 日", before)}
    if not ds and (one := re.findall(r"(?<!\d)(\d{1,2}) 月 (\d{1,2}) 日", before)) and len(set(one)) == 1:
        x = dt.date(today.year, int(one[0][0]), int(one[0][1]))
        ds = {x if (today - x).days < 60 else x.replace(year=today.year + 1)}
    if len(ds) != 1:
        return None
    n = int(_cn(m["n"]) or 0) * (-1 if re.search("前|早|減", m["a"]) else 1)
    if m["u"] == "月":
        from .lease import _month
        d = _month(ds.pop(), n)
    else:
        d = ds.pop() + dt.timedelta(days=n * (1 if m["u"] in "天日" else 7))
    return _say_day(d, today)


def _span_day(user, today):
    """「下禮拜三是幾號」。"""
    from .think import span
    m = re.fullmatch(r"(?:請問|那)?(?P<d>(?:這|下下?|上)個?(?:週|周|星期|禮拜)[一二三四五六日天]|大後天|後天|明天|昨天|前天)(?:是|會是)?(?:幾月)?(?:幾[號日]|哪一?天)(?:呢|啊)?[？?。 ]*", user)
    got = span(m["d"], today) if m else None
    return _say_day(got[0], today) if got and got[0] == got[1] else None


def _shop(user):
    """「2000 打八折」「三個人平分 2450」「50 萬存一年利率 1.7 利息多少」。"""
    show = lambda v: f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}".rstrip("0").rstrip(".")
    s = re.sub(r"[？?。！! ，,]+$|^(請問|那|幫我算一?下?)[，, ]*", "", user.strip())
    s = re.sub(r"(?<=\d)\s+(?=[萬千百])", "", s)
    if m := re.fullmatch(rf"(?P<n>{_NUMS})\s*(?:元|塊)?(?:的東西)?(?:的|打|，打|,打)\s*(?P<d>[一二兩三四五六七八九]{{1,2}}|[1-9]\d?)\s*折(?:後|完)?(?:是|要|等於|變)?(?:多少|幾)?(?:錢|元|塊)?", s):
        k = m["n"]
        n = float(k[:-1].replace(",", "")) * {"萬": 10000, "千": 1000, "百": 100}[k[-1]] if k[0].isdigit() and k[-1] in "萬千百" else _big(k)
        x = "".join(str("零一二三四五六七八九".index(c.replace("兩", "二"))) for c in m["d"]) if not m["d"].isdigit() else m["d"]
        r = int(x) / (10 if len(x) == 1 else 100)
        return f"{show(n)} 打{' ' + m['d'] + ' ' if m['d'].isdigit() else m['d']}折是 {show(round(n * r, 2))} 元，省 {show(round(n * (1 - r), 2))} 元。" if n else None
    a = re.fullmatch(rf"(?P<p>\d{{1,3}}|[二兩三四五六七八九十]{{1,3}})\s*個?(?:人|家)\s*(?:平分|分攤|平均分|分)\s*(?P<n>{_NUMS})\s*(?:元|塊)?(?:一個?人|每個?人|一人)?(?:要|付|出|是|多少|錢|幾)*", s) or \
        re.fullmatch(rf"(?P<n>{_NUMS})\s*(?:元|塊)?[，, ]*(?P<p>\d{{1,3}}|[二兩三四五六七八九十]{{1,3}})\s*個?(?:人|家)\s*(?:平分|分攤|平均分|分)[，, ]*(?:一個?人|每個?人|一人)?(?:要|付|出|是|多少|錢|幾)*", s)
    if a:
        k = a["n"]
        n = float(k[:-1].replace(",", "")) * {"萬": 10000, "千": 1000, "百": 100}[k[-1]] if k[0].isdigit() and k[-1] in "萬千百" else _big(k)
        q = int(_cn(a["p"].replace("兩", "二")) or 0)
        if not n or q < 2:
            return None
        if n != int(n) or n % q == 0:
            return f"一個人 {show(round(n / q, 2))} 元。"
        x, more = int(n // q), int(n % q)
        return f"一個人 {x:,} 元，還多 {more} 元。\n最簡單：{more} 個人付 {x + 1:,} 元，其他 {q - more} 個人付 {x:,} 元。"
    m = re.fullmatch(rf"(?:存|定存)?\s*(?P<n>{_NUMS})\s*(?:元|塊)?(?:定存|存)?[，, ]*(?:年?利率)\s*(?:是|為)?\s*(?P<r>\d{{1,2}}(?:\.\d+)?)\s*[%％]?[，, ]*(?:存|放)?\s*(?P<y>\d{{1,2}}|[一二兩三四五六七八九十]|半)\s*年(?:的)?[，, ]*(?:利息|可以(?:拿|領)|會有)+(?:是|有|會)*(?:多少|幾)(?:利息|錢|元)*", s)
    if m:
        k = m["n"]
        n = float(k[:-1].replace(",", "")) * {"萬": 10000, "千": 1000, "百": 100}[k[-1]] if k[0].isdigit() and k[-1] in "萬千百" else _big(k)
        y, r = .5 if m["y"] == "半" else float(_cn(m["y"].replace("兩", "二")) or 0), float(m["r"])
        if not n or not y or r > 20:
            return None
        return f"{show(n)} × {show(r)}% × {show(y)} 年 ＝ 利息 {n * r / 100 * y:,.0f} 元。" + ("\n這是每年把利息領出來的算法；利滾利會再多一點。" if y > 1 else "") + "\n要不要繳稅、會不會扣二代健保，看你全部的利息加起來多少。"
    return None


def _run(user):
    """「1 加到 100 是多少」。"""
    m = re.fullmatch(r"(?:請問)?(?:從)?\s*(\d{1,6}|一)\s*(?:一直)?加到\s*(\d{1,6}|[一二三四五六七八九]?[十百千])\s*(?:總共|一共)?(?:是|等於)?(?:多少)?[？?。= ]*", user)
    a, b = (int(_cn(m[1]) or 0), int(_cn(m[2]) or 0)) if m else (1, 0)
    return f"{a:,} 加到 {b:,} ＝ {(a + b) * (b - a + 1) // 2:,}。\n算法：頭尾相加 {a + b:,}，乘以有幾個數 {b - a + 1:,}，再除以 2。" if b > a else None


def _odds(user, today):
    """零碎的：BMI、換匯、一公升多少錢、一個月存多少、抽籤、幾月有幾天、閏年、一打。"""
    import random
    s = re.sub(r"[？?。！! ]+$|^(請問|那|幫我算一?下?|幫我)[，, ]*", "", user.strip())
    s = re.sub(r"(?<=\d)\s+|\s+(?=\d)", "", s)
    num = lambda x: float(x.replace(",", ""))
    show = lambda v: f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}".rstrip("0").rstrip(".")
    if re.search(r"BMI|身體質量", s, re.I) and (h := re.search(r"(1\d\d(?:\.\d+)?)(?:公分|cm)?", s, re.I)) and (w := re.search(r"(?<![\d.])(\d{2,3}(?:\.\d+)?)(?:公斤|kg)", s, re.I)):
        b = num(w[1]) / (num(h[1]) / 100) ** 2
        lo, hi = 18.5 * (num(h[1]) / 100) ** 2, 24 * (num(h[1]) / 100) ** 2
        return f"BMI 是 {b:.1f}，" + ("太輕了。" if b < 18.5 else "在正常範圍。" if b < 24 else "有一點過重。" if b < 27 else "到肥胖的範圍了。") + f"\n台灣的標準是 18.5 到 24。{show(num(h[1]))} 公分的話，大約 {lo:.0f} 到 {hi:.0f} 公斤。\n這是給大人看的；年紀大的人稍微重一點沒關係，不要急著減，先問醫生。"
    if (m := re.fullmatch(r"(?:美金|美元|日幣|日圓|歐元|人民幣|港幣|韓元)?(\d[\d,]*(?:\.\d+)?)(?:元|塊)?(美金|美元|日幣|日圓|歐元|人民幣|港幣|韓元)?[，, ]*匯率(?:是)?(\d+(?:\.\d+)?)[，, ]*(?:換成?|是|等於|要)*(?:多少)?(?:台幣|臺幣|錢)*(?:是)?(?:多少)?", s)):
        return f"{show(num(m[1]))} × {m[3]} ＝ 台幣 {num(m[1]) * num(m[3]):,.0f} 元。拿外幣去換台幣，看銀行牌價的「買進」；要買外幣，看「賣出」。"
    if (m := re.search(r"一(?P<u>公升|斤|公斤|個|盒|包|瓶|張|人|度|坪|天|小時|片)(?:是|要)?(?P<p>\d[\d,]*(?:\.\d+)?)(?:元|塊)?[，, ]*(?:加|買|用|住|總共|有)?(?:了)?(?P<n>\d[\d,]*(?:\.\d+)?)(?P=u)(?:是|要|總共|一共)*(?:多少|幾)(?:錢|元|塊)*$", s)) and m.start() <= 6:
        return f"{m['p']} × {m['n']} ＝ {show(round(num(m['p']) * num(m['n']), 2))} 元。"
    if (m := re.fullmatch(rf"(?:我)?(?:想|要)*(?:一年(?:想|要)*存|存一年|一年存)(?P<n>{_NUMS})(?:元|塊)?[，, ]*(?:一個月|每個?月)(?:要)?存?(?:多少|幾)(?:錢|元)?", s)):
        k = m["n"]
        n = num(k[:-1]) * {"萬": 10000, "千": 1000, "百": 100}[k[-1]] if k[0].isdigit() and k[-1] in "萬千百" else _big(k)
        return f"一個月存 {show(math.ceil(n / 12))} 元。（{show(n)} ÷ 12）" if n else None
    if (m := re.fullmatch(r"(?:抽籤|抽一個|選一個|抽)[，,：: ]*(?P<x>.+?)(?:[，, ]*(?:選|抽|挑)(?:一個|一位|誰)?)?", s)) and 2 <= len(xs := [x for x in re.split(r"[、，, ]+|和|跟", m["x"]) if x]) <= 30 and all(len(x) <= 8 for x in xs):
        return f"抽到：{random.choice(xs)}。（{len(xs)} 個裡面隨機選的，要再抽一次就再說一遍。）"
    if re.fullmatch(r"(?:擲|丟|骰)(?:一下|一個|一顆)?骰子?", s):
        return f"{random.randint(1, 6)} 點。"
    if (m := re.fullmatch(r"(今年|明年|去年|(?:19|20)\d\d年?)?(?:的)?(\d{1,2}|十[一二]?|[一二三四五六七八九])月(?:有|總共|一共|是)*幾天", s)) and 1 <= (k := int(_cn(m[2]) or 0)) <= 12:
        import calendar
        y = int(m[1][:4]) if m[1] and m[1][0].isdigit() else today.year + {"明年": 1, "去年": -1}.get(m[1], 0)
        return f"{k} 月有 {calendar.monthrange(y, k)[1]} 天" + (f"（{y} 年{'是' if calendar.isleap(y) else '不是'}閏年）。" if k == 2 else "。")
    if m := re.fullmatch(r"(今年|明年|後年|(?:19|20)\d\d年?)是?(?:不是)?閏年嗎?", s):
        import calendar
        y = int(m[1][:4]) if m[1][0].isdigit() else today.year + {"今年": 0, "明年": 1, "後年": 2}[m[1]]
        z = next(x for x in range(y + 1, y + 9) if calendar.isleap(x))
        return f"{'是' if calendar.isleap(y) else '不是'}。{y} 年 2 月有{' 29' if calendar.isleap(y) else ' 28'} 天，下一個閏年是 {z} 年。"
    if m := re.fullmatch(r"([一二兩三四五六七八九十\d]+)打(?:是|有|等於)?(?:幾個|多少個?|幾瓶|幾顆|幾支)", s):
        return f"{m[1]}打是 {int(_cn(m[1].replace('兩', '二')) or 0) * 12} 個。"
    return None


def _between(user):
    """「兩點到五點四十中間幾個小時」「十一點半睡到六點十分，睡了幾個小時」。"""
    t = r"(早上|上午|凌晨|清晨|中午|下午|傍晚|晚上|半夜)?\s*(\d{1,2}|十[一二]?|[一二兩三四五六七八九])\s*[點:：]\s*(半|整|\d{1,2}|[一二三四五]?十[一二三四五六七八九]?|[零〇][一二三四五六七八九]|[一二三四五六七八九])?\s*分?"
    m = re.search(rf"{t}\s*(?P<v>[\u4e00-\u9fff]{{0,4}}?)(?:到|至|睡到|做到|~|～|-)\s*{t}", user)
    if not m or len(user) > 40 or not re.search(r"(幾|多少)個?(小時|鐘頭)|多久|多少時間", user) or not re.search(r"睡|中間|一共|總共|是|有|等於|多久|幾個|多少", user):
        return None
    num = lambda x: 30 if x == "半" else 0 if not x or x == "整" else int(_cn(x.lstrip("零〇").replace("兩", "二")) or 0)
    def at(p, h, n):
        h = num(h)
        return (h % 12 + 12 if p in ("下午", "傍晚", "晚上") or p == "中午" and h < 11 else 0 if p in ("半夜", "凌晨") and h == 12 else h) * 60 + num(n)
    g = m.groups()
    x, y = at(*g[0:3]), at(*g[-3:])
    if max(x, y) >= 1500:
        return None
    sleep = "睡" in user
    if sleep and not g[0] and 7 <= x // 60 <= 11:
        x += 720
    if not sleep and g[0] and not g[-3] and y < x and y + 720 > x:          # 「下午兩點到五點」
        y += 720
    d = y - x
    d += 1440 if sleep and d <= 0 else 720 if d <= 0 else 0
    d %= 1440
    return (f"{'睡了' if sleep else '中間'} {d // 60} 小時" if d >= 60 else f"{'睡了' if sleep else '中間'}") + (f" {d % 60} 分鐘" if d % 60 or d < 60 else "") + "。"


def hear(user, today=None):
    today = today or dt.date.today()
    return _odds(user, today) or _run(user) or _span_day(user, today) or _shop(user) or _between(user) or _now(user) or sums(user) or weekday(user, today) or _festival(user, today) or _fractions(user) or _units(user) or _later(user, today) or _calendar(user, today)
