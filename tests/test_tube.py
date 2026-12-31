"""找 YouTube：小管家自己不連網，只列字；他按了，才由他的瀏覽器打開。"""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from butler import tube
from test_desk import SMALL_TALK


@pytest.mark.parametrize("q,w", [("幫我在 YouTube 找太極拳教學", "太極拳教學"), ("幫我找教太極拳的影片，要適合初學的", "太極拳 教學 初學"), ("我想在youtube上看鄧麗君的歌", "鄧麗君的歌"), ("YouTube 搜尋：太極拳 24 式", "太極拳 24 式"), ("用 YouTube 播放「月亮代表我的心」", "月亮代表我的心"), ("YouTube 有沒有修水龍頭的影片？", "修水龍頭")])
def test_words(q, w): got = tube.hear(q); assert got and got[1][0]["words"] == w, got


@pytest.mark.parametrize("q", [*SMALL_TALK, "找首爾的影片", "YouTube 廣告好多", "小孩一直看 YouTube 怎麼辦", "怎麼下載 YouTube 影片", "整理影片", "昨天看了一部電影", "我女兒想當 YouTuber"])
def test_not_these(q): assert tube.hear(q) is None


def test_local_videos_first_and_no_private_numbers():
    assert tube.hear("找教太極拳的影片", lambda w: True) is None and tube.hear("YouTube 找 A123456789 太極拳")[1] == []
    assert tube.link("太極拳 & 初學?").startswith("https://www.youtube.com/results?search_query=") and "&" not in tube.link("a & b").split("?", 1)[1]


def test_nothing_opens_until_he_presses(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QPushButton
    from butler.db import DB
    from butler.ui import app as A
    QApplication.instance() or QApplication([]); went = []; monkeypatch.setattr(A.QDesktopServices, "openUrl", staticmethod(lambda u: went.append(u.toString()) or True))
    db = DB(tmp_path / "x.db"); db.set("name", "Archie"); w = A.Main(db, tmp_path); c = w.card({"type": "tube", "words": "太極拳 初學"}); assert not went
    b = {x.text(): x for x in c.findChildren(QPushButton)}; b["用瀏覽器打開 YouTube"].click(); assert len(went) == 1 and went[0].startswith("https://www.youtube.com/results?search_query=")
    b["換幾個字"].click(); assert w.ask.toPlainText() == "YouTube 搜尋：太極拳 初學" and len(went) == 1
