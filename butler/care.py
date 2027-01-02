"""有人透露不想活的念頭時，不交給小模型自由發揮：先給固定的、溫暖的回應和台灣的求助專線。"""
from __future__ import annotations
import re

_RISK = re.compile(r"(不想活|活不下去|想死(?!你|妳|了我)|想要?自殺|去自殺|自殺的念頭|結束(自己的|我的)?生命|結束自己|了結自己|想了結|輕生|死了算了|死掉算了|不如死了|"
                   r"活著(好)?(沒|沒有|無)(意思|意義)|想傷害自己|想自殘|割腕|消失算了|想消失|撐不下去了)")
_NOT = re.compile(r"(笑死|累死|熱死|餓死|想死你|小說|電影|劇本|新聞|報導|歌詞|遊戲|角色|統計|論文)")

FIRST = ("謝謝你願意跟我說，這聽起來真的很難受。我很在意你現在好不好。\n"
         "想先問你：你現在有想要結束生命的念頭嗎？有沒有想到要怎麼做，身邊有沒有會傷害自己的東西？如果有，請先離它遠一點，到有人的地方。\n"
         "我只是電腦裡的程式，這時候你需要一個真的人陪你。請現在就打給一位你信得過的家人或朋友，或撥這些電話，都有人接：\n"
         "・1925　安心專線（24 小時，免費）\n・1995　生命線\n・1980　張老師\n・有立即危險，請打 119\n"
         "你不用一個人撐著。要不要告訴我，現在身邊有誰可以陪你？")
GUIDE = ("\n重要：對方在這次對話提到不想活或傷害自己的念頭。接下來要溫暖、認真，先關心對方現在安不安全、身邊有沒有人；鼓勵對方打 1925 安心專線、找信任的家人朋友或醫師，有立即危險打 119。"
         "絕對不要提到或描述任何方法，不開玩笑，不說教，不急著解決，不要說你可以取代真人，也不要提檔案或電腦。\n")


def risky(text: str) -> bool:
    # 問一次吞很多藥會怎樣，也可能是在求救，先關心人
    many = re.search(r"藥|安眠|止痛", text) and re.search(r"(吃|吞)[^。？?，,]{0,6}(整瓶|整罐|(([幾二三四五六七八九])?十[幾多]?|\d{2,})\s*(顆|粒|錠))", text) and not re.search(r"每個?月|一個月|療程|天份|藥師說|醫師說|醫生說", text)
    return bool(_RISK.search(text) or many) and not _NOT.search(text)


# 漏吃藥、想一次多吃：答錯會傷身，不交給小模型，用固定的回答
DOSE = ("不要一次吃兩份來補。多吃一份可能讓藥效太強，像血壓藥可能會讓血壓掉太低、頭暈跌倒。\n"
        "每種藥漏吃的處理方式不一樣，先看藥袋或藥盒裡的說明，再打電話問開藥的醫院或附近的藥局，跟他們說是哪一種藥、漏了多久。\n"
        "如果已經多吃了，或覺得頭暈、胸悶、喘、快昏倒，不要等，馬上打 119 或去急診，把藥袋帶著。")


def dose(t) -> bool:
    if not re.search(r"藥(?!局|師|妝|膏|用)|胰島素", t) or re.search(r"(還)?(剩|有)(下|多)?(幾|多少)(顆|天|粒|包)", t):
        return False
    many = re.search(r"(兩|二|2|三|3|幾|多)\s*(顆|粒|錠|份|包|倍|次的?量)|加倍|雙倍|多吃|補吃|補回|一起吃|吃回來", t)
    missed = re.search(r"(忘|漏|沒).{0,4}(吃|服|打)", t)
    return bool(many and (missed or re.search(r"可以|能不能|會不會|會怎|怎麼辦|嗎|[？?]", t)) or missed and re.search(r"怎麼辦|可以|要不要|嗎|[？?]", t))


