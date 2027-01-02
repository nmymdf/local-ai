"""小管家的本子：待辦、購物清單、記帳、量血壓、借錢還錢。東西放哪裡、誰的電話和生日記在「記得的事」（記憶與安全那一頁看得到）。
說一句就記一筆，查、加總、畫掉都由程式做，不經過 AI。沒叫我記的，第一次一定先問；只存在這台電腦。"""
from __future__ import annotations
import calendar
import datetime as dt
import re
from . import think
from .sensitive import scrub

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, n REAL, n2 REAL, unit TEXT NOT NULL DEFAULT '',
  who TEXT NOT NULL DEFAULT '', day TEXT NOT NULL, grp TEXT NOT NULL DEFAULT '', done TEXT NOT NULL DEFAULT '', batch INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS i_nkind ON notes(kind);
"""
_CN = r"[\d,，.]+\s*[萬千百]?|[一二兩三四五六七八九十百千萬零]+"
_YUAN = r"(?:元|塊錢?|圓)"
GROUPS = (("吃的", r"早餐|午餐|晚餐|宵夜|吃|餐|飯|麵|菜|肉|魚|水果|蛋|奶|咖啡|茶|飲料|便當|全聯|超市|點心|麵包|聚餐|買米|沙拉油|橄欖油"), ("交通", r"加油|油錢|停車|車票|高鐵|台鐵|火車|捷運|公車|計程車|uber|機票|過路費|修車|保養"),
          ("住", r"水電|電費|水費|瓦斯|房租|管理費|網路|電話費|修|家具|燈泡|清潔|衛生紙|房貸"), ("醫療", r"藥|看病|看牙|牙醫|醫院|診所|掛號|健檢|口罩|復健"),
          ("玩", r"電影|旅遊|門票|住宿|飯店|民宿|書$|書籍|KTV|展覽"), ("穿", r"衣|褲|鞋|襪|帽|包包"), ("人情", r"紅包|禮|奠儀|孝親|零用"), ("稅和保險", r"稅|保險|保費|健保|勞保"))
_BODY = {"血壓": "mmHg", "體重": "公斤", "血糖": "mg/dL", "體溫": "度", "心跳": "下", "脈搏": "下", "步數": "步"}
_YES = re.compile(r"(好|可以|要|對|記|OK|ok|嗯|是|麻煩|幫我|請|都|下來|進去|吧|啊|的|了|你|謝謝|[，,。！! ])+")
_NO = re.compile(r"(先)?(不用|不要|不必|算了|別記|不好)(了|記)?[，,。！! ]*(謝謝)?[。！! ]*")


def group(t) -> str:
    return next((g for g, rx in GROUPS if re.search(rx, t, re.I)), "其他")


def _n(s) -> float:
    s = s.replace(",", "").replace("，", "").strip()
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)\s*([萬千百])", s):
        return float(m[1]) * {"萬": 1e4, "千": 1e3, "百": 1e2}[m[2]]
    from .everyday import _big
    return float((_big(s) if "萬" in s else think._cn(s)) or 0)          # 「三萬」以前算成 0，整筆都沒記到


def _fmt(x) -> str:
    return f"{x:,.10g}"


def items(t) -> list[str]:
    """「蛋、醬油和衛生紙」→ 三樣。"""
    t = re.sub(r"[。！!~～]+$|(謝謝|好嗎|可以嗎)$", "", t.strip())
    out = [re.sub(r"^(還有|以及|然後|要|得|去)+|(要買|要做)$", "", x.strip(" ，,。；;")) for x in re.split(r"[、,，；;\n]|(?<=[\u4e00-\u9fffA-Za-z\d])(?:還有|以及|和|跟)(?=[\u4e00-\u9fffA-Za-z\d])", t)]
    return list(dict.fromkeys(scrub(y)[0][:60] for x in out if x for y in _glued(x)))


_GOODS = "牛奶 鮮奶 豆漿 優格 優酪乳 雞蛋 吐司 麵包 饅頭 白米 麵條 泡麵 冬粉 豆腐 青菜 高麗菜 菠菜 空心菜 花椰菜 番茄 洋蔥 紅蘿蔔 馬鈴薯 地瓜 蔥 薑 蒜頭 辣椒 香菇 木耳 蘋果 香蕉 橘子 芭樂 鳳梨 葡萄 木瓜 豬肉 牛肉 雞肉 雞腿 絞肉 排骨 魚 蝦子 蛤蜊 醬油 鹽巴 砂糖 沙拉油 橄欖油 麻油 米酒 白醋 烏醋 胡椒粉 咖啡 茶葉 果汁 餅乾 衛生紙 面紙 濕紙巾 垃圾袋 洗碗精 洗衣精 洗衣粉 沐浴乳 洗髮精 肥皂 牙膏 牙刷 電池 燈泡 保鮮膜 口罩 酒精 蛋 米 糖 鹽 醋".split()
_GLUE = re.compile("(?:" + "|".join(sorted(_GOODS, key=len, reverse=True)) + ")")


def _glued(x) -> list[str]:
    """「牛奶雞蛋」中間沒停：整串都是常買的東西才拆，不然買了牛奶會連雞蛋一起畫掉。"""
    got = _GLUE.findall(x)
    return got if len(got) > 1 and "".join(got) == x and all(len(g) > 1 for g in got) else [x]


def when(t, today=None) -> tuple[dt.date, str]:
    """這筆是哪一天的。沒說就是今天。回傳（日子, 用掉的字）。"""
    d = today or dt.date.today()
    for w, k in (("大前天", 3), ("前天", 2), ("昨天", 1), ("昨晚", 1), ("今天", 0), ("今早", 0), ("剛才", 0), ("剛剛", 0)):
        if w in t:
            return d - dt.timedelta(days=k), w
    if m := re.search(r"(\d{1,2})\s*[月/]\s*(\d{1,2})\s*[日號]?", t):
        try:
            x = dt.date(d.year, int(m[1]), int(m[2]))
            return (x if x <= d else dt.date(d.year - 1, int(m[1]), int(m[2]))), m[0]
        except ValueError:
            pass
    return d, ""


def past(t, today=None) -> tuple[dt.date, dt.date, str]:
    """問的是哪一段：這個月、上個月、今年、三月……沒說就是這個月。"""
    d = today or dt.date.today()
    end = lambda y, m: dt.date(y, m, calendar.monthrange(y, m)[1])
    if re.search(r"上(個)?月", t):
        x = d.replace(day=1) - dt.timedelta(days=1)
        return x.replace(day=1), x, "上個月"
    if re.search(r"今年", t) and not re.search(r"\d+\s*月", t):
        return dt.date(d.year, 1, 1), d, "今年"
    if re.search(r"去年", t):
        return dt.date(d.year - 1, 1, 1), dt.date(d.year - 1, 12, 31), "去年"
    if re.search(r"(這|本)(個)?(週|周|星期|禮拜)", t):
        return d - dt.timedelta(days=d.weekday()), d, "這週"
    if re.search(r"上(個)?(週|周|星期|禮拜)", t):
        x = d - dt.timedelta(days=d.weekday() + 7)
        return x, x + dt.timedelta(days=6), "上週"
    for w, k in (("前天", 2), ("昨天", 1), ("今天", 0)):
        if w in t:
            return d - dt.timedelta(days=k), d - dt.timedelta(days=k), w
    if m := re.search(r"(\d{1,2}|十[一二]?|[一二三四五六七八九])\s*月(?!\s*\d|底)", t):
        n = int(think._cn(m[1]) or 0)
        if 1 <= n <= 12:
            y = d.year - (n > d.month)
            return dt.date(y, n, 1), end(y, n), f"{y} 年 {n} 月"
    if re.search(r"全部|所有|一直以來|到現在|從以前", t):
        return dt.date(2000, 1, 1), d, "到目前為止"
    return d.replace(day=1), d, "這個月"


class Book:
    def __init__(self, db, remember=lambda t: False):
        self.remember = remember
        self.db, self.ask, self.age, self.wipe = db, [], 0, ""
        self.table = None                     # 剛列出來的表，「存成 Excel」時整張存

    # ------------------------------------------------------------ 存取
    def put(self, rows) -> str:
        """rows：一次說的幾筆。回傳要跟他說的話。"""
        b = (self.db.one("SELECT MAX(batch) m FROM notes")["m"] or 0) + 1
        for r in rows:
            r = {"n": None, "n2": None, "unit": "", "who": "", "day": dt.date.today().isoformat(), "grp": "", **r}
            self.db.run("INSERT INTO notes(kind,title,n,n2,unit,who,day,grp,batch) VALUES(?,?,?,?,?,?,?,?,?)", (r["kind"], scrub(r["title"])[0], r["n"], r["n2"], r["unit"], scrub(r["who"])[0], r["day"], r["grp"], b))
        return self._after(rows)

    def rows(self, kind, a=None, b=None, more="", v=()):
        return self.db.q("SELECT * FROM notes WHERE kind=?" + (" AND day BETWEEN ? AND ?" if a else "") + more + " ORDER BY day,id", (kind, *((a.isoformat(), b.isoformat()) if a else ()), *v))

    def used(self, kind) -> bool:
        return bool(self.db.one("SELECT 1 FROM notes WHERE kind=? LIMIT 1", (kind,)))

    def _after(self, rows) -> str:
        k, t = rows[0]["kind"], [r["title"] for r in rows]
        if k in ("待辦", "購物") or k.startswith("清單:"):
            left = len(self.rows(k, more=" AND done=''"))
            return f"記到{_name(k)}了：{'、'.join(t)}。" + (f"現在一共有 {left} 樣沒{'買' if k == '購物' else '做'}。" if left > len(t) else "")
        if k == "記帳":
            a, b, w = past(rows[0].get("day", "")[5:7] + "月" if rows[0].get("day", "")[:7] not in ("", dt.date.today().isoformat()[:7]) else "")
            s = sum(r["n"] for r in self.rows(k, a, b, " AND n>0"))
            return "記好了：" + "、".join(f"{r['title']} {_fmt(abs(r['n']))} 元" + ("（收入）" if r["n"] < 0 else "") for r in rows) + f"。{w}到現在花了 {_fmt(s)} 元。"
        if k in _BODY:
            r = rows[0]
            old = self.rows(k)[-6:-1]
            now = f"{_fmt(r['n'])}/{_fmt(r['n2'])}" if r.get("n2") else _fmt(r["n"])
            msg = f"記好了：{k} {now}" + ("。" if k == "血壓" else f" {_BODY[k]}。")
            if old:
                msg += "前幾次是 " + "、".join(f"{_fmt(x['n'])}/{_fmt(x['n2'])}" if x["n2"] else _fmt(x["n"]) for x in old) + "。"
            if k == "血壓" and (r["n"] >= 180 or (r.get("n2") or 0) >= 120):
                msg += "\n這個數字很高。先坐著休息五分鐘再量一次，還是這麼高就馬上聯絡醫師；有胸痛、喘不過氣、手腳沒力、講話不清楚，直接打 119。"
            elif k == "血壓" and (r["n"] >= 140 or (r.get("n2") or 0) >= 90):
                msg += "\n比一般建議的高一些。一次不準，連續幾天早晚都量，看診時拿給醫師看。"
            return msg
        if k == "借還":
            return "記好了：" + self._owe(rows[0]["who"])
        if k == "借物":
            return f"記好了：{'你跟' + rows[0]['who'] + '借了' if rows[0]['n'] < 0 else rows[0]['who'] + '跟你借了'}「{rows[0]['title']}」。還了再跟我說「{rows[0]['title']}還了」。"
        return f"記好了：{rows[0]['title']}。"

    def _lent(self, s, q):
        """「借小陳一把電鑽」「誰跟我借了東西」「電鑽還我了」：借的是東西，不是錢。"""
        out = lambda: self.rows("借物", more=" AND done=''")
        say = lambda r: f"・{r['title']}，{'你借給' + r['who'] if r['n'] > 0 else '你跟' + r['who'] + '借的'}（{_md(r['day'])}）"
        if len(q) < 20 and re.fullmatch(r"(有)?誰(還)?(跟|向)?我?(借|拿)(了|走)?(我)?(的)?(什麼)?(東西)?(還)?(沒還)?|(我)?(有)?(什麼|哪些|哪樣)?(東西)(還)?(借(給|了)?(誰|出去|別人|人)(了)?|(還)?沒還)+|(我)?借(給誰|出去)(了)?(什麼|哪些)(東西)?|誰(有)?(東西)?(還)?沒還(我)?(東西)?|(我)?(有)?(跟|向)(誰|別人|人家)借(了)?(什麼|哪些)?(東西)?(還沒還)?", q):
            if r := out():
                return "還沒還的有：\n" + "\n".join(map(say, r))
            return "東西都還清了。" if self.used("借物") else None
        t = s.rstrip("。！!了喔啦 ")
        if re.search(r"[？?嗎]|想|如果|要不要|可以|錢|元|塊|萬|千|百", s) or len(s) > 30:
            return None
        if m := re.fullmatch(r"(?:[\u4e00-\u9fff]{2,4}?(?:已經|把))?(?P<x>[\u4e00-\u9fffA-Za-z]{1,10}?)(?:已經|都)?(?:還(?:給)?(?:我|他|她|小?[\u4e00-\u9fff]{1,3})?|拿回來)", t):
            hit = [r for r in out() if m["x"] in r["title"] or r["title"] in t]
            if len(hit) == 1:
                self.db.run("UPDATE notes SET done=? WHERE id=?", (dt.date.today().isoformat(), hit[0]["id"]))
                left = out()
                return f"好，「{hit[0]['title']}」記成還了。" + ("還沒還的：\n" + "\n".join(map(say, left)) if left else "沒有別的東西借在外面了。")
            return None
        num, who = r"(?:一|[二兩三四五]|\d)(?:把|本|台|臺|支|枝|個|件|條|張|輛|組|套|雙|頂|片|盒|部)", r"(?P<w>(?!我|你|他|她|人|別人|朋友家)[\u4e00-\u9fff]{2,4}?)"
        t = re.sub(r"^(我)?(今天|昨天|剛剛|剛才)?(我)?|[，, ]*(幫我)?(記一下|記下來)$", "", t)
        m = re.fullmatch(rf"借(?:給|了)?{who}(?:了)?(?P<k>{num})(?P<x>[\u4e00-\u9fffA-Za-z]{{1,10}})", t) or re.fullmatch(rf"(?:把)(?P<x>[\u4e00-\u9fffA-Za-z]{{1,10}}?)借給{who}(?P<k>)", t)
        b = None if m else re.fullmatch(rf"{who}(?:跟|向)我借了?(?:走)?(?P<k>{num})(?P<x>[\u4e00-\u9fffA-Za-z]{{1,10}})", t)
        c = None if m or b else re.fullmatch(rf"(?:跟|向){who}借了?(?P<k>{num})(?P<x>[\u4e00-\u9fffA-Za-z]{{1,10}})", t)
        if not (m := m or b or c):
            return None
        return self._offer("借物", [{"kind": "借物", "title": m["x"], "n": -1 if c else 1, "who": m["w"], "day": when(s)[0].isoformat()}], True)

    def _owe(self, who) -> str:
        n = sum(r["n"] for r in self.rows("借還", more=" AND who=?", v=(who,)))
        return f"{who}現在欠你 {_fmt(n)} 元。" if n > 0 else f"你現在欠{who} {_fmt(-n)} 元。" if n < 0 else f"你和{who}已經結清了。"

    # ------------------------------------------------------------ 聽
    def hear(self, user) -> str | None:
        s = re.sub(r"^\s*(小管家)?[，,、 ]*(請|麻煩)?", "", user.strip()).strip()
        ask, self.ask, wipe, self.wipe = self.ask, [], self.wipe, ""
        if ask:
            if _NO.fullmatch(s):
                return "好，不記。"
            if _YES.fullmatch(s) and ask[0]["kind"] == "事實":
                return f"記好了：{ask[0]['title']}。要改或刪，到「記憶與安全」。" if self.remember(ask[0]["title"]) else "這句我沒有記成功，請再說一次。"
            if _YES.fullmatch(s):
                return self.put(ask) + "\n以後你直接說，我就會記；不要的話說「取消剛才那筆」。"
        if wipe:
            if re.fullmatch(r"確定(刪掉|刪除|刪)?[。！!]*", s):
                n = len(self.rows(wipe))
                self.db.run("DELETE FROM notes WHERE kind=?", (wipe,))
                return f"{_name(wipe)}的 {n} 筆都刪掉了。"
            return "好，沒有刪。" if _NO.fullmatch(s) or re.search("不", s[:3]) else None
        if len(s) > 300 or not s:
            return None
        return self._undo(s) or self._lists(s) or self._body(s) or self._loan(s) or self._people(s) or self._money(s)

    def _undo(self, s):
        if getattr(self, "older", False):
            return None
        if re.fullmatch(r"(取消|拿掉|刪掉|不要記?)(剛剛?|剛才|上一?|前一?)(記)?的?(那|這)?(一)?(筆|個|項|次|幾筆|幾樣)[。！!]*|(剛才|剛剛)(那|這)?(一)?(筆|個|項)?(記錯了?|不對|不要了?|取消|刪掉)[。！!]*|記錯了[。！!]*", s):
            b = self.db.one("SELECT MAX(batch) m FROM notes")["m"]
            if not b:
                return None
            r = self.db.q("SELECT * FROM notes WHERE batch=?", (b,))
            self.db.run("DELETE FROM notes WHERE batch=?", (b,))
            return f"拿掉了：{'、'.join(x['title'] for x in r)}。正確的是什麼？再跟我說一次就好。"
        if m := re.fullmatch(r"(把)?(我的)?(所有的?|全部的?)?(?P<k>記帳|帳本?|待辦(清單|事項)?|購物清單|血壓|體重|血糖|借還|借錢)(的?紀錄|的?記錄)?(都|全部)*(刪掉|刪除|清掉|清空)(了|吧)?[。！!]*", s):
            k = _kind(m["k"])
            if n := len(self.rows(k)):
                self.wipe = k
                return f"{_name(k)}一共有 {n} 筆，刪掉就找不回來了。真的要刪，請說「確定刪掉」。"
        return None

    def _lists(self, s):
        # 加
        m = (re.match(r"(?P<k>待辦(?:事項|清單)?|要做的事|購物清單|採買清單|買菜清單|[\u4e00-\u9fff]{1,8}清單)\s*(?:加上?|新增|再加|補上|[：:])\s*(?:一[項樣個件])?[：: ]*(?P<x>.+)", s) or
             re.match(r"(?:幫我)?(?:把)?\s*(?P<x>.+?)\s*(?:加|放|記|寫|補)(?:到|進|入|在)\s*(?P<k>待辦(?:事項|清單)?|購物清單|採買清單|買菜清單|[\u4e00-\u9fff]{1,8}清單)(?:裡|中|上|裡面)?(?:去)?[。！!]*$", s))
        if m and not re.search(r"[？?]|什麼|哪些|檔案|照片", s):
            return self.put([{"kind": _kind(m["k"]), "title": x} for x in items(m["x"])]) if items(m["x"]) else None
        m = re.match(r"(?:幫我|記得|記一下|記下來?|提醒我|別忘了|要|我|，|,| )*(?:記得?|記一下|記下來?)(?:一下)?[，,：: ]*(?:我|今天|明天|等一下|待會)?(?:還)?(?:要|得|該)?去?買(?P<x>[^？?]{1,80})$", s)
        if m and not re.search(r"\d\s*[點:：]|[早晚]上|下午|元|塊", s):
            return self.put([{"kind": "購物", "title": x} for x in items(m["x"])])
        m = re.match(r"(?:幫我|請)?(?:列|記|排)(?:一下|出|下)?(?:我)?(?:今天|明天|等一下|待會)?(?:我)?(?:要|該)(?P<k>打的?電話|聯絡的人?|做的事情?|辦的事情?|買的東西)(?:清單)?[：:，, ]\s*(?P<x>[^？?]{2,120})$", s)
        if m and items(m["x"]):
            call = m["k"][0] in "打聯"
            return self.put([{"kind": "購物" if "買" in m["k"] else "待辦", "title": ("打電話給" if call and not x.startswith("打") else "") + x} for x in items(m["x"])])
        if re.fullmatch(r"(還有|還剩|剩)?(誰|哪些人|哪幾個)(還)?沒(有)?(打|聯絡)(電話)?(了)?[？?呢啊]*", s) and (left := [r for r in self.rows("待辦", more=" AND done=''") if "打電話" in r["title"]]):
            return f"還有 {len(left)} 個沒打：" + "、".join(r["title"].replace("打電話給", "") for r in left) + "。"
        if (m := re.fullmatch(r"(?:我)?(?:已經)?(?:打|聯絡)(?:完|好|過)(?:電話)?(?:給)?(?P<x>[^，,？?]{1,16}?)(?:的電話)?了[。！!]*|(?P<y>[^，,？?]{1,16}?)(?:的電話)?(?:已經)?(?:打|聯絡)(?:完|好|過)(?:電話)?了[。！!]*", s)) and (hit := [r for r in self.rows("待辦", more=" AND done=''") if "打電話" in r["title"] and (m["x"] or m["y"]) in r["title"]]):
            self.db.run("UPDATE notes SET done=? WHERE id=?", (dt.date.today().isoformat(), hit[0]["id"]))
            left = [r for r in self.rows("待辦", more=" AND done=''") if "打電話" in r["title"]]
            return f"好，{m['x'] or m['y']}畫掉了。" + (f"還剩 {len(left)} 個：{'、'.join(r['title'].replace('打電話給', '') for r in left)}。" if left else "電話都打完了。")
        # 看
        q = s.rstrip("？?。！!呢啊嗎 ")
        if m := re.fullmatch(r"(我|看一下|看看|列出|列一下|給我看|唸一下)*(的)?(?P<k>待辦(事項|清單)?|購物清單|採買清單|買菜清單|[\u4e00-\u9fff]{1,8}清單)(裡|上)?(還|裡面|現在)*(有|剩)?(什麼|哪些|哪幾樣|列出來|給我看|是什麼)?", q):
            k = _kind(m["k"])
            if k in ("待辦", "購物") or self.used(k):
                return self._left(k)
        if re.fullmatch(r"(我)?(現在|今天|還)*(有)?(什麼|哪些)(事)?(還)?沒(有)?(做|辦)(完)?(的)?(事)?|(我)?還(剩|有)(什麼|哪些)(事)?(要|沒)(做|辦)(的)?(事)?", q) and self.used("待辦"):
            return self._left("待辦")
        if re.fullmatch(r"(我)?(還|等一下|今天)*(要|得|該)(去)?買(些|了)?(什麼|哪些)(東西)?|還(有|剩)?(什麼|哪些)(東西)?(還)?沒買", q) and self.used("購物"):
            return self._left("購物")
        if re.fullmatch(r"還剩(下)?(什麼|哪些|幾樣)", q):
            k = self.db.one("SELECT kind FROM notes WHERE kind IN('待辦','購物') OR kind LIKE '清單:%' ORDER BY batch DESC LIMIT 1")
            return self._left(k["kind"]) if k else None
        # 畫掉
        if m := re.fullmatch(r"(?:我)?(?:把|已經)?(?P<x>[^，,？?]{1,30}?)\s*(?:已經|都|我)?\s*(?:買|做|弄|繳|打|辦|處理|完成|寄|換|洗|修|拿|領|畫|劃|去|訂)?(?:過|好|完|到|掉)?(?:電話)?了?[。！!]*", s) if re.search(r"(好|完|過|到|掉|了)[。！!]*$", s) and len(s) < 34 else None:
            got = []
            for x in items(m["x"]):
                k = re.sub(r"\W|了|已經", "", x)
                hit = [r for r in self.db.q("SELECT * FROM notes WHERE done='' AND (kind IN('待辦','購物') OR kind LIKE '清單:%') ORDER BY batch DESC,id") if len(k) > 1 and (k in re.sub(r"\W", "", r["title"]) or re.sub(r"\W|^(買|去|打|打給|繳|換|修)", "", r["title"]) in re.sub(r"\W", "", s))]
                got += hit[:1]
            got = list({r["id"]: r for r in got}.values())
            if got:
                now = dt.date.today().isoformat()
                for r in got:
                    self.db.run("UPDATE notes SET done=? WHERE id=?", (now, r["id"]))
                left = self.rows(got[0]["kind"], more=" AND done=''")
                return f"好，畫掉了：{'、'.join(r['title'] for r in got)}。" + (f"還剩：{'、'.join(r['title'] for r in left)}。" if left else f"{_name(got[0]['kind'])}都完成了。")
        return None

    def _left(self, k):
        left, done = self.rows(k, more=" AND done=''"), self.rows(k, more=" AND done<>''")
        if not left and not done:
            return f"{_name(k)}現在是空的。要加的話，說「{_name(k)}加 …」。"
        self.table = [["事情" if k != "購物" else "要買的", "記的日期", "完成"], *[[r["title"], r["day"], r["done"]] for r in [*left, *done]]]
        return (f"{_name(k)}還有 {len(left)} 樣：\n" + "\n".join("・" + r["title"] for r in left) if left else f"{_name(k)}都完成了。") + (f"\n（已經{'買' if k == '購物' else '做'}好 {len(done)} 樣。）" if done and left else "")

    def _offer(self, kind, rows, clear):
        """第一次先問；用過這一種了，或他明白說要記，就直接記。"""
        if clear or self.used(kind):
            return self.put(rows)
        self.ask = rows
        r = rows[0]
        if kind == "記帳":
            self._late = rows
        what = f"{r['title']} {_fmt(abs(r['n']))} 元" if kind == "記帳" else f"{kind} {_fmt(r['n'])}" + (f"/{_fmt(r['n2'])}" if r.get("n2") else "") if kind in _BODY else r["title"]
        high = kind == "血壓" and (r["n"] >= 180 or (r.get("n2") or 0) >= 120)
        return ("這個數字很高。先坐著休息五分鐘再量一次，還是這麼高就馬上聯絡醫師；有胸痛、喘不過氣、手腳沒力、講話不清楚，直接打 119。\n" if high else "") + f"要我記下來嗎？（{what}，只存在這台電腦。）"

    def _body(self, s):
        q = s.rstrip("？?。！!呢啊嗎 ")
        clear = bool(re.search(r"記(一下|下|錄)?", s))
        m = re.search(r"血壓\s*(?:是|為|量起來|量到|：|:|=)?\s*(\d{2,3})\s*(?:/|／|、|，|,|和|跟|\s|到)\s*(\d{2,3})", s)
        if m and not re.search(r"[？?]|正常|算高|怎麼|好不好", s) and len(s) < 50 and 60 <= int(m[1]) <= 260 and 30 <= int(m[2]) <= 160:
            return self._offer("血壓", [{"kind": "血壓", "title": "血壓", "n": float(m[1]), "n2": float(m[2]), "unit": "mmHg", "day": when(s.replace(m[0], ""))[0].isoformat()}], clear)
        if (w := re.search(r"走(?:了|路)?\s*(\d[\d,]{2,6})\s*步", s)) and not re.search(r"[？?]|目標|想|要走|可以|夠", s) and len(s) < 30:          # 「今天走了 6500 步」
            return self._offer("步數", [{"kind": "步數", "title": "步數", "n": float(w[1].replace(",", "")), "unit": "步", "day": when(s.replace(w[0], ""))[0].isoformat()}], clear)
        m = re.search(r"(體重|血糖|體溫|心跳|脈搏|步數)\s*(?:是|為|量到|：|:)?\s*(\d{1,6}(?:\.\d+)?)", s)
        if m and not re.search(r"[？?]|正常|怎麼|好不好|目標|想|要", s) and len(s) < 40:
            return self._offer(m[1], [{"kind": m[1], "title": m[1], "n": float(m[2]), "unit": _BODY[m[1]], "day": when(s.replace(m[0], ""))[0].isoformat()}], clear)
        m = re.search(r"血壓|體重|血糖|體溫|心跳|脈搏|步數", s)
        if m and self.used(m[0]) and re.search(r"怎麼樣|如何|紀錄|記錄|列出|平均|最近|多少|最高|最低|趨勢|變化", q) and len(q) < 26 and not re.search(r"正常值|標準|應該|\.csv|excel檔", q):
            r = self.rows(m[0])[-60:]
            two = m[0] == "血壓"
            self.table = [["日期", "收縮壓", "舒張壓"] if two else ["日期", f"{m[0]}（{_BODY[m[0]]}）"], *[[x["day"], x["n"], x["n2"]] if two else [x["day"], x["n"]] for x in r]]
            last = r[-10:]
            avg = lambda k: sum(x[k] for x in last) / len(last)
            show = lambda x: f"{_fmt(x['n'])}/{_fmt(x['n2'])}" if two else _fmt(x["n"])
            return (f"最近 {len(last)} 次的{m[0]}：\n" + "\n".join(f"・{int(x['day'][5:7])} 月 {int(x['day'][8:])} 日　{show(x)}" for x in last) +
                    f"\n平均 {avg('n'):.0f}/{avg('n2'):.0f}" * two + f"\n平均 {avg('n'):.1f}" * (not two) + f"，最高的一次是 {show(max(r, key=lambda x: x['n']))}。" + ("\n要拿給醫師看的話，說「存成 Excel」。" if two else ""))
        return None

    def _loan(self, s):
        q = s.rstrip("？?。！!呢啊嗎 ")
        if re.search(r"誰(還)?(欠|沒還)(我)?|(我)?(還)?欠(了)?誰|借(出去|給別人)(的)?(錢)?(有)?(哪些|多少)|(?P<w>[\u4e00-\u9fffA-Za-z]{2,4})(還)?(欠我?|沒還我?)多少", q) and len(q) < 22:
            if not self.used("借還"):
                return None
            by = {}
            for r in self.rows("借還"):
                by[r["who"]] = by.get(r["who"], 0) + r["n"]
            by = {k: v for k, v in by.items() if v}
            self.table = [["誰", "欠你（負的是你欠他）"], *[[k, v] for k, v in by.items()]]
            return "\n".join(f"・{k}欠你 {_fmt(v)} 元" if v > 0 else f"・你欠{k} {_fmt(-v)} 元" for k, v in by.items()) or "都結清了，沒有人欠你，你也沒有欠別人。"
        if got := self._lent(s, q):
            return got
        if re.search(r"[？?]|嗎|該不該|要不要|可以|想|如果|利息", s) or len(s) > 40:
            return None
        s = re.sub(r"^(請|麻煩)?(幫我)?(記一下|記下來|記)[，,： ]*", "記一下，", s)
        amt, who = rf"(?P<n>{_CN})\s*{_YUAN}?", r"(?P<w>[\u4e00-\u9fffA-Za-z]{1,6}?)"
        s = re.sub(r"借我(?=(兒子|女兒|媳婦|女婿|弟|妹|哥|姊|姐|爸|媽|同事|朋友|鄰居|同學|孫|姪|侄|外甥|阿))", "借給", s)          # 「借我兒子三萬」是借給兒子
        s = re.sub(rf"(?<=還)了(?=(?:{_CN})\s*{_YUAN}?\s*[。！!]*$)", "了我", s) if (k := re.match(r"(?:記一下，)?([\u4e00-\u9fff]{1,5}?)還了", s)) and k[1] != "我" and self.db.one("SELECT 1 FROM notes WHERE kind='借還' AND who=?", (k[1],)) else s
        for rx, sign in ((rf"(?:我)?借(?:給|了)\s*{who}\s*{amt}", 1), (rf"{who}(?:跟|向)我借了?\s*{amt}", 1), (rf"(?:我)?(?:跟|向){who}借了?\s*{amt}", -1), (rf"{who}(?:還)?欠我\s*{amt}", 1), (rf"我(?:還)?欠\s*{who}\s*{amt}", -1), (rf"我還(?:了|給)?{who}\s*{amt}", 1), (rf"{who}(?:已經)?還(?:了我?|我了?)\s*{amt}", -1)):
            m = re.search(r"(?:^|[，,。 天])" + rx + r"\s*(?:了)?[。！!]*$", s)
            if m and _n(m["n"]) > 0:
                w = re.sub(r"^(今天|昨天|前天|我|把)+", "", m["w"])
                if not w or re.search(r"銀行|書|車", w):
                    return None
                return self._offer("借還", [{"kind": "借還", "title": re.sub(r"^(記一下|幫我記)[，,： ]*", "", s).rstrip("。！!"), "n": sign * _n(m["n"]), "unit": "元", "who": w, "day": when(s)[0].isoformat()}], bool(re.search("記", s)))
        if (m := re.fullmatch(r"(?P<w>[\u4e00-\u9fffA-Za-z]{2,5}?)(已經)?(把錢)?(都|全部)?(還錢了|還清了|還完了|還我了)[。！!]*", s)) and self.used("借還"):
            n = sum(r["n"] for r in self.rows("借還", more=" AND who=?", v=(m["w"],)))
            return self.put([{"kind": "借還", "title": s, "n": -n, "unit": "元", "who": m["w"]}]) if n > 0 else None
        return None

    def _people(self, s):
        q = s.rstrip("？?。！!呢啊嗎 ")
        clear = bool(re.search(r"記(一下|下|住|得)|別忘", s))              # 明白說「記下來」的，走「記得的事」那條路
        t, know = s, [r["text"] for r in self.db.q("SELECT text FROM memory ORDER BY id")]
        offer = lambda x: None if clear else self._offer("事實", [{"kind": "事實", "title": x}], False)
        # 吃藥：記時間，免得忘了又吃一次
        if (m := re.fullmatch(r"(?:我)?(?:今天|剛剛|剛才|早上|中午|晚上|睡前)*(?:的)?(?:已經)?(?:把)?(?P<x>[\u4e00-\u9fff]{0,6}藥)(?:已經|剛剛?|剛才|都)*吃(?:過|完|好)?了[。！! ]*", t) or re.fullmatch(r"(?:我)?(?:今天|剛剛|剛才|早上|中午|晚上|睡前)*(?:已經)?吃(?:過|完|好)?(?:了)?(?P<x>[\u4e00-\u9fff]{0,6}藥)(?:了)[。！! ]*", t)) and not re.search(r"不|沒|錯|多", t):
            now, x = dt.datetime.now(), re.sub(r"^(今天|早上|中午|晚上|睡前|的|把|我)+", "", m["x"]) or "藥"
            had = [r for r in self.rows("吃藥", now.date(), now.date()) if r["title"] == x]
            self.put([{"kind": "吃藥", "title": x, "unit": now.strftime("%H:%M")}])
            return f"記下來了，今天 {now:%H:%M} 吃了{x}。" + (f"\n今天你在 {'、'.join(r['unit'] for r in had)} 也說過吃了{x}。如果真的多吃了一次，先不要再吃，打電話問藥局或醫院；不舒服就打 119。" if had else "")
        if m := re.fullmatch(r"(?:我)?(?:今天|早上|中午|晚上|剛剛|剛才)*(?:的)?(?:我)?(?P<x>[\u4e00-\u9fff]{0,6}藥)?(?:我)?(?:是不是)?(?:已經)?吃(?:過|了)*(?P<y>[\u4e00-\u9fff]{0,6}藥)?(?:了)?(?:沒有?|嗎|過了嗎)", s.strip("？?。！!呢啊 ")):
            if m["x"] or m["y"]:
                x = re.sub(r"^(今天|早上|中午|晚上|的|我)+", "", m["x"] or m["y"]) or "藥"
                r = [r for r in self.rows("吃藥", dt.date.today(), dt.date.today()) if x == "藥" or x in r["title"] or r["title"] == "藥"]
                if r:
                    return "今天你跟我說過：\n" + "\n".join(f"・{k['unit']} 吃了{k['title']}" for k in r) + "\n我只知道你跟我說的，真的有沒有吃，看一下藥盒最準。"
                return f"今天你沒有跟我說過吃了{x}，所以我不知道。先看藥盒或藥袋少了沒有。\n還是不確定，就不要再補一次，多吃比少吃一次危險；打電話問藥局。\n以後吃完跟我說一聲「{x}吃了」，我幫你記時間。"
        # 車停哪裡：每次都不一樣，只看最後一次
        if (m := re.fullmatch(r"(?:記一下[，, ]*)?(?:我)?(?:今天)?(?:把)?(?:車子?|機車|汽車|摩托車|腳踏車)(?:我)?(?:是)?停(?:在|到)(?P<y>[^，,。？?]{2,24})(?:[，, ]*記一下)?[。！! ]*", t)) and not re.search(r"哪|什麼|可以|會不會|嗎", m["y"]):
            now = dt.datetime.now()
            self.db.run("UPDATE notes SET done=? WHERE kind='停車' AND done=''", (now.date().isoformat(),))
            self.put([{"kind": "停車", "title": m["y"].strip(), "unit": now.strftime("%H:%M")}])
            return f"記住了，車停在{m['y'].strip()}。找不到的時候問我「車停哪」。"
        if re.fullmatch(r"(我|我們)?(的)?(把)?(車子?|機車|汽車|摩托車|腳踏車)(我)?(是)?停(在|到)?(哪裡?|哪兒|哪邊|什麼地方)(了)?", q) and (r := self.db.one("SELECT * FROM notes WHERE kind='停車' AND done='' ORDER BY id DESC LIMIT 1")):
            d = dt.date.fromisoformat(r["day"])
            return f"停在{r['title']}。（{'今天' if d == dt.date.today() else think.nice(d, dt.date.today())} {r['unit']} 你跟我說的。）"
        # 東西放哪裡
        if m := re.fullmatch(r"(?:請問)?(?:我|我們|家裡)?(?:的)?(?P<x>[^，,]{1,14}?)(?:我)?(?:是)?(?:放|收|擺|藏|存)?(?:在|到|去)?(?:哪裡?|哪兒|哪邊|什麼地方)(?:去)?(?:了)?", q):
            k = re.sub(r"\W|我的?|的|那個", "", m["x"])
            r = [x for x in know if len(k) > 1 and re.search(re.escape(k) + r".{0,6}[放收擺藏在]", x)]
            return f"你說過：「{r[-1]}」。" if r else None
        if (m := re.fullmatch(r"(?:我)?(?:把)?(?P<x>[^，,。？?]{1,14}?)(?:我)?(?:先)?(?:放|收|擺|藏)(?:在|到|進)(?P<y>[^，,。？?]{2,30})[。！!]*", t)) and not re.search(r"檔案|照片|資料夾|桌面|電腦|硬碟|行事曆|清單|待辦|心|重點|怎麼|[A-Z]槽", t):
            x = re.sub(r"^(我的|那個|這個)", "", m["x"])
            return offer(f"{x}放在{m['y']}") if len(t) < 24 and len(x) > 1 and re.search(r"抽屜|櫃|盒|箱|包|袋|架|書房|房|廳|廚|車|冰箱|保險|床|桌|樓|家|辦公室|銀行|裡|上|下", m["y"]) else None
        # 生日
        if m := re.fullmatch(r"(?P<w>[\u4e00-\u9fffA-Za-z]{1,8}?)的?生日(?:是|在)?\s*(?:農曆)?\s*(\d{1,2}|十[一二]?|[一二三四五六七八九])\s*[月/]\s*(\d{1,2}|[一二三]?十?[一二三四五六七八九十])\s*[日號]?[。！!]*", t):
            a, b = int(think._cn(m[2]) or 0), int(think._cn(m[3]) or 0)
            if "農曆" in t:
                return None
            if 1 <= a <= 12 and 1 <= b <= 31:
                return offer(f"{m['w']}的生日是 {a} 月 {b} 日")
        born = [{"who": m[1], "n": int(think._cn(m[2]) or 0), "n2": int(think._cn(m[3]) or 0), "title": x} for x in know if "農曆" not in x and (m := re.search(r"([\u4e00-\u9fffA-Za-z]{1,8}?)的?生日(?:是|在)?\s*(\d{1,2}|十[一二]?|[一二三四五六七八九])\s*[月/]\s*(\d{1,2}|[一二三]?十?[一二三四五六七八九十])", x))]
        if re.search(r"生日", q) and born and re.search(r"誰|什麼時候|哪天|幾號|幾月|有哪些|是哪", q):
            r = born
            mon = dt.date.today().month
            if "誰" in q or "哪些" in q:
                k = mon % 12 + 1 if re.search(r"下(個)?月", q) else mon if re.search(r"(這|本)(個)?月", q) else int(think._cn(m[1]) or 0) if (m := re.search(r"(\d{1,2}|十[一二]?|[一二三四五六七八九])\s*月", q)) else 0
                hit = sorted((x for x in r if not k or x["n"] == k), key=lambda x: (x["n"], x["n2"]))
                return "\n".join(f"・{x['who']}：{x['n']} 月 {x['n2']} 日" for x in hit) or f"我記得的人裡，沒有人在 {k} 月生日。"
            hit = [x for x in r if x["who"] in q]
            return f"{hit[-1]['title']}。" if hit else None
        # 電話
        if (m := re.search(r"(?<!\d)(0\d{1,3}[- ]?\d{3,4}[- ]?\d{3,4})(?!\d)", t)) and re.search(r"電話|手機|號碼", t) and not re.search(r"[？?]|詐騙|打來|簡訊", t) and len(t) < 60:
            who = re.sub(r"的?(電話|手機|號碼)(是|號碼)*|[：:，,。]", " ", t[:m.start()]).strip()
            return offer(t.rstrip("。！!")) if who else None
        if re.search(r"電話|手機號碼", q) and len(q) < 20 and re.search(r"幾號|多少|是什麼|幾$|號碼|電話$", q):
            k = re.sub(r"請問|的?(電話|手機|號碼)+(是)?(幾號|多少|什麼|幾)?|我|那個|給我|查一下", "", q)
            hit = [x for x in know if len(k) > 1 and re.sub(r"\W", "", k) in re.sub(r"\W", "", x) and re.search(r"0\d{1,3}[- ]?\d{3,4}", x)]
            return "你跟我說過：\n" + "\n".join("・" + x for x in hit[-5:]) if hit else None
        return None

    def _money(self, s):
        q = s.rstrip("？?。！!呢啊嗎 ")
        # 問
        if (w := getattr(self, "_late", None)) and not self.used("記帳") and re.fullmatch(r"(我)?今天(總共|一共)?花(了|掉)?多少(錢)?", q):          # 剛剛說的那筆他還沒說要不要記
            self.ask = w
            return f"剛剛說的是{'、'.join(r['title'] + ' ' + _fmt(r['n']) + ' 元' for r in w)}，還沒有記下來。要我記嗎？記了以後隨時可以問我花多少。"
        if self.used("記帳") and re.search(r"花(了|掉)?(多少|幾)|支出(多少|總共)|(帳本?|記帳|花費|開銷)(列出來|給我看|紀錄|明細|有哪些|多少)|花在哪|哪(個|一)?(種|類|項).{0,4}(花|最多)", q) and len(q) < 30 and not re.search(r"檔|excel|文件|裡|預計|要花|會花|旅費|報價", q, re.I):
            a, b, w = past(q)
            r = [x for x in self.rows("記帳", a, b) if x["n"] > 0]
            k = re.sub(r"(這|上|本)(個)?(月|週|周|星期|禮拜)|今[年天]|昨天|前天|去年|\d+\s*月|到目前|總共|一共|到現在|在|花(了|掉|費)?|多少(錢)?|幾(元|塊)|我|的|錢|支出|開銷|記帳|帳本?|列出來|給我看|明細|紀錄|都|哪|裡|有哪些|最多|種|類|項|是|個|[，, ]", "", q)
            if len(k) >= 1:
                g = [x for x in r if k in x["title"] or x["grp"] == k or group(k) == x["grp"] != "其他" and k not in "".join(y["title"] for y in r) or k in ("吃", "伙食", "吃飯", "食物") and x["grp"] == "吃的"]
                if not g:
                    return f"{w}的帳裡沒有「{k}」。" if r and len(k) < 7 else None
                r, w = g, w + ("吃的" if k in ("吃", "伙食", "吃飯", "食物") else f"「{k}」")
            if not r:
                return f"{w}還沒有記帳。"
            self.table = [["日期", "項目", "金額", "類別"], *[[x["day"], x["title"], x["n"], x["grp"]] for x in r]]
            by = {}
            for x in r:
                by[x["grp"]] = by.get(x["grp"], 0) + x["n"]
            more = "\n".join(f"・{g} {_fmt(v)} 元" for g, v in sorted(by.items(), key=lambda x: -x[1])) if len(by) > 1 else "\n".join(f"・{_md(x['day'])} {x['title']} {_fmt(x['n'])} 元" for x in r[-8:])
            return f"{w}花了 {_fmt(sum(x['n'] for x in r))} 元，{len(r)} 筆：\n{more}"
        # 記
        clear = bool(re.search(r"記帳|記一筆|記一下|記下來", s))
        if len(s) > 80 or re.search(r"[？?]|嗎|預算|大概|如果|想|應該|會不會|太貴|便宜|划算|每個?月|一年|薪水是|報價", s) or not clear and re.search(r"要(花|付|繳)|會花|明天|下(個)?(週|周|月)", s):
            return None
        t = re.sub(r"(幫我)?(記帳|記一筆|記一下|記下來)[，,：: ]*", "", s)
        d, w = when(t)
        t = t.replace(w, "", 1) if w else t
        out = []
        for x in re.split(r"[，,、；;。\n](?!\d{3}(?!\d))", t):
            x = x.strip()
            if not x:
                continue
            m = re.fullmatch(rf"(?:我)?(?:又)?(?:花了?|付了?|繳了?|用了?|刷了?)\s*(?P<n>{_CN})\s*{_YUAN}?(?!\s*(?:個|小時|天|次|年|分|趟|週|周|張|杯|份))\s*(?:買了?|在|付|繳|去|吃)?\s*(?P<x>.{{0,20}})", x) or re.fullmatch(rf"(?:我)?(?P<x>[^\d]{{1,20}}?)\s*(?:花了?|付了?|繳了?|用了?|刷了?|共|是|：|:)*\s*(?P<n>\d[\d,.]*\s*[萬千百]?|[一二兩三四五六七八九十百千萬零]+(?={_YUAN}))\s*{_YUAN}?", x)
            m = m or re.fullmatch(r"(?:我)?(?P<x>[^\d]{1,20}?)\s*(?:花了?|付了?|繳了|刷了?)\s*(?P<n>[一二兩三四五六七八九十]*[百千萬][一二兩三四五六七八九十百千萬零]*)", x)          # 「買沙發花了三萬二」
            n = _n(m["n"]) if m else 0
            what = re.sub(r"^(買|去|吃|在|了)+(?=.{2})", "", (m["x"] if m else "").strip())
            if not n or n > 9e7 or not what and not clear or re.search(r"^第|號$|點$|月$|年$|人$|歲$|個$|公里|公斤|分$|電話|血壓", what):
                return None
            inc = bool(re.search(r"薪水|收入|領到|退稅|退費|股利|利息|獎金|租金收", x))
            out.append({"kind": "記帳", "title": what or "沒寫項目", "n": -n if inc else n, "unit": "元", "day": d.isoformat(), "grp": "收入" if inc else group(what)})
        if not out or not clear and not re.search(rf"花|付|繳|刷|{_YUAN}", s) and not (self.used("記帳") and len(s) < 16):
            return None
        return self._offer("記帳", out, clear)


def _md(day) -> str:
    return f"{int(day[5:7])} 月 {int(day[8:10])} 日"


def _like(a, b) -> bool:
    k = lambda s: re.sub(r"\W|我|的", "", s)
    a, b = k(a), k(b)
    return bool(a) and bool(b) and (a in b or b in a)


def _kind(k) -> str:
    if re.match(r"待辦|要做的事", k):
        return "待辦"
    if re.match(r"購物|採買|買菜", k):
        return "購物"
    if re.match(r"記帳|帳", k):
        return "記帳"
    if k.startswith("借"):
        return "借還"
    return k if k in _BODY else "清單:" + re.sub(r"^我的|清單$", "", k)


def _name(k) -> str:
    return {"待辦": "待辦清單", "購物": "購物清單", "記帳": "記帳"}.get(k, k[3:] + "清單" if k.startswith("清單:") else k)


def table(db, kind) -> list[list] | None:
    """給「自己拆步驟」那邊用：把某一種紀錄整張拿出來。"""
    k = _kind(kind) if not kind.startswith("清單") else kind
    r = db.q("SELECT * FROM notes WHERE kind=? ORDER BY day,id", (k,))
    if not r:
        return None
    if k == "記帳":
        return [["日期", "項目", "金額", "類別"], *[[x["day"], x["title"], x["n"], x["grp"]] for x in r if x["n"] > 0]]
    if k == "血壓":
        return [["日期", "收縮壓", "舒張壓"], *[[x["day"], x["n"], x["n2"]] for x in r]]
    if k in _BODY:
        return [["日期", k], *[[x["day"], x["n"]] for x in r]]
    if k == "借還":
        return [["日期", "誰", "金額", "說明"], *[[x["day"], x["who"], x["n"], x["title"]] for x in r]]
    return [["事情", "記的日期", "完成"], *[[x["title"], x["day"], x["done"]] for x in r]]
