# 待辦（由上往下做）
## 第 1 輪（2026-12-29）v0.1.0
- [x] 掃描、分類、日期、重複、搬移計畫、同意、復原、斷電修復、遮號碼、擋網路、文件讀取、行事曆、記憶、畫面
- [x] 自動偵測顯示卡與記憶體、挑引擎和模型（hardware.py；只有模擬測試，還沒在真的顯示卡上驗證）
- [x] 真畫面＋真 AI 完整測試（tests/e2e.py，基底資料夾 /home/claude/base）

## 第 2 輪（2026-12-29）v0.3.1 已交給 Archie 試
- [x] 全方位對話（7 題聊天題）；沒查過不准說查過
- [x] Windows 自動測試與打包（exe 分支）；防火牆在 Windows 上實測真的擋住；燈號核對實際路徑
- [x] 模型安裝（瀏覽器下載 → 找到 → 核對 SHA256 → 放使用者資料夾）
- [ ] 等 Archie 回報：GTX 1050 Ti 有沒有用上、第一句和之後幾秒、畫面意見
- [ ] 計畫表在小視窗時「要搬到」仍會被截短
- 備忘：腳本 /home/claude/ci.sh 等 Windows 測試結果；exe 分支的 .part 用 cat 合併後對 SHA256

## 第 3 輪（2026-12-29）v0.4.1
- [x] 聊天為主的版面（Archie 已同意）、多個對話、逐句顯示、第一次問稱呼
- [x] 學習習慣（learn.py，問過才記）；資料庫加密（vault.py，SQLCipher + DPAPI，舊資料自動轉）
- [x] 計算、日期、相關字、撞期提醒；說記了就要真的記；關懷專線（care.py）；理財用藥地方知識提醒
- [x] 難題 tests/eval_hard.py（32 題）
- [x] 核對備份的畫面；舊 Office 格式
- [ ] 「慢慢想」：讓 32GB 記憶體的電腦可以選更聰明的大模型（Gemma 4 26B）回答難題
- [ ] 計畫回覆有時重複兩次「還沒有動任何檔案」，要去掉一次
- 語音實測（雲端 2 核）：kokoro-multi-lang-v1_1 一句約 1–2 秒產生完、比講話快；SenseVoice 聽一句 0.1–0.2 秒；melo 慢且差，不用。模型在 /home/claude/voice。試聽檔已給 Archie：中文 1–6 號 = sid 3,12,21,32,43,50；英文老師 A,B,C = sid 0,1,2，等他選
- 注意授權：sherpa-onnx 內含 espeak-ng（GPL-3）要確認分享時的義務；SenseVoice 是 FunASR 自訂授權，分享前要讀

## 語音對話（Archie 12/29 要的；聊天和安全穩了再做）
- [ ] 用 sherpa-onnx（Windows 有現成套件，全離線）：SenseVoice 聽（中英）＋ silero 判斷講完沒 ＋ kokoro 多語女聲說。先在這裡測速度和準確度
- [ ] 規則：按一下麥克風才聽（不做喚醒詞，免得誤醒）；講多久都行、停了才答；回答要短；女聲、溫和；點一下畫面就閉嘴；講英文就用英文回；不要說「我在」「請說」，不要每句都「好的」
- [ ] 語音模型跟文字模型一樣：瀏覽器下載、核對指紋、放使用者資料夾；沒裝也不影響其他功能
- [ ] 查每個模型的授權能不能分享給別人用

## 練英文（Archie 12/29 要的，跟語音一起做）
- [ ] 情境對話（機場、飯店、餐廳、看醫生、隨便聊）；短句、可放慢；說「中文」就用中文解釋；先回應意思再輕輕糾正；常錯的只記本機

## 學習使用者（Archie 12/29 要的）
- [x] 觀察筆記（只存本機）：常找的檔案、分類偏好、改掉的建議、回答長短、決定時重視什麼。用固定規則統計，不讓模型憑空下結論
- [x] 規則：先問「要記下來嗎」，他說好才記；全部看得到、可改、可刪、可暫停、一鍵全忘；健康、金錢、證件號碼、密碼不推測不記；不帶進分享版
- [x] 筆記影響：整理計畫的預設、對話提示（限 20 條、短句）

## 分享給別人之前一定要有
- [x] 第一次開啟問稱呼（在聊天裡問，不跳視窗），AI 和畫面都用那個名字
- [ ] D:＼claude 鎖定改成可設定（之前誤打勾，還沒做）
- [ ] 太舊的電腦（記憶體 8GB 以下、沒有 AVX2）老實說明，不當掉
- [ ] 授權清單（Qwen Apache-2.0、llama.cpp MIT、PySide6 LGPL、libheif LGPL…）放進程式
- [ ] 未簽章的 exe 會被 SmartScreen 擋：說明與數位簽章的做法
- [ ] 解除安裝、匯出、清除全部資料
- [x] 聊天當主角的新版面

