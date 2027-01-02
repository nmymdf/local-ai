"""還在不在保固：日期由程式算。"""
import datetime as dt, sys; from pathlib import Path
import pytest
sys.path[:0] = [str(Path(__file__).parent.parent)]
from butler import inside, scan, warranty
from butler.db import DB
T = dt.date(2027, 1, 2)


@pytest.fixture
def db(tmp_path):
    r = tmp_path / "碟"; r.mkdir(); d = DB(tmp_path / "x.db")
    for n, t in {"洗衣機保固書.txt": "保固書\n洗衣機 15 公斤\n購買日期：2026 年 3 月 8 日\n保固一年，馬達保固 5 年\n客服 0800-222-333", "冷氣保固.txt": "保固書\n分離式冷氣\n安裝日 2025 年 2 月 1 日\n全機保固 3 年，壓縮機保固 10 年\n維修專線 0800-111-222",
                 "冰箱保固卡.txt": "保固卡\n冰箱 聲寶 580 公升\n購買日期：2025 年 2 月 1 日\n保固期限：2027 年 2 月 1 日\n服務專線 0800-111-222", "眼鏡行.txt": "收據\n2026 年 11 月 28 日\n老花眼鏡 2,800 元\n七天內可調整\n保固半年",
                 "電視.txt": "保固書 電視\n購買日期 民國 113 年 5 月 2 日\n保固兩年", "水電估價單.txt": "估價單 熱水器 12,800 元\n保固兩年"}.items(): (r / n).write_text(t, encoding="utf-8")
    scan.scan(d, r); inside.build(d); return d


@pytest.mark.parametrize("q,want", [("洗衣機壞了還在保固嗎？電話幾號？", ["到 2027 年 3 月 7 日", "還在保固內", "馬達的部分", "2031 年 3 月 7 日", "0800-222-333"]), ("冷氣還在保固嗎？壞了要打給誰？", ["2028 年 1 月 31 日", "壓縮機的部分", "0800-111-222"]),
    ("冰箱還有沒有保固？打哪支電話？", ["2027 年 2 月 1 日", "還有 30 天", "0800-111-222"]), ("老花眼鏡還在保固嗎", ["2027 年 5 月 27 日", "還在保固內"]), ("電視過保了嗎", ["2026 年 5 月 1 日", "已經過了", "檢查費"])])
def test_math(db, q, want): r = warranty.hear(db, q, T); assert r and all(w in r[0] for w in want), (q, r and r[0])


@pytest.mark.parametrize("q", ["熱水器估價多少？有保固嗎？", "哪一家保固最久？", "還在保固嗎", "手機還在保固嗎", "保固是什麼意思", "洗衣機壞了怎麼辦", "提醒我冰箱保固到期"])
def test_leave_the_rest(db, q): assert warranty.hear(db, q, T) is None, q


def test_which_ones(db): r = warranty.hear(db, "哪些東西還在保固內嗎", T); assert r[0].count("「") == 5
