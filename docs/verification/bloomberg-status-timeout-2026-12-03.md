# Bloomberg 狀態檢查誤報修正（2026-12-03）

資料管理頁的「Windows／Bloomberg 回應逾時」在本次重現中是狀態探測失敗；實際 Bloomberg 資料查詢仍成功。修正後本機 API 及資料管理頁均顯示已連線。這不保證每個 ticker、歷史期間或資料權限皆可查詢。

## 重現及根因範圍

同一台 Windows 11、相同 .NET DLL，依序執行唯讀請求，沒有重新登入、重啟 BBComm 或更改 API 權限。

| 請求 | 結果 | 秒數 |
| --- | --- | --- |
| 原狀態探測，第 1 次 | 主機等待逾時 | 45.021 |
| ReferenceDataRequest：SDSOAA Curncy 的 NAME、CRNCY | 成功，SGD SWAP OIS (V SORA) 1M / SGD | 12.313 |
| 精簡狀態探測，第 1 次 | 成功 | 13.728 |
| 原狀態探測，第 2 次 | 主機等待逾時 | 45.043 |
| 精簡狀態探測，第 2 次 | 成功 | 18.441 |

原狀態命令為 3,662 字元，移除 worker 的整行註解、空行後為 3,210 字元。相同程式邏輯在精簡路徑成功，支持故障位於 Parallels 執行較長命令的路徑，而非 Bloomberg 已登出。未觀測到 Parallels 內部的卡住位置，也不能將這組長度推論成所有電腦的固定失敗上限。

後端原本把主機 45 秒期限到期轉成未連線狀態，再由資料管理頁顯示，因此正常的資料通道也會被標示為未連線。一般歷史查詢的 worker、連線 TTL 與世代控制均未更改。

## 最小修正

`backend/market/bloomberg_parallels.py` 的 `_probe_status` 使用現有 `compact_worker=True`。僅去除整行註解及空行，保留 SDK 的 SessionStarted、ServiceOpened、失敗事件、期限、StopAsync 與 JSON 協定檢查。未延長期限，未以 TCP 連接成功代替 API 就緒。

新增回歸測試以長命令逾時重現修正前的失敗，要求探測命令小於 3,300 字元，並解碼檢查初始化及服務就緒邏輯仍在。3,300 是本測試的保守命令大小預算。測試也確認原生 SessionStarted 失敗仍回報未連線。

## 驗證證據

- 修正前執行單一新增測試：退出碼 1，準確重現原「Windows／Bloomberg 回應逾時」。
- `./run.sh python -m unittest tests.unit.backend.test_bloomberg_bridge`：20 項通過，退出碼 0。
- `.runtime/python/bin/python3 -m black backend/market/bloomberg_parallels.py tests/unit/backend/test_bloomberg_bridge.py`：兩檔無需修改，退出碼 0。
- `.runtime/python/bin/python3 -m ruff check backend/market/bloomberg_parallels.py tests/unit/backend/test_bloomberg_bridge.py`：通過，退出碼 0。
- `./run.sh verify`：退出碼 0；前端 196 項、後端 840 項測試通過，lint、Python lint、TypeScript、正式建置、格式檢查均通過。建置保留既有大型 chunk 與 CSS plugin 耗時提示，不影響通過結果。
- 確認本專案 API 程序歸屬後重啟，`POST /api/connection/reconnect` 回傳 202；輪詢 `/api/health` 得到 `connected=true`、`checking=false`、`errors=[]`。核實時刻為台北時間 2026-12-03 23:48:52。
- 台北時間 23:51:06 再次取得新 `checked_at` 的成功結果，確認超過 30 秒 TTL 後的背景重檢仍成功，並非只沿用第一次成功快取。
- 瀏覽器重載並進入「資料管理」，確認「Bloomberg 已透過 Parallels 連線」及「行情連線：已連線（仍須逐筆核實）」實際出現。

本機原始探測紀錄位於 `.runtime/logs/bbg-connection-2026-12-03/` 與 `.runtime/workspace/.runtime/logs/bbg-connection-2026-12-03/`；完整驗證紀錄為 `.runtime/logs/bbg-connection-verify-2026-12-03.log`。均依既有 `.gitignore` 排除，不提交資料或日誌。

歷史更新工作的 partial / failed 紀錄仍保留；這些是過去工作結果，不能拿來覆蓋目前連線狀態。本次沒有重新執行整批行情刷新。
