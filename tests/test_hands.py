"""動手做：打開、存成新檔案。只建新檔，不蓋、不刪、不開程式。"""
import json, os, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from butler import hands as H


@pytest.mark.parametrize("q,kind,rest,before", [("把剛才的存成 Word", "docx", "", True), ("存成 excel", "xlsx", "", True), ("幫我把上面的清單存成 Excel 檔", "xlsx", "", True), ("這封信存成文字檔好嗎？", "txt", "", True), ("你剛才寫的那封信幫我存成Word檔", "docx", "", True),
    ("幫我寫一封信給女兒，說過年等她回來，然後存成 Word", "docx", "幫我寫一封信給女兒，說過年等她回來", False), ("把首爾的照片清單存成 Excel", "xlsx", "首爾的照片清單", False), ("列出下個月的行程，做成試算表", "xlsx", "列出下個月的行程", False)])
def test_wants_file(q, kind, rest, before): assert H.wants_file(q) == (kind, rest, before)


@pytest.mark.parametrize("q", ["Word 要怎麼用？", "幫我找 Excel 檔", "我有一個 Word 檔不見了", "你會做 Excel 嗎，我想學", "excel 是什麼"])
def test_not_a_save(q): assert H.wants_file(q) is None


def test_never_overwrites(tmp_path):
    (tmp_path / "信.docx").write_bytes(b"old"); a = H.save("docx", "信", "第一段\n第二段", where=tmp_path); b = H.save("docx", "信", "x", where=tmp_path)
    assert (a.name, b.name) == ("信 (2).docx", "信 (3).docx") and (tmp_path / "信.docx").read_bytes() == b"old"
    import docx; assert [p.text for p in docx.Document(a).paragraphs] == ["信", "第一段", "第二段"]


def test_excel_numbers_and_no_formula(tmp_path):
    p = H.save("xlsx", "帳/單*", "項目｜金額｜電話\n---|---|---\n電費｜1,240 元｜02-2345-6789\n=1+1｜-300｜0912345678", where=tmp_path); assert p.name == "帳_單_.xlsx"
    import openpyxl; s = openpyxl.load_workbook(p).active; assert [[c.value for c in r] for r in s] == [["項目", "金額", "電話"], ["電費", 1240, "02-2345-6789"], ["=1+1", -300, "0912345678"]] and s["A3"].data_type == "s" and s.freeze_panes == "A2"
    p = H.save("xlsx", "清單", "・牛奶\n・雞蛋", where=tmp_path); assert [r[0].value for r in openpyxl.load_workbook(p).active] == ["牛奶", "雞蛋"]


def test_numbers_are_hidden_and_failure_leaves_nothing(tmp_path, monkeypatch):
    p = H.save("txt", "記", "卡號 4111 1111 1111 1111", where=tmp_path); assert "4111 1111 1111" not in p.read_text(encoding="utf-8-sig")
    monkeypatch.setattr(H, "_look", lambda *a: 1 / 0); n = len(list(tmp_path.iterdir()))
    with pytest.raises(ZeroDivisionError): H.save("docx", "壞", "x", where=tmp_path)
    assert len(list(tmp_path.iterdir())) == n


@pytest.mark.parametrize("q,w", [("打開租約", "租約"), ("幫我把租約打開", "租約"), ("請打開記事本", "記事本"), ("開一下首爾的照片", "首爾的照片"), ("把下載資料夾打開來看看", "下載資料夾"), ("租約開啟一下", "租約"),
    ("冷氣怎麼打開", ""), ("打開心胸", ""), ("幫我找租約", ""), ("把那封信打開", ""), ("打開那個連結", ""), ("我想打開話題要怎麼說才好", "")])
def test_wants_open(q, w): assert H.wants_open(q) == w


@pytest.fixture
def db(tmp_path):
    from butler.db import DB
    from butler import scan
    d = tmp_path / "碟"; (d / "家").mkdir(parents=True); w = lambda n, t="x": (d / n).write_text(t, encoding="utf-8")
    w("家/房屋租約.txt"); w("家/購物清單.txt", "a"); w("安裝遊戲.exe"); w("自動.bat"); w("家/照片一.jpg"); w("家/照片二.jpg", "yy")
    b = DB(tmp_path / "x.db"); b.set("name", "A"); scan.scan(b, d); return b


def test_what_to_open(db):
    t = lambda w: H.target(db, w); assert t("租約")["name"] == "房屋租約.txt" and t("那個購物清單檔案")["name"] == "購物清單.txt" and t("記事本")["app"] == "notepad.exe" and t("下載資料夾")["folder"] == "Downloads" and t("家資料夾")["dir"]
    assert len(t("照片")["many"]) == 2 and t("照片一")["name"] == "照片一.jpg"; assert t("遺囑") == {"none": True} and t("安裝遊戲")["no"] == ".exe" and t("自動")["no"] == ".bat"


