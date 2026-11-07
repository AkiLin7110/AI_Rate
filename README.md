# Rates Desk｜利率交易與風險工作台

React／TypeScript 前端與 Python API，提供七國經濟數據、央行研究、券商報告、部位、Trade Sheet 與每日複盤。

| 平台 | 啟動 | 可用功能 |
| --- | --- | --- |
| Windows | `.\launch_dashboard.ps1` | 全部功能，含 Bloomberg 擷取（需 Terminal 登入與授權 SDK） |
| macOS | `./launch_dashboard.sh` | 全部功能；Bloomberg 擷取透過 Parallels 的 Windows（需啟動並登入 Terminal） |

工作台位於 <http://localhost:7110/>，API 位於 <http://127.0.0.1:8765/api/health>。執行環境的準備方式見 [執行環境說明](docs/environment/local-environment.md)。

launch 會先以專案內建的背景瀏覽器確認工作台介面與樣式可顯示，再開啟預設瀏覽器；無須等待 Bloomberg 或外部資料來源連線成功。若畫面未能在啟動期限內顯示，會回報原因，檢查記錄位於 `.runtime/logs/page.log`。

更新程式碼後，macOS 執行 `./relaunch_dashboard.sh`，Windows 執行 `.\relaunch_dashboard.ps1`，即可先停止背景服務再重新啟動，載入最新程式碼並開啟工作台。停止失敗時會中止重啟；服務尚未啟動時也可直接使用。此指令不會下載程式碼或安裝依賴。

## 專案結構

```text
src/features/          依畫面功能分類的 React 元件與計算
src/shared/            共用 API、型別、表單與樣式
backend/               API、資料存取、行情、官方資料匯入、研究與爬蟲協調
integrations/brokers/  券商入口與下載器
scripts/               來源核實、資料修正與央行預測更新等維護工具
tests/                 單元、API 與瀏覽器測試
public/                圖示與字型
data/                  九個可攜 SQLite 資料庫（唯一會被執行結果修改的專案資料夾）
.runtime/              該電腦專用的 Python、Node.js、依賴、暫存、記錄、建置與打包結果
manage.py              統一執行入口
```

所有指令都經 `manage.py` 執行：程式先同步到 `.runtime/workspace/` 再啟動，因此來源目錄不會產生快取或建置檔。數值與人工紀錄寫入 `data/` 資料庫；PDF、官方原件、地圖與設定存入 `data/document_library.sqlite3`。

## 指令

Mac 使用 `./run.sh <指令>`，Windows 使用 `.\run.ps1 <指令>`。

| 指令 | 用途 |
| --- | --- |
| `install` | 依 `pnpm-lock.yaml` 安裝前端依賴到 `.runtime/node_modules/` |
| `api`／`dev` | 分別啟動 API 與前端（兩個終端機） |
| `verify` | lint、型別檢查、前後端測試、建置與格式檢查 |
| `lint`、`lint:python`、`typecheck`、`test`、`test:frontend`、`test:backend`、`build`、`format:check` | 單項檢查 |
| `format`、`format:python` | 直接格式化專案來源 |
| `test:e2e` | 前端啟動後依序執行 dashboard、回測、商品、交易四組瀏覽器測試 |
| `test:relocation` | `build` 後驗證搬移到新路徑的冷啟動 |
| `env:check` | 檢查執行環境都在專案內；加 `--bloomberg` 檢查原生 Windows SDK 或 Mac／Parallels 的 Bloomberg 連線 |
| `research:extract` | 列出尚未萃取摘要的研報並補萃取；加 `--check` 只列出不寫入 |
| `python -m <模組>` | 執行 `scripts/` 內的維護工具 |
| `package` | 產生傳送用 ZIP（見下方） |

建置後 API 連接埠也提供同一個工作台（<http://127.0.0.1:8765/>）。

## 傳送到公司電腦

`./run.sh package` 會在 `.runtime/packages/` 產生 ZIP。內容包含來源、文件與九個資料庫的一致性快照，不含 `.runtime/`、`.git/`、`.env` 與 SQLite 的 `-wal`／`-shm` 暫存檔；專案內若出現 `.js`／`.mjs`／`.cjs`／`.jsx` 檔，打包會中止。

之後只需傳回 `data/` 的資料庫：關閉服務後，以完整的 `data/` 取代對方的 `data/`。

Mac 以 `./stop_dashboard.sh` 關閉背景服務；前景服務按 `Ctrl+C`。

[使用手冊](docs/user-guide.md) · [架構](docs/architecture.md) · [券商報告](docs/crawler-integration.md)
