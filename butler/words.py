"""相關字：說「韓國」也找得到「首爾」，說「合約」也找得到「租約」。固定對照表，不靠 AI 猜。"""
from __future__ import annotations

PLACES = {
    "韓國": "首爾 釜山 濟州 仁川 明洞 弘大 江南 南怡島 慶州 大邱 korea seoul busan jeju",
    "日本": "東京 大阪 京都 奈良 北海道 札幌 函館 小樽 沖繩 那霸 福岡 九州 熊本 名古屋 神戶 廣島 箱根 橫濱 富士 仙台 金澤 輕井澤 japan tokyo osaka kyoto hokkaido okinawa",
    "中國": "北京 上海 廣州 深圳 成都 重慶 杭州 蘇州 西安 桂林 廈門 南京 昆明 麗江 張家界 九寨溝 青島 china beijing shanghai",
    "大陸": "中國 北京 上海 廣州 深圳 成都 重慶 杭州 蘇州 西安 桂林 廈門 南京 昆明 麗江 張家界 九寨溝",
    "泰國": "曼谷 清邁 普吉 芭達雅 thailand bangkok phuket", "越南": "河內 峴港 胡志明 下龍灣 富國島 vietnam danang hanoi",
    "新加坡": "singapore 聖淘沙", "馬來西亞": "吉隆坡 沙巴 檳城 蘭卡威 malaysia", "印尼": "峇里島 巴里島 雅加達 bali indonesia", "香港": "hong kong hongkong 迪士尼 九龍", "澳門": "macau macao",
    "美國": "紐約 舊金山 洛杉磯 西雅圖 拉斯維加斯 夏威夷 波士頓 芝加哥 華盛頓 usa america new york hawaii", "加拿大": "溫哥華 多倫多 洛磯山 班夫 canada vancouver",
    "英國": "倫敦 愛丁堡 牛津 劍橋 uk london", "法國": "巴黎 尼斯 普羅旺斯 france paris", "德國": "柏林 慕尼黑 法蘭克福 germany berlin munich", "義大利": "羅馬 威尼斯 米蘭 佛羅倫斯 italy rome venice",
    "瑞士": "蘇黎世 日內瓦 少女峰 琉森 switzerland", "奧地利": "維也納 薩爾斯堡 哈修塔特 vienna austria", "西班牙": "巴塞隆納 馬德里 spain barcelona", "澳洲": "雪梨 墨爾本 布里斯本 黃金海岸 australia sydney", "紐西蘭": "奧克蘭 皇后鎮 new zealand",
    "歐洲": "巴黎 倫敦 羅馬 威尼斯 柏林 維也納 蘇黎世 巴塞隆納 布拉格 阿姆斯特丹 europe",
    "台灣": "台北 臺北 台中 臺中 台南 臺南 高雄 花蓮 台東 臺東 宜蘭 墾丁 阿里山 日月潭 澎湖 金門 馬祖 九份 淡水 太魯閣",
}
THINGS = [
    "合約 契約 租約 協議 同意書 contract agreement", "房東 房客 租客 承租人 出租人 租約 租賃 房屋租賃", "保單 保險 理賠 insurance", "發票 收據 invoice receipt", "履歷 簡歷 resume cv", "稅 報稅 所得稅 扣繳 tax",
    "照片 相片 相簿 photo", "結婚 婚禮 婚紗 wedding", "生日 慶生 大壽 壽宴 做壽 birthday", "孫子 孫女 寶寶 baby", "旅遊 旅行 出國 自由行 trip travel", "說明書 使用手冊 manual", "食譜 菜單 recipe",
    "車險 汽車保險 汽車保險單 機車保險 強制險 第三責任險", "火險 火災保險 住宅火險 地震險", "壽險 人壽保險 終身壽險", "醫療險 醫療保險 健康保險 住院險", "旅平險 旅遊平安險 旅行平安險 旅遊保險",
    "到期 期限 期間 有效期 截止 屆滿", "電話 手機 專線 聯絡方式", "租金 房租 月租", "維修 修繕 修理", "保固 保證書 warranty", "學歷 畢業證書 成績單", "帳單 繳費 應繳", "房貸 貸款 房屋貸款 購屋貸款", "車貸 貸款 汽車貸款", "水管 水電 水電行 漏水 馬桶 水龍頭", "漏電 跳電 水電 水電行 電燈 插座", "醫生 醫師 看診 門診", "演講 講座 邀請",
    "看診 看病 看醫生 診所 門診 掛號費 部分負擔 醫療收據", "體檢 健檢 健康檢查 檢查報告", "房契 地契 權狀 所有權狀", "過年 春節 除夕 新年", "車 汽車 行照 保養",
]


def related(word: str) -> list[str]:
    w = word.strip().lower()
    out = list(PLACES.get(w.replace("臺", "台"), "").split())
    for line in THINGS:
        g = line.split()
        if w in g:
            out += [x for x in g if x != w]
    if "台" in w:
        out.append(w.replace("台", "臺"))
    if "臺" in w:
        out.append(w.replace("臺", "台"))
    return list(dict.fromkeys(out))