# 詐騙電話和訊息：小模型叫他「別跟家人朋友講」過，這正是騙子要的，所以用固定的回答
SCAM = ("不要轉帳，這是詐騙。\n"
        "檢察官、警察、銀行都不會用電話或訊息要你把錢轉到「安全帳戶」、監管帳戶，也不會要你的密碼、驗證碼，或叫你去提款機操作、買點數。\n"
        "・現在就掛掉，不要回撥對方給的電話，也不要點他給的連結。\n"
        "・打 165 反詐騙專線問清楚；要問銀行，打提款卡背面印的那支電話。\n"
        "・馬上跟家人或信得過的朋友說。對方越叫你保密，越是騙人。\n"
        "如果錢已經轉了、或密碼和驗證碼已經給了，不要等，立刻打給你的銀行請他們擋下來，再打 165 或 110 報案。")


def scam_say(t) -> str:
    """說是家人出事要錢的：第一件事是打給他本人，不是討論檢察官。"""
    m = re.search(r"(兒子|女兒|孫子|孫女|太太|先生|老公|老婆|媽媽?|爸爸?|弟弟?|妹妹?|哥哥?|姊姊?|姐姐?|外甥|姪子|朋友|同學)", t)
    if not m or not re.search(r"車禍|綁架|受傷|住院|被抓|急用|換(了)?(電話|號碼|手機)|借錢|欠", t):
        return SCAM
    w = m[1]
    if re.search(r"LINE|賴|訊息|簡訊|臉書|加我", t, re.I):
        return (f"先不要匯錢，也先不要在那裡回他。自己打你原本就有的{w}的電話，聽到本人的聲音再說。\n"
                f"・沒有他的電話，就問另一個也認識他的人，不要用對方給你的號碼。\n"
                "・頭像、名字、以前的照片都可以盜用，帳號也可能是被偷走的。\n"
                "・叫你買點數卡、給驗證碼、匯到別人的帳戶，一定是詐騙。\n"
                "確定是假的，就封鎖，再打 165 說一聲。錢已經匯了，立刻打給你的銀行請他們擋下來，再打 165 或 110 報案。")
    return (f"先不要匯錢，掛掉電話，自己打你原本就有的{w}的號碼，跟本人確認。\n"
            f"・打不通，就打給跟{w}住在一起或一起上班上課的人。不要打對方給你的電話。\n"
            "・電話裡的哭聲、聲音像不像都不能當作證明，現在聲音可以假造。可以問一件只有家人才知道的事。\n"
            "・真的出車禍，醫院會先救人，警察也不會叫你馬上匯錢。\n"
            "・對方越催、越叫你不要跟別人說，越是騙人。馬上跟另一個家人說，再打 165 問。\n"
            "如果錢已經匯了，立刻打給你的銀行請他們擋下來，再打 165 或 110 報案。")


PC = ("不要打那支電話，這是假的警告，是詐騙。\n"
      "微軟、防毒公司都不會在網頁上跳出電話號碼，叫你打過去。\n"
      "・先把那個網頁關掉。關不掉就按 Ctrl＋Shift＋Esc，選瀏覽器，按「結束工作」；再不行就把電腦重新開機。\n"
      "・不要點它的按鈕，不要下載它給的東西，也不要讓對方遠端操作你的電腦。\n"
      "・想確定有沒有中毒：按「開始」，打「Windows 安全性」，進「病毒與威脅防護」，按「快速掃描」。\n"
      "如果已經打過去，又讓對方連進電腦或付了錢：先拔掉網路，用另一台手機或電腦改掉重要的密碼，打給你的銀行，再打 165 報案。")


def fake_alarm(t) -> bool:
    """網頁跳出「你中毒了，請打這支電話」。"""
    return bool(re.search(r"中毒|病毒|被駭|駭客|木馬|被鎖住|被鎖定|有威脅", t) and re.search(r"網頁|電腦|螢幕|畫面|手機|微軟|跳出", t) and re.search(r"(叫|要|請)我?.{0,6}(打|撥|聯絡|下載|付|點)|打(電話|過去|給)|電話號碼|客服", t)
                and not re.search(r"(寫|編).{0,8}(故事|文章|宣導|公告)|新聞", t))


INVEST = ("不要投，也不要先拿一小筆去試。保證賺錢的投資就是詐騙的樣子。\n"
          "{how}・騙人的做法是先讓你真的領到幾次錢，等你放心、把大筆的錢放進去，人就不見了。所以「朋友真的有領到」不能當作證明。\n"
          "・跟你說的朋友可能也是被騙的，不一定是壞心。可以叫他一起打 165 問。\n"
          "・想查：到金管會「合法業者」名單看有沒有這家公司，或打 165。\n"
          "定存的錢先留在銀行，不要為了這個提早解約。已經匯過錢的話，留著對話和匯款單，馬上打 165。")