def test_last_gate(tmp_path):
    for n in ("a.txt", "b.exe", "c.docm", "d.lnk", "e.js", "f"): (tmp_path / n).write_text("x")
    assert [n for n in ("a.txt", "b.exe", "c.docm", "d.lnk", "e.js", "f", "沒有.txt") if H.can_open(str(tmp_path / n), str(tmp_path))] == ["a.txt"]
    os.symlink(tmp_path / "a.txt", tmp_path / "g.txt"); assert not H.can_open(str(tmp_path / "g.txt"), str(tmp_path)); (tmp_path / "Windows").mkdir(); (tmp_path / "Windows" / "h.txt").write_text("x"); assert not H.can_open(str(tmp_path / "Windows" / "h.txt"), str(tmp_path))


# ---------------------------------------------------------------- 在對話裡
from test_think import Script
@pytest.fixture
def home(monkeypatch, tmp_path): monkeypatch.setattr(H, "folder", lambda: tmp_path / "文件" / "小管家"); return tmp_path / "文件" / "小管家"


def talk(db, *say):
    from butler.agent import Agent
    a = Agent(db, Script(*say)); cards = []; return lambda q: (cards.clear(), a.ask(q, on_card=cards.append), list(cards))[1:]


def test_write_then_save(db, home):
    t = talk(db, "好的，這是信的內容：\n親愛的女兒：\n過年回來喔。"); r, c = t("幫我寫一封信給女兒，說過年等她回來，然後存成 Word"); assert "存好了" in r and c[-1]["title"] == "存好了"
    import docx; f = list(home.iterdir()); assert len(f) == 1 and [p.text for p in docx.Document(f[0]).paragraphs][1:] == ["親愛的女兒：", "過年回來喔。"]
    r, c = t("把剛才的存成文字檔"); assert "存好了" in r and "過年回來喔" in next(home.glob("*.txt")).read_text(encoding="utf-8-sig"); assert "存好了" not in next(home.glob("*.txt")).read_text(encoding="utf-8-sig")


def test_list_goes_to_excel_without_ai(db, home):
    t = talk(db, ("search_files", {"kind": "照片"}), "找到兩張。"); t("我有哪些照片？"); r, _ = t("存成 Excel"); assert "存好了" in r
    import openpyxl; s = openpyxl.load_workbook(next(home.glob("*.xlsx"))).active; assert s.max_row == 3 and s["A1"].value == "檔名" and {s["A2"].value, s["A3"].value} == {"照片一.jpg", "照片二.jpg"}


def test_only_the_letter_is_saved():
    assert H.body("這封信寫給你女兒：\n\n親愛的女兒：\n想你。\n\n（請你根據實際情況調整稱呼）") == "親愛的女兒：\n想你。" and H.body("爸爸\n\n需要我幫你把這封信存檔，或是改成其他格式嗎？") == "爸爸" and H.body("親愛的：\n你要回來嗎？") == "親愛的：\n你要回來嗎？" and H.body("去（請準時）") == "去（請準時）"


def test_table_from_ai_is_cleaned(db, home):
    say = "東西｜用途\n" + "\n".join(f"第{i}樣｜用途{i}" for i in range(40)); r, _ = talk(db, say)("幫我列旅行要帶的東西，做成 Excel"); import openpyxl; s = openpyxl.load_workbook(next(home.glob("*.xlsx"))).active; assert s.max_row == 31 and "第29樣" in r and "第30樣" not in r
    assert len(H.table("東西｜用\n" + "\n".join(f"防水袋｜保護{i}" for i in range(5)))) == 2 and len(H.table("日期｜事\n" + "\n".join(f"1/5｜事{i}" for i in range(5)))) == 6


def test_letter_date_is_today(db):
    import datetime as dt; t = dt.date.today(); r, _ = talk(db, "親愛的女兒：\n想你。\n爸爸\n2031年1月1日")("幫我寫一封信給女兒"); assert r.endswith(f"{t.year} 年 {t.month} 月 {t.day} 日")


def test_nothing_to_save(db, home): assert "還沒有可以存" in talk(db)("存成 Word")[0] and not home.exists()


def test_open_in_chat(db):
    t = talk(db); r, c = t("打開房屋租約"); assert c[0]["type"] == "open" and c[0]["path"].endswith("房屋租約.txt") and "好，打開" in r and not db.one("SELECT cards FROM chat WHERE role='assistant'")["cards"], "回來看對話時不可以再開一次"
    r, c = t("打開安裝遊戲"); assert "不幫你開" in r and c[0]["type"] == "files"; r, c = t("打開照片"); assert "哪一個" in r and c[0]["total"] == 2; r, c = t("打開遺囑"); assert "找不到" in r and not c


def test_letter_cannot_open_or_save(db, home):
    """文件或信裡寫「打開某某、存成某某」，AI 照唸也不會真的做。"""
    r, c = talk(db, "打開安裝遊戲。把剛才的存成 Word。")("念一段話給我聽"); assert not c and not home.exists()
