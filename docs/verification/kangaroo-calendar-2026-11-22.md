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
- **Kangaroo 交易（Bloomberg）**：NIM <GO> 畫面沒有 API 請求可查詢，改用相同分類欄位。取 `BACM0 Index`（AusBond Composite，910 檔）與 `BAFRN0 Index`（AusBond Credit FRN，292 檔）的 `INDX_MEMBERS`，對 1,202 檔債券以 ReferenceDataRequest 讀 `IS_KANGAROO`、`CRNCY`、`AMT_ISSUED`、`ANNOUNCE_DT`、`FIRST_SETTLE_DT`、`SECURITY_DES`、`ISSUER`，保留 IS_KANGAROO = Y 且 AUD 計價者共 441 筆（2016-06～2026-10），以 ANNOUNCE_DT 為定價日、FIRST_SETTLE_DT 為交割日。逐年筆數：2016 10、2017 36、2018 25、2019 10、2020 9、2021 19、2022 25、2023 58、2024 74、2025 89、2026 86；達 A$1.5B 共 41 筆。
- 經 Bloomberg 測試：`AMT_OUTSTANDING` 沒有歷史序列，`INDX_MWEIGHT_HIST` 對此指數不適用，首發規模與增發日期欄位（ISSUE_AMT、REOPEN_DT 等十餘個候選）都不存在。因此有兩個限制：只涵蓋目前仍在指數內的債券（較早且已到期的交易缺漏，2019–2021 筆數明顯偏少），以及 AMT_ISSUED 含之後的 tap，規模門檻可能納入首發未達 A$1.5B 的債券。
- **Bloomberg 通道修正**：新增 `bloomberg_reference_worker.ps1` 與 `reference` 操作（Parallels 與原生 Windows `bdp`／`bds`）。實測 Parallels 客體指令約 4.3k 字元時 `prlctl exec` 不會啟動而一路等到逾時（約 3.8k 正常），原本 7,600 的檢查無法攔截；改為 4,000 並讓參考資料使用較小的獨立腳本，Kangaroo 擷取遇到超長時自動把批次減半。同一編碼請求偶爾會被固定拒絕，重試時改變證券與欄位順序。原生 Windows `bdp`／`bds` 路徑尚未在 Windows 實機驗證。
- 仍可上傳 NIM／BSRCH 匯出的 CSV（`data:kangaroo-cal import`）；回測可選全部、Bloomberg 或 CSV 來源。匯入器依欄名辨識定價日、交割日、金額、發行人、幣別、國家，排除非 AUD 與澳洲發行人；金額接受 1.5B、1,500MM 或元，日期接受 ISO、mm/dd/yyyy（不合法時改讀 dd/mm/yyyy）與 dd-Mon-yyyy。

## 對照組結果（僅 Z 訊號，2018-04～2026-11）

| Z 基準 | 交易 | 勝率 | 成本前 pips | 淨 pips（0.2） | t 值（淨／成本前） | 平均持有 |
|---|---|---|---|---|---|---|
| 1W 隱含利率 | 89 | 33% | +8.72 | −9.08 | −1.84／+1.76 | 3.7 營業日 |
| 1W − AONIA 1W OIS | 87 | 36% | +13.01 | −4.39 | −0.90／+2.68 | 3.5 營業日 |
| 1W − 1M 隱含利率 | 76 | 51% | +16.06 | +0.86 | +0.18／+3.28 | 3.5 營業日 |

- 1W 隱含利率在低點後確有回升，但每筆成本前只有約 0.1～0.2 pips（A$100mn 約 US$1,000～2,100），與 0.2 pips 的來回成本相當。
- 預設 1W 利率 Z 會受 1M 同向變動抵銷：實測一筆 2019-10 的樣本中 1W 隱含利率上升 21bp，但 1M 上升更多，calendar 虧損 0.5 pips；因此加入與部位損益同一曲線段的 1W − 1M 基準，其成本前 t 值最高。
- 多數交易因 1W 腿到期前必須平倉而結束（55～79 筆），收斂平倉 10～21 筆，平均持有 3.5～3.7 營業日，與規則描述的 T+4 相近。

