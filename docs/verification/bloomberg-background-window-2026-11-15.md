# Bloomberg 背景視窗修正驗證

## 修正範圍

Mac 透過 Parallels 執行背景行情探測時，曾觀察到 `prl_tools_service.exe` 指令視窗蓋住已登入的 Terminal。原本的 PowerShell 呼叫雖有 `-NonInteractive`，但未要求隱藏視窗。加入 `-WindowStyle Hidden` 後，相同的實際連線探測成功，對照觀察中 Terminal 保持前景。

此修正處理行情工作程序的視窗干擾，不代表已解決所有客體輸入問題，也沒有新增新聞 API。

## 已執行檢查

- 背景視窗版本的完整檢查 `./run.sh verify`：512 個後端測試、140 個前端測試，以及 lint、型別、建置與格式檢查通過。
- 本次完整時間顯示版本的 `./run.sh verify`：513 個後端測試、140 個前端測試、lint、型別及建置通過；最後格式階段指出一處換行，套用格式後 `./run.sh format:check` 通過。紀錄為本機 `news-terminal-final-verify.log` 與 `news-terminal-final-format.log`。
- 新版損益瀏覽器流程 `./run.sh python -m tests.e2e.test_position_pnl_browser` 通過，核對完整時間欄位的介面契約、只有日期的來源及交易方向與因果提示。紀錄為本機 `news-terminal-final-browser.log`。
- 修正後針對性檢查 `./run.sh python -m unittest tests.unit.backend.test_bloomberg_bridge tests.unit.backend.test_position_explanations`：28 個測試通過，退出碼 0。
- `tests/e2e/test_*_browser.py` 全部 8 組瀏覽器流程逐一執行，全部退出碼 0，涵蓋首頁、回測、商品反應、交易、損益、組合、刪除復原及跨來源 DELETE。這些流程使用隔離資料庫，Bloomberg 的外部資料驗證另外執行。
- 正式修正版本的實際 `connection_status(force=True)` 回覆 `connected=true`；`historical_rows(...)` 取得兩個既有商品在兩個交易日共 4 筆報價。呼叫紀錄同時確認兩個實際命令均含 `-WindowStyle Hidden`。此檢查只讀取行情，未修改實際部位。
- `git diff --check` 通過；本機行情、資料庫與測試紀錄仍由 `.gitignore` 排除。

完整測試及外部行情證據位於本機 `.runtime/logs/news-repair-*`，不提交真實部位、報價或授權新聞內容。

## 完整發布時間的來源比對修正

後續檢查另重現來源篩選問題：以完整發布時間保存的新聞，例如 `2026-11-13T09:15:00+00:00`，會因 SQL 將整個字串與日期上限比較，而被漏列。現在先取發布日期部分作損益日期比對，資料庫中的原始時間不變。回歸測試確認日期、含 `T` 時間及空格時間均列入，下一天來源仍排除，所有原始時間亦保持不變。

原本的新測試失敗，修正後 15 個損益說明測試及損益瀏覽器流程通過；Python lint、格式及 diff 檢查通過。紀錄位於本機 `.runtime/logs/news-publication-*`。這項程式修正不代表下列 Terminal 原文驗收已通過。

## Terminal 原文與來源外部驗收：本次通過

使用者明確指定改用 Windows 原生 UI Automation／PowerShell 後，已在客體內辨識 Bloomberg 主視窗，核對視窗標題與前景句柄後送出 `N UK rates`，再從 NSE 的實際結果開啟 11/13 原文。查詢到同一篇原文的路徑已重複成功；發布日期、完整時間、作者與本文均已在 Terminal 畫面核對，無須更改虛擬機鍵盤設定或重新登入。

原文使用自訂控制項，UI Automation 未提供可設定的文字欄位；改以客體原生按鍵傳入指令。操作前核對 `bplus64` 的主視窗及前景，標題改變或無法取得焦點時停止送鍵。選單操作在同一客體程序中完成，原生滑鼠按壓保留 150 ms，並依實際頁面標題等待載入。未操作聊天或交易。

來源連結透過原文的 `Send → Copy Link → Copy External Link` 取得；檢查剪貼簿序號已更新且網址為 Bloomberg 來源。已將短摘錄、原始完整發布時間及來源連結保存於本機研究庫。Terminal 畫面未附發布時區，保存時未補時區；`published_at` 提供來源原值，`published_date` 保留日期契約供舊介面使用。

實際部位 API 已確認兩個 GBP 部位均匹配 1 篇 BBG News，原始連結可列示，既有損益未改動。最終部位畫面已看到相關線索、完整原始發布時間及「開啟來源」，並保存畫面證據。原文畫面與連結複製畫面保存在本機 `.runtime/logs/news-terminal-*.png`，中繼資料與部位檢查位於同目錄的 `news-terminal-*.json`，不提交授權內容或真實部位資訊。

### 通過範圍與因果限制

本次通過既有登入 Terminal 的按需新聞查詢、原文及時間核對、來源連結複製、短摘錄保存及部位來源比對。行情橋接仍提供行情；本次沒有新增新聞 API 或每日無人值守排程。

該報導描述公債市場，對 IRS 部位列為市場背景。原文取得成功不等於已證明兩腿各自的精確獲利原因，畫面保留「交易方向與因果仍待核對」。Commentary／Research Daily 缺少同日來源時仍如實列示，不補造資料。
