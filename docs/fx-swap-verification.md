# FX Swap 交易與因果證據核實

此流程接續五幣別事件研究，依序核實交割日、曲線及成交成本，再補NZD現金與AUD發債事件，最後擴充GBP／SGD。輸出分為「資料已核實」「扣成本交易成立」「因果解釋成立」三欄。缺資料或尚未檢驗的狀態不代表已證明沒有交易或因果效果。

## 命令及證據範圍

```sh
./run.sh research:fx-verify dates
./run.sh research:fx-verify curves
./run.sh research:fx-verify nzd --d12-file /path/to/hd12.xlsx --d10-file /path/to/hd10.xlsx
./run.sh research:fx-verify costs
./run.sh research:fx-verify aud
./run.sh research:fx-verify operations --boe-file /path/to/boe-sales.xlsx --mas-file /path/to/mas-bills.csv --as-of 2026-11-29
./run.sh research:fx-verify report
```

- `dates`：11個事先指定的壓力／跨月季年交易日、五幣別、1W／1M／3M，合計165組。使用`SETTLE_DT`配合`REFERENCE_DATE`，spot security為near、forward security為far，與QuantLib模型比對。
- `curves`：以2020-03-16及2026-06-26為曲線日，取`YCSW0514 Index`及`YCSW0490 Index`的`INTEREST_RATE_CURVE_ANALYTICS`。保存日期、term、zero rate及discount factor；以1D節點校驗日期override。負利率下DF可以大於1，不強制遞減。
- `nzd`：唯讀解析從RBNZ官方頁取得的D12、D10原檔，保存不可混淆的日餘額／雙向總額、月度淨額及SRF本金流代理。原檔按SHA256保存於`receipts/nzd/`，記錄來源sheet／row與保守發布規則；不改寫原研究事件資料表。
- `costs`：在使用者明確要求以價差估算成本時，保存`cost-assumption.json`研究設定；單獨啟用此設定不代表成交假設也已啟用。
- `aud`：依使用者指定「發債日收盤已知」整理既有Kangaroo名單，唯讀讀取`--aud-database`（預設`data/aud_issuance_flow.sqlite3`），保存原列雜湊、收盤假設、逐債日期及部分宇宙二元事件；不改寫舊資料庫或原研究事件表。
- `operations`：唯讀匯入BoE gilt sales XLSX及MAS bills官方CSV；分階段事件、交割現金流與同日淨額分開輸出。`--as-of`用於已知操作與未到期現金流區分，當前vintage仍不是歷史可得資料庫。
- `report`：在原研究輸出旁建立`verification.html/json`、日期比對CSV、曲線樣本CSV、EUR候選缺口CSV與`evidence/`回條副本。保留輸入／回條／程式SHA256，原事件研究結果不改寫。

## 同起訖日OIS及CSA基準試算

`report`現在也會用既有日期、曲線回條及不補值的行情執行日期配對，輸出`matched-curves.csv`、`curve-gaps.csv`及`csa-scenario.json`，並同步顯示在原研究頁的曲線門檻下。資料日不足會留下缺口，不沿用其他日期或外插。

