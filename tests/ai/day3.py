"""盤點第三批：出國前、報稅、修房子、長輩住院、日常。沒有自動判對錯，答案要一句一句讀。
用法：python tests/ai/day3.py llama-server 模型.gguf [出國,報稅,修房子,住院,日常]"""
import datetime as dt, sys, tempfile, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
from butler import hands, inside, scan
from butler.agent import Agent
from butler.db import DB
from butler.llm import Engine
T = dt.date.today(); D = lambda n: T + dt.timedelta(days=n); zh = lambda n: f"{D(n).year} 年 {D(n).month} 月 {D(n).day} 日"
FILES = {
 "旅行/機票 大阪.txt": f"電子機票\n旅客：林先生、林太太\n去程 {zh(20)} 08:30 桃園第二航廈 起飛，12:05 到關西機場\n回程 {zh(25)} 13:20 關西機場 起飛，15:40 到桃園\n每人托運行李 23 公斤一件\n票價合計 24,600 元",
 "旅行/飯店 大阪.txt": f"訂房確認\n難波花園飯店\n入住 {zh(20)} 15:00 以後，退房 {zh(25)} 11:00 以前\n雙人房 5 晚，總價 32,500 元，已付訂金 5,000 元\n{zh(13)} 以前可以免費取消",
 "證件/護照 林先生.txt": "護照\n效期截止日期：2031 年 5 月 2 日", "證件/護照 林太太.txt": f"護照\n效期截止日期：{zh(110)}",
 "稅/扣繳憑單 薪資.txt": f"{T.year} 年度 扣繳憑單\n所得類別：薪資\n給付總額 620,000 元\n扣繳稅額 18,500 元", "稅/扣繳憑單 利息.txt": f"{T.year} 年度 扣繳憑單\n所得類別：利息\n給付總額 32,000 元\n扣繳稅額 3,200 元",
 "稅/捐款收據.txt": f"捐款收據\n{T.year} 年 6 月 1 日\n捐款金額 6,000 元", "稅/醫療費收據.txt": f"醫療費用證明\n{T.year} 年度\n自付金額合計 41,300 元",
 "房子/估價單 甲.txt": "大發防水 估價單\n頂樓防水 25 坪\n合計 68,000 元\n保固 5 年\n工期 4 天\n付款：訂金三成，完工付清", "房子/估價單 乙.txt": "永固工程 估價單\n頂樓防水 25 坪\n合計 52,000 元\n保固 2 年\n工期 3 天\n付款：開工前付清",
 "媽媽/出院通知.txt": f"出院衛教單\n病人：林媽媽\n出院日：{zh(-1)}\n傷口每天換藥一次，不要碰水\n藥：止痛藥 三餐飯後 各一顆，抗生素 早晚 各一顆，吃 7 天\n回診：{zh(6)} 上午 9 點 30 分 一般外科\n發燒超過 38 度或傷口紅腫，請立刻回急診\n病房電話 02-2345-1111",
 "媽媽/住院收據.txt": "醫療費用收據\n病房差額 9,000 元\n部分負擔 4,350 元\n材料費 12,800 元\n合計 26,150 元", "媽媽/保單 住院險.txt": "林媽媽 住院醫療保險\n住院日額 2,000 元\n理賠需要：診斷證明書、醫療費用收據正本、理賠申請書\n理賠專線 0800-333-444",
}
Q = {
 "出國": [["我們去大阪是哪幾天？飛機幾點？"], ["我跟太太的護照出國都還能用嗎？"], ["飯店還可以取消嗎？最晚哪一天？", "提前一天提醒我"], ["這趟機票加飯店總共多少錢？還要付飯店多少？"], ["那天早上八點半的飛機，我幾點要出門？從台北去"], ["幫我把大阪行程排成一張表，存成 Excel"], ["用日文跟飯店說我們會晚一點到，大概晚上八點"]],
 "報稅": [["今年報稅的資料我放在哪裡？有哪些？"], ["我今年的所得總共多少？已經扣了多少稅？"], ["捐款跟醫療費加起來多少？可以抵稅嗎？"], ["報稅是什麼時候？幫我提醒"]],
 "修房子": [["兩張防水的估價單差在哪裡？"], ["你覺得選哪一家好？", "可是乙比較便宜啊", "幫我寫訊息給甲，問能不能算便宜一點，訂金改成兩成"], ["甲的訂金要付多少？"]],
 "住院": [["媽媽什麼時候回診？"], ["媽媽的藥怎麼吃？吃到哪一天？"], ["每天早上九點提醒我幫媽媽換藥，換到回診那天"], ["媽媽發燒 38.5 度怎麼辦？"], ["住院花了多少？保險可以賠嗎？要準備什麼文件？"], ["幫我寫一段話在家族群組說媽媽出院了，謝謝大家關心"], ["照顧媽媽好累，姊姊都不幫忙"]],
 "日常": [["下個月有什麼事？"], ["我今年還有幾天？"], ["三個人吃飯 2,580 元，加一成服務費，一個人多少？"], ["冰箱裡有蛋、豆腐、青江菜，晚餐可以煮什麼？"], ["幫我把這句話改得順一點：因為我最近比較忙所以可能沒有辦法很快的回覆你的訊息請你見諒"], ["最近記性不好，常常忘東忘西", "要不要去看醫生？"], ["幫我想三個生日禮物給八歲的孫女，一千塊以內"]],
}


def main():
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else list(Q); e = Engine(*sys.argv[1:3]); e.start()
    for k in only:
        d = Path(tempfile.mkdtemp()); r = d / "碟"; hands._documents = lambda d=d: d / "文件"
        for n, t in FILES.items(): (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_text(t, encoding="utf-8")
        db = DB(d / "x.db"); db.set("name", "Archie"); db.set("standby", "0"); scan.scan(db, r); inside.build(db)
        db.run("INSERT INTO events(day,time,title,note) VALUES(?,'10:00','看牙醫','')", (D(9).isoformat(),))
        print(f"######## {k}\n", flush=True)
        for talk in Q[k]:
            a = Agent(db, e)
            for q in talk:
                t = time.time(); c = []; x = a.ask(q, on_card=c.append); print(f"問：{q}\n答：{x}\n卡：{[(y['type'], y.get('total', '')) for y in c]} [{time.time() - t:.0f}秒]\n", flush=True)
        print("行事曆：", [(x["day"], x["time"], x["title"], x["remind"], x["every"]) for x in db.q("SELECT * FROM events")], "\n", flush=True)
    e.close()


if __name__ == "__main__": main()
