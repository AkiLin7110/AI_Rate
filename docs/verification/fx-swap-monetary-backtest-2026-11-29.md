# 逐筆FX Swap貨幣模型回測：2026-11-29

## 本輪交付與範圍

使用者要求進行尚未完成的完整逐筆交易損益回測。沿用既有全額bid／ask成交、成本只估swap points價差的授權，完成可執行、逐筆有現金流與每日NAV的模型回測。真實CSA／成交及獨立估值尚未核實，模型數值與原驗證頁的實際交易判定分開，沒有發送任何訂單或外部訊息。

資料來源為獨立研究SQLite，採read-only URI及同一讀取transaction凍結完整行情；原操作資料庫及原統計JSON不改寫。原統計SHA256仍應為`74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`。Bloomberg補抓ON／TN及隔夜指標經初次加一次重試均為Parallels傳輸失敗，沒有取得新數值；原始回條在`.runtime/logs/fx-backtest/acquisition-20261129T095149Z-d2c19b7d/`。未使用舊監控DB僅有LAST、沒有完整新請求回條的短端數列冒充bid／ask。

2020–2023只供RV方向訓練，模型交易期間2024-01-01至2026-11-26。五幣別固定買本幣Near／賣本幣Far月底參考交易，以及EUR/AUD月底、EUR/NZD月底、EUR/NZD季底三組RV，均測1／3／5／10個共同銀行營業日。32個策略／持有期基準組合乘上1／2／3倍價差及stub basis 0／−25／+25bp，合計288個模型情境；相同日曆事件反覆計於不同情境，不是獨立交易證據。

每腿入場USD等值100萬元，RV各腿等USD名目額、不是basis DV01中性；每個情境獨立使用1,000萬USD正研究資本，未把不同策略組合當成同一投資組合，也未宣稱實際資本需求／可成交容量。

## 訊號與前視控制

訊號是模型日曆上首次進入1W合約跨月底／季底視窗的收盤，先由日期決定，再依已授權共同報價快照成交；不先看退出是否有價才保留訊號。RV方向凍結2020–2023條件係數符號，不使用既有全域BH的`train.fdr_q`：原推論的BH同時涵蓋所有split，不能當2023年時已知的策略選擇規則。改動未來係數／q值的測試不改變方向。

三組RV候選本身已利用後段重現結果篩選，因此本次全部模型績效仍為「候選挑選後的探索性歷史模擬」，沒有宣稱乾淨樣本外策略驗證。五幣別固定方向參考交易沒有因本次獲利／虧損再調整方向。新增NZD現金、AUD發債及GBP／SGD操作事件未加入此日曆交易規則，因果判定仍未成立。

## 現金帳、估值、成本及續作

近端之前估兩腿未交割合約；近端以合約金額入兩幣現金帳，之後才計息；遠端到期現金流只入帳一次。利息依前一共同銀行營業日可用OIS代理與實際間隔日曆天數計算，包含週末假日。單日缺1W可用同日1M／3M並標記；沒有跨日期補行情，SGD使用SORA 1M代理。

短OIS par報價視為平坦短零息／融資代理，不是完整bootstrap曲線或真實融資報價。cash→spot的外匯錨點用OIS/CIP模型；目標在spot後，則按同日、各節點實際Far日期對forward points及其價差插值，不向3M之後外插。目標在cash到spot之間則採明示短端模型及比例價差代理，並以本幣stub basis ±25bp測敏感度。原合約的Far沒有被新1W Far替換。

USD報價的四幣別以USD DF乘以`baseCF×F+USD_CF`；USD/SGD直接以USD DF乘以`USD_CF+SGD_CF/F`，現金帳亦統一USD。估值包含已融資現金帳，沒有只算剩餘衍生品PV或把basis bp乘名目額當收益。

入場及roll使用實際bid／ask points，價差嵌入Far金額；毛損益另有mid book。退出以原剩餘日期的假設現金closeout清算，按同日淨額後外幣風險選bid／ask側。原Far與新Near同日抵銷本金不重收兩次退出價差。Far恰等於退出日，不做不必要roll；Far早於退出日，於模型T+2反推交易日建立新1W，Near恰接舊Far。

融資代理利息與續作價差已在現金流／估值中，不再另扣同名成本。僅估swap points價差，排除額外spot價差、內部資本及其他費用。理想化USD抵押下，VM融資及抵押利息假設同基準抵銷；沒有獨立VM／IM容量帳。OIS風險及殘餘利息FX風險未額外避險，不能稱完全delta／DV01中性。

## NAV與績效口徑

每日NAV＝正研究資本＋已實現USD PnL＋全部未平倉清算MTM，包含空倉日。退出當日仍計最後MTM，次日起才轉已實現，避免兩次計入。期末未平倉列明，沒有用截止後行情強行平倉。若入場缺價則記拒絕；入場後缺資料保留交易及缺口，不刪掉不完整交易來挑選績效。