1. FX合約日期先確定為Near、Far。對每個估值日`t`、每條曲線，查`D(t,Near)`與`D(t,Far)`；缺中間節點時，依實際日曆天數對`log(DF)`線性插值。
2. 區間DF比率為`R = D(t,Far) / D(t,Near)`，等價單利為`(1/R−1)/τ`，`τ`依該利率慣例採實際天數／360或365。它不是逐日隔夜fixing，也不能把par OIS報價視為零息利率。只有par quotes時，必須先按工具日曆、起訖日及計息／付款慣例bootstrap。
3. 保留負利率及DF大於1；不強迫DF單調遞減。同日期且DF完全相同的期限別名合併運算、原始回條不改；同日期DF不一致、混合曲線日期／身分、無覆蓋或非有限值一律拒絕。
4. USD抵押情境下，EUR/USD、GBP/USD、AUD/USD、NZD/USD的本幣期間DF比率為`R_USD × F/S`；USD/SGD為`R_USD × S/F`。`S`必須交割於Near，`F`交割於Far；不能用cash-today spot直接替代。現有歷史曲線身分與節點只足夠處理EUR／USD樣本，其餘列明缺口。
5. 本幣FX-implied等價區間利率減去本幣獨立OIS的**同日期**區間利率，作指示性funding basis。獨立EUR OIS與USD抵押下的EUR曲線不同，後者含跨幣別資金溢價。區間比率仍缺估值日到Near的跨幣別錨點，不能直接代入完整交易PV。用輸入F校準再還原同一F只是校準恒等式，並非獨立市場估值核對。
6. 日後估值須保留原合約日期，在每個估值日重取剩餘日期的DF。需另取得同步行情、歷史已知時點、ON／TN與足夠broken-date節點、實際CSA、獨立估值及成本，才可向交易門檻前進。

使用者已授權先按常見做法建立研究情境：USD現金、SOFR抵押利息、每日雙向VM、零門檻、單一抵押幣別。`MTA=0`、補繳延遲0、現金haircut0及完美VM是模型簡化，IM／IA尚未建模，不代表真實沒有。此情境與`contract-status.json`分開，不改寫已簽CSA的待查條款，也不表示該合約必然覆蓋這些FX swaps。若實際抵押利息為EFFR，需改用對應曲線；多幣別／非現金抵押含選擇權、折扣與流動性成本，不能默認SOFR估值相同。歷史條款及轉換日期需逐期間核實。

