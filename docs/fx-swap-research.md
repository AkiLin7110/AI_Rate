# 五幣別 FX Swap 事件研究

此研究 runner 執行 EUR/USD、GBP/USD、AUD/USD、NZD/USD、USD/SGD 的跨幣別比較，獨立於既有 Dashboard、AUD 套件重現回測與正式部位資料。新行情只寫入忽略追蹤的 `data/fx_swap_research.sqlite3`。

## 執行與輸出

安裝可選的研究依賴，再擷取、檢查及分析：

```sh
./run.sh python -m pip install -r requirements-research.txt
./run.sh research:fx-swap capture --start 2020-01-01 --end 2026-11-26
./run.sh research:fx-swap audit
./run.sh research:fx-swap run --start 2020-01-01 --end 2026-11-26
```

省略 `--end` 時，以紐約收盤已結束的工作日為上限。預設輸出為 `.runtime/workspace/docs/research/fx-swap-five-pairs/`：

- `report.html`：可閱讀的執行結果、樣本及資料缺口。
- `report.json`：完整係數、區間、FDR、阻擋原因、依賴版本、輸入與程式 SHA256。
- `panel.csv`：逐幣別／天期／日期的原始輸入與正規化 basis。
- `event_results.csv`：事件×幣別係數及獨立事件群集數。
- `currency_contrasts.csv`：直接檢定兩幣別係數差異。
- `replicated_candidates.csv`：前後兩段同向、皆通過 FDR 與事件群集門檻的對比。
- `rolling.csv`：只用過去樣本決定方向的年度條件均值診斷，非貨幣損益。
- `report.view.json`：本頁顯示的核實狀態，以及原計算、核實回條、renderer與HTML雜湊。

已完成統計後，可用`./run.sh research:fx-swap refresh-report`更新原HTML，不重算係數或改寫`report.json`／CSV。`research:fx-verify report`亦會同步更新原研究頁的「問題修復進度與交易／因果門檻」，顯示日期／曲線抽樣進展、ISDA／CSA狀態及交換日／計息天數的查詢說明。只載入`source_report_sha256`與原計算JSON一致的核實回條；不同版本或無法核對時顯示提示，不套用舊狀態。

首頁`#current-results`由已保存的原係數及匹配核實回條產生，分列資料、扣成本交易及因果三層狀態。重現對比依幣對／對照幣對／天期／事件合併，完整列反應日數；同一現象不因3／5／10日而算成多個獨立策略，分組也不代表統計獨立。示範數字固定優先5日，沒有5日才列最短日數，不再挑最大效果。頁面明示1W序列10日變化不是單筆1W合約可免roll持有10日；新增外部事件是否已進入這批係數，另依原`panel_audit.imported_events_used`顯示。總覽亦存於`report.view.json.current_research`，原計算時間與後續核實時間分開，不把更新文字當成重算策略。

