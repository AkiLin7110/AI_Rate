# Bloomberg 背景視窗修正驗證

## 修正範圍

Mac 透過 Parallels 執行背景行情探測時，曾觀察到 `prl_tools_service.exe` 指令視窗蓋住已登入的 Terminal。原本的 PowerShell 呼叫雖有 `-NonInteractive`，但未要求隱藏視窗。加入 `-WindowStyle Hidden` 後，相同的實際連線探測成功，對照觀察中 Terminal 保持前景。

此修正處理行情工作程序的視窗干擾，不代表已解決所有客體輸入問題，也沒有新增新聞 API。

## 已執行檢查

- 完整檢查 `./run.sh verify`：512 個後端測試、140 個前端測試，以及 lint、型別、建置與格式檢查通過。
- 修正後針對性檢查 `./run.sh python -m unittest tests.unit.backend.test_bloomberg_bridge tests.unit.backend.test_position_explanations`：28 個測試通過，退出碼 0。
- `tests/e2e/test_*_browser.py` 全部 8 組瀏覽器流程逐一執行，全部退出碼 0，涵蓋首頁、回測、商品反應、交易、損益、組合、刪除復原及跨來源 DELETE。這些流程使用隔離資料庫，Bloomberg 的外部資料驗證另外執行。
- 正式修正版本的實際 `connection_status(force=True)` 回覆 `connected=true`；`historical_rows(...)` 取得兩個既有商品在兩個交易日共 4 筆報價。呼叫紀錄同時確認兩個實際命令均含 `-WindowStyle Hidden`。此檢查只讀取行情，未修改實際部位。
- `git diff --check` 通過；本機行情、資料庫與測試紀錄仍由 `.gitignore` 排除。

完整測試及外部行情證據位於本機 `.runtime/logs/news-repair-*`，不提交真實部位、報價或授權新聞內容。

## 尚未通過的外部驗收

已確認 Bloomberg Terminal 登入畫面可以轉為主畫面；先前也曾開啟新聞結果清單並看見 11/13 標題。但本次原文驗收中，客體點擊與文字輸入仍未穩定送達，直接連結 Bloomberg App Host 也回覆逾時。尚未取得並核對 11/13 原文、原始發布時間及來源連結，未將標題代替原文存入研究庫。

因此，新聞自動讀取與損益原因的來源核對仍未通過；應繼續顯示缺少來源。行情橋接成功及程式測試通過不能代替這項外部驗收。