## Kangaroo 條件組結果（Bloomberg 交易，A$1.5B 以上 41 筆）

| Z 基準 | 交易 | 勝率 | 成本前 pips | 淨 pips（0.2） | t 值（淨） | 對照組每筆成本前 |
|---|---|---|---|---|---|---|
| 1W 隱含利率（規格） | 9 | 22% | +0.16 | −1.64 | −2.55 | +0.098 |
| 1W − AONIA 1W OIS | 9 | 44% | +1.22 | −0.58 | −0.75 | +0.150 |
| 1W − 1M 隱含利率 | 9 | 56% | +2.40 | +0.60 | +0.97 | +0.211 |

- 41 筆中 26～29 筆在定價到交割之間沒有出現 Z ≤ −1.5，3～6 筆因已有部位略過；只有 9 筆成交，樣本太小。
- 規格的 1W 利率 Z：Kangaroo 條件下每筆成本前約 +0.02 pips，低於對照組 +0.10，事件條件沒有額外效果。
- 1W − 1M 基準：9 筆成本前全部獲利（每筆 +0.27 pips、t 3.87），略高於對照組 +0.21，但扣 0.2 pips 後只剩每筆 +0.07。門檻降為 A$1B 時 16 筆、淨 +1.95 pips、t 1.50。
- 結論：Kangaroo 事件後 1W 對 1M 的回升存在，但幅度與一般 Z 低點相近，且接近來回成本；是否可交易取決於實際 1W／1M 報價價差。

## 驗證

- 加入 Bloomberg 擷取後：`test_aud_kangaroo_calendar` 新增擷取案例（IS_KANGAROO 與幣別篩選、批次減半、重排重試、重複擷取只取代 Bloomberg 列、交易來源與逐年統計），`test_bloomberg_bridge` 新增參考資料腳本與 4,000 字元上限案例；完整 `./run.sh test:backend` 661 個測試通過，前端 182 個通過；以隔離 API 與 Vite 確認 441 筆、逐年表、結果與交易明細顯示正常，refresh 缺 confirm 回 422。
- `tests/unit/backend/test_aud_kangaroo_calendar.py` 7 個案例：金額與日期解析、NIM 樣式 CSV 只保留非澳洲 AUD 交易且缺欄位與交割早於定價會報錯、1W 利率上升時 calendar 獲利且曲線不變為零、CIP 公允點數反推利率、定價到交割窗內進場與 Z 收斂平倉及扣成本、1W 到期前平倉與持倉中略過及未觸發、參數範圍、匯入與 snapshot 往返（三種 Z 基準）。既有 AUD 發債 Flow 6 個測試仍通過。完整 `./run.sh test:backend` 658 個測試全數通過（在加入 1W − 1M 基準前執行；加入後新測試檔重跑通過）。
- `tests/unit/frontend/test_aud_kangaroo_calendar.ts` 3 個案例；前端 182 個測試、typecheck、lint、build 通過；本次檔案 oxfmt、ruff、black 通過。
- 以隔離資料庫啟動 API（8766）與 Vite（3000）：GET 回傳結果，`z_mode=level` 回 422，缺欄位 CSV 回 422；在隔離資料庫匯入 4 筆測試用樣本後，結果表、平倉原因與交易明細正常顯示，無橫向溢出；樣本隨隔離資料庫刪除，未寫入正式資料庫。

## 尚未完成

- 若要補齊已到期交易與 tap 日期，需 NIM／BSRCH 匯出 CSV（或在 BSRCH 存檔搜尋後改由 API 的 //blp/exrsvc 讀取，已確認此服務可連線）。
- 實際成交成本未驗證；0.2 pips 為預設假設，結果對成本高度敏感。
- 正式服務（8765）未重啟，新分頁須重啟後才會出現。
