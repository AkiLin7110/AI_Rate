# NZD現金資料取得與解讀修復：2026-11-28

使用者要求同時修復D12下載失敗及將央行資料用作交易訊號的解讀問題。直接HTTP重試仍有403，一般無頭瀏覽器亦顯示存取受限；依官方自動存取User-Agent格式測試D10則逾時。透過標準in-app browser的官方頁面下載，已實際取得兩份可解析XLSX。可證實的原因界線是存取途徑不同；底層網路／WAF原因未確立，不把403解讀為資料不存在，也不聲稱已修復直接HTTP。

## 已取得及分開保存的資料

| 資料 | 實際範圍 | 意義及限制 |
|---|---|---|
| D12日資料 | 1999-03-17至2026-11-26，共6,958筆 | 日終settlement cash及相鄰觀測餘額變化；不是央行操作淨額 |
| D12 Total FX swaps | 2020-03-20至2026-11-26，共1,675筆數值 | 雙向總額；先前5,283筆保持缺值；2020年起54筆缺值不補0 |
| D10月資料 | 1999-04至2026-09，共330個月 | Net FX swaps and basis swaps有正負方向，仍為月度現金影響，含basis swaps及到期等效果，不展開為每日新交易 |
| SRF本金流代理 | 253個正分配額，506腿 | 正分配交易日2022-07-20至2024-09-27；交割日回收NZD、到期歸還本金，非FX swap或全系統淨注入；不含利息，近期缺列不當作0 |
| 2020年起研究範圍 | 日資料1,729筆、月資料81個月 | 僅新來源整理，不改寫原7項跨期重現比較或原統計 |

原檔SHA256：D12為`aac5b43d58b23af2be1ade1d108fd77fb0301f4b6e2a2bdef7206bd13e1fc9d6`；D10為`0c8b30964ae2d09fca84300e12fd891b4452abf67046a169a9745c6eef0aa12b`。原檔保持不變，按雜湊保存，記錄來源sheet／row及解析程式版本。匯入後讀取會核對原檔雜湊；解析程式改版需重匯，避免沿用舊推導。

## 時序與因果界線

D12依官方次一銀行日規則；D10依次月最後工作日規則，使用當前QuantLib Wellington日曆推算發布日，再推到下一銀行日00:00作保守可得時間代理（Pacific/Auckland，隨夏令時間）。例如2026-09月資料推算於2026-10-30發布，保守候選時點為2026-11-02T00:00:00+13:00；不能在9月底使用該月數字進場。精確歷史時刻未取得，當前下載也不能當point-in-time資料庫，`historical_publication_verified=false`、`verified_trade_signal=false`。

央行淨NZD現金流應按實際交割日合計「支付NZD－收到NZD」，包括兩端及實際金額。D12總額沒有這些拆分，`net_fx_injection_m`保留空值。Settlement cash餘額變化可能同時受政府收支、債券／票券交割、其他央行工具等影響；央行也可能回應市場壓力。公布事件與實際交割事件應分開，後續仍需美元、OIS、日曆及其他現金因素控制、前趨勢／placebo／跨幣別差異與可辯護的外生識別。

## 核對差異及驗證

全歷史有38組官方相鄰觀測與當前日曆不同，可見地方假日等日期差異，未逐筆確認原因，不直接判為缺資料。D12與D10月末餘額比較330個月，有14個月差異超過NZD100萬元的檢查容差；2020年後80／81個月在容差內，2024-12差異約36.2733百萬元，尚待解釋。原值不改，該月份加註`cross_source_month_requires_review=true`。資料不一致的原因不能由目前兩份原檔直接判定。

71項相關測試通過，包含混合日期格式、0／缺值符號分離、總額不轉淨額、月度有向欄位跨2008年版型、SRF兩端及日期、假日／DST／可得時點邊界、原檔改動拒絕、CLI匯入及原頁同步且舊統計不變。Python lint通過；未新增依賴或修改官方工作簿。

`./run.sh verify`退出0：190項前端、733項後端、lint、Python lint、typecheck、build及format通過，五個相關Python檔案通過Black檢查。補充總額欄缺值範圍與SRF歷史涵蓋說明後，另重跑10項解析／報告測試通過。獨立XML讀取器逐列核對6,958筆日餘額、1,675筆總額與330個月淨額／結存欄位，253組SRF兩端本金相抵核對通過；這是原檔欄位與算術驗證，不是交易或因果證明。

兩份HTML的NZD區塊、六個資料連結、五份CSV筆數、來源副本與程式雜湊、原統計雜湊及既有假設成交設定均經本機核對通過，記錄於`nzd-output-check.json`。瀏覽器安全政策拒絕開啟本機`file:`報告，因此本輪未完成新報告的目視／響應式檢查；上述核對不替代目視驗證。

判定為**verified with limitations**：原檔取得、列級資料意義與保守時序整理已完成；歷史精確發布時刻、日頻FX swap有向現金流、跨來源差異解釋，以及完整交易／因果證據仍未成立。

```sh
./run.sh research:fx-verify nzd --d12-file /path/to/hd12.xlsx --d10-file /path/to/hd10.xlsx
./run.sh research:fx-verify report
```

原頁：`.runtime/workspace/docs/research/fx-swap-five-pairs/report.html#nzd-liquidity`。同目錄含五份NZD CSV及`evidence/nzd/`原檔；完整列級來源及時序存於`evidence/nzd-evidence.json`。原始檔、授權行情與核實產物不提交Git。既有`downloads.json`保留當時403紀錄，修復路徑及當前官方頁比對另記於`nzd-download-repair.json`。

來源：[D12定義與原檔](https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities)、[D10定義及發布規則](https://www.rbnz.govt.nz/statistics/series/reserve-bank/influences-on-settlement-cash)、[設施現金方向](https://www.rbnz.govt.nz/financial-markets/domestic-markets/our-monetary-policy-implementation-framework/key-facilities)、[D3公開操作說明](https://www.rbnz.govt.nz/statistics/series/reserve-bank/open-market-operations)、[官方自動存取與使用規則](https://www.rbnz.govt.nz/about-our-site/terms-of-use)。D3說明操作可有注入／回收方向，尚不能提供本輪缺少的完整日頻FX swap逐筆淨交割資料。
