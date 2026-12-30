"""盤點：一位助理一天會被交代的事（32 題）。用真 AI 跑，沒有自動判對錯，答案要一句一句讀。
用法：python tests/ai/day.py llama-server 模型.gguf [題目裡的字…]   （不給字就全部跑，4B 在雲端約一小時）"""
import sys,tempfile,time,datetime as dt; from pathlib import Path; sys.path[:0]=[str(Path(__file__).parents[2]),str(Path(__file__).parents[1])]
from pathlib import Path
from butler import scan, inside, hands
from butler.db import DB
from butler.agent import Agent
from butler.llm import Engine
d=Path(tempfile.mkdtemp()); r=d/"碟"; T=dt.date.today(); hands._documents=lambda: d/"文件"
F={"保險/車險保單 2026.txt":"汽車保險單\n保險期間：2026 年 2 月 10 日至 2027 年 2 月 10 日\n第三責任險 500 萬元\n年繳保費 13,960 元","保險/醫療險保單.txt":"住院醫療保險\n保單到期日：2031 年 6 月 1 日\n住院日額 2,000 元\n年繳保費 21,500 元","證件/護照影本.txt":"護照 效期截止日期：2027 年 3 月 15 日","家電/冰箱保固書.txt":"冰箱保證書\n購買日期 2024 年 8 月 20 日\n保固期限：2027 年 8 月 19 日\n維修專線 0800-111-222","帳單/11月電費.txt":"台灣電力 電費通知單\n用電期間 2026 年 9 月 10 日至 11 月 9 日\n應繳金額 2,340 元","帳單/9月電費.txt":"台灣電力 電費通知單\n用電期間 2026 年 7 月 10 日至 9 月 9 日\n應繳金額 4,120 元","租屋/租約 2025.txt":"房屋租賃契約\n承租人：陳小姐\n租期：2025 年 7 月 1 日至 2027 年 6 月 30 日\n每月租金 18,000 元\n押金 36,000 元\n電費由承租人負擔","健康/健檢報告 2025.txt":"健康檢查報告 2025 年\n血壓 142/88\n空腹血糖 108\n總膽固醇 215","健康/健檢報告 2026.txt":"健康檢查報告 2026 年\n血壓 134/84\n空腹血糖 112\n總膽固醇 198","草稿/給管委會的信.txt":"我覺得你們停電都不先講真的很過分，害我冰箱東西全壞，你們到底有沒有在做事，下次再這樣我就不繳管理費了","雜/會議記錄.txt":"12 月社區會議\n決議一：1 月 15 日清洗水塔，當天早上停水\n決議二：停車費自 2 月起調為 1,800 元"}
for n,t in F.items(): (r/n).parent.mkdir(parents=True,exist_ok=True); (r/n).write_text(t,encoding="utf-8")
db=DB(d/"x.db"); db.set("name","Archie"); db.set("standby","0"); scan.scan(db,r); inside.build(db); db.run("UPDATE roots SET can_move=1")
db.run("INSERT INTO events(day,time,title,note) VALUES(?,'10:00','看牙醫','')",((T+dt.timedelta(days=2)).isoformat(),))
Q=[["幫我列出所有保單和到期日"],["我的證件和保險，有哪些今年到明年要處理的？幫我都設提醒"],["兩期電費差多少？為什麼會差這麼多？"],["比較兩年的健檢報告，我有變好嗎？"],["把給管委會的信改得客氣一點","再短一點","存成 Word"],["租約什麼時候到期？提前一個月提醒我"],["幫我算每年保險費總共多少"],["我一年的固定支出有哪些？"],["冰箱壞了，還在保固嗎？要打給誰？"],["1 月 15 日要注意什麼？"],["幫我列一張過年前的待辦清單，存成 Excel"],["我這禮拜的事幫我安排一下順序"],["上次會議決定了什麼？"],["我太太生日是 3 月 12 日，記住，每年提醒我"],["幫我把陳小姐租約的重點寫成一封提醒她續約的信"],["你能幫我做哪些事？"],
# 第二批
["幫我找去年的健檢報告，血糖多少？"],["把兩份電費單的金額做成表格存成 Excel"],["陳小姐的押金要退多少？"],["停車費什麼時候開始漲？一年要多付多少，原本是一千五"],["我今天有點累，不想動，但還有很多事，怎麼辦"],["幫我想一個家族群組的新年祝福，三種不同口氣"],["幫我記下來：水電工王師傅電話 0912-345-678，修過廚房水管","上次修水管的師傅電話幾號？"],["明天下午去銀行，後天早上洗牙，大後天跟老同學吃飯，都記下來","後天有什麼事","把洗牙改到大後天早上"],["我要出國五天，出門前家裡要檢查什麼？"],["這個月花了多少電費？比上一期多還是少"],["幫我把會議記錄整理成重點，寄給管委會"],["保單放在哪裡？打開給我看"],["昨天我請你做了什麼？"],["幫我看看有沒有什麼忘記處理的"],["我想把舊照片整理一下，你建議怎麼開始？"],["翻成英文：我們下週三下午兩點到，請準備兩間房"]]
only=sys.argv[3:] ; e=Engine(sys.argv[1],sys.argv[2]); e.start()
for talk in Q:
    if only and not any(o in talk[0] for o in only): continue
    a=Agent(db,e)
    for q in talk:
        t=time.time(); c=[]; x=a.ask(q,on_card=c.append); print(f"問：{q}\n答：{x}\n卡：{[k['type'] for k in c]} [{time.time()-t:.0f}秒]\n",flush=True)
print("行事曆：",[(x['day'],x['time'],x['title'],x['remind'],x['every']) for x in db.q("SELECT * FROM events")]); e.close()
