# 每日監控 · 情境診斷：Bloomberg 與官方資料串接（2026-11-23）

## 範圍

FX Swap 流動性頁的「每日監控 · 情境診斷」分頁原本只有報告 p.10–11 的清單與情境文字，多數項目標示「尚未擷取」。本次新增 `backend/market/fx_liquidity_monitor.py`，擷取 Bloomberg 行情與政府／央行官方資料（操作、發債、購債），存於 `data/fx_liquidity_monitor.sqlite3`，並在分頁中：

- 每日共通監控的狀態改由最新擷取顯示（O/N–3M points、OIS、Local Funding Basis、SOFR−IORB、本幣隔夜與期限利差）。
- 每個情境展開後，列出其「如何驗證」對應的串接指標（最新值、Δ1／5／20 日、1 年 z、日期、來源），並註明沒有自動來源的驗證項目。
- 新增「資料串接 · 指標總表」與「政府與央行操作 · 發債 · 購債」兩個區塊。

情境與清單文字仍為報告原文；串接指標與缺口說明是工作台的資料對照，不是報告內容，也不產生交易建議。

## 資料來源（2026-11-23 實測）

| 來源 | 端點 | 內容 | 結果 |
|---|---|---|---|
| Bloomberg（Parallels） | PX_LAST 歷史，近 400 天 | 64 檔：五幣對 Spot、O/N、T/N、1M、3M points；SOFR、TGCR、EFFR、FDTR、SOFR 量、SOFR OIS 1W/1M/3M；€STR、EUORDEPO、€STR OIS、Euribor 3M；SONIA、Bank Rate、SONIA OIS、GBP O/N 存款；RBACOR、RBACTRD、AONIA OIS、BBSW 1M/3M；NZOCRS、NDDR1T、NZD OIS、BKBM 1M/3M；SIBCSORA、SORA 1M/3M 複利、SORA OIS 1M/3M | 64／64 成功 |
| 紐約聯準銀行 | `markets.newyorkfed.org/api` | SOFR（含成交量）、TGCR、EFFR、ON RRP、SRF、國債公開市場買賣、SOMA | 全部成功 |
| FRED | `fredgraph.csv` | IORB、WRESBAL（準備金）、WTREGEN（TGA） | 成功（只接受預設 client User-Agent） |
| TreasuryDirect | `TA_WS/securities` | 近 120 天標售結果、即將標售 | 成功（標售日取 `competitiveAuctionCloseDate`） |
| ECB Data Portal | `data-api.ecb.europa.eu` | €STR、DFR（全部變動日）、存款機制、往來帳戶、MRO、LTRO、貨幣政策持有證券 | 全部成功（週資料以 ISO 週五為日期） |
| BoE 統計資料庫 | IADB CSV | SONIA、Bank Rate | 成功（拒絕預設 client User-Agent） |
| RBA、RBNZ | 統計 CSV／XLSX | OMO、ES balances、settlement cash | HTTP 403，以 Bloomberg 替代 |
| MAS | eservices API | SORA、MMO | 維護頁面，以 Bloomberg 替代 |
| UK DMO、AOFM | 資料頁 | Gilt／ACGB 標售 | 機器人驗證或無回應，未取得 |

US Treasury Fiscal Data 的 `auctions_query` 最新只到 2026-10-30 且結果欄為空，因此改用 TreasuryDirect。Bloomberg 沒有 1W SORA OIS、GBP／EUR GC repo 指數與 RBA ES balances、RBNZ settlement cash 的可用代碼（`USRGCGC ICUS`、`GCTRRATE`、`BGCRRATE`、`SORA Index`、`SDSOA1Z` 等回應 Unknown Security）。

## 計算契約

- Local Funding Basis = FX-implied 本幣融資 − 本幣 OIS（bp），與前端 `fx-liquidity-math.ts` 同一單利慣例：USD ACT/360、EUR ACT/360、其他 ACT/365F，1 pip = 0.0001；USD/SGD 以 F/S 換算。報告 p.9 的 EUR/USD（+54.73）與 USD/SGD（−65.24）教學案例在單元測試中還原 2% 本幣利率。
- 利差：SOFR／TGCR − IORB、本幣隔夜 − 政策利率、本幣隔夜 − SOFR、USD − 本幣 OIS（1W/1M/3M）、Euribor／BBSW／BKBM 3M − 本幣 OIS 3M。政策利率與 IORB 依生效日向後延用。
- Δ 為與前 1／5／20 筆觀測之差；1 年 z 以近 365 天觀測（至少 20 筆）計算。
- 單一來源或單一代碼失敗只寫入擷取紀錄，不中斷其他來源；畫面列出「未取得」。

## 結果（2026-11-20 收盤附近）

| 指標 | 最新 | Δ1日 | 1 年 z |
|---|---|---|---|
| SOFR − IORB | +1.0 bp | +1.0 | 0.27 |
| ON RRP 承作量 | $0.40 bn | −0.004 | −0.32 |
| 準備金（2026-11-18） | $2,980 bn | +19.1 | −0.11 |
| €STR − DFR | −5.9 bp | −0.1 | 1.69 |
| APP／PEPP 持有證券（2026-11-13） | €3,273 bn | −3.6 | −1.55 |
| EUR Local Funding Basis 1M／3M | +3.2／−7.2 bp | −0.4／−1.5 | 0.99／−1.13 |
| GBP Local Funding Basis 1M／3M | +1.4／+2.1 bp | −0.1／−1.1 | 0.01／−0.47 |
| AUD Local Funding Basis 1M／3M | +2.0／+1.4 bp | +1.0／+0.5 | −0.05／−0.55 |
| NZD Local Funding Basis 1M／3M | −3.0／−5.2 bp | +0.7／−0.4 | −0.71／−1.85 |
| SGD Local Funding Basis 1M／3M | +19.6／+10.3 bp | +4.1／−0.9 | 1.76／1.77 |
| BBSW 3M − AONIA OIS 3M | +5.3 bp | +0.6 | −0.45 |
| BKBM 3M − NZD OIS 3M | +26.5 bp | −0.4 | 1.03 |

另取得 Fed 國債買賣 20 筆（最新 2026-11-18 Outright Bill Purchase 承作 $1.76bn）、美國國債標售結果 30 筆與即將標售 14 筆。

## 驗證

- 後端 `tests/unit/backend/test_fx_liquidity_monitor.py` 14 項：各官方解析器（含錯誤序列、空值、非結果狀態）、CIP 還原、政策利率延用、Δ／z、指標組合、單一來源失敗不中斷與快照內容。
- 前端 `tests/unit/frontend/test_fx_liquidity_monitor.ts` 6 項：單位格式、報告 10 個情境都有串接指標、清單狀態與退回文字、指標表、官方操作區塊與更新按鈕。
- `./run.sh verify`：lint、型別檢查、前端 190 項、建置與格式檢查通過。
- 後端完整測試 678 項中 677 項通過；`test_home_crawlers` 的 `test_full_feed_pages_validate_and_checkpoint_original_pdfs` 失敗，該測試的報告日期固定為 2026-10-23，今天已超出爬蟲的日期範圍，與本次修改無關。
