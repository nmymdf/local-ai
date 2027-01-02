"""帶著他做事：照急的排、一次一件、說為什麼；大事只列要想的，由他決定。"""
import datetime as dt, sys; from pathlib import Path
import pytest
ROOT = Path(__file__).parent.parent; sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "ai")]
from butler import hands; keep = hands.folder
import know, lead as L; hands.folder = keep                 # 考題檔會改存檔的地方，不要影響別的測試

from butler.agent import Agent
T = dt.date.today()


class E:
    port, exe, turn, ctx = 0, None, 0, 8192
    def __getattr__(s, n): return lambda *a, **k: None
    def chat(s, m, tools=None, *a, **k): return {"text": "〔模型〕", "calls": []}


def test_one_at_a_time():
    db = L.home(); a = Agent(db, E()); r = a.ask("我現在該做什麼"); assert r.startswith("先做這一件：停車費 3,600 元") and "已經過了 3 天" in r and "付錢要你自己來" in r and "舊電費" not in r and "吃藥" not in r and "23:50 跟老同學吃飯" in r, r
    r = a.ask("為什麼先做這個"); assert "照期限排" in r
    r = a.ask("繳好了"); assert "記起來了：「停車費」" in r and "接下來：水費" in r, r
    assert db.one("SELECT 1 FROM paid WHERE what LIKE '停車費%'")
    r = a.ask("後面還有哪些"); assert "1. 水費" in r and r.index("租約") < r.index("汽車保單") < r.index("換浴室燈泡"), r        # 租約 25 天後到期，但是要 14 天前通知，比保單急
    r = a.ask("下一件"); assert "租約" in r and "14 日前通知" in r and "這要你決定" in r, r
    n = db.one("SELECT COUNT(*) n FROM events")["n"]; a.ask("下一件"); r = a.ask("好"); assert "決定要不要續：汽車保單" in r and db.one("SELECT COUNT(*) n FROM events")["n"] == n + 1, r
    r = a.ask("好"); assert "換浴室燈泡" in r; r = a.ask("做好了"); assert "畫掉了" in r and "整理護照影本" in r and db.one("SELECT done FROM notes WHERE title LIKE '%燈泡%'")["done"]
    r = a.ask("明天再做"); assert "提醒" in r and "整理護照影本" in r and "〔模型〕" not in r, r
    assert db.one("SELECT text FROM chat WHERE role='user' ORDER BY id DESC")["text"] == "明天再做"        # 存下來的是他說的話
    r = Agent(db, E()).ask("早安"); assert "停車費" not in r and "帶你一件一件做嗎" in r, r


def test_morning_then_yes(): a = Agent(L.home(), E()); a.ask("早安"); r = a.ask("好"); assert "停車費" in r and "為什麼" in r, r


def test_nothing_to_do(): r = Agent(know.empty(), E()).ask("我現在該做什麼"); assert "沒有急著要做的事" in r


@pytest.mark.parametrize("q", ["我是不是忘了什麼", "事情好多 不知道從哪開始", "下一步做什麼", "我今天該做什麼", "等一下要做什麼", "幫我安排今天", "你帶我一件一件做", "從哪一件開始"])
def test_ways_to_ask(q): assert "先做這一件" in Agent(L.home(), E()).ask(q), q


@pytest.mark.parametrize("q", ["那我該先做什麼？", "退休後該做什麼", "感冒了該做什麼", "出國前要做什麼", "你可以做什麼", "你在做什麼", "颱風來要做什麼", "好", "做好了", "下一件", "明天再做", "接下來一個月我該辦哪些事？", "我上個月做了什麼"])
def test_other_talk_is_left_alone(q): from butler.lead import Lead; assert Lead(L.home()).hear(q) is None, q


def test_other_talk_in_the_middle(): a = Agent(L.home(), E()); a.ask("我現在該做什麼"); a.ask("今天好冷"); assert "接下來：" not in a.ask("好了")


def test_it_never_decides_or_pays():
    from butler import lead
    s = (ROOT / "butler/lead.py").read_text(encoding="utf-8"); assert "approve" not in s and "execute" not in s and "send" not in s
    for x in lead.gather(L.home()):
        if x["big"]: assert "你決定" in x["do"] or "按「同意" in x["do"]


def test_what_he_put_off_is_not_asked_again():
    """今天說過「明天再做」的，今天不再提；設過提醒的不要再問要不要提醒。強制險不可以問要不要續。"""
    db = L.home(); a = Agent(db, E()); a.ask("我現在該做什麼"); a.ask("下一件"); a.ask("下一件"); r = a.ask("下一件"); assert "汽車保單" in r and "一定要有" in r and "續不續" not in r, r
    a.ask("好"); a.ask("好"); r = a.ask("明天再做"); assert "提醒" in r
    from butler import lead
    g = {x["what"]: x for x in lead.gather(db)}; assert "換浴室燈泡" not in g and "整理護照影本" in g, list(g)
    c = next(x for k, x in g.items() if k.startswith("汽車保單")); assert c["offer"] == "" and "已經設好" in c["why"]


def test_nothing_left(): a = Agent(know.empty(), E()); a.ask("我現在該做什麼"); assert "沒有別的了" in a.ask("下一步呢"); a.ask("今天好冷"); assert "沒有別的了" not in a.ask("下一步呢")
