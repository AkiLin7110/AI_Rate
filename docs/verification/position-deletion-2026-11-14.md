# 部位刪除與復原驗證

## 行為

- 持倉中、已關閉及有逐批成交的部位均可刪除。確認畫面列出商品與外部編號，提供取消與失敗重試。
- 使用獨立刪除時間保留原始部位及相關資料，正常持倉狀態不被覆寫。「已刪除」篩選可復原原 ID、外部編號、組合、成交、損益與報價快取。
- 刪除後排除一般清單、人工帳本、BBG 估算、組合貢獻及候選腿；不能透過修改、CSV、成交或作廢重建。CSV 預覽會明示需先復原。
- 既有 Trade Sheet 保留轉入關聯，顯示復原提示並防止重複轉入。一般清單與損益使用有效部位，已刪除資料僅供復原。
- 更新在交易鎖內重讀刪除狀態，同時檢查外部編號及原 ID，避免改編號的舊請求繞過刪除。延遲 BBG 工作不再寫入已刪除部位；前端只套用最新清單回應。
- 刪除／復原使用明確且可重試的操作。復原後重送先前刪除的操作識別，只重播結果，不再次刪除。DELETE 會讀完請求內容，避免未讀內容造成連線中斷。

## 已完成檢查

| 檢查 | 結果 |
| --- | --- |
| 刪除、組合、BBG、人工損益、利率、工作台及儲存單元測試 | 121 項通過，退出碼 0 |
| 前端測試 | 132 項通過 |
| 型別、前後端靜態檢查、格式與修改範圍 Black | 通過 |
| 正式建置 | 通過；既有大型 bundle 提示仍保留 |
| `test_position_deletion_browser.py` | 持倉／關閉／逐批刪除、取消、503 重試、統計排除、復原、重載、延遲舊清單與手機版通過 |
| `test_position_groups_browser.py` | 組合及加碼／減碼／平倉回歸通過 |
| `test_position_pnl_browser.py` | 日週月年、組成、閉倉利率及手機版回歸通過 |
| `test_trading_workflow_browser.py` | 交易計畫轉入、刪除提示、禁止重轉入及復原原關閉狀態通過 |
| 本機升級 | 重啟前後核對既有部位與帳本，新增刪除欄位不改寫既有值；部位與組合 API 可讀取 |

後端執行指令：`./run.sh python -m unittest tests.unit.backend.test_position_deletion tests.unit.backend.test_position_groups tests.unit.backend.test_position_bbg tests.unit.backend.test_position_pnl tests.unit.backend.test_position_rate_pnl tests.unit.backend.test_trader_workspace tests.unit.backend.test_api_and_storage`。

前端與檢查：`./run.sh test:frontend`、`./run.sh typecheck`、`./run.sh lint`、`./run.sh lint:python`、`./run.sh format:check`、`./run.sh build`；瀏覽器測試使用 `./run.sh python tests/e2e/<檔名>`。

## 資料範圍

刪除與復原的實際操作均在隔離資料庫測試，未替使用者刪除任何既有部位。升級比對備份及截圖位於已忽略的本機目錄，不提交私人資料。這是可復原的移除機制，原成交與損益紀錄保留，不提供永久清除。

跨來源預檢的後續修正與真實瀏覽器驗證見 [跨來源刪除修正](position-delete-cors-2026-11-14.md)；上述操作測試未涵蓋瀏覽器預檢。
