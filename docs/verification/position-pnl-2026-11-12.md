# 部位損益驗證紀錄（2026-11-12）

## 驗證目標

在「目前部位」提供每日、本週損益及組成，預設連接既有 Bloomberg Windows／Parallels 擷取流程。原幣估算與人工實際損益分開，不送單。

## 變更內容

- BBG：債券每百元價格、整筆部位 DV01、實際期貨合約的固定規模行情估算；保留報價、設定及擷取時間。
- 統計：所選日、週一至所選日、近 12 週與本週；依商品、國家、商品類別及交易簿分解。幣別分開，缺資料不補零。
- 人工帳本：已實現價差、未實現每日變動、Carry、成本及其他；同日更正、CSV 預覽及原子匯入。
- 背景更新：冪等重試、進度恢復、過時摘要競態防護；改設定後不沿用不同規模的快取。

## 執行檢查

| 檢查 | 結果 |
| --- | --- |
| `./run.sh verify` | 前端 132 項全通過；完整後端 456 項中 455 通過、1 項既有研究共識請求逾時。整體命令失敗，後續步驟另行執行。 |
| `./run.sh python -m unittest tests.unit.backend.test_position_bbg tests.unit.backend.test_position_pnl` | 最後版本 24 項全通過，包含 HTTP、背景工作、快取、缺報價、設定及幣別更正。 |
| `./run.sh lint`、`./run.sh lint:python`、`./run.sh typecheck` | 通過。 |
| `./run.sh build`、`./run.sh format:check` | 通過；建置保留既有大型程式區塊提示。 |
| `./run.sh test:e2e` | 總覽流程遇研究共識逾時而停止；其餘四組另行逐一執行。 |
| `tests.e2e.test_position_pnl_browser` | 通過：BBG 可控報價、慢摘要競態、日週及組成、已關閉部位人工損益、原幣、更正、CSV、缺值、錯誤恢復及手機版。 |
| `tests.e2e.test_backtesting_browser` | 通過。 |
| `tests.e2e.test_product_reactions_browser` | 首次前端載入未找到導覽；服務穩定後單獨重跑通過。 |
| `tests.e2e.test_trading_workflow_browser` | 通過：計畫與成交分開、轉入部位、來源導覽、編輯關閉及手機版。 |
| 實際工作台重啟與 API 確認 | `/api/ready`、`/api/positions/pnl`、`/api/positions/pnl/bloomberg` 均回應 200；無可估值資料時回傳缺值而非虛構 0。 |

前述自動測試使用隔離資料庫與明確的測試行情；下方另列後續實機復驗，兩者不混為同一項證據。

## 驗收結果

每日、本週與損益組成的計算及使用者操作已驗證。BBG 估算未含票息、應計、融資、成本或已平倉實現損益；這些實際金額由選用的人工帳本呈現。固定目前規模的回放不重建歷史加減碼。

## 發現與回歸

修正成交日缺報價時誤用成交前行情、較早日期更新遮蔽新報價、第二筆阻擋工作遮蔽正在執行工作、舊摘要覆寫新工作，以及一般 CSV 匯入改掉交易日或清除 BBG 設定的問題。各項均有回歸驗證。

完整測試的研究共識逾時可單獨重現，位於既有 `consensus_analysis.py` 的 PDF 文字解析。唯讀分析中約 89% 時間耗於文字擷取。該程式不在本次改動範圍，未放寬測試逾時或跳過測試。

## 外部驗證復驗（2026-11-12）

先前 Windows 顯示執行中，但登入使用者指令逾時，實機取數尚未通過。本次先比較系統與登入使用者的最小指令，再經使用者明確授權切換 Windows Console Host；保存原設定並讀回兩個終端機偏好值後，登入使用者的同一條 `cmd.exe /d /c echo` 指令以退出碼 0 正常回傳，約 6.66 秒完成。單獨暫停／恢復虛擬機未能排除此問題。

通道恢復後，原有 API 程式回覆 `Bloomberg session unavailable`，不再只是傳輸逾時。確認 Terminal 程序存在，但沒有 `bbcomm.exe`，亦沒有本機 8194 API 監聽；啟動已安裝的 `C:\blp\DAPI\bbcomm.exe` 後，原有 Session 與行情擷取流程通過。未新增常駐服務、自動啟動或防火牆規則。

| 實機驗收項目 | 結果 |
| --- | --- |
| `connection_status(force=True)` | 通過：`connected=true`、`transport=parallels`、`dotnet=true`，成功開啟 `//blp/refdata`。 |
| 原有 `_historical_rows()`，`PX_LAST`、不補值 | 通過：`USGG10YR Index` 與 `TYZ6 Comdty`，各 8 筆實際報價，日期 2026-11-02 至 2026-11-11。 |
| 原有 `start_refresh()` → `run_refresh()` → `summary()` | 通過：臨時 SQLite 中兩筆示範部位的更新工作成功；所選日與本週均可計算 2 筆，保留 2 份原始報價快取。 |
| 金額與組成核對 | 通過：直接以真實報價獨立計算日週變動，與日週統計及商品組成合計一致；程序退出碼 0。 |
| 實際工作台重新連線 | 通過：`POST /api/connection/reconnect` 回應 202，後續 `/api/health` 顯示 `connected=true`、`checking=false`；沒有改寫真實持倉。 |

API 與報價擷取未使用替代資料或模擬回應；只有部位規模為明確的示範假設：每 bp USD 1,000，以及期貨 2 口、每口每點 USD 1,000。示範部位與快取只存在自動清除的臨時資料庫，沒有寫入實際持倉。本次證明真實取數及估算流程，沒有宣稱取得真實未平倉部位損益。實際持倉仍需有效的合約與成交規模。

本機復驗程式及結果保存在忽略提交的 `.runtime/logs/bbg-live-check-2026-11-12.py` 與 `.jsonl`；前者可用 `./run.sh python - < .runtime/logs/bbg-live-check-2026-11-12.py` 重跑固定歷史期間的實機驗證。原終端機設定備份亦保留在本機 `.runtime/logs/`。未將報價、使用者識別碼或機器專用設定提交至 Git。

## 最終評估

**BBG 外部復驗通過**：登入使用者客體通道、實際 API Session、兩種商品的真實歷史報價，以及隔離示範部位的日週損益與組成均已驗證。實際持倉損益仍需有效未平倉成交資料；全站原有研報解析逾時不在本次外部復驗範圍，仍保留先前未通過紀錄。
