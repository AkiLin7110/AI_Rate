# 央行因子與 FX Swap 交易機會檢查（2026-11-30）

資料截止 2026-11-26；研究計算日期 2026-11-30，續作驗證日期 2026-12-02。

2026-12-03更新：[SGD 1W 曲線已補足並完成獨立 MCB 診斷](fx-swap-sgd-curve-2026-12-03.md)。下方維持本輪原始快照，SGD 原「缺曲線」狀態由新報告補充；兩方向訓練淨利皆負，仍未通過交易資格。

本輪預先固定 8 組規則，7 組完成貨幣模型回測，SGD 因缺合格 1W 曲線未模擬。**目前沒有一組通過全部模型交易篩選門檻。** EUR 的部分正收益不足以證明因子增加交易優勢；AUD、NZD 未跨期穩定，GBP 事件過少。本結論只涵蓋這 8 組規則。

新增因子結果獨立保存；既有策略 Dashboard、原始事件研究與原逐筆回測沒有被這批結果取代。這批規則仍屬事後探索，2024–2025 及 2026 資料以前已看過，不能稱為乾淨樣本外。

## 已補入與仍缺少的變數

| 幣別／共同因子 | 已補入資料、範圍 | 在本輪的用途與限制 |
| --- | --- | --- |
| USD 共同融資 | Fed 週平均準備金 365 筆；NYFed 隔夜逆回購 1,723 日；SOFR−EFFR | 準備金及 ON RRP 分開；SOFR−EFFR 以次一美國銀行日作可得日，不讀當日尚未發布 fixing |
| EUR | ECB current accounts 與 deposit facility 各 364 週；兩者相加的準備金代理；每日 excess liquidity 791 筆 | 週代理涵蓋 2019-12 起，可建訓練期變數，但包含最低準備金，不能稱 excess liquidity。每日真實 EXLIQ 僅自 2024-09-27，不能補回 2020–2023 訓練期；未拿它擬合門檻 |
| GBP | SONIA−Bank Rate；213 次 BoE STR 配售量；既有 120 筆 APF 銷售與交割現金流 | SONIA 壓力作固定交易訊號；STR 配售及 APF 作背景。STR 配售量不等於市場 GC repo rate；實際 LDI／避險流仍缺 |
| AUD | 既有 231 筆部分 Kangaroo 名單事件，下一銀行日脈衝 | 依使用者授權假設發債日收盤已知；不把存量當單次發行量。完整淨 offshore／Kangaroo 發行與 super 實際避險流仍缺；RBA 下載回應 403，2026 ABS 單期調查也不回填為逐日歷史 |
| NZD | D12 settlement cash 日序列、D10 月度 FX／basis swaps 淨額 | 五銀行日已可得現金增幅及 D10 新發布訊號；D12 雙向 gross swaps 不當淨注入。D10 是月度會計流，不是淨 offshore minus Kauri 或逐日新交易方向。補抓相關 RBNZ 發行／融資檔仍遇 403 |
| SGD | MCB 規則日曆、既有 1,808 筆 MAS bills 拍賣／發行／到期及限定工具現金流 | MCB 為規則推導，非逐期核實歷史；票券金額僅特定工具代理。Bloomberg 補抓 1W 曲線在傳輸層失敗，不能推論 ticker 不存在，亦不以 1M 冒充 |

可得日採固定保守規則：ECB 週資料以該週週五加 3 個 TARGET 銀行日、每日 EXLIQ 加 2 個 TARGET 銀行日；Fed 週資料加 3 個美國銀行日；ON RRP 加 1 個美國銀行日；BoE STR 加 1 個英國銀行日、SONIA 加 3 個英國銀行日。NZD 沿用原核實輸出的 `conservative_available_at`。這些是研究時序代理，沒有把它們標成歷史發布時間已核實。