[ISDA 2026-04-29調查](https://www.isda.org/2026/04/29/isda-margin-survey-shows-leading-derivatives-firms-collected-record-1-6-trillion-of-margin-in-2025/)指出2025年底現金占樣本已收取VM金額67.6%，沒有證明USD／SOFR條款、CSA合約數或FX swap的占比；因此不稱整組情境為「市場最多人簽的合約」。抵押幣別與跨幣別曲線的理論依據見[Fujii／Takahashi](https://arxiv.org/abs/1508.06339)。VM適用範圍仍須按實際交易、對手、CSA及管轄核對，[BCBS／IOSCO框架](https://www.bis.org/bcbs/publ/d499.htm)不能取代雙方合約確認。

預設輸出為`.runtime/workspace/docs/research/fx-swap-five-pairs/`，原始回條為`.runtime/logs/fx-verification/`，皆不提交Git。可用`--output`與`--receipts`指定`.runtime`下或repository外的資料夾。

Bridge以獨立、唯讀worker處理欄位說明、欄位搜尋、帶override參考資料及日期型歷史請求。失敗重試維持金融參數，只改傳輸nonce；原始錯誤保留。`response.ok`只代表transport回應，不代表欄位可用；security／field errors不能通過日期核實。

## 不能省略的證據

下表為「真實資料／成交核實」標準。使用者已另外授權研究先假設可按bid／ask成交；該研究情境依下一節放行成交假設，不以缺RFQ或對手接受紀錄阻擋，仍與真實成交核實分開。

| 階段 | 可接受的證據 | 仍不足以通過的證據 |
|---|---|---|
| 日期 | 指定reference date的原始回條、歷史規則版本及獨立確認；納入交易的日期需逐筆可追溯 | 當前metadata或僅少數樣本與模型相同 |
| 曲線 | 歷史曲線日期／基準／收盤時點、CSA幣別與FX basis一致校準、原合約殘餘期限及獨立估值對帳 | 同天期單一OIS報價，或只有兩條獨立OIS折現曲線 |
| 執行及成本 | 有效RFQ／成交方向、規模、時間、near／far cashflows、funding、margin及成本帳 | 每日mid或indicative bid/ask、任意固定成本假設 |
| 交易成立 | 凍結規則後、未看過期間的實際可執行逐日淨損益及資本占用 | Basis係數、當期重估正PV或程式測試通過 |
| 因果成立 | 公告／操作／交割及known-at分開、共同美元因子、直接幣別對比、前趨勢／placebo及可辯護的外生識別 | 政策操作與basis同時變動，或一幣顯著而另一幣不顯著 |

`REFERENCE_DATE`回算的交割日屬當前vendor規則的回溯計算，不能改稱歷史存檔。獨立OIS曲線分析資料可確認歷史折現節點的取得途徑，不能單獨證明實際CSA合約的公平價值。

## 假設可依Dealer bid／ask成交

使用者指示「無法考證他是否可以成交，先預設會成交」。本機回條`execution-assumption.json`記錄明確授權、時間及啟用狀態；未提供此回條的研究不自動啟用。原研究頁Dealer門檻改為「研究假設通過」，不改稱已核實成交。

- 基準為有效買賣價全額成交、拒單率0、額外滑價0；每日spot及points報價視為共同快照，規模容量不另限制。這些皆為研究假設，不會送出訂單。
- 近端買／遠端賣基準幣用points bid，近端賣／遠端買用ask。USD/SGD基準幣為USD、報價幣為SGD，不能把SGD現金流直接當USD損益。
- 同基準本金matched swap使用共同near匯率reference；spot bid／ask中點僅用作reference，far依reference加上選定points。沒有用points mid成交，也沒有把near當作獨立現貨交易再收一次spot spread。額外現貨避險、不同本金或其他交易仍須另計成本。
- 價差已嵌入far現金流；相對points mid的價差成本欄只是診斷，不重複扣費。以mid為中心放大1／2／3倍價差，示範本金100萬基準幣只作標準化，非真實下單或容量證明。
- 缺價、倒掛、非有限價格或不合法日期仍拒絕，不以mid、PX_LAST或前值補成成交。策略訊號需早於可用成交報價；跨日平倉仍須匹配原合約剩餘日期，不以當日新1M替代。

`report`輸出`execution-assumption.json`、`assumed-fills.csv`及`execution-gaps.csv`。`ledger_mark(record, execution_assumption=policy)`可在明示情境下略過原始`execution_source`要求，保留成本、融資現金帳、抵押及曲線等其餘輸入檢查；返回`execution_assumed=true`、`execution_verified=false`，不自動宣稱策略獲利。完整交易帳的成本缺失不當作0；以下使用者指定價差估算情境另列。

## 僅以買賣價差估算成本

使用者指定扣成本交易以買賣價差估算。`costs`保存明確授權設定，`report`同步更新原頁`#spread-costs`及核實頁。公式為`N_base × 0.0001 × (entry_ask−entry_bid + exit_ask−exit_bid) / 2`；相對mid進出場各扣半個價差。100萬基準幣、進場價差2點及出場4點，來回成本為300報價幣。若原合約mid毛利500，扣價差估計為200；若已按bid／ask計現金流，就不能再扣一次價差。

1／2／3倍價差分開，負點數可以有正價差，零價差保留為0；缺價、非有限或倒掛報價不補值。EUR／GBP／AUD／NZD的成本是USD，USD/SGD成本是SGD；不能直接跨幣別加總。示範本金100萬基準幣僅作標準化。融資、roll、資本、抵押、額外避險及其他費用不納入本輪估算，相當於估算式中設0，不是實際成本已核實為0。

從已核對日期抽樣，依聯合銀行日曆前推1／3／5／10日，以目標日同tenor價差作平倉成本代理，不把新tenor報價當成原合約平倉價格。若模型出場spot日期已達原far，標記需roll或另訂broken dates，額外交易成本仍排除。實際取得的出場價差只能作事後成本預算，不是進場時已知的成本；各組日期／期限／持有期也不是獨立策略交易。成本明細保留原bid／ask及輸入雜湊。

輸出`spread-costs.csv`、`spread-cost-summary.csv`及`spread-cost-gaps.csv`。成本方法可先採估算，缺實際費用紀錄不再阻擋此情境；但原候選係數不是合約毛損益，缺原合約mid毛損益時，`spread_adjusted_estimated_pnl_quote`及`net_pnl`仍為null，不把basis bp當成USD。原完整交易帳及因果門檻不因成本假設自動通過。

原先無法由買賣價證明成交，是因價格未必帶有有效金額、時段及對手接受；部分電子市場另有接受／拒絕流程，見[FX Global Code原則17](https://www.globalfxc.org/uploads/fx_global.pdf)。本輪依使用者授權直接採成交假設繼續；該真實證據缺口不再阻擋研究情境。

## EUR交易帳的機械核對

`ledger_mark`要求pair、實際near／far、帶時區的估值與市場可得時間、execution／CSA／curve／funding／cost來源、已融資現金帳及剩餘現金流。新增必填`curve_maturity_date`須等於原Far、`curve_valuation_date`須等於估值日；舊呼叫缺欄會回`blocked_missing_inputs`，不可用新tenor補入。缺任何必要輸入時，`net_pv_quote`保持null；未知或未來可得時間、非有限金額、已交割far或尚未發生的near會拒絕。

估值沿用`contract_pv_quote`，在quote currency加總剩餘現金流、已計息funded accounts與成本。測試可證明合成covered package的算術對帳及成本影響，回傳仍為`mechanical_valuation_only`，不會宣稱真實執行或策略獲利。現有7項EUR比較僅列候選與缺口，不製造交易日期、成交或淨收益。

`fx_swap_pnl.trade_pnl`另比對原合約pair、Near／Far與遠端兩幣金額，將貨幣組合估值減去明確提供的`opening_book_value_quote`才作研究會計PnL；不將basis bp或單筆PV直接改名為交易收益。現金帳須包含適用融資／投資、抵押利息、避險及已付費用；已有費用嵌入現金流時不得另扣同一筆。`components_quote`分列現金、原Far兩腿PV及顯式費用。`capital_charge_quote`是同報告幣別的金額，另算`capital_adjusted_pnl_quote`；未知時保持null，不阻擋會計PnL。若內部資本已混在成本，先拒絕並要求分拆，即使沒有另加資本費也不能當作會計費用。

`interest_scale(1_000_000,10,7)`約19.44，只是年化利差的利息量級；新報告`#ledger-pnl`另列模型原Far及第5個營業日新1M Far的差異，沒有將該數字填入EUR淨損益。成本仍採使用者授權的價差估算；本金融資現金帳是估值必要部分，不能因排除額外費率而省略。原合約完整曲線及真實帳本未取得，實際交易對帳仍未完成。

ISDA／CSA簽署狀態與估值條款分別記錄。使用者已確認簽署兩份文件；尚未核實適用交易對手／生效期間、合格抵押幣別／資產、現金抵押利息及補繳門檻。成交與融資／費用紀錄亦尚未提供，因此本輪保持交易與因果狀態未成立。日後若取得資料，須先核實來源及對帳；不能因已簽署文件、檔名或手動填入來源欄位就自動升級交易狀態。

## 本地事件

RBNZ原檔下載途徑已修復：直接HTTP在本環境仍403／逾時，一般瀏覽器可下載官方D12、D10。本輪取得6,958筆日資料、330個月及506腿SRF本金流代理，原檔與失敗回條分開保留。D12 FX swaps是雙向總額，不能當日頻淨注入；D10有向淨FX／basis swap現金影響是月頻，不能展開為每日新操作。D12總額欄2020-03-20才開始有數值，先前5,283筆缺值保持空值。

發布與交割日期分開。D12依次一銀行日、D10依次月最後工作日，採當前QuantLib Wellington日曆推算；將下一個銀行日00:00（Pacific/Auckland）作保守可得時間代理，夏令時間隨日期轉換。這不是歷史發布時刻或point-in-time vintage證明，僅供明示限制的探索性候選。若檢驗公布後反應，事件日是公布日；若研究所屬月實際現金影響，是另一種事後關聯問題。

SRF收到NZD的交割日為負、到期歸還本金為正，不含利息，不稱作FX swap或全系統淨注入。一般淨NZD現金流應按每個value date合計央行實際支付減實際收到，近遠端均列入。缺逐筆FX swaps拆分時保留日頻net FX injection空值。餘額變化可能同時受政府收支、債券與票券交割、其他央行工具影響，操作內生性及共同美元衝擊仍需獨立識別。

`report`同步輸出`nzd-daily.csv`、`nzd-monthly.csv`、`nzd-srf-principal.csv`、`nzd-reconciliation.csv`、`nzd-calendar-differences.csv`及可點閱的原檔。0、空白、-、..不混為0；混合Excel日期／文字日期可解析，未知格式、欄位或非有限值拒絕。當前日曆與相鄰官方觀測有38組不同，不直接宣稱缺日。330個月末跨來源比較中14個月超過NZD100萬元檢查容差，2020年後有2024-12一個月差異約36.2733百萬元；原值保留並加註待查。這些差異不是已證明的資料錯誤。

AUD依使用者指示，採「發債日收盤已知」，可得時間不再阻擋本輪事件整理；按日期嚴格晚於發債日的第一筆AUD spot PX_LAST報價對齊，不能在同日收盤進場。使用現有FIRST_SETTLE_DT所對應的首次交割日作發債日代理；原pricing_date實際由ANNOUNCE_DT填入，因此另標公告，pricing本身保持未核實。時區Australia/Sydney，不編造精確收盤時刻；歷史known-at未獨立核實。

441筆快照中360筆對齊為231個二元事件，81筆早於樣本，不移到樣本首日。合併同一候選報價日的事件為value=1，不以當前AMT_ISSUED加權，不推定逐次增額或有方向換匯流量。已到期／離開指數的債券仍未完整補回，二元化不能消除存續偏誤。`report`輸出`aud-events.csv`、`aud-security-events.csv`及`aud-event-gaps.csv`，並更新原頁`#aud-issuance`；事件表尚未自動匯入原研究或計算新策略績效。詳見[AUD事件核實](verification/fx-swap-aud-close-events-2026-11-29.md)。

BoE官方原檔本輪已經一般瀏覽器下載成功，直接HTTP仍403；取得1,499列債券並彙整120次APF銷售（2022-11-01至2026-09-14），實際Operation／Settlement date分開。按sales proceeds交割，不拿nominal或APF初始購入成本存量差額代替現金。另列2026-09-17暫停拍賣公告，不將舊日程延伸至今；逐次日程公告及歷史精確發布時間仍未齊備，repo／LDI不得由basis單獨歸因。

MAS透過官方公開下載表單取得2011-04-25至2026-11-27發行的1,808筆票券，拍賣／發行／到期分列；使用原日期，不以當前T+3或公告提前一日規則回填歷史。發行現金代理為Auction Amount×Cut-off Price／100的負數，到期本金代理為正數，同日合併；Auction Amount未獨立核實實際配售／付款，故不是已驗證資金帳。原term欄保留，期間由日期相減，不直接解讀成週數。缺價格的淨額留空；零金額保持0。

共5,665個階段事件、3,736腿現金流及1,272組同日彙總。全系統淨注入保持null，MAS的其他票券、政府收支、repo與FX swaps未包含。公告／發布時間缺口另列，不由basis反推MAS進場。候選對齊只採階段日與最早資訊日之後spot報價日的代理，非經核實歷史可交易訊號。原始資料與六份CSV於原頁`#local-operations`連結，未自動匯入原事件研究或計算新策略績效。詳見[操作與PnL核實](verification/fx-swap-local-events-pnl-2026-11-29.md)。

來源：[Bloomberg API欄位與request說明](https://data.bloomberglp.com/professional/sites/4/BLPAPI-Core-Developer-Guide.pdf)、[Bloomberg SOFR曲線490](https://assets.bbhub.io/professional/sites/10/LIBOR-Fallback-and-Transition-FAQ-July-2021.pdf)、[RBNZ D12](https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities)、[BoE操作結果](https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data)、[MAS bill拍賣欄位](https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx)。
