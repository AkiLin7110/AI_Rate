# 已關閉部位與成交利率試算驗證

## 行為與範圍

- 目前部位預設為「全部」，可篩選持倉中或已關閉；關閉後紀錄仍可見。
- 利率 DV01 模式保存成交與平倉利率，並在清單顯示百分比、bp 變動及整筆 DV01 的原幣線性毛損益。
- 方向 1（Long／Receive）利率上升虧損，方向 -1（Short／Pay）相反。公式為 `−方向 ×（平倉利率 − 成交利率）× 100 × 整筆 DV01`，不再乘本金。
- 未填平倉利率不試算；零、負利率均可保存。非有限數字與非利率模式的平倉利率會被拒絕。
- CSV 更新既有部位時，未填或留空的成交利率、數量、本金、方向保留原值；明確填 0 才歸零。未提供的狀態、BBG 設定與平倉利率保留。
- 試算未含 carry、交易成本與凸性，不寫入每日帳本，亦不自動分配到日、週、月、年。BBG 固定規模回放仍排除已關閉部位。

## 執行結果

下列檢查均為退出碼 0，合計 99 項相關後端測試及 132 項前端測試通過；修正後針對輸入檢查與帳本隔離重跑 32 項亦通過。

| 檢查 | 指令／動作 | 結果 |
| --- | --- | --- |
| 利率、BBG、人工損益與部位 API | `./run.sh python -m unittest tests.unit.backend.test_position_rate_pnl tests.unit.backend.test_position_bbg tests.unit.backend.test_position_pnl tests.unit.backend.test_trader_workspace.ManualApiTests` | 43 項通過 |
| 儲存與工作台投影 | `./run.sh python -m unittest tests.unit.backend.test_api_and_storage tests.unit.backend.test_trader_workspace.WorkspaceProjectionTests` | 56 項通過 |
| 最後輸入與帳本隔離確認 | `./run.sh python -m unittest tests.unit.backend.test_position_rate_pnl tests.unit.backend.test_position_bbg tests.unit.backend.test_trader_workspace.ManualApiTests` | 32 項通過 |
| 前端測試 | `./run.sh test:frontend` | 132 項通過 |
| 型別、靜態檢查與建置 | `./run.sh typecheck`、`./run.sh lint`、`./run.sh lint:python`、`./run.sh build` | 通過；建置保留既有大型 bundle 提示 |
| 格式與空白檢查 | `./run.sh format:check`、Black 檢查修改的 Python、`git diff --check` | 通過 |
| 損益操作 | `./run.sh python tests/e2e/test_position_pnl_browser.py` | 隔離資料庫；實際編輯、保存、重新載入利率與毛損益；三種狀態篩選、日週月年與組成、手機版通過 |
| 交易流程 | `./run.sh python tests/e2e/test_trading_workflow_browser.py` | 隔離資料庫；計畫／成交分離、轉入、來源定位、編輯、關閉與手機版通過 |
| 本機實際紀錄 | 保存使用者提供的成交與平倉利率，再 GET 讀回並核對原始資料 | 利率、閉倉狀態、DV01 試算正確；每日帳本未變更，其餘部位欄位未改動 |
| 本機實際畫面 | 桌面與 390px 手機視窗 | 顯示已保存利率、價差與原幣毛損益；預設全部；無頁面錯誤或整頁橫向溢出 |

## 限制

既有紀錄中的零利率無法證明原先輸入值，需使用者提供正確成交資料後修復。本次修復明確提供的利率，未推定平倉日期，未新增損益帳目。未重新進行 BBG 外部行情驗證；此次平倉試算使用明確成交／平倉利率與既有設定的整筆 DV01，不需新的市場行情。完整現金流、成本及日期歸屬仍須實際成交資料。

實際紀錄備份及畫面截圖保留於被忽略的本機目錄，未提交個人部位識別或金融資料。
