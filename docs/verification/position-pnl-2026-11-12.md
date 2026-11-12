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

所有自動測試使用隔離資料庫；BBG 成功擷取的測試行情為明確的測試資料，不代表實機連線已成功。

## 驗收結果

每日、本週與損益組成的計算及使用者操作已驗證。BBG 估算未含票息、應計、融資、成本或已平倉實現損益；這些實際金額由選用的人工帳本呈現。固定目前規模的回放不重建歷史加減碼。

## 發現與回歸

修正成交日缺報價時誤用成交前行情、較早日期更新遮蔽新報價、第二筆阻擋工作遮蔽正在執行工作、舊摘要覆寫新工作，以及一般 CSV 匯入改掉交易日或清除 BBG 設定的問題。各項均有回歸驗證。

完整測試的研究共識逾時可單獨重現，位於既有 `consensus_analysis.py` 的 PDF 文字解析。唯讀分析中約 89% 時間耗於文字擷取。該程式不在本次改動範圍，未放寬測試逾時或跳過測試。

## 尚未通過的外部驗證

Bloomberg Terminal 已開啟，使用者確認就緒後再次檢查仍逾時。Parallels 顯示 Windows 執行中，但連最小客體指令也未回應，因此尚未取得實際 BBG 行情，不能聲稱真實資料串接已通過。需恢復 Parallels 客體通道後重新測試；實際部位仍需有效合約及成交規模。

## 最終評估

**功能驗證通過，附有限制（verified with limitations）**：損益功能與四組相關瀏覽器操作通過；全站研報解析逾時及 BBG 實機通道仍未通過。
