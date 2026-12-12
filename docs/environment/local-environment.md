# 執行環境與平台

所有電腦專用檔案都在 `.runtime/`：Python、Node.js、前端依賴、瀏覽器、驅動、暫存、記錄、建置結果、打包結果及執行副本。這個資料夾可以重建，登入狀態只能用在建立它的電腦，不要在電腦之間複製。

| 平台 | Bloomberg 擷取 | 其他功能 |
| --- | --- | --- |
| Windows 64 位元 | 可用（需 Terminal 登入、授權與 `blpapi`／`xbbg`） | 可用 |
| macOS | 透過 Parallels 的 Windows 與已登入 Terminal；使用 Windows 安裝的 Bloomberg .NET API | 可用 |

Mac／Parallels 的 API 連線與單一商品歷史取數已在 Apple Silicon／Windows ARM 實測。Windows 原生 Python SDK 路徑有隔離測試，仍需在公司 Windows 電腦完成實機驗收。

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

## Mac 透過 Parallels 取數

1. 在 Parallels 啟動 `Windows 11`，登入 Bloomberg Terminal，確認能顯示行情。
2. Windows 需已安裝 Bloomberg Office Tools 的 `.NET API`，預設位置為 `C:\blp\API\Office Tools\Bloomberglp.Blpapi.dll`。Mac 需能執行 Parallels 附帶的 `prlctl`，虛擬機需有可用的 Parallels Tools。
3. 在 Mac 照常執行 `./launch_dashboard.sh`。側欄顯示「Bloomberg · Parallels」代表 API Session 與行情服務都已驗證；按「每日刷新內容」取得行情。
4. 如需診斷，執行 `./run.sh env:check --bloomberg`；此檢查只驗證 API 服務，不下載行情。

Mac 不需安裝 Windows 的 `blpapi`／`xbbg`，Windows 虛擬機也不需另外安裝 Python。取數程式經 Parallels 在目前登入的 Windows 使用者下執行，只回傳 JSON；無須開放網路連接埠或共享資料夾。日期、欄位轉換、增量更新、請求紀錄與資料庫寫入由 Mac 的專案處理。

背景行情探測與歷史取數使用 PowerShell `-WindowStyle Hidden`，避免指令視窗蓋住 Terminal、干擾正在輸入的新聞查詢。這項修正不提供新聞 API；行情連線成功仍須與 Terminal 新聞搜尋、原文日期及來源保存分別驗證。只看到新聞標題，不能標示已讀取原文或完成損益原因核對。

Terminal 原文按需讀取已透過使用者明確指定的 Windows 原生 UI Automation／PowerShell 驗證。此環境的主視窗可辨識，但新聞使用自訂控制項，需在確認主視窗及前景後以客體原生按鍵操作；不能把輸入送到 IB 或其他視窗。頁面以實際標題等待就緒，選單操作應在同一客體程序中完成，連結以 `Copy External Link` 取得並核對剪貼簿更新。此路徑保留 Terminal 的來源原始時間，未顯示時區時不自行補值。詳見 [原文與來源驗收](../verification/bloomberg-background-window-2026-11-15.md)。

預設不需設定。虛擬機名稱或 DLL 位置不同時，建立本機檔案 `.runtime/bloomberg.json`：

```json
{
  "vm": "Windows 11",
  "dll_path": "C:\\blp\\API\\Office Tools\\Bloomberglp.Blpapi.dll"
}
```

也可在啟動程式前設定 `RATES_BLOOMBERG_VM`／`RATES_BLOOMBERG_DLL` 環境變數，優先於 JSON。設定留在本機 `.runtime/`，不會提交或打包。換電腦時依該電腦的 Parallels／Bloomberg 安裝調整。

程式不會自動啟動或恢復虛擬機，也不代為登入 Bloomberg。Windows 暫停、未登入、缺少 API 或逾時時，畫面顯示原因並保留既有行情。一般頁面先顯示「正在確認」並在背景檢查，完成後自動更新側欄，不會阻擋離線功能；狀態快取 30 秒，手動刷新會重新檢查。等候其他取數請求的上限為 10 秒，單一歷史取數最多再等待 90 秒。Windows 原生執行仍直接使用本機 `blpapi`／`xbbg`，不會呼叫 Parallels。

## Mac 透過內網 Windows 取數

在內網 Windows 啟用 OpenSSH 並登入 Bloomberg Terminal。Mac 須能以公鑰登入，
而且 Windows 的 SSH 主機金鑰須已加入 Mac 的 `known_hosts`。在 Mac 的專案目錄建立
`.runtime/bloomberg-ssh.json`，填入實際主機、Windows SSH 帳號與私鑰路徑。

```json
{
  "host": "bbg-windows.example",
  "user": "Windows SSH 帳號",
  "identity_file": "~/.ssh/id_rsa"
}
```

`port` 可省略，預設為 22。設定檔留在本機。Dashboard 的「重新連線 Bloomberg」
優先檢查 Parallels，失敗便使用內網 Windows。「連線內網 Windows BBG」會先檢查 SSH。
首次切到內網 Windows 前會驗證一筆 Bloomberg 報價，連線列會顯示取數方式及主機。
行情刷新使用當前已連線的來源。Windows 上的 Bloomberg Desktop API 使用本機的 8194 埠。

## Mac／Windows 指令逾時與 BBG Session 排查

若 Parallels 顯示 Windows 執行中，但登入使用者的最小指令仍逾時，先測試：

```sh
prlctl exec "Windows 11" --current-user cmd.exe /d /c echo RATES_GUEST_READY
```

Windows 11 的預設終端機可能影響此執行路徑。本機 Parallels 18／Windows 11 曾出現系統身分可回應、登入使用者卻只開空白指令視窗的情況。經使用者同意，將預設終端機改為 **Windows Console Host** 後，同一條指令恢復回傳。可在 Windows Terminal「設定 → 啟動 → 預設終端機應用程式」設定；本次以 Microsoft 公布的管理方式套用並讀回確認。這是 Windows 使用者層級的偏好；應先記錄原值，不能把此設定當作所有逾時的通用修復。Microsoft 的 [終端機管理文件](https://learn.microsoft.com/windows/terminal/group-policy#default-terminal-application) 說明此選項及對應的兩個登錄值。

客體通道恢復後，若 API 回覆 `Bloomberg session unavailable`，確認 Terminal 已登入，且 Bloomberg 通訊程序 `bbcomm.exe` 執行中。此電腦的已安裝位置為 `C:\blp\DAPI\bbcomm.exe`；其他電腦請以實際安裝位置為準。缺少該程序時，可啟動已安裝的 Bloomberg 通訊程式，再重新連線。Bloomberg 的 [Core Developer Guide](https://data.bloomberglp.com/professional/sites/4/BLPAPI-Core-Developer-Guide.pdf) 將 Terminal 登入狀態與 BBComm 程序列為 `Session.Start()` 失敗的檢查項目。程式不會代為登入、安裝、設定自動啟動或更改防火牆。

驗收須分別確認：登入使用者指令回傳、API Session 與 `//blp/refdata` 成功開啟、真實商品／欄位回傳有效報價。僅開啟 Terminal 或僅看到埠可連接，都不代表取數已通過。2026-11-12 已透過原有擷取程式取得 `USGG10YR Index` 與 `TYZ6 Comdty` 各 8 筆實際歷史報價，並在隔離示範部位完成日週損益與組成核對；詳見 [驗證紀錄](../verification/position-pnl-2026-11-12.md)。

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
