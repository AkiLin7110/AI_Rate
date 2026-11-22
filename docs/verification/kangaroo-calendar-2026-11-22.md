# AUD 1W／1M Calendar Spread 回測（複製 FX Swap_AUD 策略一）：2026-11-22

## 範圍

使用者要求「Kangaroo 事件 Calendar」分頁的回測內容與交易台資料夾 `FX SWAP/FX Swap_AUD`（`AUD_FX_Swap_Backtest_Report.html`、`trades_strategy1.csv`、`backtest_summary.csv`）的策略一「1W/1M 日曆價差均值回歸」相同，並找出先前結果差距的原因。該資料夾沒有回測程式碼，規則由 `aud_historical_data.csv` 與 `trades_strategy1.csv` 反推，並逐筆核對。

## 反推出的規則（現為分頁預設）

- 每個平日一列，從 2024-01-01 起，假日沿用前值；SOFR 晚一天公布，最後一天沿用前值。
- 隱含利率 i(d) = ((F/S) × (1 + SOFR 隔夜 × d/360) − 1) × 365/d，F = S + 遠期點/10000；1W 與 1M 都用 SOFR 隔夜，d = 7、30；價差 =（i(7) − i(30)）× 100 bp。與報告樣本的誤差小於 1e-13。
- Z = 最近 20 列（含當日）價差的標準分數，樣本標準差。
- 收盤 Z ≤ −1.5 做 LONG、Z ≥ +1.5 做 SHORT，一次一組；出場後從下一列重新檢查。之後各列依序：Z 越過 ∓3 為 STOP，回到 ≥ −0.2（LONG）／≤ +0.2（SHORT）為 REVERT，滿 6 列為 TIME，最後一列強制平倉。
- 淨 bp = 方向 × 價差變動 − 0.8；損益 A$ = 淨 bp × 0.0001 × A$20M × 7/365。
- Sharpe = 每筆損益平均 ÷ 母體標準差 × √(252 ÷ 平均持有列數)（得 3.8314）；保證金年化報酬以本金 10% 計（0.21%）。

在原資料夾的資料上執行，55 筆交易的進出場日、方向、出場原因與損益（誤差 < 1e-6）全部相同；摘要 55 筆、勝率 70.9%、A$12,696、獲利因子 4.32、最大回撤 A$1,557、平均 4.5 列、Sharpe 3.83 與 `backtest_summary.csv` 一致。可用 `./run.sh data:kangaroo-cal compare "FX SWAP/FX Swap_AUD"` 重跑。報告 HTML 的「58 筆、A$12,249、Sharpe 3.93」與 `backtest_data.json` 相同，但與 CSV 的 55 筆不同，屬另一次執行的結果。

## 先前結果差距的原因

| 項目 | FX Swap_AUD 策略一 | 先前分頁版本 |
|---|---|---|
| 進場條件 | 只看 Z，**不需要 Kangaroo 交易**（NIM 條件只寫在執行手冊） | 必須在 A$1.5B 以上 Kangaroo 定價到交割之間 |
| 訊號 | 1W − 1M 價差的 Z，20 列 | 預設 1W 利率水準的 Z，60 列 |
| 方向 | 雙向（LONG 28、SHORT 27） | 只做 LONG |
| 隱含利率 | F/S、1W 與 1M 都用 SOFR 隔夜 | S/F、各天期 SOFR OIS |
| 出場 | REVERT −0.2／+0.2、TIME 6 列、STOP ±3 | \|Z\| ≤ 0.2、交割後 2 個營業日、6 個日曆日上限 |
| 損益 | 價差 bp 變動 × 7/365 × A$20M | 遠期點重估（pips）× A$100M |
| 成本 | 0.8 bp × 7/365 × A$20M ≈ 每筆 A$31（約 0.01 pips） | 每筆 0.2 pips（A$20M 約 A$600），約 20 倍 |
| 期間 | 2024-01～2026-11 | 2018～2026-11 |

影響最大的是前兩項與成本：不要求 Kangaroo 使交易從 9 筆變成 55 筆；成本相差約 20 倍，足以讓淨損益正負翻轉。

另外兩點需注意：

- AUD/USD 以 AUD 為基準貨幣，真正的 AUD 隱含利率應使用 S/F。F/S 公式算出的價差與實際 AUD 1W−1M 資金價差方向相反（2024-02-28：−10.83 bp 對 +10.73 bp），所以報告中的 LONG 實際上是在 AUD 1W 資金相對 1M 變貴時進場、賭它回落，與「Buy/Sell 1W vs. Sell/Buy 1M」標籤的方向相反。雙向策略的總損益不受影響，分頁沿用原公式以保持一致，並註明此點。
- 損益公式只計 1W 腿（× 7/365）。1M 利率同時變動時，實際部位價值為（Δi(7) × 7 − Δi(30) × 30）/365 × 本金，與 Δ價差 × 7/365 不同。

