# Dealer bid／ask假設成交：2026-11-28

使用者要求「無法考證他是否可以成交，先預設會成交」。本輪將Dealer門檻改為研究假設通過，RFQ規模、有效期與對手接受紀錄不再阻擋本研究情境；真實成交是否發生仍獨立標為未核實。

## 採用的情境與執行結果

| 項目 | 本輪結果 |
|---|---|
| 基準假設 | 有效bid／ask全額成交，拒單率0、額外滑價0；日報價視為共同快照，容量不另限制 |
| 本金 | 每筆100萬基準幣作標準化，非實際下單或容量證明 |
| 方向 | 近買／遠賣基準幣用points bid，近賣／遠買用ask；USD/SGD的報價幣為SGD |
| 現金流 | matched-base swap共用near匯率reference，spot中點僅作reference，far採該方向points；價差已嵌入far，不重複扣費 |
| 敏感度 | 以points mid為中心放大1／2／3倍價差；2／3倍為壓力設定，非實證成本估計 |
| 報價樣本 | 165組指定日期，150組有完整同日spot及points bid／ask；15組為2026-11-27未擷取報價，不補前值、不用mid補成交 |
| 假設成交 | 基準兩方向合計300筆，各幣對60筆；含三種價差共900筆。不是策略進出場或勝率樣本 |
| 尚未假設 | 融資、roll、額外避險及資本成本不當作0；原合約剩餘日期與策略訊號時序仍須處理 |

合成算例：EUR/USD points為10／12、near reference為1.1。近買／遠賣EUR，far報價為1.101；反向則為1.1012。每筆100萬EUR，兩方向相對mid價差成本各100 USD，反向合併far現金流為−200 USD。這只是同報價反向現金流核對，沒有融資／折現或跨日策略損益含義；實際報價僅留於忽略的本機輸出。

`ledger_mark`在明示成交情境下只略過`execution_source`，其餘成本、融資現金帳、CSA及曲線輸入檢查保留，返回`execution_assumed=true`及`execution_verified=false`。沒有啟用授權回條的呼叫保留原行為。原研究`report.json`雜湊與7項重現比較不變，`panel.executable=false`保留實際成交未核實的原含義，假設另存。

## 核對與產物

64項相關測試通過，涵蓋明示授權、關閉情境、兩腿方向、負points、五幣對及SGD單位、1／2／3倍價差、名目本金縮放、缺值／倒掛／不合法日期、不重複計費，以及假設只放行成交來源而不放行其他缺失。用Decimal另核對450組反向現金流，最大差異為報價幣0.0000000002；所有900筆`net_pnl=null`及`execution_verified=false`。

原頁及核實頁於1440px、390px共4種組合通過瀏覽器檢查，無頁面錯誤或整頁橫向溢出，並目視確認桌面內容。Dealer門檻顯示「研究假設通過」，EUR候選所需輸入不再列`execution_source`；三層證據中完整資料、真實扣成本交易及因果均未自動升級。

`./run.sh verify`退出0：190項前端、726項後端、lint、Python lint、typecheck、build及format通過；五個相關Python檔案另通過Black檢查。測試使用隔離的本機HTTP及無頭瀏覽器，不連線券商送單。既有fontTools及大型bundle提示為非阻斷警告。

依`verify-change`判定為**verified with limitations**：成交假設與現金流計算已驗證，真實成交未核實；完整融資／roll／資本等成本、策略進出場及因果仍待完成。

```sh
./run.sh research:fx-verify report
./run.sh python -m unittest tests.unit.backend.test_fx_swap_execution tests.unit.backend.test_fx_swap_curves tests.unit.backend.test_fx_swap_report_gates tests.unit.backend.test_fx_swap_verification tests.unit.backend.test_fx_swap_event_study tests.unit.backend.test_bloomberg_bridge
```

原頁為`.runtime/workspace/docs/research/fx-swap-five-pairs/report.html#execution-assumption`。同目錄含成交假設JSON、`assumed-fills.csv`、`execution-gaps.csv`、`verification.json`與`execution-assumption-browser-check.json`；原始授權回條及測試日誌位於`.runtime/logs/fx-verification/`，皆不提交Git。撤回情境可將原始`execution-assumption.json`的`enabled`改為false再重建報告，原始研究不變。

為什麼報價本身不能當真實成交證據：價格可能只有指示性、未包含特定金額及有效時段，電子市場也可能在報價後接受／拒絕請求，見[FX Global Code原則17](https://www.globalfxc.org/uploads/fx_global.pdf)。本輪依使用者要求直接假設成交，不以此理由繼續阻擋研究；該假設亦不會向券商送出任何訂單。
