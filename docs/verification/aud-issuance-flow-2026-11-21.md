# AUD 發債 Flow 因子（報告 4.2）回測：2026-11-21

## 範圍

採用《FX Swap 流動性研究｜五大美元貨幣對整合報告》4.2「Offshore USD Funding 與 Kangaroo 相反 flow」（p.6），以官方 BIS 債券統計與 Bloomberg 行情建立因子並回測。FX Swap 流動性頁新增第七個分頁「AUD 發債 Flow 回測」，原文與 4.1 兩列因素照錄並附頁碼與 R7–R9。

## 資料來源

- **BIS 債券統計**（`WS_DEBT_SEC2_PUB`，季資料，USD 百萬，2015-Q1 起，最新 2026-Q2）：
  - 銀行離岸發行：`Q.AU.3P.E.1.C.A.F.TO1.A.A.A.A.A.C`（澳洲居民民營銀行、國際市場、外幣、總發行）；另存淨發行與 USD 總發行。
  - Kangaroo 代理：`Q.3P.3P.1.1.C.A.A.AUD.A.A.A.A.A.C`（非澳洲居民、國際市場、AUD、總發行）；另存淨發行。BIS 的國際市場 AUD 發行含 Kangaroo 與境外 AUD 債，故標示為「代理」。
- **Bloomberg**（PX_LAST，2018-01-02 至 2026-11-20，經 Parallels 取得）：`AUD Curncy`、`AUD{1M,3M,6M,12M} Curncy`、`USOSFR{A,C,F,1} Curncy`、`ADSO{A,C,F,1} Curncy`、`ADBB3M Index`，以及 LIBOR 時期 CCS basis `ADBS1`、`ADBS5 Curncy`（至 2022-07-26）。
- **RBA 統計表**：`rba.gov.au` 的 CSV 對自動下載回應 403，本次未使用。

## 計算契約

- Net flow = 銀行離岸總發行 − Kangaroo 代理總發行；z = 本季 Net flow 相對前 N 季（預設 8）的標準分數，只用當時已有的季度。
- 季末後預設 120 天才視為已公布（2026-Q2 於 11 月已可取得，Q3 尚未公布），訊號在該日之後第一個有行情的日期進場，持有到下一季公布日。
- Basis = FX-implied AUD funding − AONIA OIS，與前端 `fx-liquidity-math.ts` 同一單利慣例（USD ACT/360、AUD ACT/365F、1 pip = 0.0001，天數 30／90／180／365）；報告 p.9 的 AUD/USD 教學案例在公允點數 −7.05 時 basis 為 0。
- z ≥ 門檻做多 basis、z ≤ −門檻做空，損益 = 方向 × basis 變動 − 每筆成本（預設 0.5bp），不含 carry 與 roll-down。
- 「同期相關」= 當季 Net flow 與當季 basis 變動的相關，使用當時尚未公布的資料，只用來檢驗 4.2 方向；「預測 IC」= 已公布 z 與下一持有期 basis 變動的相關。

## 結果（預設參數）

| 天期 | 期間 | 交易 | 勝率 | 累計 bp | t 值 | 預測 IC (n) | 同期相關 (n) |
|---|---|---|---|---|---|---|---|
| CCS 5Y（LIBOR） | 2018-01～2022-07 | 8 | 25% | −24.0 | −2.17 | −0.40 (18) | +0.31 (17) |
| CCS 1Y（LIBOR） | 2018-01～2022-07 | 8 | 13% | −32.2 | −2.30 | −0.31 (18) | +0.59 (17) |
| FX-implied 1Y | 2018-01～2026-11 | 17 | 35% | −38.5 | −0.88 | −0.10 (36) | +0.08 (33) |
| FX-implied 6M | 2018-01～2026-11 | 17 | 29% | −21.5 | −0.49 | −0.02 (36) | +0.17 (33) |
| FX-implied 3M | 2018-01～2026-11 | 17 | 41% | −8.4 | −0.17 | +0.08 (36) | +0.19 (33) |
| FX-implied 1M | 2018-01～2026-11 | 17 | 47% | +15.9 | +0.27 | +0.16 (36) | −0.04 (33) |

- 同期相關在長天期 CCS 最高（1Y +0.59、5Y +0.31），短天期接近零，與 4.2「發債 flow 首先更貼近長天期 CCS 的 basis」方向一致。
- 依公布時點交易則不成立：長天期的預測 IC 為負，順向策略虧損；把延遲設為 0（含未來資訊，不可交易）時各天期轉為小幅正值。表示發行壓力在當季已反映，BIS 公布時 basis 傾向回落。樣本僅 7–18 季，不足以據此建立反向策略。
- 敏感度：門檻 0.5 或視窗 12 季時，短天期結果在 ±70bp 內來回，t 值都未超過 1，沒有穩定優勢。

## 驗證

- 新增 `tests/unit/backend/test_aud_issuance_flow.py` 6 個案例：BIS 解析只接受指定序列與 USD 百萬、教學案例 basis 為零且方向正確、z 不使用未來季度與公布延遲、回測進出場與成本、參數範圍、擷取與 snapshot 往返（含單一 ticker 失敗）。
- 新增 `tests/unit/frontend/test_aud_issuance_flow.ts` 3 個案例：4.2 原文與頁碼、訊號門檻、FX 流動性頁列出新分頁。`test:frontend` 179 個測試全數通過；typecheck、lint、build 通過；本次檔案的 oxfmt、ruff、black 通過。
- `./run.sh test:backend` 650 個測試只有 `test_broker_adapters` 1 個失敗，原因是工作目錄中尚未提交的 SC 爬蟲多註冊了 `sc`，與本次無關。
- 以隔離資料庫啟動 API（8766）與 Vite（3000）實測：GET 回傳完整 snapshot，`window=99` 回 422，refresh 未帶 `confirm=true` 回 422；瀏覽器中分頁、兩張圖、結果表、因子明細與交易明細正常。375px 下本分頁沒有超出寬度的元素（圖表容器裁切 Recharts 隱藏 tooltip）。

## 尚未完成

- SOFR 時期的 AUD/USD CCS basis ticker 尚未找到（`ADBSS*`、`ADBSO*` 等候選不存在或無資料），長天期回測只涵蓋 2018-01～2022-07；找到正確 ticker 後加入 `BBG_SERIES` 與 `CCS_TENORS` 即可。
- RBA D4／F1／A1 需要手動下載；若要改用 RBA Kangaroo 發行或 ES balances，需另加匯入器。
- 正式服務（8765）未重啟，新分頁與 API 須重啟後才會出現。