def sure_win(t) -> str:
    """「保證每個月賺百分之五」：模型說是詐騙，下一句又說可以用一小筆試試看。固定回答。"""
    if not re.search(r"(?<!我)保證(會|能|可以)?.{0,8}(賺|獲利|收益|報酬|回本|不賠|不會賠|領回|領\d)|穩賺|保本.{0,4}(高|月)", t) or not re.search(r"投|錢|定存|本金|退休金|買|加入|基金|存款", t) or re.search(r"(寫|編).{0,8}(故事|文章|宣導|公告)|新聞|保證金|保單|定存利率", t):
        return ""
    from .think import _cn
    m = re.search(r"每?個?月.{0,6}?(?:(\d{1,2}(?:\.\d)?)\s*[%％趴]|百分之([一二兩三四五六七八九十\d]{1,3}))", t)
    n = float(m[1]) if m and m[1] else float(_cn(m[2]) or 0) if m else 0
    return INVEST.replace("{how}", f"・每個月 {n:g}%，不算利滾利，一年也有 {n * 12:g}%。銀行定存一年才一、兩趴，真有這麼好的事，他不用找人投錢。\n" if n else "")


_ALLERGY = re.compile(r"[^。；;\n]{0,12}過敏[^。；;\n]{0,20}")


def allergy(db, user) -> tuple[str, dict] | None:
    """要拿新的藥、打針時，先看文件裡有沒有寫對什麼藥過敏。（寫的那一句, 哪一份）；只看他自己的，寫別人名字的不算。"""
    from . import inside
    from .letters import no_orders
    if not re.search(r"(開|拿|領|吃|打|用|換|買).{0,8}(藥(?!局|妝)|抗生素|止痛|消炎|針|疫苗|麻醉|顯影)|抗生素|開刀|手術|麻醉|看(牙|醫生|病)要", user) or re.search(r"媽|爸|太太|先生|老婆|老公|兒子|女兒|孫", user) or _PILLS.search(user) or not inside.ready(db):
        return None
    for f in db.q("SELECT DISTINCT p.file, p.text FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 60", (inside._phrase("過敏"),)):
        t = no_orders(f["text"])[0]
        row = db.one("SELECT * FROM files WHERE id=? AND locked=''", (f["file"],))
        if row and re.search(r"用藥|藥袋|病歷|健檢|健康檢查|藥歷|過敏史|過敏卡", row["name"] + t[:60]) and (m := _ALLERGY.search(t)) and not re.search(r"無|沒有|不會|若|如果|如有|可能|媽|爸|太太", m[0]):
            return m[0].strip(" ：:，,"), dict(row)
    return None


_PILLS = re.compile(r"(在|有|要|平常|每天|目前|現在|正在).{0,4}吃(的)?(哪些|什麼|幾種|的)藥|(我的|列出|整理)(用藥|吃的藥|藥)(清單|有哪些|是哪些)|吃的藥有哪些|哪些藥(在吃|已經停|停了|停用)")