曲線核實另執行near／far日期DF比率配對，輸出`matched-curves.csv`及`curve-gaps.csv`；USD現金／SOFR、每日雙向VM的基準假設獨立存為`csa-scenario.json`，與實際已簽CSA的條款分開。方法與驗收邊界見[同起訖日OIS及CSA基準試算](fx-swap-verification.md#同起訖日ois及csa基準試算)。配對樣本不會回填原事件研究或自動產生淨損益。

使用者已授權先假設Dealer bid／ask可全額成交，原頁Dealer門檻改為研究假設通過。啟用需明確本機授權回條，輸出兩方向及1／2／3倍價差的`assumed-fills.csv`，缺價不填造；原計算`panel.executable=false`保留真實成交未核實的原始含義，研究假設另記，不改寫原統計。詳見[假設成交方法](fx-swap-verification.md#假設可依dealer-bidask成交)。

NZD已支援以`research:fx-verify nzd`匯入官方D12／D10原檔，再由`report`更新原頁及日／月CSV。日終餘額、雙向總額、月度有向淨額與SRF本金流代理分開；發布規則代理不是已核實歷史時點，原研究事件不自動回填。詳見[NZD資料與時序核實](verification/fx-swap-nzd-data-2026-11-28.md)。

成本依使用者指示可用`research:fx-verify costs`啟用進出場買賣價差估算，`report`更新原頁成本區塊及來回成本CSV；融資／roll／資本等費用排除。現有basis係數不直接轉成貨幣損益，原合約mid毛損益未取得時仍列缺口。詳見[價差成本方法](fx-swap-verification.md#僅以買賣價差估算成本)。

AUD可用`research:fx-verify aud`依「發債日收盤已知」假設整理事件，再執行`report`更新原頁。原名單的ANNOUNCE_DT與FIRST_SETTLE_DT分開，現有金額不作歷史單次發行量；以部分存續宇宙的二元事件輸出，不自動匯入原研究或宣稱換匯方向。詳見[AUD事件核實](verification/fx-swap-aud-close-events-2026-11-29.md)。

GBP／SGD可用`research:fx-verify operations`匯入BoE／MAS官方原檔，`report`更新分階段事件與限定工具同日現金流；不把票券淨額當作全系統或FX淨操作。PnL方法另增加原Far及估值日期檢查、明確期初帳面值與內部資本分列，年化basis量級不冒充收益。詳見[操作與PnL核實](verification/fx-swap-local-events-pnl-2026-11-29.md)。

## 逐筆貨幣模型回測

```sh
./run.sh research:fx-backtest --start 2024-01-01 --end 2026-11-26
```

沿用已確認的全額bid／ask成交及價差成本回條，交易期必須晚於2023年底訓練截止。五幣別固定方向月底參考交易、三組EUR相對價值候選，各測1／3／5／10個共同銀行營業日；1／2／3倍價差與本幣cash→spot stub basis ±25bp合計288個情境，不是288個獨立策略。RV方向只用2020–2023係數符號，不用混入後段p值的全域FDR；候選本身已曾用後段資料選擇，全部績效仍屬探索性，並非乾淨樣本外驗證。

以固定原Near／Far記帳、兩幣OIS代理現金帳、實際日曆天數融資、同日期forward points插值及USD計價closeout產生貨幣PnL。10日持有真的續作，原Far與新Near同日本金先淨額後估退出價差；新舊合約的既有價差不再另扣。ON／TN補抓失敗，cash→spot以OIS/CIP模型建立；短OIS par報價當平坦短零息／融資代理，當日缺1W可改用同日1M／3M並標記，沒有跨日補值。SGD以SORA 1M代理，USD/SGD依反向報價直接換成USD估值。

每腿USD等值100萬元、每個情境以正研究資本1,000萬美元計逐日NAV；五幣別參考交易不是統計選出的策略，RV為等USD名目額、非DV01中性。NAV包含空倉日、同策略重疊部位與期末未平倉的假設清算MTM。Sharpe採252年化及零比較基準，空置研究資本不計息，並非扣無風險利率的基金Sharpe。缺估值或NAV非正時不輸出正常Sharpe／回撤；已平交易統計與完整NAV分開。年度PnL接續前年末NAV，沒有在跨年把未平倉歸零。融資／續作現金流屬毛損益組成，只把swap points價差視為額外估算成本；其他費用／內部資本計價與spot額外價差排除。

`backtest.json`保留模型假設、原報告／完整輸入行情／程式雜湊與QuantLib版本；另有逐筆交易、逐日NAV、年度PnL、合約、現金流／估值拆解、缺口、凍結行情及日期樣本九份CSV。原頁`#monetary-backtest`會先核對原計算、六個相依程式及明細雜湊／版本，才呈現模型績效；不改寫原`report.json`或將實際交易／因果判定升級。完整方法與數字見[貨幣模型回測驗證](verification/fx-swap-monetary-backtest-2026-11-29.md)。

`--output` 可以指定絕對路徑。`run.sh` 會切換至 runtime 工作目錄，因此相對路徑也相對於該工作目錄。程式拒絕把授權行情輸出到 repository 的可追蹤區域。資料庫、研究報告與使用者提供的 `FX SWAP/` 原始包均不提交。

## 央行因子與交易機會檢查

2026-11-30新增[央行因子與交易機會檢查](verification/fx-swap-factor-opportunities-2026-11-30.md)：接入 Fed 準備金／ON RRP、ECB 準備金代理與 excess liquidity、BoE STR／SONIA，以及 NZD 現金與月度發布、AUD 發債和 SGD 票券／MCB 時序。固定 8 組規則，只用 2020–2023 定門檻與方向，7 組完成 funded 貨幣模型回測，SGD 缺合格 1W 曲線未模擬；2024–2025 和已看過的 2026 分段檢查，沒有一組通過全部模型交易門檻。

以 `./run.sh python -m scripts.research.backtest_fx_swap_factors` 重現，獨立輸出在 `.runtime/logs/fx-factor-opportunities/results/`，包含 `results.json`、逐筆／每日／每月損益及 9 種價差／stub 情境；`scripts.research.audit_fx_swap_factors` 另做雜湊、可得時間與貨幣對帳。此批新因子結果不替換下方舊 Dashboard，實際成交、CSA、歷史資訊版本與因果仍未核實。12/02 新增測試全數通過，但全站回歸有既有共識 PDF API 逾時，詳見報告驗證段落。

2026-12-03另完成[SGD 1W 曲線補足與 MCB 回測](verification/fx-swap-sgd-curve-2026-12-03.md)：核實 Bloomberg `YCSW0527` 為 SGD OIS SORA，補齊 1,673 日原生曲線並由 Near／Far DF 推導 1W 利率。此為曲線模型節點，非獨立 1W 可成交報價。MCB 兩方向訓練淨利皆負，後段僅作診斷，沒有新增合格交易機會；原報告與舊 Dashboard 不改寫。新明細在 `.runtime/logs/fx-sgd1w/results/`，重現命令為 `scripts.research.capture_sgd_curve`、`scripts.research.backtest_sgd_mcb`、`scripts.research.audit_sgd_mcb`。完整回歸前端196／196、後端839／839通過。

## 策略回測 Dashboard

2026-11-30另完成[五幣別月底觸發成因檢查](verification/fx-swap-trigger-causes-2026-11-30.md)：EUR普通／季／年底互斥比較、GBP反轉及SONIA／APF敏感度、AUD發債重合、NZD有方向現金與發布延遲，以及SGD缺1W下明確分開的1M票券／MCB／假日診斷。這批為獨立事後分析，不改原策略或Dashboard績效；以 `./run.sh python -m scripts.research.analyze_fx_swap_triggers` 重現，結果在 `.runtime/logs/fx-trigger-analysis/`。

開啟本機工作台 `http://localhost:7110/`，選擇「Funding Market」下的「FX Swap」，再開啟「策略回測 Dashboard」。頁面直接讀取上述已保存的貨幣模型回測，不會重新擷取行情、重算交易或送出委託。完整使用與驗證說明見[Dashboard 驗證](verification/fx-swap-strategy-dashboard-2026-11-29.md)。

可切換三組相對價值候選、五幣別固定方向參考，以及1／3／5／10日持有期、1／2／3倍價差、短端basis ±25bp。各情境分別顯示進出場規則、近遠端收付幣別、損益方法、訓練／模擬／實際估值日期、累計／每日／每月淨損益、MDD、交易次數及每日NAV Sharpe。每日範圍只影響每日圖表及明細，不改變全期指標。逐筆交易可展開原合約及續作日期／現金流，並可下載每日、每月及逐筆CSV。

每月損益為月底NAV減上月底NAV，跨年連續；期末未平倉含清算MTM，續作不另算策略交易。MDD與Sharpe沿用每情境USD1,000萬研究資本及零基準口徑，各策略不能直接加總為投資組合。原計算、輸入、版本或CSV雜湊不一致時顯示不可用；缺值不當成零。實際成交、CSA條款、因果與乾淨樣本外績效仍未核實。

## 資料與日期契約

Bloomberg 每筆請求保留起訖日期、security、field、不補值設定、擷取時間、回應雜湊與錯誤。成功的相同請求可續用；失敗 batch 按 security 拆分。傳輸重試只改 nonce，不移動起始日期。當前 reference metadata 不會寫成歷史行情。

報告的輸入 SHA256 同時涵蓋行情、匯入交割日與事件資料，不能只以行情雜湊代表全部研究輸入。

取 spot、1W／1M／3M points 的 `PX_LAST/PX_BID/PX_ASK`；USD 及本幣同天期 OIS；SOFR、EFFR、TGCR；DXY 與 VIX。SGD 沒有已核實的 1W OIS，該組 basis 不估計。不使用政策利率替代缺失 OIS，也不合併 LIBOR 與 SOFR 的 CCS 曲線。

主分析不補行情。`--seed-saved` 可另匯入舊資料庫的 raw observations 作探索診斷，但其原請求未保存，明確標記 `legacy_request_not_archived`。新擷取應優先於舊資料；不能藉 seed 擴大嚴格可成交樣本。

有歷史 value dates 時使用匯入值；否則採 QuantLib 的本幣／USD Settlement 聯合假日、T+2、Modified Following、EOM 重建。重建日期是**模型**，不是經 vendor 核對的歷史結算日期。FX 現金流、OIS 起訖日與 CSA 尚未完全配對時，只輸出指示性 basis 診斷。

本幣在前的四組以 `S/F` 反推本幣利率；USD/SGD 用 `F/S`。USD／EUR ACT/360，其他本幣 ACT/365F。實際天數取 near 到 far，而非固定 30／90 天。短 OIS 報價以單利近似使用，不能冒稱完整多曲線 bootstrap。

## 預先指定的統計

- 天期：1W、1M、3M；反應期：1、3、5、10 個雙邊銀行營業日。若精確目標日沒有行情，剔除，不取下一筆替代。
- 事件：合約跨月底、季底、年底、六月底、三月底的 premium window；美元指數正向衝擊（相對過去60筆報酬，超過1個樣本標準差）。暖機不足不當成非事件。
- 幣別截距、事件×幣別，以及雙邊 OIS 變動、DXY 變動、VIX、上一可得 fixing 的 SOFR−EFFR 與可識別日曆控制。SOFR／EFFR 在次一工作日發布，不能用當日尚未發布值作進場資訊。
- 以共同日期聚合 regression scores，再做 Newey–West；lag 至少10，亦涵蓋各幣別假日造成的實際反應期重疊。這同時處理同日跨幣別相關與重疊持有期。
- 直接檢定兩幣別事件係數之差。不能以「一幣顯著、另一幣不顯著」推論兩者不同。
- 固定 seed 的共同時間區塊 bootstrap，區塊至少20日／兩倍 HAC lag；原始事件均值區間與控制後回歸係數區間分列。
- 對全部可估計的幣別／事件／天期／反應期／切分與直接對比共同做 Benjamini–Hochberg FDR。
- 同一 premium window 的連續報價只算一個事件群集；相鄰 pulse 也保守合併。少於8個群集不列入主要差異候選，即使 p／q 很小。8只是最低門檻，不保證檢定力。
- 2020–2023 與2024起各自重新估計，作時間樣本驗證；這不是凍結訓練係數的預測。另列年度條件均值方向診斷，只用測試年前資料，並列訓練事件群集數。它不使用成本、不代表策略收益。

結果是條件關聯，不是外生因果衝擊；不同市場收盤時區、日曆重建與利率曲線近似限制仍存在。相同方向必須在獨立年份與不同持有期重現，並通過交易資料門檻，才值得進一步做策略測試。

發布時間依據：[NYFed reference rates 說明](https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates)。日曆規則依據：[QuantLib 官方日曆介紹](https://www.quantlib.org/slides/dima-ql-intro-1.pdf)。NZD 現金資料及發布說明：[RBNZ D12](https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities)。

## 匯入經核實的歷史資料

```sh
./run.sh research:fx-swap import-dates --file /absolute/path/value-dates.csv
./run.sh research:fx-swap import-events --file /absolute/path/events.csv
```

Value dates CSV 欄位：`pair,day,tenor,near_date,far_date,source_url`。每列須有來源、合法日期且 day ≤ near < far。

事件 CSV 欄位：`event_id,event_type,pair,event_date,available_date,value,source_url`。研究 effective-date 反應，對齊至 `max(event_date,available_date)` 之後的首個 source-pair 報價日；其他幣別同日接受相同事件脈衝以便比較。保留 value 的正負與幅度，係數為每輸入單位的 bp；須在 event_type／來源中清楚說明單位。不能把今日擷取時間當作歷史發布時間，也不能把雙向承作總額當淨注入。

## 貨幣損益門檻

`contract_pv_quote` 按原合約日期重估尚未交割的 base／quote 現金流，另加已融資且已計息的 near-leg 現金帳，扣除同一報告幣別成本。它要求呼叫端提供與抵押條件一致、包含 FX basis 的殘餘日期折現因子。只給兩條普通 OIS 曲線並不充分。

本次 runner 沒有經核實的原合約／RFQ／現金帳／資金及資本成本，因此 `net_pnl_status=blocked_missing_inputs`。交易次數、淨損益、勝率、Sharpe、最大回撤、同時占用本金與損益兩平成本保持 null。不能把 basis 變動乘名目額，或把 trade-PnL Sharpe 當作已融資投資組合績效。

若要取得可成交策略結論，尚須補：歷史 near/far、殘餘期限曲線、可成交 bid/ask／size／時間戳、事件 known-at、實際 funding／roll／capital cost，並建立逐日現金帳與避險成交帳。現有 AUD 套件重現與 Dashboard 未改用此模型。
