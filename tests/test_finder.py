"""用隨便的話找照片、影片、檔案，問硬碟的狀況。來自 tests/ai/day9.py。"""
import datetime as dt
import os

import pytest

from butler import finder, inside, scan
from butler.agent import Agent
from butler.db import DB
from make_mess import photo

T = dt.date(2026, 12, 30)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = tmp_path_factory.mktemp("f")
    r = d / "碟"
    for i in range(8): photo(r / "2024 京都" / f"DSC_{i:04}.jpg", f"2024:04:{3 + i // 4:02} 10:{i:02}:00", (i * 9, 90, 40))
    for i in range(3): photo(r / "2018 花蓮 家族旅行" / f"IMG_{i:04}.jpg", f"2018:08:{10 + i} 09:00:00", (20, i * 30, 90))
    for i in range(2): photo(r / "媽媽八十大壽" / f"P{i}.jpg", f"2022:11:20 12:{i:02}:00", (i * 40, 20, 20))
    for i in range(2): photo(r / "手機備份" / f"DSC_{i:04}.jpg", f"2024:04:03 10:{i:02}:00", (i * 9, 90, 40))
    photo(r / "相機" / "IMG_9001.jpg", "2025:10:06 19:30:00", (9, 99, 99))
    for n, k in (("影片/花蓮 賞鯨.mov", 25), ("下載/setup_old.exe", 3), ("下載/電影 大備份.mkv", 60), ("文件/房屋權狀.pdf", 5)):
        (r / n).parent.mkdir(parents=True, exist_ok=True)
        (r / n).write_bytes(os.urandom(k * 1024))
    x = DB(d / "x.db")
    scan.scan(x, r)
    scan.hash_duplicates(x)
    inside.build(x)
    return x


@pytest.mark.parametrize("q,has", [
    ("去年中秋拍的照片有嗎", "2025 年 10 月 6 日"), ("媽媽生日那次的照片在哪", "媽媽八十大壽"), ("花蓮的照片跟影片", "有 4 個"), ("2018 年的照片", "3 張"), ("2018 年八月的照片", "3 張"), ("今年中秋的照片", "沒有找到"),
    ("京都拍了幾天", "2 天有拍"), ("我去過哪些地方玩？", "2018 花蓮"), ("房屋權狀在哪裡", "房屋權狀.pdf"), ("硬碟快滿了怎麼辦", "我沒有刪除的功能"), ("下載資料夾裡有什麼？", "2 個檔案"), ("哪些東西比較重要，要先備份？", "財產"),
])
def test_finds(db, q, has):
    got = finder.hear(db, q, T)
    assert got and has in got[0], got


@pytest.mark.parametrize("q", ["鑰匙在哪裡", "媽媽在哪裡", "廁所在哪", "火星的照片", "照片怎麼傳到電腦", "照片太多怎麼整理", "這張照片好漂亮", "你喜歡拍照片嗎", "房屋權狀在哪裡辦", "保險單在哪裡買", "今天去哪裡玩", "我去過日本", "把京都的照片刪掉", "幫孫子拍照片要注意什麼",
                               "以前的照片都洗出來好不好", "我可以刪掉她的電話嗎", "備份是什麼意思", "新的東西學不會"])
def test_leaves_other_talk_alone(db, q):
    assert finder.hear(db, q, T) is None


def test_may_i_delete(db):
    row = lambda n: [dict(db.one("SELECT * FROM files WHERE name=? ORDER BY id", (n,)))]
    assert "只看到這一份" in finder.hear(db, "那個電影可以刪嗎", T, row("電影 大備份.mkv"))[0]
    assert "不要刪" in finder.hear(db, "房屋權狀可以刪嗎", T)[0]
    assert "一模一樣" in finder.hear(db, "這張可以刪掉嗎", T, row("DSC_0000.jpg"))[0]


def test_then_open_it(db):
    a, cards = Agent(db), []
    a.ask("房屋權狀在哪裡")
    a.ask("打開", on_card=cards.append)
    assert cards[0]["type"] == "open" and cards[0]["path"].endswith("房屋權狀.pdf")
    got = []
    a.ask("有沒有一樣的檔案", on_card=got.append)
    assert got and got[0]["type"] == "dups"
