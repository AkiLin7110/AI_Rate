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
