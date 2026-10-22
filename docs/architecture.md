# 程式架構

## 前端

`index.html` 與 `src/main.tsx` 是 Vite 首頁入口，載入 `src/features/dashboard/dashboard-page.tsx`。入口負責導覽、載入工作區、錯誤訊息與刷新後重載；畫面內容由各功能資料夾提供。

| 資料夾 | 職責 |
| --- | --- |
| `dashboard` | 首頁協調、側欄、手機導覽與標題 |
| `workspace` | 七個市場的頁面組合、資料型別與今日更新 |
| `macro` | 指標卡片、GDP／通膨、景氣分類與整合說明 |
| `central-banks` | 央行決議、發言、政策情境與預測路徑 |
| `fiscal` | 國家經濟帳、財政與主權資料 |
| `regions` | 區域地圖、人口、產業與薪資 |
| `politics` | 國際事件、政治風險模型與地圖 |
| `energy` | 能源依賴與風險傳導 |
| `research` | 研報資料庫、交易主題、共識、熱力圖與統計表 |
| `trading` | 人工部位、Trade Sheet、交易腿與複盤表單 |
| `data` | 資料品質清單與服務狀態 |

跨功能共用的請求在 `src/shared/api-client.ts`；基本 UI 在 `src/shared/ui/`。API 請求工具不依賴畫面元件。`@/` 對應 `src/`。

建置與套件設定檔保留工具要求的慣用名稱；應用程式以功能命名。TypeScript 啟用嚴格型別檢查，以及未使用變數／參數檢查。

## 後端

啟動入口為 `./run.sh api`，透過專案內 Python 執行 `backend.api.http_server`。API 只提供前端實際使用的路由；建置後同一連接埠也提供 `dist/` 的工作台。

| 資料夾 | 職責 |
| --- | --- |
| `api` | HTTP 路由、請求檢查、序列化與下載 |
| `storage` | SQLite 連線、資料表、查詢與持久化 |
| `market` | Bloomberg、每日刷新、央行預測與國家帳目 |
| `official_data` | 每日刷新使用的官方統計匯入（BLS、Eurostat、DG ECFIN、ONS） |
| `research` | 報告、PDF 完整性、文字摘錄、主題與共識 |
| `crawlers` | 券商工作管理、獨立程序與入口網頁解析 |
| `validation` | 官方證據、數值計算及來源核對 |
| `workspace` | 將已核實資料投影成前端使用的結構 |

`backend/settings.py` 統一來源、執行副本與資料庫路徑。數值資料庫位於 `data/`；設定與官方來源證據由 `document_library.sqlite3` 還原至 `.runtime/workspace/`。

`scripts/` 是手動執行的維護工具，網站執行時不使用：

| 資料夾 | 用途 |
| --- | --- |
| `builders` | 重建設定資料；`generate_central_bank_forecasts` 用於新增央行預測版本 |
| `data_import` | 需人工審閱、未納入每日刷新的官方資料匯入 |
| `source_review` | 逐項核對官方原件的來源佐證工具 |
| `maintenance` | 已執行過的資料修正與核對紀錄，可重跑以重現結果 |
| `exports` | 地圖、交易員簡報與資料品質稽核匯出 |
| `verification` | 瀏覽器檢查與搬移冷啟動測試 |
| `development` | 執行環境檢查與券商登入視窗 |

以模組方式執行，例如：

```sh
./run.sh python -m scripts.builders.generate_central_bank_forecasts --fetch
```

券商下載器集中於 `integrations/brokers/`，由 `backend/crawlers/portal_worker.py` 調用。瀏覽器登入狀態、下載暫存與記錄皆位於 `.runtime/workspace/data/crawlers/`。

## 測試與資料邊界

`tests/support/database_sandbox.py` 在載入後端前，以 SQLite backup API 複製共享及七國資料庫。測試只寫入暫存資料，原始來源證據供唯讀核對。快照包含既有資料，因此這些來源回歸測試需要本機完整的 `data/`。

前端測試為 TypeScript，以 Node.js 內建 test runner 執行；`tests/support/typescript-loader.ts` 用既有 TypeScript 套件轉譯 TS／TSX 與 `@/` 路徑，不另加入測試框架。專案內沒有 JavaScript 原始檔。瀏覽器測試將請求導向隔離 API，覆蓋桌面、手機、資料失敗與人工寫入流程。外部券商與 Bloomberg 的實際登入／授權連線不由測試觸發。

## 執行環境邊界

`backend/runtime.py` 統一專案內 Python、Node.js、瀏覽器與 Selenium 驅動路徑。Python 使用獨立搜尋路徑，不載入使用者或全域套件；Node.js 停用全域搜尋。`run.sh`／`run.ps1` 與爬蟲子程序不再回退其他資料夾的環境。字型及共用 shadcn 樣式已存於專案內。

環境的必要套件範圍與平台限制見 [獨立環境說明](environment/local-environment.md)。