官方來源：[ECB ILM 資料](https://data.ecb.europa.eu/data/datasets/ILM)、[Fed H.4.1](https://www.federalreserve.gov/releases/h41/)、[NYFed 操作資料](https://markets.newyorkfed.org/)、[BoE 操作結果](https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data)、[RBNZ D12](https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities)、[RBNZ D10](https://www.rbnz.govt.nz/statistics/series/reserve-bank/influences-on-settlement-cash)、[MAS bills](https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx)。原檔、失敗下載回條及 SHA256 保存在本機 evidence 目錄。

## 進出場規則

只用 2020–2023 資料決定門檻和方向。每組相同訓練進場日比較近端兩個方向，要求至少 8 筆共同完整交易，較高平均淨損益者才可固定方向；若訓練平均仍非正，不能通過。訓練缺資料不另挑有利方向。本輪 7 組的訓練結果均選擇 +1：**近端買本幣／付 USD，遠端賣本幣／收 USD**；方向是訓練結果，沒有把央行操作直接視為相同方向的訂單。

各組以 1W FX swap 進場，持有 5 個兩幣共同銀行日，重估原 Far；若原 Far 先到，依既有交易帳進行續作。一組只保留一個未平部位，持有期間的新訊號略過；不在同一平倉日再開新倉。進場前已確定的第 5 日若越過分段終點，事先剔除，不依事後損益選樣。

| 規則 | 訊號 | 訓練門檻／數量 |
| --- | --- | --- |
| EUR_ordinary | EUR普通月底基準 | 無需門檻；訓練共同交易 32 |
| EUR_USD_stress | EUR普通月底＋已可得美元現金壓力高於訓練中位數 | -3；訓練共同交易 12 |
| EUR_relative_liquidity | EUR普通月底＋美歐準備金代理20銀行日相對增幅高於訓練中位數 | -0.0007933861；訓練共同交易 14 |
| GBP_SONIA_stress | 已可得SONIA−Bank Rate首次高於訓練75分位 | -4.92；訓練共同交易 8 |
| AUD_issue | 部分Kangaroo名單發債日收盤已知假設，下一銀行日 | 無需門檻；訓練共同交易 53 |
| NZD_cash_increase | 已可得settlement cash五銀行日正增幅首次高於訓練75分位 | 0.053425014；訓練共同交易 74 |
| NZD_D10_release | 已可得D10月度淨額高於訓練中位數的新發布期 | -5.3328295；訓練共同交易 23 |
| SGD_MCB | MCB維持期末兩日；缺合格1W曲線時禁止模擬交易 | 無需門檻；訓練共同交易 未模擬 |

月底訊號限 1W 原 Near／Far **首次跨普通月底**的窗口，排除季底、年底；額外因子必須在第一天即符合，不能等看到後續走勢再延後進場。SONIA 及 NZD cash 用「首次從門檻以下跨到以上」；缺上一個可得值不觸發。D10 只在新的可得發布期觸發，不把每天重複的月資料視為新事件。

EUR 相對流動性為 `Δ20bank log(美國準備金) − Δ20bank log(歐元準備金代理)`，不把 USD 金額直接減 EUR 金額。NZD 現金門檻 0.053425 為 log 增幅，約相當於 5.49%；美元現金壓力門檻 −3bp、SONIA 門檻 −4.92bp，所謂「高於門檻」是相對訓練分位數，並非一定已轉正。

## 回測損益與期間

每筆 USD 等值 100 萬；每個策略／情境分別用 USD 1,000 萬研究資本。2020-01-01–2023-12-31 為訓練；2024-01-01–2025-12-31 為探索檢查；2026-01-01–2026-11-26 為已看過資料的後段診斷，各段獨立由研究資本起算。不同策略績效不能直接相加當成投資組合。

沿用已授權的 bid／ask 全額成交假設，帳內依固定原 Near／Far、兩幣現金帳與實際日曆天數計算融資、續作及同日剩餘期限 closeout。淨損益＝同一交易的 mid 毛損益減 swap points 價差拖累，不將 basis bp 當美元收入，也不重複扣已在現金流內的資金／roll。Spot 額外價差、手續費、實際抵押品、IM 與資本內部計價仍排除。

模型現金／OIS 仍採同日短端平坦曲線代理，既有引擎缺當日 1W 時的同日較長天期代理依原規格保留，並非已核實的完整 CSA 折現與融資曲線。交割日優先使用凍結的 Bloomberg reference date recalculation，否則使用 QuantLib 聯合日曆；重算日期不冒稱當年的成交確認。

表中金額為 **USD**，MDD 為負向百分比，Sharpe 為全期每日 NAV（包含空倉日）的零基準 252 年化值，空置資本不計息；不是扣無風險利率的基金 Sharpe。小幅 MDD 與大額研究資本相關，不能用它推論可投入更大部位。

| 規則 | 期間 | 累計淨損益 USD | MDD % | 交易次數 | 日 NAV Sharpe | FDR q |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| EUR_ordinary | 2024–2025 | 43.79 | -0.000352 | 16 | 0.53 | 0.816 |
| EUR_ordinary | 2026 至 11/26 | 24.49 | -0.000145 | 7 | 0.78 | 0.684 |
| EUR_USD_stress | 2024–2025 | 44.94 | -0.000184 | 12 | 0.61 | 0.684 |
| EUR_USD_stress | 2026 至 11/26 | 21.75 | -0.000145 | 6 | 0.75 | 0.684 |
| EUR_relative_liquidity | 2024–2025 | 8.92 | -0.000400 | 8 | 0.14 | 1.000 |
| EUR_relative_liquidity | 2026 至 11/26 | 23.99 | -0.000145 | 5 | 0.79 | 0.684 |
| GBP_SONIA_stress | 2024–2025 | -7.54 | -0.000135 | 1 | -0.43 | 1.000 |
| GBP_SONIA_stress | 2026 至 11/26 | 0.00 | 0.000000 | 0 | — | 1.000 |
| AUD_issue | 2024–2025 | -466.86 | -0.005989 | 44 | -1.55 | 1.000 |
| AUD_issue | 2026 至 11/26 | 54.00 | -0.000877 | 18 | 0.50 | 0.816 |
| NZD_cash_increase | 2024–2025 | -270.62 | -0.004512 | 41 | -0.57 | 1.000 |
| NZD_cash_increase | 2026 至 11/26 | -534.52 | -0.005669 | 18 | -2.63 | 1.000 |
| NZD_D10_release | 2024–2025 | -66.97 | -0.001358 | 13 | -0.40 | 1.000 |
| NZD_D10_release | 2026 至 11/26 | -229.62 | -0.002746 | 7 | -2.30 | 1.000 |

SGD 未計交易，損益為「不可估」，不填 0。GBP 2026 的 0 是符合規則後沒有觸發交易；它的 Sharpe 因零波動為空值。

## 穩健性與交易解讀

固定原規則、門檻與方向，測價差 1／2／3 倍 × cash→spot stub basis 0／−25／+25bp，共 9 情境；stub 是短現金段敏感度，不是把整條曲線平移。7 組 × 2 期間 × 9 情境＝126 組模擬，不是 126 個獨立策略。基準情境共 196 次交易；含訓練兩方向與重複壓力情境的 2,196 筆模型紀錄不當成獨立事件數。

對基準淨損益使用共同銀行日期 NAV 差額、20 日期區塊、999 次固定 seed 聯合 bootstrap；保留空倉零損益，但不把缺價或外國假日強填 0。共同日期間可能涵蓋多個日曆日，檢定名稱中的日均值指共同銀行日期區間，個別策略 Sharpe 則用該策略的完整銀行日日曆。使用中心化虛無假設計正平均損益單尾 p；95% 區間由未中心化重抽樣得到。兩期間 14 組基準檢定加 EUR 兩種篩選相對基準的 4 組配對增益檢定，合計 18 組統一做 BH FDR；9 種壓力情境不拿來挑最好績效。

模型交易通過需：正訓練淨利、兩段均至少 8 筆完整交易、正淨利、bootstrap 區間下限為正且 FDR q≤0.05、所有固定成本情境都正利；EUR 篩選還要證明相對原基準有增益。AUD 即使數值通過，部分存續發行宇宙仍不得升級為完整發行策略。這是本輪研究門檻，不是獲利保證或因果檢定。

| 規則 | 目前解讀 |
| --- | --- |
| EUR 普通月底 | 兩段淨利 +43.79／+24.49，但全成本壓力不穩定、區間含零，2026 僅 7 筆；保留觀察，未通過 |
| EUR＋美元現金壓力 | 兩段 +44.94／+21.75；相對基準的增益 FDR q=1，不能宣稱加因子提高勝算 |
| EUR＋相對流動性 | 兩段 +8.92／+23.99；增益未通過，代理定義與資料頻率也有限制 |
| GBP SONIA | 訓練 8 筆、2024–2025 僅 1 筆、2026 零筆；不足以評估可持續交易效果 |
| AUD 發債 | 2024–2025 −466.86，2026 +54.00；方向／收益不穩定且宇宙不完整，不能據後段正利認定機會 |
| NZD 現金增加 | 毛利可被價差吃掉；2024–2025 淨利 −270.62、2026 −534.52，本規則不支持交易 |
| NZD D10 發布 | 兩段淨利 −66.97／−229.62；月度會計變數未帶來可交易優勢 |
| SGD MCB | 缺 1W 曲線，維持未模擬；無法用 1M 替代後聲稱相同規則成立 |

EUR 美元壓力篩選相對基準的淨利差是 +1.15／−2.73 美元；相對流動性篩選則是 −34.87／−0.50 美元。這些是配對策略帳的收益差，不是因果效果。看到 AUD／NZD 虧損後反向交易，會引入新的事後選擇；本輪沒有用它製造新的贏家。

## 三層狀態與後續證據

| 層級 | 本輪狀態 | 證據與仍缺項 |
| --- | --- | --- |
| 資料已核實 | 原檔／單位／公式／可得日規則及完整性檢查通過；歷史 point-in-time 尚未通過 | 已保留原檔與雜湊，Fed/FRED 準備金交叉比對；目前 vintage 及保守發布日規則，無歷史修訂版本或逐筆時間戳。實際交割日與 CSA 仍為模型／條款假設 |
| 扣成本交易成立 | 本輪 0／8 通過全部模型交易門檻；實際成交未核實 | 完成 funded 現金帳與價差估算；即使正收益也需先過統計及成本門檻，且尚缺實際融資、CSA、成交確認與額外費用 |
| 因果解釋成立 | 未通過 | 現金變動可能是央行回應市場，發債也未必對應固定換匯方向。尚需有方向的實際操作／避險、可信可得時間、共同美元與利率等控制，以及具識別力的對照／事件設計 |

後續最有價值的資料工作是補完整歷史發行宇宙、實際避險方向和 SGD 合格 1W 曲線，以及真正的歷史發布版本。下一階段須在尚未看過的新期間保持本輪規則，或另行預先登記新假說；本輪資料無法提供已核實的即時交易訊號。

## 重現、明細及驗證

```sh
./run.sh python -m scripts.research.build_fx_swap_factor_inputs
./run.sh python -m scripts.research.backtest_fx_swap_factors
./run.sh python -m scripts.research.audit_fx_swap_factors
./run.sh python -m unittest tests.unit.backend.test_fx_swap_factors tests.unit.backend.test_fx_swap_factor_inputs -v
./run.sh verify
```

標準化命令讀取已保存的官方原檔，不會重新下載；SONIA 原始檔沿用前一輪已保存的官方回應。需保留本機 `.runtime/logs/fx-factor-opportunities/evidence/`、`.runtime/logs/fx-trigger-analysis/evidence/boe-sonia-bankrate.json` 與 `.runtime/workspace/docs/research/fx-swap-five-pairs/` 凍結輸入。全套授權行情／原檔不提交 Git；只有程式、測試及此摘要提交。

完整輸出在 `.runtime/logs/fx-factor-opportunities/results/`：`results.json`、`factors.csv`、`training.csv`、`summary.csv`、`trades.csv`、`daily.csv`、`monthly.csv`、`contracts.csv`、`ledger.csv`、`gaps.csv`、`skipped.csv`、`bootstrap.csv`。每日 CSV 同時有淨／毛 NAV 與每日差額；每月 CSV 由逐日差額合併，不把跨月未平倉清零。兩段獨立起算，不假裝成已組合的連續投資績效。

原研究 `report.json` SHA256 維持 `74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`；舊 Dashboard 依賴及回測明細雜湊核對仍有效。本輪重跑的 11 份 CSV 雜湊逐一一致，訓練、交易摘要、檢定、候選與輸入／程式雜湊均一致，執行時間戳分開。

新增 23 項測試涵蓋可得日／陳舊值、五銀行日 as-of 變化、單位尺度、訓練期固定門檻、首次跨越、發債次日、未知現金流不當零、交割日優先、SGD 阻擋、同訊號兩方向／成本符號、未來邊界、交易／每日 NAV 對帳、固定訊號成本壓力、共同區塊重抽樣、官方單位／RRP 方向與期限／重複操作／Fed mirror 一致性。獨立實際資料稽核另核對 108,319 個因子引用沒有未來日期、2,196 筆交易的期間與毛／淨／價差、58,364 日 NAV 差額，以及全部 126 情境的 MDD 與可計 Sharpe。

2026-11-30 的 `./run.sh verify` 通過（exit 0）：前端 196／196、後端 825／825（含新增 23 項）、Python／前端 lint、TypeScript、格式及正式建置。原日誌為 `.runtime/logs/fx-factor-opportunities/full-verify.log`。

2026-12-02 依續作要求重跑完整驗證：前端 196／196，後端 **824／825，1 個 error**（exit 1）。錯誤為既有 `test_feature_contracts.FeatureContractsTests.test_reports_positions_trades_reviews_and_status_feeds` 的 `/api/reports/consensus` 子測試觸發 `TimeoutError`；HTTP 測試上限 60 秒。本輪新增 23 項均通過。lint、TypeScript 均已通過；完整驗證在後端錯誤後停止，另執行 `./run.sh build` 與 `./run.sh format:check` 均通過（exit 0）。建置有既有 chunk 過大提示。

最小重現只執行上述既有測試，30 秒堆疊顯示伺服器在 `backend/research/consensus_analysis.py:391` 的 `pypdf` PDF 文字解析，客戶端在 `tests/unit/backend/test_feature_contracts.py:44` 等待 HTTP 回應。最小重現也出現相同 `TimeoutError`（1 test、71.850 秒、exit 1）。該 API／PDF 處理程式及測試本輪均未修改；目前定位到同步 PDF 解析耗時路徑，未進一步證明是特定檔案、處理量或主機負載造成。沒有以放寬測試逾時或略過測試來標成通過。完整回歸仍有此未解項，不能宣稱全站驗證全綠。

12/02 日誌：`full-verify-2026-12-02.log`、`consensus-reproduction-2026-12-02.log`、`build-2026-12-02.log`、`format-2026-12-02.log`，均在 `.runtime/logs/fx-factor-opportunities/`。
2026-12-02 再次執行結果稽核與新增程式 lint／格式檢查通過；另在暫存副本注入三種錯誤：輸出雜湊被改、因子可得日改為未來、NAV 改動 1 美元且重新計算檔案雜湊。三者分別在 output_hash、no_future_factor、daily_NAV_difference 被拒絕，原輸出維持不變，回條為 `fault-injection.json`。

程式驗證結論為 **verified with limitations**：新增實作、可得日規則、重跑與貨幣帳對帳通過；全站回歸仍有上述既有 API 逾時。尚未取得的因子、實際可成交／CSA、歷史發布版本及因果解釋，仍未通過。
