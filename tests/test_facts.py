"""緊急狀況和查過的規定：該馬上說的要馬上說，不該搶答的不可以搶。"""
import sys; from pathlib import Path
import pytest
ROOT = Path(__file__).parent.parent; sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "ai")]
from butler import facts


@pytest.mark.parametrize("q,first", [
    ("我爸突然嘴歪 講話不清楚", "中風"), ("媽媽一隻手突然沒力", "中風"), ("爸爸突然半邊沒力", "中風"), ("胸口很悶 冒冷汗 左手麻", "119"), ("他昏倒了", "119"), ("我太太叫不醒", "119"), ("有人噎到怎麼辦", "咳"), ("孫子被糖果噎住了", "咳"),
    ("被熱水燙到", "沖水"), ("小孩喝到漂白水", "不要催吐"), ("誤喝清潔劑", "不要催吐"), ("廚房有瓦斯味", "電器開關"), ("家裡冒煙", "119"), ("地震來了怎麼辦", "趴下"), ("被狗咬了", "清水"), ("被虎頭蜂叮", "離開"), ("傷口的血止不住", "壓"), ("爺爺跌倒站不起來", "不要急著扶"), ("他好像中暑了", "陰涼"), ("有人觸電了", "斷電")])
def test_emergency_first_line(q, first): t = facts.urgent(q); assert t and first in t.split("\n")[0], (q, t[:60])


@pytest.mark.parametrize("q", ["我爸去年中風講話不清楚", "幫我寫一篇中暑的文章", "瓦斯費繳了沒", "提醒我換瓦斯", "笑到肚子痛", "地震險要不要買", "燙衣服怎麼燙才平", "明天去燙頭髮", "電池要買幾號", "帶狗去打針", "狗咬了拖鞋", "我的手機沒電了", "心臟科什麼時候", "新聞說昨天有火災", "今天胸口的扣子掉了", "家裡的插座壞了", "他講話很快", "孫子跌倒又站起來了", "這個魚刺很多", "吃了火鍋", "買清潔劑", "提醒我買漂白水和洗碗精", "電費單", "嘴巴破了", "車子漏油", "咳嗽三天了", "我不小心買到電池", "網路斷了怎麼辦", "臉書打不開", "他說話有點太直"])
def test_not_an_emergency(q): assert not facts.urgent(q), q


@pytest.mark.parametrize("q,w", [("爸媽給我 200 萬要繳稅嗎", "273 萬"), ("遺產多少以上要繳遺產稅", "1,492 萬"), ("扶養爸媽可以報多少", "15.15 萬"), ("股利要繳稅嗎", "28%"), ("賣房子要繳什麼稅", "400 萬"), ("房屋稅什麼時候繳", "5 月"), ("退休金要繳稅嗎", "618 萬"), ("發票中獎要繳稅嗎", "5,000"),
    ("銀行倒了怎麼辦", "300 萬"), ("定存利率多少", "1.85%"), ("最低工資多少", "30,900"), ("勞保幾歲可以領", "65 歲"), ("強制險賠多少", "300 萬"), ("買保險十天內可以退嗎", "隔天起 10 天"), ("保險理賠要在多久之內申請", "2 年"), ("保單繳不出來怎麼辦", "減額繳清"), ("爸爸過世欠很多錢 我要還嗎", "3 個月"), ("遺囑自己手寫有效嗎", "親手寫"),
    ("網路買東西可以退嗎", "7 天"), ("血壓 150/95 算高嗎", "130/80"), ("空腹血糖 118 是不是糖尿病", "前期"), ("成人健檢幾歲可以做", "40 到 64 歲"), ("大腸癌篩檢要多久做一次", "每 2 年"), ("帶狀皰疹疫苗打幾劑", "2 劑"), ("普拿疼一天最多可以吃幾顆", "8 顆"), ("行動電源可以放托運嗎", "不可以"), ("飛機上可以帶多少液體", "100 毫升"), ("從日本可以帶什麼回來 不能帶什麼", "肉類"),
    ("在國外護照掉了怎麼辦", "+886-800-085-095"), ("去日本要簽證嗎", "90 天"), ("Windows 11 一定要升級嗎", "2025 年 10 月 14 日")])
def test_rules(q, w): t = facts.told(q); assert w in t and ("查的" in t or "有疑問" in t), (q, t[:80])


@pytest.mark.parametrize("q", ["房屋稅繳了嗎", "提醒我繳房屋稅", "我的保單什麼時候到期", "我的房屋稅多少", "定存什麼時候到期", "血壓藥可以跟葡萄柚一起吃嗎", "血壓 128/78", "幫我記血壓 130/85", "保險單在哪裡", "護照在哪裡", "護照什麼時候到期", "日本行程排好了嗎", "買行動電源", "健檢報告在哪裡", "我上次健檢是什麼時候", "我兒子要結婚 想送他 300 萬 你覺得好嗎", "今天天氣好嗎", "水費多少", "要不要去日本玩", "遺囑放在哪裡", "股利什麼時候發", "強制險什麼時候到期", "下個月健檢要準備什麼", "蝦皮買的東西什麼時候到"])
def test_his_own_things_are_not_rules(q): assert not facts.told(q), (q, facts.told(q)[:40])


def test_numbers_reach_the_model(): h = facts.hint("兒子要買房 我想送他 300 萬 你覺得好嗎"); assert "273 萬" in h and facts.CHECKED in h and not facts.hint("今天好累")


def test_every_rule_has_a_source(): s = (ROOT / "docs/知識來源.md").read_text(encoding="utf-8"); assert not [r[0] for r in facts.RULES if f"| {r[0]} |" not in s]


def test_wrong_turns():
    """盤點抓到的：問知識的話，被當成要記血壓、要提醒、在難過、在問詐騙。"""
    from butler import hands; keep = hands.folder; import know; hands.folder = keep
    from butler.agent import Agent
    class E:
        port, exe, turn, ctx = 0, None, 0, 8192
        def __getattr__(s, n): return lambda *a, **k: None
        def chat(s, m, tools=None, *a, **k): return {"text": "〔模型〕", "calls": []}
    for q in ("空腹血糖 118 是不是糖尿病", "朋友叫我買美金 說會漲", "爸爸過世欠很多錢 我要還嗎", "發票中獎要繳稅嗎"):
        x = Agent(know.empty(), E()).ask(q); assert not any(w in x for w in ("記下來嗎", "提醒你", "真的不好受", "165")), (q, x)


def test_every_other_exam_question_is_left_alone():
    """拿全部考題、測試裡說過的話當反例：不是在問緊急或規定的，一句都不可以搶答。"""
    import re
    ok = {"血壓多少算高？", "要定時吃。吃藥後覺得不舒服，不要自己停藥，先打電話問開藥的醫院或藥局；喘、胸痛、快昏倒就打 119。"}
    bad = {q for f in (ROOT / "tests").rglob("*.py") if f.name not in ("test_facts.py", "know.py", "lead.py") for q in re.findall(r'"([^"\\\n]{3,80})"', f.read_text(encoding="utf-8")) if re.search(r"[\u4e00-\u9fff]", q) and (facts.urgent(q) or facts.told(q))}
    assert bad <= ok, bad - ok
