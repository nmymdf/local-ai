"""盤點第二批：連了信箱之後的一天、照片很多的一天、連續講十幾句換話題、認字之後的對話。沒有自動判對錯，答案要一句一句讀。
用法：python tests/ai/day2.py llama-server 模型.gguf [信箱,照片,長聊,認字]"""
import sys, tempfile, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
import eval_think as W
from make_mess import photo
from test_eyes import page
from butler import hands, inside, scan
from butler.agent import Agent
from butler.db import DB
from butler.llm import Engine


def photos():
    d = Path(tempfile.mkdtemp()); r = d / "碟"
    for i in range(12): photo(r / "2024 京都" / f"DSC_{i:04}.jpg", f"2024:04:{3 + i // 4:02} 10:{i:02}:00", (i * 9, 90, 40))
    for i in range(6): photo(r / "新增資料夾" / f"IMG_{i:04}.jpg", f"2019:07:{10 + i} 09:00:00", (20, i * 30, 90))
    for i in range(4): photo(r / "手機備份" / f"DSC_{i:04}.jpg", f"2024:04:03 10:{i:02}:00", (i * 9, 90, 40))
    photo(r / "孫子" / "生日 01.jpg", "2025:09:01 18:00:00", (200, 100, 9)); photo(r / "桌面" / "未知.jpg", None, (3, 3, 3))
    db = DB(d / "x.db"); db.set("name", "Archie"); scan.scan(db, r); scan.hash_duplicates(db); inside.build(db); db.run("UPDATE roots SET can_move=1"); return db


def scans():                                    # 放在「收據」資料夾，程式才會自己去看照片上的字
    d = Path(tempfile.mkdtemp()); r = d / "碟" / "收據"; r.mkdir(parents=True)
    page("和平診所　收據", "日期：2026 年 12 月 3 日", "掛號費 150 元", "部分負擔 200 元", "合計 350 元", "下次回診：2027 年 1 月 14 日 上午 10 點").save(r / "IMG_2001.png")
    page("大明水電行　估價單", "更換熱水器　12,800 元", "安裝工資　2,500 元", "合計　15,300 元", "保固兩年", "電話 02-2345-6789").save(r / "IMG_2002.png")
    db = DB(d / "x.db"); db.set("name", "Archie"); scan.scan(db, r.parent); inside.build(db); inside.look(db); return db


CASES = {
 "信箱": (W.world, [["早安"], ["今天有什麼信要處理的？"], ["玉山那封信在說什麼？"], ["幫我回陳大文，說我會去，問他要不要帶東西"], ["那天停水，我要先準備什麼？"], ["國泰世華那封是真的嗎？"], ["信用卡跟車險都還沒繳，先繳哪一個？"]]),
 "照片": (photos, [["我去京都是哪一年？拍了幾張？"], ["我有多少張照片？哪一年最多？"], ["有沒有重複的照片？"], ["幫我把京都的照片整理好"], ["孫子生日的照片在哪？"], ["2019 年七月拍的那些是去哪裡？"]]),
 "長聊": (W.world, [["你好，我今天早上去公園走了一圈", "最近膝蓋有點緊緊的", "對了，我下週有什麼事？", "看牙醫那天順便想去找老朋友阿明", "阿明以前是我同事，他喜歡喝茶", "帶什麼伴手禮好？", "預算五百塊以內", "嗯，那車險的保費是多少？", "比去年貴嗎？", "算了，幫我寫一句話給阿明，說我下週去看他", "再親切一點", "我剛剛說阿明喜歡什麼？", "那天是星期幾？"]]),
 "認字": (scans, [["上次看診花了多少錢？"], ["我什麼時候要回診？", "提前一天提醒我"], ["熱水器估價多少？有保固嗎？", "水電行的電話幾號？"], ["上次看診花了多少錢？", "熱水器估價多少？", "這兩張單子加起來多少錢？"]]),
}


def main():
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else list(CASES); d = Path(tempfile.mkdtemp()); hands._documents = lambda: d; e = Engine(*sys.argv[1:3]); e.start()
    for k in only:
        make, talks = CASES[k]; db = make(); print(f"######## {k}\n", flush=True)
        for talk in talks:
            a = Agent(db, e)
            for q in talk:
                t = time.time(); c = []; x = a.ask(q, on_card=c.append); print(f"問：{q}\n答：{x}\n卡：{[(k['type'], k.get('total', '')) for k in c]} [{time.time() - t:.0f}秒]\n", flush=True)
        print("行事曆：", [(x["day"], x["time"], x["title"], x["remind"]) for x in db.q("SELECT * FROM events")], "\n")
    e.close()


if __name__ == "__main__": main()
