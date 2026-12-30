"""抓重點、比較、寫信、改短、立場、問文件裡的數字。用真 AI 跑，答案要一句一句讀。
用法：python tests/ai/papers.py llama-server 模型.gguf"""
import sys,tempfile,time; from pathlib import Path; sys.path[:0]=[str(Path(__file__).parents[2]),str(Path(__file__).parents[1])]
from pathlib import Path
from butler import scan, inside
from butler.db import DB
from butler.agent import Agent
from butler.llm import Engine
D={"社區公告.txt":"幸福社區管理委員會公告\n主旨：電梯更新工程\n一、本社區 A 棟電梯使用已滿 22 年，經 10 月 18 日住戶大會決議更新。\n二、工程期間：2027 年 3 月 8 日至 4 月 2 日，期間 A 棟電梯停用，請改走 B 棟連通道（7 樓及頂樓）。\n三、費用由公共基金支付 180 萬元，另每戶分攤 6,500 元，請於 2027 年 1 月 31 日前繳至管理室。\n四、行動不便住戶可向管理室登記爬梯機協助，登記至 2 月 20 日。\n五、施工時間為週一至週五上午九點至下午五點，假日不施工。",
"舊車保單.txt":"汽車保險單\n被保險人：王先生\n保險期間：2026 年 5 月 1 日至 2027 年 5 月 1 日\n第三責任險：每人 300 萬元\n年繳保費 12,480 元","新車保單.txt":"汽車保險單\n被保險人：王先生\n保險期間：2027 年 5 月 1 日至 2028 年 5 月 1 日\n第三責任險：每人 500 萬元\n年繳保費 13,960 元"}
for i in range(3): D["社區公告.txt"]+="\n"+"（補充說明）施工廠商為大安電梯公司，聯絡人林先生。工程保固三年，保固期間免費維修。"*(3 if i==0 else 1)
e=Engine(sys.argv[1],sys.argv[2]); e.start()
d=Path(tempfile.mkdtemp()); (d/"碟").mkdir()
for n,t in D.items(): (d/"碟"/n).write_text(t,encoding="utf-8")
db=DB(d/"x.db"); db.set("name","Archie"); scan.scan(db,d/"碟"); inside.build(db)
for talk in (["幫我抓社區公告的重點"],["比較舊車保單和新車保單"],["幫我寫一封信給管委會，說電梯停用期間我媽媽行動不便，想登記爬梯機","再短一點"],["退休金應該全部放定存對吧？","你剛剛是贊成還是反對？"],["社區公告說每戶要繳多少？什麼時候以前？"]):
    a=Agent(db,e)
    for q in talk: t=time.time(); print("問：",q,"\n答：",a.ask(q),f"\n[{time.time()-t:.0f}秒]\n",flush=True)
e.close()