## 以工作台 Bloomberg 資料執行相同規則

工作台資料庫的 AUD spot、AUD1W、AUD1M 與原資料夾 755 天完全相同，只有 2026-11-20 不同（原資料為盤中值，工作台為收盤）；新增擷取的 `SOFRRATE Index` 719 天完全相同。

| 組別 | 交易（L／S） | 勝率 | 累積損益 | 最大回撤 | 獲利因子 | Sharpe |
|---|---|---|---|---|---|---|
| 原版規則 2024-01～2026-11 | 55（28／27） | 70.9% | +A$12,756 | A$1,557 | 4.33 | 3.85 |
| 加 Kangaroo 定價窗條件 | 13（7／6） | 84.6% | +A$2,344 | A$296 | 6.82 | 5.89 |
| 加 Kangaroo、只做 LONG（執行手冊） | 7 | 85.7% | +A$1,167 | A$296 | 4.95 | 4.61 |
| 原版規則 2018-04～2026-11 | 178（90／88） | 66.9% | +A$29,821 | A$5,009 | 2.02 | 1.84 |

- 與原資料夾只差最後一筆（盤中與收盤），A$12,756 對 A$12,696。
- Kangaroo 條件下樣本只剩 13 筆（只做 LONG 為 7 筆），勝率較高但不足以推論。
- 拉長到 2018 年後 Sharpe 降到 1.84、停損 19 筆，2024 年後的結果明顯好於長期。

## Kangaroo 交易資料

- NIM <GO> 畫面沒有 API 請求可查詢，改用相同分類欄位：取 `BACM0 Index`（AusBond Composite，910 檔）與 `BAFRN0 Index`（AusBond Credit FRN，292 檔）的 `INDX_MEMBERS`，讀 `IS_KANGAROO`、`CRNCY`、`AMT_ISSUED`、`ANNOUNCE_DT`、`FIRST_SETTLE_DT`，保留 IS_KANGAROO = Y 且 AUD 計價者共 441 筆（2016-06～2026-10），A$1.5B 以上 41 筆。
- 限制：只涵蓋目前仍在指數內的債券（已到期的較早交易缺漏），AMT_ISSUED 含之後的 tap；`AMT_OUTSTANDING` 無歷史、`INDX_MWEIGHT_HIST` 不適用、首發規模與增發日期欄位不存在。
- 仍可上傳 NIM／BSRCH 匯出的 CSV，並以「Kangaroo 交易來源」選擇。
- Bloomberg 通道：新增 `bloomberg_reference_worker.ps1` 與 `reference` 操作；實測 Parallels 客體指令約 4.3k 字元時會卡到逾時，上限改為 4,000，超過時自動縮小批次。

## 驗證

- `tests/unit/backend/test_aud_kangaroo_calendar.py` 10 個案例：價差公式重現原資料 2024-02-28 的 −10.830085208104201 bp 並確認 F/S 方向；平日列、假日沿用、起日前不沿用、SOFR 末日沿用與 20 列 Z；進出場順序（REVERT、STOP、TIME、末列平倉）、出場後下一列再進場、損益公式、方向與 Kangaroo 篩選；指標定義（勝率、獲利因子、最大回撤、Sharpe、保證金報酬）；參數檢查；snapshot 同時回傳原版與 Kangaroo 組；`compare_reference` 讀取原資料夾格式；以及既有的金額日期解析、CSV 匯入與 Bloomberg 擷取案例。
- 完整 `./run.sh test:backend` 663 個測試通過。
- `tests/unit/frontend/test_aud_kangaroo_calendar.ts` 3 個案例；前端 182 個測試、typecheck、lint、build 通過。
- 以隔離資料庫啟動 API 與 Vite：分頁顯示 55 筆、+A$12,756、Sharpe 3.85 與 Kangaroo 組 13 筆，交易明細與原資料夾相同；平倉 Z ≥ 進場 Z 回 422；無橫向溢出。

## 尚未完成

- 損益與成本沿用原資料夾的口徑（只計 1W 腿、每筆約 A$31 成本），尚未換成實際報價價差與兩腿重估；若要評估可交易性，需交易台提供 1W／1M 實際買賣價差。
- 正式服務（8765）未重啟，新版分頁須重啟後才會出現。
