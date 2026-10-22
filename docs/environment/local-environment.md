# 執行環境與平台

所有電腦專用檔案都在 `.runtime/`：Python、Node.js、前端依賴、瀏覽器、驅動、暫存、記錄、建置結果、打包結果及執行副本。這個資料夾可以重建，登入狀態只能用在建立它的電腦，不要在電腦之間複製。

| 平台 | Bloomberg 擷取 | 其他功能 |
| --- | --- | --- |
| Windows 64 位元 | 可用（需 Terminal 登入、授權與 `blpapi`／`xbbg`） | 可用 |
| macOS | 不支援，畫面顯示未連線；已儲存行情照常顯示 | 可用 |

目前已實測的是 macOS Apple Silicon；Windows 與 Bloomberg 連線需在公司電腦驗收。

## Windows 準備步驟

在公司電腦解壓 ZIP 後，於專案資料夾準備 `.runtime/`。所有安裝來源須經公司核准。

```text
.runtime/
  python/python.exe            Python 3.12（Windows x64）
  python/python312._pth        內容：python312.zip、.、Lib/site-packages、../workspace（每行一項）
  node/node.exe                Node.js 22.18 以上（Windows x64 zip 版）
  browsers/                    Playwright Chromium
  selenium/                    對應的 chromedriver
  manifest.json                平台與瀏覽器相對路徑
```

1. 安裝 Python 套件（核准的離線 wheelhouse）：
   ```powershell
   .\run.ps1 python -m pip install --no-index --no-cache-dir --find-links "<核准的離線套件目錄>" -r requirements-windows.txt -r requirements-dev.txt
   ```
2. 安裝前端依賴：`.\run.ps1 install`。依 `pnpm-lock.yaml` 安裝到 `.runtime/node_modules/`，套件快取也放在 `.runtime/cache/`。需要可連到 npm registry（或公司核准的 mirror）；這些 `.js` 依賴只在該電腦產生，不經郵件傳送。
3. 撰寫 `manifest.json`：`platform` 為 `win32`、`architecture` 為 `x86_64`；`browser_executable`、`chromedriver` 為相對於 `.runtime/` 的路徑（使用 `/`）。
4. 檢查：`.\run.ps1 env:check --bloomberg`，確認所有執行檔與套件都在專案內，且 Bloomberg SDK 可載入、Terminal 已連線。

`requirements-lock.txt` 是目前 Mac 已驗證的完整版本清單；`requirements-maintenance.txt` 只有重建歷史資料的維護工具需要。

## 啟動、關閉與驗證

| | macOS | Windows |
| --- | --- | --- |
| 啟動 | `./launch_dashboard.sh` | `.\launch_dashboard.ps1` |
| 關閉 | `./stop_dashboard.sh` | `.\stop_dashboard.ps1` |
| 指令 | `./run.sh <指令>` | `.\run.ps1 <指令>` |

關閉腳本只停止本專案 `.runtime/` 內的程序。記錄位於 `.runtime/logs/`。`verify` 執行完整檢查；`env:check --native` 另外檢查 macOS 原生依賴的連結路徑。`test:relocation` 會把來源、資料庫與本機 Python／Node 複製到含中文、空格與 `#` 的暫存路徑冷啟動，確認沒有依賴絕對路徑。

更新外部官方網站或券商報告需要該電腦能連到這些網站；離線時仍可瀏覽已儲存的資料、報告，並使用部位、交易與複盤功能。

## 資料交換

- **整包傳送**：`./run.sh package` 在 `.runtime/packages/` 產生 ZIP，包含來源與資料庫快照，不含 `.runtime/` 與任何 `.js` 檔。
- **只傳回資料**：在公司電腦關閉服務後，複製整個 `data/`（九個 `.sqlite3`，含 `document_library.sqlite3`）。執行中產生的 `-wal`／`-shm` 是資料庫交易狀態，服務關閉後會自動併回；不可在服務執行中只複製主檔。

`document_library.sqlite3` 保存原始報告、官方證據、地圖與設定；新電腦第一次啟動時會還原到 `.runtime/workspace/`。只交換數值資料庫會遺漏這些原件。