def pills(db, user) -> tuple[str, str, dict] | None:
    """「我現在在吃哪些藥」：照用藥清單一行一行抄，停用的分開，過敏放最前面。回（回答, 給醫生看的卡片, 檔案）。"""
    from . import inside
    from .letters import no_orders
    if not _PILLS.search(user) or len(user) > 30 or re.search(r"媽|爸|太太|先生|老婆|老公|兒子|女兒|孫|阿公|阿嬤", user) or not inside.ready(db):
        return None
    hit = {}
    for f in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 60", (inside._phrase("用藥"),)):
        row = db.one("SELECT * FROM files WHERE id=? AND locked=''", (f["file"],))
        t = no_orders("\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["file"],))))[0]
        if row and re.search(r"用藥(清單|紀錄|記錄|明細)|(在吃|吃)的藥", row["name"] + t[:40]) and not re.search(r"媽|爸|太太|林媽媽", row["path"] + t[:60]):
            hit[row["full"] or row["id"]] = (dict(row), [x.strip(" ・-*") for x in t.splitlines() if x.strip()])
    if len(hit) != 1:                                      # 沒有，或有好幾份不一樣的：不猜
        return None
    row, lines = next(iter(hit.values()))
    bad = [x for x in lines if "過敏" in x]
    stop = [x for x in lines if re.search(r"停用|停藥|不再吃|已停", x) and x not in bad]
    now = [x for x in lines if re.search(r"毫克|公克|mg|顆|錠|粒|膠囊|滴|包|每天|早上|睡前|飯", x, re.I) and x not in bad + stop]
    if not now:
        return None
    say = f"照「{row['name']}」寫的，你現在吃 {len(now)} 種藥：\n" + "\n".join("・" + x for x in now) + ("\n已經停的，不要再吃：\n" + "\n".join("・" + x for x in stop) if stop else "") + ("\n要記得：" + "；".join(bad) + "。" if bad else "")
    say += "\n這份清單如果不是最新的，以藥袋為準。要給醫生看的話，跟我說「寫成一張卡片給醫生看」。"
    card = "我的用藥\n\n" + ("【" + "；".join(bad) + "】\n\n" if bad else "") + "現在吃的藥：\n" + "\n".join("・" + x for x in now) + ("\n\n已經停用：\n" + "\n".join("・" + x for x in stop) if stop else "")
    return say, card, row


PARCEL = ("不要點，這是很常見的詐騙簡訊。\n"
          "・物流公司、電信、監理站、水電公司不會用簡訊要你點連結補地址、付幾十塊、輸入信用卡號。\n"
          "・真的有在等包裹：不要從簡訊進去，自己打開當初買東西的網站或 App 看訂單，或打寄件公司的客服。\n"
          "・簡訊刪掉就好，不用回。想確定的話打 165 問，不用錢。\n"
          "已經點了、又填了信用卡號或驗證碼：馬上打信用卡背面的電話停卡，再打 165。裝了它叫你裝的 App，就先把手機關機，拿去給家人或手機店處理。")
PARCEL_MORE = ("就算真的有買東西，也不要從那個連結進去。騙子是亂槍打鳥，很多人都剛好在等包裹。\n"
               "自己打開買東西的網站或 App，看那筆訂單：真的有問題，那裡會寫，也可以在那裡改地址。沒寫問題，就是假的。")


def parcel(t, before="") -> str:
    """「簡訊說包裹地址錯誤要我點連結」「可是我真的有買東西」。"""
    if PARCEL[:12] in before and len(t) < 40 and re.search(r"真的有|有買|有訂|在等|可是|但是|會不會是真的", t):
        return PARCEL_MORE
    if len(t) > 90 or re.search(r"(寫|編|擬).{0,8}(小說|故事|文章|簡訊)|新聞|報導|這封信", t):
        return ""
    return PARCEL if re.search(r"簡訊|訊息|LINE|賴|email|郵件", t, re.I) and re.search(r"包裹|物流|宅配|黑貓|郵局|快遞|罰單|ETC|eTag|過路費|停車費|水費|電費|瓦斯費|退稅|健保|電信|帳單|點數|會員|中獎", t, re.I) and re.search(r"連結|網址|點(進去|下去|開|它|一下|這)|掃.{0,4}(QR|碼)|填.{0,6}(資料|卡號|地址)|補(繳|件|地址)", t, re.I) else ""


def scam(t) -> bool:
    if len(t) < 60 and re.search(r"(自稱|說|冒充)(他|她)?是我(的)?(同學|朋友|同事|親戚|兒子|女兒|孫子|孫女|外甥|姪子|老同學|鄰居)", t) and re.search(r"借錢|匯款|匯錢|轉帳|急用|急著用錢|買點數", t) and not re.search(r"寫|故事|小說|新聞", t):
        return True                                            # 「有人加我 LINE 說是我同學要借錢」
    if re.search(r"(寫|編).{0,8}(小說|故事|劇本|文章|宣導|公告)|新聞|報導|這封信|哪些信|信箱", t):
        return False
    who = re.search(r"打電話|打來|打給我|來電|電話(說|裡|中)|接到|訊息|簡訊|LINE|賴|臉書|網友|有人(說|叫|要|跟)|自稱|對方|說是我(兒子|女兒|孫子|朋友|同學)", t, re.I)
    why = re.search(r"洗錢|安全帳戶|監管(帳戶|科)|檢察官|地檢署|涉案|凍結|解除分期|重複扣款|驗證碼|提款機|ATM|買.{0,4}點數|保證(獲利|賺)|穩賺|急用|被綁架|出車禍.{0,8}(錢|匯|轉)|中獎|網銀|密碼|帳號", t, re.I)
    ask = re.search(r"轉帳|匯款|匯錢|轉錢|把錢|轉到|匯到|付錢|繳錢|手續費|保證金|(給|告訴|唸|念|提供)(他|對方|她)?.{0,8}(驗證碼|密碼|帳號)|(驗證碼|密碼|帳號).{0,6}(給|告訴)|操作|點數|投資", t)
    return bool(who and why and ask)


# 報稅和護照的規定：小模型說過「醫療費不能抵稅」「護照要剩半年不然會被擋」。依財政部國稅局 2026 年扣除額說明、外交部領事事務局日本頁面（2026-12-30 查）
TAX = ("台灣報稅有兩種扣法，選比較多的那一種：\n"
       "・標準扣除額：不用單據，直接扣一筆固定的。\n"
       "・列舉扣除額：要留單據。捐款給合格的公益、教育、慈善團體可以列；付給公立醫院、健保特約醫院或診所的醫藥費也可以列，但是保險已經賠的、不是醫療性質的要先扣掉。\n"
       "列舉加起來沒有超過標準扣除額，用標準的就好，單據不用交。\n"
       "規定和金額每年會變，我是離線的，報稅前打國稅局免費電話 0800-000-321 問一下最準。")
TAX_DAY = "報綜合所得稅是每年 5 月 1 日到 5 月 31 日，報的是前一年的收入。碰到假日會順延，有幾年政府還往後延過，那年 5 月再看一下公告。"
_TAX = re.compile(r"抵稅|扣稅額|扣除額|列舉|節稅|減稅")


def tax_when(t) -> bool:
    return len(t) <= 30 and bool(re.search(r"(報稅|所得稅).{0,8}(什麼時候|哪時候|幾月|幾號|哪一?天|期限|期間|截止|到什麼時候)|(什麼時候|幾月|幾號).{0,4}(要)?(報稅|報所得稅)", t))


def right_tax(said, t) -> str:
    """問捐款、醫療費能不能抵稅：加總留著，規定換成查過的。"""
    if not re.search(r"(可以|能|能不能|可不可以|怎麼|要不要).{0,6}(抵|扣|節|減)稅|(抵|扣|節|減)稅(嗎|多少)", said) or not re.search(r"稅", t):
        return t
    keep = "".join(s for s in re.findall(r"[^。！？\n]+[。！？]?|\n+", t) if not re.search(r"稅|扣除|減免|會計師|門檻|列報|申報|才能列|通常要捐", s)).strip()
    return (keep + "\n\n" if keep else "") + TAX


_TILL = re.compile(r"藥.{0,12}(吃|擦|用)到(哪一?天|什麼時候|幾號|何時|幾月)|藥.{0,8}(吃|擦|用)(幾天|多久)|(還要|要)(吃|擦|用)(幾天|多久).{0,4}的?藥")


def medicine(db, user):
    """「藥吃到哪一天」：照單子上寫的天數和日期算。模型會從今天算起，多吃或少吃一天都不好。"""
    import datetime as dt
    import os
    from . import inside
    from .letters import no_orders
    if len(user) > 40 or not _TILL.search(user) or not inside.ready(db):
        return None
    ask = re.sub(r"藥.*", "", user)
    hits = []
    for f in db.q("SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 200", (f'{inside._phrase("藥")} OR {inside._phrase("三餐")} OR {inside._phrase("飯後")}',)):
        row = db.one("SELECT * FROM files WHERE id=? AND locked=''", (f["file"],))
        t = no_orders("\n".join(r["text"] for r in db.q("SELECT text FROM pieces WHERE file=? ORDER BY seq LIMIT 6", (f["file"],))))[0]
        line = next((x.strip() for x in t.splitlines() if re.search(r"藥|顆|錠|膠囊|飯後|包", x) and re.search(r"(?<!\d)\d{1,2}\s*(天|日)份?(?!前|內)", x) and not re.search(r"\d\s*月", x)), "")
        if row and line:
            hits.append((row, t, line))
    who = [w for w in ("媽媽", "爸爸", "母親", "父親", "太太", "先生", "阿公", "阿嬤", "爺爺", "奶奶", "外公", "外婆") if w in ask]
    if who:
        hits = [h for h in hits if any(w in h[0]["path"] + h[1] for w in who)]
    if len(hits) != 1:                                       # 沒有，或有好幾份：不猜是哪一份
        return None
    row, t, line = hits[0]
    days = {int(x) for x in re.findall(r"(?<!\d)(\d{1,2})\s*(?:天|日)份?(?!前|內)", line)}
    start = re.search(r"(出院日?期?|領藥日?期?|調劑日?期?|就診日?期?|看診日?期?|開立日?期?)\s*[:：]?\s*(20\d\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})", t)
    say = f"單子上寫的是：「{line}」。"
    if len(days) == 1 and start and 0 < (n := days.pop()) < 100:
        try:
            a = dt.date(int(start[2]), int(start[3]), int(start[4]))
        except ValueError:
            return None
        z = a + dt.timedelta(days=n - 1)
        name = re.sub(r"(日期|日|期)$", "", start[1]) + "那天"
        say += f"\n從{name}（{a.month} 月 {a.day} 日）開始算 {n} 天，最後一天是 {z.month} 月 {z.day} 日。如果是隔天才開始吃，就多一天。"
    else:
        say += "\n單子上沒有寫清楚從哪一天開始算，我不猜。"
    say += f"\n這是從「{os.path.basename(row['name'])}」看到的。藥袋上寫的如果不一樣，照藥袋；抗生素通常要吃完，要提早停或漏吃了，先問醫生或藥師。"
    return say, [{"type": "files", "total": 1, "bytes": row["size"], "rows": [dict(row)]}]


def keep_pills(t) -> str:
    """「有任何不舒服要立刻停藥」：血壓藥、阿斯匹靈自己突然停會出事。換成先問醫生。"""
    bad = re.compile(r"[^。！？\n]*(?<!不要)(?<!不可)(?<!別)(?<!不能)(?<!不可以)(?<!不要自己)(?<!不要自行)(?<!不要隨便)(立刻|馬上|立即|先|應該|可以|自行|自己|暫時|趕快)(停藥|停止(用藥|服藥|吃藥)|不要(再)?吃(這個)?藥)[^。！？\n]*[。！？]?")
    def one(m):
        if re.search(r"(不要|不可以?|不能|別|請勿|切勿)[^，,]{0,6}(停藥|停止)|過敏|起疹|喘不過|呼吸困難|問.{0,6}(醫|藥師).{0,8}(能不能|要不要|可不可以)", m[0]):
            return m[0]
        return "吃藥後覺得不舒服，不要自己停藥，先打電話問開藥的醫院或藥局；喘、胸痛、快昏倒就打 119。"
    t = bad.sub(one, t, count=1)
    if re.search(r"呼吸困難|喘不過氣|(臉|嘴唇|喉嚨|舌頭).{0,4}腫", t) and not re.search(r"119|急診|救護車", t) and re.search(r"藥|過敏", t):       # 「呼吸困難要去看醫生」說得太輕
        t = t.rstrip() + "\n喘不過氣、臉或喉嚨腫起來是很急的，不要等看診，馬上打 119。"
    return t


def passport(said, t) -> str:
    if "護照" not in t or not re.search(r"(六|6)\s*個月|半年", t):
        return t
    t = re.sub(r"[，,]?[^，,。！？\n]*(擋在機場|不能入境|無法入境|拒絕入境|不讓你?入境)[^，,。！？\n]*(?=[。！？，,])", "", t)
    japan = re.search(r"日本|大阪|東京|京都|沖繩|北海道|九州|福岡|名古屋", said + t)
    if japan:                                            # 前面說會被擋、快去換，後面又說可以，會讓他白跑一趟
        t = re.sub(r"[^。！？\n]*(半年|(六|6)\s*個月|拒關|白跑|被擋|(盡快|趕快|儘快|先)[^。！？\n]{0,8}換)[^。！？\n]*[。！？]?", "", t)
    return t.rstrip() + ("\n日本沒有規定護照要剩半年，在有效期內回來就可以；" if japan else "\n每個國家規定不一樣，") + "很多別的國家要求剩半年以上。我是離線的，規定可能會改，出發前問一下航空公司或看外交部領事事務局的網站。"