## 接下來
- [ ] 等 Archie 看過截圖對畫面的意見（還沒回覆前不要大改版面）
- [ ] 在畫面上下載更聰明模型的按鈕（開瀏覽器）、自己選要用哪個模型、夜間大模型模式
- [x] 真模型考試 24 題（第 1 輪分批跑，錯的都修過重跑；還沒有一次從頭跑完）
- [ ] 24 題一次從頭跑完；再加 30 題難題（多步驟、模糊、前後矛盾、長對話）
- [x] GitHub repo 與 Windows 自動打包
- [ ] Windows 專屬驗證：長路徑、junction、唯讀檔、被占用的檔案、OneDrive 線上檔案（不可觸發下載）、防火牆規則真的有效
- [ ] 資料庫加密（SQLCipher 或 Windows DPAPI）＋ 自動備份目錄資料庫
- [ ] 大量測試：100 萬個檔案的掃描與搜尋速度、記憶體
- [ ] 重複檔案頁：可以自己選要留哪一個；照片預覽小圖
- [ ] 照片地點：GPS → 離線地名（不上網）；看圖說內容（mmproj，晚上跑）
- [ ] 相似照片（連拍、縮圖版）
- [ ] 信件：匯入 .eml / .mbox / Thunderbird；舊 Outlook .pst
- [x] 舊格式 .doc / .xls / .ppt 和 .pptx 讀文字（tests/data 有真的檔）
- [ ] 掃描 PDF 的 OCR（本機）
- [ ] 行事曆提醒跳出；重複行程；匯入 .ics
- [ ] 其他助理本領：到期提醒（保單、護照、證件）、找保固收據、帳單整理、家人生日、旅遊回顧、重要文件清單與備份檢查
- [x] 兩顆硬碟比對的核心（scan.compare）
- [ ] 兩顆硬碟比對的畫面
- [ ] 合併「離線目錄管理程式」（等 Archie 給原始碼）
- [ ] 語音輸入（本機）

## 備忘
- 測試引擎：/home/claude/engine/llama_cpp_python-0.3.38/vendor/llama.cpp/build/bin/llama-server（自己編譯，比 conda 版快很多）；模型在 /home/claude/models；Python 在 /home/claude/venv。

## 聲音（2026-12-29）
- **Kokoro 的中文 Archie 聽了說「差太多」，不要用在中文。** 等他從試聽 v2 挑：1 ZONOS3 Meilin｜2 ZONOS3 套 Qwen Serena 聲線｜3 套 Qwen Vivian｜4 同 2 但慢一點｜5 Qwen3-TTS 0.6B 原聲 Serena（慢，要好顯示卡）；英文 1 Savannah、2 Imogen。沒選好以前不打包語音版。
- 實測（雲端 2 核、只用 CPU）：ZONOS3-Mini Q8 用 llama.cpp b13793 `llama-server` 的 `POST /tts`（stream、pcm16、lang=zh、voice=Meilin_zh-energetic_F_1）第一聲 0.7–0.8 秒，算一秒聲音要 0.9 秒；套聲線要多等 5–8 秒（每次重算參考音），而且很短的句子會多唸怪音。Qwen3-TTS 用 PyTorch CPU 要 4–10 倍時間。
- 檔案：ggml-org/ZONOS3-Mini-GGUF 的 Q8_0（854,726,208 bytes）＋ mmproj F32（1,142,502,880 bytes），Apache-2.0。採用的話：`voice.Mouth` 換成第二個 llama-server（一樣只聽 127.0.0.1、隨機鑰匙、--offline、進防火牆），`voice.PACKS`、選聲音畫面、安裝卡一起改；引擎版本要重測大腦。
- [x] 語音流程 ui/talk.py（聽→想→說→再聽、點畫面閉嘴、25 秒沒人講就關麥克風）＋假麥克風測試 tests/test_talk.py
- [x] 練英文選單與情境對話畫面
- [ ] 真麥克風喇叭、Windows 中文使用者路徑、練英文真模型考試、打包加 assets／sherpa-onnx／sounddevice
- [ ] 聊天卡片右邊比輸入框短幾個像素（捲軸的位置），對齊
- **Archie 選定中文 5 號＝Qwen3-TTS 0.6B CustomVoice 的 Serena（Apache-2.0）。** ZONOS3 的英文他覺得退步，改用同一套 Qwen3-TTS 做英文：Emma、Claire、Lucy、Grace（VoiceDesign 1.7B 設計的虛構聲音，不是真人）、Serena；試聽 v3 已給，等他選。
- 官方 llama-server b13793 可以直接跑：CustomVoice 的主模型＋Base 的 speaker_encoder 合併後用 convert_hf_to_gguf.py 轉（主模型、--mmproj 各一次），`/tts` 帶 speaker_ref_b64＝那個聲音的一小段。聲線和官方 Serena 相似度 0.97。
- 速度是最大問題（雲端 2 核 CPU）：約 3–4 倍時間；其中「聲音解碼」固定一次算 72 格，再短的句子也要約 6–7 秒。模型縮成 Q4 沒有變快。方向：解碼放顯示卡、短句用小視窗、句子切短。**還沒解決前不打包語音版。**
- 核對時有幾句英文的第一個字沒被辨識出來（Lucy 1、2，Emma 2，Serena 2），還沒查清楚是沒唸還是沒聽到。
