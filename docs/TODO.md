# 待辦（由上往下做）
## 第 1 輪（2026-12-29）v0.1.0
- [x] 掃描、分類、日期、重複、搬移計畫、同意、復原、斷電修復、遮號碼、擋網路、文件讀取、行事曆、記憶、畫面
- [x] 自動偵測顯示卡與記憶體、挑引擎和模型（hardware.py；只有模擬測試，還沒在真的顯示卡上驗證）
- [x] 真畫面＋真 AI 完整測試（tests/e2e.py，基底資料夾 /home/claude/base）

## 分享給別人之前一定要有
- [ ] 第一次開啟問稱呼（在聊天裡問，不跳視窗），AI 和畫面都用那個名字；D:\\claude 鎖定改成可設定
- [ ] 太舊的電腦（記憶體 8GB 以下、沒有 AVX2）老實說明，不當掉
- [ ] 授權清單（Qwen Apache-2.0、llama.cpp MIT、PySide6 LGPL、libheif LGPL…）放進程式
- [ ] 未簽章的 exe 會被 SmartScreen 擋：說明與數位簽章的做法
- [ ] 解除安裝、匯出、清除全部資料
- [ ] 聊天當主角的新版面：先給 Archie 看示意圖

## 接下來
- [ ] 等 Archie 看過截圖對畫面的意見（還沒回覆前不要大改版面）
- [ ] 在畫面上下載更聰明模型的按鈕（開瀏覽器）、自己選要用哪個模型、夜間大模型模式
- [x] 真模型考試 24 題（第 1 輪分批跑，錯的都修過重跑；還沒有一次從頭跑完）
- [ ] 24 題一次從頭跑完；再加 30 題難題（多步驟、模糊、前後矛盾、長對話）
- [ ] GitHub repo（等 Archie 建立 nmymdf/local-ai）→ Actions 在 Windows 上跑測試、打包 exe、用打包好的 exe 再測一次
- [ ] Windows 專屬驗證：長路徑、junction、唯讀檔、被占用的檔案、OneDrive 線上檔案（不可觸發下載）、防火牆規則真的有效
- [ ] 模型安裝：畫面開瀏覽器下載 → 自動從「下載」找到 → 對 SHA256 → 放進 models
- [ ] 資料庫加密（SQLCipher 或 Windows DPAPI）＋ 自動備份目錄資料庫
- [ ] 大量測試：100 萬個檔案的掃描與搜尋速度、記憶體
- [ ] 重複檔案頁：可以自己選要留哪一個；照片預覽小圖
- [ ] 照片地點：GPS → 離線地名（不上網）；看圖說內容（mmproj，晚上跑）
- [ ] 相似照片（連拍、縮圖版）
- [ ] 信件：匯入 .eml / .mbox / Thunderbird；舊 Outlook .pst
- [ ] 舊格式 .doc / .xls / .ppt 讀文字；掃描 PDF 的 OCR（本機）
- [ ] 行事曆提醒跳出；重複行程；匯入 .ics
- [ ] 其他助理本領：到期提醒（保單、護照、證件）、找保固收據、帳單整理、家人生日、旅遊回顧、重要文件清單與備份檢查
- [x] 兩顆硬碟比對的核心（scan.compare）
- [ ] 兩顆硬碟比對的畫面
- [ ] 合併「離線目錄管理程式」（等 Archie 給原始碼）
- [ ] 語音輸入（本機）

## 備忘
- 測試引擎：/home/claude/engine/llama_cpp_python-0.3.38/vendor/llama.cpp/build/bin/llama-server（自己編譯，比 conda 版快很多）；模型在 /home/claude/models；Python 在 /home/claude/venv。
