# 小管家（Archie 的本機 AI 助理）— 給 Claude 的專案說明

稱呼使用者「Archie」。一律台灣繁體中文、白話。字要大。先讀 https://github.com/nmymdf/READFIRST。**紫微斗數那邊獨立作業，不用再去看、也不用等它（Archie 12/30）。**
iPhone 版：不需要。只做 Windows。主要測試機：i7-8700、32GB、GTX 1050 Ti 4GB。**這個 repo 是公開的，不要寫進任何人的個人資料。**

## 他要什麼
- 一個完全離線、可以放心交付私密資料的個人助理：檔案整理為主，加上行事曆、信件等本機的事；要能聊天討論。
- **上網的事（比價、訂票、訂位、淘寶）不做**，那些交給 Claude。他已同意「本機助理永遠不上網」。
- 不求快，求穩：「慢工出細活」，不要粗糙、一直出錯、前後矛盾。安全性最重要。
- 之後要和他的「離線目錄管理程式」合併（原始碼還沒拿到，等他提供）。

- 全方位聊天：像一位離線的老朋友，什麼都能聊、能討論、能建議；檔案和行事曆是專長。聊天是主角，左邊的項目是輔助。
- **以後要分享給別人用**：不寫死個人資料（稱呼第一次開啟時問），各種電腦都要能跑或老實說跑不動，不用看說明書。順序：Archie 滿意 → 一兩位親友試 → 才公開。

- **還沒完整以前不要打包、不要交任何版本**（Archie 12/29：「你完成還非常的遙遠，不急不徐，一切完整、沒有漏洞、又精又廣為主」）。GitHub 平常只跑測試；要交時才手動執行打包。完整的標準寫在 docs/TODO.md「真的動手做事」。
- 想事情的方法見 docs/思想.md（先讀）。

## 絕對規則（有測試把關，不准放寬）
1. 整個程式沒有刪除檔案的功能；不覆蓋檔案；只在同一顆硬碟內搬。
2. AI 只能提議計畫。搬檔案必須有畫面按鈕產生的 `plans.Approval`；agent/tools/rules/llm/organize 不得出現 approve/execute。
3. 只連 127.0.0.1（netguard）＋ Windows 防火牆（firewall）。下載模型由使用者用瀏覽器做，程式本身不下載。
   **Archie 12/30：「不管連上網的時候，也不能把之前交代的事物往雲端任何地方散播或傳。」** 不只小管家自己不連，也不可以讓別人代傳（stay.py）：不存到會同步的資料夾、不進雲端剪貼簿、不送當機回報和使用統計、每 10 秒問 Windows 有沒有對外連線。以後加任何元件，先查它會不會自己連網、送統計；加任何會產生檔案的功能，都要經過 stay.local。tests/test_stay.py 不准放寬。
4. 卡號、身分證號、護照號碼、帳號、密碼先遮再存、再給 AI（sensitive）。
5. 讀過文件內容的那一輪，不准呼叫會改變東西的工具（tools.CHANGING）；文件內容不留在對話歷史。
6. 系統檔、程式資料夾、D:\claude 鎖住（guard）。人取的資料夾名稱保留（classify.meaningful_folder）。
7. 猜的日期要標「推測」，不可以裝作確定。

## 介面規則
Excel 式輸入（butler/ui/table.py，和影音工坊同一套）：點一下或 Tab 開始輸入；下拉再點或按↓才開，↑↓不換值；Enter 確定跳下一格；滾輪不改值；
空白列在最下面，填完自動存；錯誤標紅不存；數字靠右、千分位；先勾選再按按鈕；刪除前確認；不跳大視窗。
右上角斜體金色「作者：ArchieKUO」＋版本。深淺色跟 Windows。改版面前先給他看示意圖。

## 收信員（mailman/）
唯一可以連外的程式，和小管家分開：不准 import butler 的 AI，不能寄信、不能永久刪信，刪信＝搬到信箱的垃圾桶，而且要使用者按按鈕。小管家（butler/）照樣完全不上網，也不准碰信箱密碼。

## 程式
butler/：guard 路徑保護｜sensitive 遮號碼｜netguard、firewall 擋網路｜db SQLite｜classify 分類｜dates 日期｜scan 掃描與重複｜plans 計畫／同意／搬／復原／斷電修復｜
organize 產生建議｜reader 讀文件｜tools AI 工具｜llm 連 llama-server｜agent 對話｜rules 沒有模型時的基本對話｜ui/ 畫面
**模型（Archie 12/30 決定）：他的電腦統一用 Qwen3.5-9B-Q4_K_M.gguf（5.68 GB），和紫微斗數、影音工坊共用同一個檔，不再用 4B。** 換成 9B 後要重跑 eval_model、eval_hard，並請他在自己的電腦量速度；太慢就老實告訴他，由他決定，不要自己換回小的。原本用的是 Qwen3.5-4B-Q4_K_M.gguf（2,740,937,888 bytes）。引擎：llama.cpp llama-server；GTX 1050 Ti 是 Pascal，**CUDA 13 不支援，要用 CUDA 12 或 Vulkan 版**。

## 測試（每次改完都要跑，全部過才算完成）
- `python -m pytest -q tests`
- `python tests/shots.py 輸出資料夾 dark|light 1360x860`：真的操作一遍並截圖，**每張都要自己看過**
- `python tests/eval_model.py llama-server 模型.gguf [關鍵字]`：真模型考試
進度與待辦見 docs/TODO.md。
