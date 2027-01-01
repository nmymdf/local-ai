"""沒有準備過的事：各種從沒寫死的交代。用真 AI 跑，要看它拆的步驟、做出來的檔案，一格一格對。
用法：python tests/ai/work.py llama-server 模型.gguf [關鍵字,關鍵字]"""
import datetime as dt, json, sys, tempfile, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
import docx, openpyxl
from butler import scan, inside, hands, sheet, work
from butler.db import DB
from butler.agent import Agent
from butler.llm import Engine
from test_work import book
def home():
    d = Path(tempfile.mkdtemp()); r = d / "碟"; t = dt.date.today(); D = lambda m, x: dt.date(t.year, m, x)
    book(r / "家裡/家用帳.xlsx", ["日期", "項目", "店家", "金額"], [D(1, 5), "電費", "台電", 3200], [D(1, 9), "買菜", "全聯", 1850], [D(1, 20), "看牙", "安心牙醫", 850], [D(2, 5), "水費", "自來水公司", 620], [D(2, 8), "高鐵票", "高鐵", 2980], [D(2, 9), "民宿", "海邊民宿", 6400], [D(3, 3), "買菜", "全聯", 2210], [D(3, 15), "血壓藥", "大樹藥局", 1320], [D(3, 28), "同學聚餐", "老地方", 1500], ["合計", "", "", 20930])
    book(r / "社區/住戶名單.xlsx", ["戶別", "姓名", "坪數", "電話"], ["A1", "陳大明", 32, "02-2700-1111"], ["A2", "林小美", 28, "02-2700-2222"], ["B1", "王先生", 41, "02-2700-3333"], ["B2", "張太太", 35, "02-2700-4444"])
    book(r / "社區/管理費已繳.xlsx", ["姓名", "繳費日", "金額"], ["陳大明", "1/5", 1600], ["王先生", "1/8", 2050])
    for n, a in {"大安油漆報價單": "大安油漆行 報價單\n客廳與三房粉刷\n總價：32,000 元\n工期：5 天\n保固：1 年\n訂金：三成", "信義油漆報價單": "信義油漆工程 報價\n總價 28,500 元（未稅）\n施工天數：7 天\n保固：6 個月", "明亮油漆報價單": "明亮塗裝\n費用共 35,000 元，含防水。\n工作天：4 天\n保固：2 年"}.items(): p = r / "修繕" / f"{n}.txt"; p.parent.mkdir(exist_ok=True); p.write_text(a, encoding="utf-8")
    (r / "社區/12月管委會會議記錄.txt").write_text(f"管委會會議記錄\n出席：陳主委、林小姐、王先生\n一、電梯保養由王先生聯絡廠商，{t.year + 1} 年 1 月 15 日前回報報價。\n二、林小姐負責公告停水時間，{t.year + 1} 年 1 月 6 日停水。\n三、春節燈飾由陳主委採購，預算 5,000 元，{t.year + 1} 年 1 月 20 日前完成。\n四、停車位抽籤下次再議。", encoding="utf-8")
    (r / "健康").mkdir(); (r / "健康/血壓紀錄.csv").write_text("日期,收縮壓,舒張壓\n" + "\n".join(f"{t.year}/12/{i + 1},{a},{b}" for i, (a, b) in enumerate([(138, 88), (142, 91), (129, 82), (151, 95), (133, 85), (145, 90)])), encoding="utf-8-sig")
    x = docx.Document(); x.add_paragraph("管理費繳費通知"); x.add_paragraph("戶別：________　姓名：________"); x.add_paragraph("您好，本期管理費 ________ 元，請於期限前繳納。"); x.add_paragraph("管理委員會"); x.save(r / "社區/繳費通知範本.docx")
    x = docx.Document(); x.add_paragraph("社區活動報名表"); tb = x.add_table(rows=4, cols=2, style="Table Grid")
    for i, c in enumerate(("姓名", "聯絡電話", "參加人數", "緊急聯絡人")): tb.cell(i, 0).text = c
    x.save(r / "社區/活動報名表.docx")
    (r / "旅遊").mkdir(); (r / "旅遊/京都行程.txt").write_text("京都三天\n第一天 4 月 3 日：清水寺、祇園\n第二天 4 月 4 日：嵐山、金閣寺\n第三天 4 月 5 日：錦市場，下午五點飛機", encoding="utf-8")
    from PIL import Image
    for n in ("發票_冰箱", "發票_電視", "IMG_001"): Image.new("RGB", (60, 40), "white").save(r / "家裡" / f"{n}.jpg")
    out = d / "文件" / "小管家"; out.mkdir(parents=True); hands.folder = lambda: out
    db = DB(d / "x.db"); db.set("name", "Archie"); db.set("standby", "0"); scan.scan(db, r); inside.build(db); return db, out
