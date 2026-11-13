# 瀏覽器跨來源刪除失敗修正

## 根因與重現

前端與 API 使用不同連接埠。刪除帶 JSON 內容及操作識別碼，瀏覽器先送 OPTIONS 預檢；原 `Access-Control-Allow-Methods` 只有 GET、POST、PATCH、OPTIONS，缺少 DELETE。API 雖在線且預檢回應 204，瀏覽器仍會拒絕送出刪除，前端只得到 `TypeError: Failed to fetch`。

原先操作測試攔截 API 後轉送至隔離服務，未驗證真實跨來源限制。新增獨立前端與 API 連接埠的原生瀏覽器測試，不使用路由攔截或 `route.fetch`。修正前實際重現：只收到 OPTIONS 204，瀏覽器刪除失敗，沒有送出 DELETE。

## 修正

在既有跨來源允許方法加入 DELETE，保留原來的來源與標頭處理。新增 HTTP 預檢契約測試，以及 localhost、127.0.0.1 兩種主機名的真實瀏覽器刪除／復原驗證。

## 驗證

| 指令／動作 | 結果 |
| --- | --- |
| `./run.sh python tests/e2e/test_position_delete_cors_browser.py` 修正前 | 重現 Failed to fetch；DELETE 未送出 |
| 同一瀏覽器測試修正後 | localhost 與 127.0.0.1 的 OPTIONS、DELETE、復原 POST 均通過，資料可復原 |
| `./run.sh python -m unittest tests.unit.backend.test_position_deletion tests.unit.backend.test_api_and_storage` | 32 項通過 |
| `./run.sh lint:python`、`./run.sh format:check`、Black 與 `git diff --check` | 通過 |
| 本機正式服務預檢 | 重啟後允許 DELETE |
| 本機實際頁面 | 依使用者原確認操作重試指定刪除，成功後可在已刪除清單復原 |

測試刪除／復原使用隔離資料庫；本機指定部位的操作與核對紀錄僅留於忽略的本機目錄，不提交私人資料。
