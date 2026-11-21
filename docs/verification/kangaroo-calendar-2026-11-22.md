# Kangaroo 事件 AUD 1W／1M Calendar Spread 回測：2026-11-22

## 範圍

依使用者指定的交易台規則（不是研究報告原文），在 FX Swap 流動性頁新增第八個分頁「Kangaroo 事件 Calendar」：

- 監控訊號：NIM <GO> 出現 A$1.5B 以上 Kangaroo 定價，且 AUD 1W 隱含利率 Z-Score 跌破 −1.5σ 時，建立 Long Calendar Spread（Buy/Sell 1W vs. Sell/Buy 1M）。
- 平倉：持有至交割日後 1～2 天（平均 T+4 營業日），Z-Score 收斂至 ±0.2σ 內即平倉。

## 實作契約

- 觸發窗：定價日到交割日之間第一個 Z ≤ −1.5 的營業日收盤進場；缺交割日時以定價日 T+3 營業日代替（可調）。同一時間只持有一組部位，重疊事件記為「持倉中略過」。
- 平倉：之後第一個 |Z| ≤ 0.2 的營業日；否則交割日後 2 個營業日；若會超過進場後 6 個日曆日（1W 腿到期），提前在最後一個不超過的營業日平倉。
- 1W 隱含利率 = AUD spot、`AUD1W Curncy` 遠期點與 `USOSFR1Z Curncy`（USD 1W SOFR OIS），AUD ACT/365F、USD ACT/360。Z 以前 60 個營業日計算、不含當日。Z 基準有三種：1W 隱含利率（預設，依使用者描述）、減 `ADSO1Z Curncy`（AONIA 1W OIS），以及 1W − 1M 隱含利率（1M 使用 `AUD1M`、`USOSFRA`）。
- 部位等同從 1W 到 1M 的遠期 AUD 放款，1W 隱含利率相對 1M 回升時獲利。損益 =（進場 1W 點 − 1M 點）−（平倉日曲線在剩餘 7−h 與 30−h 天的插值點差），以 spot、1W、1M 三點線性插值；spot 變動在兩腿互相抵銷。單位為每 1 AUD 的 pips，名目損益 = pips × 0.0001 × 名目本金（預設 A$100mn）。預設每筆來回成本 0.2 pips，另列成本前數字。
- 對照組：相同進出場規則，但不要求 Kangaroo 定價，每個 Z ≤ −1.5 的營業日都是候選事件。

## 資料

- Bloomberg 新增擷取 `AUD1W Curncy`、`USOSFR1Z Curncy`、`ADSO1Z Curncy`（2018-01～2026-11-20），與既有 spot、`AUD1M`、`USOSFRA` 一起存於 `data/aud_issuance_flow.sqlite3`。
- NIM 沒有 Bloomberg API 查詢方式，Kangaroo 交易須由使用者從 NIM 或 BSRCH 匯出 CSV 後上傳或以 `data:kangaroo-cal import` 匯入。匯入器依欄名辨識定價日、交割日、金額、發行人、幣別、國家，排除非 AUD 與澳洲發行人；金額接受 1.5B、1,500MM 或元，日期接受 ISO、mm/dd/yyyy（不合法時改讀 dd/mm/yyyy）與 dd-Mon-yyyy。**本次尚未取得 NIM 匯出，Kangaroo 條件組沒有實際結果。**

## 對照組結果（僅 Z 訊號，2018-04～2026-11）

| Z 基準 | 交易 | 勝率 | 成本前 pips | 淨 pips（0.2） | t 值（淨／成本前） | 平均持有 |
|---|---|---|---|---|---|---|
| 1W 隱含利率 | 89 | 33% | +8.72 | −9.08 | −1.84／+1.76 | 3.7 營業日 |
| 1W − AONIA 1W OIS | 87 | 36% | +13.01 | −4.39 | −0.90／+2.68 | 3.5 營業日 |
| 1W − 1M 隱含利率 | 76 | 51% | +16.06 | +0.86 | +0.18／+3.28 | 3.5 營業日 |

- 1W 隱含利率在低點後確有回升，但每筆成本前只有約 0.1～0.2 pips（A$100mn 約 US$1,000～2,100），與 0.2 pips 的來回成本相當。
- 預設 1W 利率 Z 會受 1M 同向變動抵銷：實測一筆 2019-10 的樣本中 1W 隱含利率上升 21bp，但 1M 上升更多，calendar 虧損 0.5 pips；因此加入與部位損益同一曲線段的 1W − 1M 基準，其成本前 t 值最高。
- 多數交易因 1W 腿到期前必須平倉而結束（55～79 筆），收斂平倉 10～21 筆，平均持有 3.5～3.7 營業日，與規則描述的 T+4 相近。

## 驗證

- `tests/unit/backend/test_aud_kangaroo_calendar.py` 7 個案例：金額與日期解析、NIM 樣式 CSV 只保留非澳洲 AUD 交易且缺欄位與交割早於定價會報錯、1W 利率上升時 calendar 獲利且曲線不變為零、CIP 公允點數反推利率、定價到交割窗內進場與 Z 收斂平倉及扣成本、1W 到期前平倉與持倉中略過及未觸發、參數範圍、匯入與 snapshot 往返（三種 Z 基準）。既有 AUD 發債 Flow 6 個測試仍通過。完整 `./run.sh test:backend` 658 個測試全數通過（在加入 1W − 1M 基準前執行；加入後新測試檔重跑通過）。
- `tests/unit/frontend/test_aud_kangaroo_calendar.ts` 3 個案例；前端 182 個測試、typecheck、lint、build 通過；本次檔案 oxfmt、ruff、black 通過。
- 以隔離資料庫啟動 API（8766）與 Vite（3000）：GET 回傳結果，`z_mode=level` 回 422，缺欄位 CSV 回 422；在隔離資料庫匯入 4 筆測試用樣本後，結果表、平倉原因與交易明細正常顯示，無橫向溢出；樣本隨隔離資料庫刪除，未寫入正式資料庫。

## 尚未完成

- 需要 NIM／BSRCH 的 Kangaroo 交易匯出（2018 年起，含定價日、交割日、金額、發行人），匯入後即可得到 Kangaroo 條件組結果並與對照組比較。
- 實際成交成本未驗證；0.2 pips 為預設假設，結果對成本高度敏感。
- 正式服務（8765）未重啟，新分頁須重啟後才會出現。
