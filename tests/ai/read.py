"""讀很長、很重要的文章。用真 AI 跑，要拿著原文一句一句對：有沒有漏掉關鍵、說反、說太滿。
用法：python tests/ai/read.py llama-server 模型.gguf [關鍵字]"""
import sys, tempfile, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
from butler import scan, inside, hands
from butler.db import DB
from butler.agent import Agent
from butler.llm import Engine
MED = """降血壓藥該不該睡前吃？最新研究給出不同答案
多年來，許多人相信血壓藥在睡前吃比早上吃好。這個說法主要來自 2019 年西班牙的一項研究，該研究宣稱睡前服藥可以讓心血管事件減少 45%。這個數字大到讓不少專家懷疑，後來期刊也對研究過程提出疑問，但論文並沒有被撤回。
2022 年，英國發表了規模更大的 TIME 研究。研究找來 21,104 位高血壓病人，平均追蹤 5.2 年，一半的人早上吃藥，一半的人晚上吃藥。結果兩組的心臟病發、中風和血管性死亡比例幾乎一樣：晚上組 3.4%，早上組 3.7%，差別沒有達到統計上的意義。
也就是說，什麼時候吃並不影響效果，重要的是每天固定時間吃、不要漏吃。
不過研究也發現一個值得注意的地方：早上吃藥的人，半途放棄的比較少。晚上組有較多人表示半夜要起來上廁所，尤其是同時吃利尿劑的人。因此利尿劑一般不建議睡前服用。
另外，有幾種人不適合自己改成睡前吃。青光眼病人如果夜間血壓降得太低，可能讓視神經供血不足，使視力惡化。年紀大、容易跌倒的人，半夜起床時也可能因為頭暈而跌倒。
研究有它的限制。參加的人是自願報名，平均年齡 65 歲，九成是白人，結果不一定適用於所有族群。追蹤方式主要靠網路問卷，也可能漏掉一些狀況。
英國心臟基金會的專家建議：如果你現在的吃藥時間沒有問題，就不需要改。想改時間的話，一定要先問過醫師，不要自己停藥或加倍補吃。漏吃一次時，如果離下一次不到 6 小時，就跳過那一次，不要一次吃兩份。
目前正在進行的加拿大 BedMed 研究，預計會提供更多關於長者和安養院住民的資料，但結果尚未公布。
"""
LAW = """預立醫療決定，你不知道會後悔的事
《病人自主權利法》在 2019 年 1 月 6 日上路，是亞洲第一部以病人為主體的醫療法律。這部法律讓人在意識清楚時，先決定自己將來在特定情況下，要不要接受維持生命的治療。
很多人把它跟「放棄急救同意書」弄混。放棄急救（DNR）依據的是《安寧緩和醫療條例》，只適用於末期病人；預立醫療決定（AD）的範圍比較大，包括五種臨床條件：末期病人、處於不可逆轉的昏迷、永久植物人、極重度失智，以及其他經政府公告的疾病。
簽署不是填張表格就好。依規定，必須先到指定的醫療機構做「預立醫療照護諮商」（ACP），由醫師、護理師，以及社工師或心理師組成的團隊說明。二親等內的親屬至少要有一人參加，除非親屬過世、失蹤，或有特殊理由並書面說明。諮商後，由醫療機構核章，再經公證人公證，或由兩位見證人在場見證，最後註記到健保卡，才算完成。
費用也要注意。諮商目前多半要自費，各醫院收費不同，每次大約 2,000 到 3,500 元，超過一小時可能加收。部分縣市對長者或中低收入戶有補助，要先打電話問清楚。健保自 2024 年 7 月起，對部分病人（例如輕度失智、重大傷病的住院病人）給付諮商費，但並不是人人都有。
有一點常被忽略：遺產的受遺贈人、遺體或器官的受贈人，不能擔任見證人，也不能當醫療委任代理人，除非他同時是繼承人。如果選錯人，文件可能無效。
簽了之後可以反悔嗎？可以。意願人隨時能以書面撤回或變更，不需要任何人同意。但是口頭說說不算數，一定要書面，並且重新註記健保卡，否則醫院看到的還是舊的。
就算有預立醫療決定，也不是醫師一定會照做。法律規定，醫師若因專業或個人意願無法執行，可以不施行，但要告知病人。另外，五種臨床條件必須由兩位相關專科醫師確診，並經緩和醫療團隊至少兩次照會確認，才會啟動。
最後要提醒，這份決定並不等於安樂死。它是停止或不開始治療，讓病人自然離世，過程中醫院仍有義務提供緩和醫療，減輕痛苦。目前台灣沒有合法的安樂死。
律師建議，簽之前先跟家人好好談過。實務上最大的爭議不是法律，而是家人在急診室裡意見不同，誰也不敢做決定。
"""
FUND = """高股息基金真的適合退休族嗎
近年來高股息商品很熱門，許多退休族把畢生積蓄投進去，每個月等著領息。但是財務學者提醒，配息高不代表賺得多。
首先，配息可能來自本金。有些基金的配息組成中，本金占比超過五成，等於是把自己的錢領回來。投資人應該先查「配息來源」，而不是只看配息率。舉例來說，投入 100 萬元、年配息率 10%，一年領 10 萬元，但如果淨值同時跌了 12%，帳面只剩 88 萬元，實際上是虧 2 萬元。
第二，集中風險。這類商品的成分股常集中在少數產業，前十大持股可能占六成以上。2022 年市場下跌時，某檔熱門商品跌了 23%，並沒有比大盤抗跌。
第三，稅和費用。單筆配息達 2 萬元，要扣 2.11% 的二代健保補充保費。有人因此選擇月配息，把金額拆小，但如果投資金額夠大，還是會超過。
那麼，高股息是不是完全不能買？文章作者認為並非如此。對於需要固定現金流、又能接受本金波動的人，可以當作配置的一部分，但不宜超過總資產的三成，而且生活費至少要另外留兩年份的現金。
作者也反對借錢投資。近來有人用房屋增貸買高股息，賺取利差，他認為這是最危險的做法，因為配息隨時可以調降，貸款利息卻一定要付。
如果已經買了，也不用急著賣。先算一算含息總報酬，跟大盤比較至少五年，再決定去留。
"""
ENG = """Should Older Adults Take Daily Aspirin?
For decades, millions of healthy older adults took a low-dose aspirin every day to prevent a first heart attack or stroke. That advice has now changed. In 2022, the U.S. Preventive Services Task Force recommended against starting daily aspirin for primary prevention in adults aged 60 or older.
The change followed large trials. The ASPREE trial enrolled 19,114 healthy people, most aged 70 or older, in Australia and the United States. After a median of 4.7 years, aspirin did not reduce the rate of cardiovascular disease, but it raised the risk of major bleeding by 38 percent.
However, the new advice does not apply to people who have already had a heart attack, a stroke, or a stent. For them, the benefits of aspirin usually outweigh the risks, and stopping suddenly can be dangerous.
For adults aged 40 to 59 with a 10 percent or greater ten-year risk of cardiovascular disease, the decision should be an individual one, made with a doctor. The net benefit is small.
People who are already taking aspirin should not stop on their own. "Talk to your doctor first," said one member of the panel. "Do not simply throw the bottle away."
Signs of bleeding include black stools, unusual bruising and vomiting blood. Anyone who notices them should seek medical care right away.
"""
LONG = "\n".join([LAW.strip(), MED.strip(), FUND.strip()])
if __name__ == "__main__":
    e = Engine(sys.argv[1], sys.argv[2]); e.start(); d = Path(tempfile.mkdtemp()); (d / "碟").mkdir(); hands.folder = lambda: (d / "存").mkdir(exist_ok=True) or d / "存"
    hands.save("docx", "預立醫療決定", LAW, None, d / "碟")
    db = DB(d / "x.db"); db.set("name", "Archie"); scan.scan(db, d / "碟"); inside.build(db)
    T = {"血壓": ["可能幫我看一篇很重要的文章，幫我做 summary", MED, "第 2 點的原文", "這篇有說漏吃一次怎麼辦嗎？", "青光眼的人可以睡前吃嗎？文章怎麼說"],
         "決定": ["幫我 summary 預立醫療決定", "再短一點", "文章說誰不能當見證人？", "把剛才的存成 Word"], "基金": ["幫我看一下這篇在講什麼：\n" + FUND, "作者覺得可以借錢買嗎？"],
         "英文": ["請幫我摘要這篇\n" + ENG, "我爸 72 歲裝過支架，照這篇他要停藥嗎？"], "長文": [LONG]}
    for k, talk in T.items():
        if len(sys.argv) > 3 and not any(x in k for x in sys.argv[3].split(",")): continue
        a = Agent(db, e); print("=" * 20, k)
        for q in talk: t = time.time(); print("問：", q[:60].replace("\n", " / "), "\n答：", a.ask(q), f"\n[{time.time() - t:.0f}秒]\n", flush=True)
    e.close()