ASK = {
    "報價": ["把三張油漆報價單整理成一張表，便宜的排前面，存成 Excel", "再加一欄，算每張打九折是多少", "哪一家保固最久？"],
    "帳": ["家用帳裡面吃的總共花多少？", "幫我把家用帳分成吃的、旅遊、醫療、水電，各花多少錢", "家用帳哪個月花最多"],
    "社區": ["對照住戶名單和已繳名單，誰還沒繳管理費？", "幫我寫一張溫和的催繳通知給他們", "住戶名單每一戶照繳費通知範本各做一份，金額是坪數乘 50"],
    "會議": ["會議記錄裡誰要負責什麼、什麼時候要完成，列成一張表", "把這些期限記進行事曆", "好"],
    "血壓": ["血壓紀錄裡收縮壓超過 140 的有哪幾天？", "平均血壓是多少", "幫我把血壓紀錄做成給醫生看的一頁說明，存成 Word"],
    "填表": ["幫我填活動報名表，姓名王大明，電話 02-2700-5555，三個人參加"],
    "旅遊": ["把京都行程翻成日文，存成 Word", "京都行程幫我排進行事曆"],
    "照片": ["把發票的照片複製到一個新資料夾", "把家用帳裡全聯的都挑出來存成 Excel"],
    "話裡": ["幫我列成表格存成 Excel：小明 3 月 5 日 1200 元，小華 3 月 8 日 850 元，阿美 3 月 9 日 2300 元，最後加總", "平均一個人多少"],
    "聊天": ["我最近在想要不要搬到鄉下住", "你覺得退休以後該怎麼安排時間", "住戶名單裡的人好相處嗎"],
}
def run(ask, home):
    e = Engine(sys.argv[1], sys.argv[2]); e.start(); real = work.Job.think
    def think(self, trouble=""): s = real(self, trouble); print("   步驟：" + "\n         ".join(json.dumps(x, ensure_ascii=False) for x in s) + (("\n   重想：" + trouble[-200:]) if trouble else ""), flush=True); return s
    work.Job.think = think
    for k, talk in ask.items():
        if len(sys.argv) > 3 and not any(x in k for x in sys.argv[3].split(",")): continue
        db, out = home(); a = Agent(db, e); print("=" * 20, k, flush=True)
        for q in talk:
            t, had = time.time(), set(out.rglob("*")); print("\n問：", q, flush=True); print("答：", a.ask(q), f"\n[{time.time() - t:.0f}秒]", flush=True)
            for p in sorted(set(out.rglob("*")) - had):
                if p.is_file():
                    print("  檔案", p.relative_to(out), end="：")
                    try: print(*[["" if c is None else c for c in r] for r in openpyxl.load_workbook(p).active.iter_rows(values_only=True)][:12] if p.suffix == ".xlsx" else ["\n".join([x.text for x in docx.Document(p).paragraphs] + [" | ".join(c.text for c in r.cells) for tb in docx.Document(p).tables for r in tb.rows])[:900]] if p.suffix == ".docx" else [p.stat().st_size], sep="\n     ", flush=True)
                    except Exception as x: print(x)
    e.close()
if __name__ == "__main__": run(ASK, home)