Sharpe依每日NAV報酬、252年化、零比較基準計算，空置研究資本不計息，並非扣無風險利率的基金Sharpe。NAV缺值或非正不輸出正常Sharpe／回撤。平均／中位數／勝率及均值95%區間僅用已平倉；區間為399次連續3事件區塊重抽樣，少於8筆不估計，並未對本次績效比較另做FDR。逐年PnL接續前一年NAV及未平倉，不在跨年重設部位。

損益兩平成本預算是已平毛利能承受的USD總價差成本及每筆預算，毛利非正則留空。`closed_gross_to_current_spread_drag_ratio`只作線性預算指標，不當作精確價差倍數；尤其SGD除以F的轉換使成本與價差非線性。

## 本輪模型結果

以下為基準1倍價差、stub位移0、每腿USD100萬元的交易；總淨PnL含期末未平倉MTM，非年化報酬率。

| RV候選 | 持有日 | 已平／未平 | 總淨PnL USD | 2倍價差淨PnL USD |
| --- | --- | --- | --- | --- |
| EUR相對AUD月底 | 3 | 35／0 | −374.69 | −980.90 |
| EUR相對AUD月底 | 5 | 34／1 | −25.67 | −476.78 |
| EUR相對NZD月底 | 3 | 35／0 | −390.44 | −1,113.01 |
| EUR相對NZD月底 | 5 | 34／1 | −247.26 | −797.37 |
| EUR相對NZD季底 | 3 | 11／0 | −32.59 | −270.25 |
| EUR相對NZD季底 | 5 | 11／0 | +22.03 | −160.62 |

12個RV候選／持有期基準組合只有季底5日為正，全部成本及stub情境均為正者0個。季底5日平均已平淨PnL約2.00 USD，均值95%區間約−15.79至+16.89 USD，且2倍價差即翻負，不能視為穩健可交易策略。

EUR單幣固定方向月底5日參考交易基準總淨PnL約+238.13 USD，2倍價差約+121.54、3倍約+4.95；stub basis −25／+25bp則約−588.34／+1,064.61，模型依賴明顯。GBP／AUD／NZD／SGD固定方向參考交易的基準1／3／5／10日均為負；不代表其他方向、其他事件或真實市場必然無機會。

## 輸出及驗收

新程式為`backend/market/fx_swap_backtest.py`（市場模型、現金帳、續作、逐筆交易、NAV與年度統計），`scripts/research/backtest_fx_swap.py`（唯讀輸入、定版行情及匯出），透過`manage.py`的`research:fx-backtest`執行。原renderer新增`#monetary-backtest`，核實頁連回此區，模型及實際核實三層判定分開。

產物位於`.runtime/workspace/docs/research/fx-swap-five-pairs/`：`backtest.json`與九份CSV（績效、年度、交易、逐日NAV、現金流／估值、合約、缺口、輸入行情、日期樣本）。原始行情、生成報告與失敗回條皆在忽略範圍，不提交至Git。程式與回條雜湊／版本不一致或明細被改動時，原頁不套用模型績效。

### 驗證結果

新增17項貨幣算術／生命週期測試及兩項小型實際匯出測試，與報告回歸合計23項新功能相關檢查通過。`./run.sh verify`完整退出0：190項前端、783項後端、lint、Python lint、typecheck、build及format通過；七個修改Python檔以來源路徑通過Black檢查。完整日誌為`.runtime/logs/fx-backtest/full-verify.log`，既有fontTools／bundle警告未導致失敗。

獨立驗證未呼叫回測定價／績效函式，使用定版行情、Decimal與另寫的計算逐項核對3,179,250個數值：288情境、864年度、9,090已平／126未平的情境交易紀錄、69,030筆分腿估值、197,424項剩餘現金流PV、30,816次gross／net交割與11,646組同日淨額。最大絕對誤差約5.98×10⁻⁹ USD，低於0.0001 USD門檻；這些情境紀錄不是新增獨立事件。回條`backtest-independent-check.json`，腳本及日誌分別為`.runtime/logs/fx-backtest/independent_validator.py`與`independent-validator.log`。

另以NumPy獨立重抽樣核對288組均值區塊bootstrap區間，保存`backtest-bootstrap-check.json`；它僅驗證重抽樣算術，不證明因果或挑選候選後的信賴區間涵蓋率。報告雜湊、所有本機連結與錨點、原統計不變及實際判定未提升，另由`backtest-report-check.json`核對。報告目視及響應式檢查尚未執行。

按功能分拆pricing-only暫存版本，先獨立編譯並通過八組兩幣對／雙方向生命週期與Decimal PV檢查，且通過Black；其後才加入訊號／NAV功能，避免拆分提交製造不可用中間狀態。日誌為`pricing-only-check.log`。

來源：[BIS：CIP與FX swaps](https://www.bis.org/publications/cip-fx-swaps-cross-currency-swaps-and-factors-move-basis)、[Infront官方：broken-date points插值](https://software.infrontservices.com/helpfiles/infront/ver62/en/fx_forward_calculator.htm)、[CME：續作與交割日期](https://www.cmegroup.com/articles/2022/price-discovery-complementary-liquidity-to-roll-forward-fx-risk.html)。這些來源支持工具定義及方法背景，不是本輪假設模型獲利的背書。
