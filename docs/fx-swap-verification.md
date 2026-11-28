# FX Swap 交易與因果證據核實

此流程接續五幣別事件研究，依序核實交割日、曲線及成交成本，再補NZD現金與AUD發債事件，最後擴充GBP／SGD。輸出分為「資料已核實」「扣成本交易成立」「因果解釋成立」三欄。缺資料或尚未檢驗的狀態不代表已證明沒有交易或因果效果。

## 命令及證據範圍

```sh
./run.sh research:fx-verify dates
./run.sh research:fx-verify curves
./run.sh research:fx-verify report
```

- `dates`：11個事先指定的壓力／跨月季年交易日、五幣別、1W／1M／3M，合計165組。使用`SETTLE_DT`配合`REFERENCE_DATE`，spot security為near、forward security為far，與QuantLib模型比對。
- `curves`：以2020-03-16及2026-06-26為曲線日，取`YCSW0514 Index`及`YCSW0490 Index`的`INTEREST_RATE_CURVE_ANALYTICS`。保存日期、term、zero rate及discount factor；以1D節點校驗日期override。負利率下DF可以大於1，不強制遞減。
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

| 階段 | 可接受的證據 | 仍不足以通過的證據 |
|---|---|---|
| 日期 | 指定reference date的原始回條、歷史規則版本及獨立確認；納入交易的日期需逐筆可追溯 | 當前metadata或僅少數樣本與模型相同 |
| 曲線 | 歷史曲線日期／基準／收盤時點、CSA幣別與FX basis一致校準、原合約殘餘期限及獨立估值對帳 | 同天期單一OIS報價，或只有兩條獨立OIS折現曲線 |
| 執行及成本 | 有效RFQ／成交方向、規模、時間、near／far cashflows、funding、margin及成本帳 | 每日mid或indicative bid/ask、任意固定成本假設 |
| 交易成立 | 凍結規則後、未看過期間的實際可執行逐日淨損益及資本占用 | Basis係數、當期重估正PV或程式測試通過 |
| 因果成立 | 公告／操作／交割及known-at分開、共同美元因子、直接幣別對比、前趨勢／placebo及可辯護的外生識別 | 政策操作與basis同時變動，或一幣顯著而另一幣不顯著 |

`REFERENCE_DATE`回算的交割日屬當前vendor規則的回溯計算，不能改稱歷史存檔。獨立OIS曲線分析資料可確認歷史折現節點的取得途徑，不能單獨證明實際CSA合約的公平價值。

## EUR交易帳的機械核對

`ledger_mark`要求pair、實際near／far、帶時區的估值與市場可得時間、execution／CSA／curve／funding／cost來源、已融資現金帳及剩餘現金流。缺任何必要輸入時，`net_pv_quote`保持null；未知或未來可得時間、非有限金額、已交割far或尚未發生的near會拒絕。

估值沿用`contract_pv_quote`，在quote currency加總剩餘現金流、已計息funded accounts與成本。測試可證明合成covered package的算術對帳及成本影響，回傳仍為`mechanical_valuation_only`，不會宣稱真實執行或策略獲利。現有7項EUR比較僅列候選與缺口，不製造交易日期、成交或淨收益。

ISDA／CSA簽署狀態與估值條款分別記錄。使用者已確認簽署兩份文件；尚未核實適用交易對手／生效期間、合格抵押幣別／資產、現金抵押利息及補繳門檻。成交與融資／費用紀錄亦尚未提供，因此本輪保持交易與因果狀態未成立。日後若取得資料，須先核實來源及對帳；不能因已簽署文件、檔名或手動填入來源欄位就自動升級交易狀態。

## 本地事件

RBNZ D12次一銀行日發布，FX swaps為雙向總額；不當作有方向淨注入。AUD既有存續名單須補已到期、增額、歷史公告版本與換匯證據。BoE銷售交易日與APF存量交割日分列；SGD票券公告、拍賣、發行及到期分列，缺有方向的操作資料時不推論MAS進場。

來源：[Bloomberg API欄位與request說明](https://data.bloomberglp.com/professional/sites/4/BLPAPI-Core-Developer-Guide.pdf)、[Bloomberg SOFR曲線490](https://assets.bbhub.io/professional/sites/10/LIBOR-Fallback-and-Transition-FAQ-July-2021.pdf)、[RBNZ D12](https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities)、[BoE操作結果](https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data)、[MAS bill拍賣欄位](https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx)。
