# AUD發債日收盤可得假設與事件整理：2026-11-29

使用者指定發債日當天收盤可取得資訊。本輪依此建立明確的研究假設，可得時間不再阻擋事件整理；不把這項指示當成已取得逐筆歷史發布回條，也不代表當日收盤可同時成交。

## 日期、金額與研究範圍

唯讀讀取既有`kangaroo_deals`，原採集器`bloomberg_kangaroo_deals`把`ANNOUNCE_DT`存為`pricing_date`、`FIRST_SETTLE_DT`存為`settlement_date`。因此新表分開列公告與首次交割日，真正pricing未核實。本輪以首次交割日作發債日代理；不是把公告日改名為pricing，也不以今日擷取時間作歷史可得時間。使用Australia/Sydney日級收盤假設，不編造精確收盤時刻。

從日期嚴格晚於發債日的第一筆AUD spot PX_LAST報價整理候選日；各swap tenor及OIS仍須另外配對。若公告或交割日缺失／不合法，列缺口而不自動互相替代。樣本前發債不推遲成樣本首日；樣本後無下一筆報價則列缺口，不回填。

當前AMT_ISSUED未核實為逐次原發／增額金額，所以不作金額加權。事件value=1只表示有發債日事件，同一候選報價日多筆債券仍只計1；不代表發行金額或換匯方向。同security、同日期的重複快照合併，金額變更不自動製造增額；不同日期的同security衝突隔離待查，不冒充逐次增額歷史。歷史tranche金額與signed FX flow均保持null。

二元化只能避免把未核實的當前金額帶回歷史，不能消除存續偏誤。已到期／退出指數的債券與逐次增額仍未完整補回；適用範圍是這份現有名單。換匯比例、方向與時刻均未假定，不把BIS季度資料拆成逐日事件。事件CSV尚未自動匯入原研究，沒有產生新策略損益或因果估計。

## 實際取得及核對

名單441筆、來源security ID亦441個，首次交割日2016-06-09至2026-10-23。AUD spot報價樣本2020-01-01至2026-11-26；360筆對齊為231個二元事件，81筆早於樣本而剔除。原始六欄按SHA256保存為`aud-source-3a576070137621695645ef0fff2f7726b9c6992b348a266de64157ea0fdece95.json`；保留原始當前金額但不輸入事件值。

`aud`指令建立`aud-assumption.json`及`aud-evidence.json`，記錄原列與AUD報價日曆雜湊、解析程式版本及列級來源。讀取時核對來源、程式及假設，修改後需重整。`report`更新原頁`#aud-issuance`與核實頁，輸出`aud-events.csv`、`aud-security-events.csv`、`aud-event-gaps.csv`。不改寫舊AUD資料庫、舊AUD套件回測或原研究事件表，原7項候選不變。

## 驗證

- 新增8項測試；與日期／核實／NZD／成本回歸共35項通過。涵蓋明確授權、同日收盤禁用、公告與pricing分離、金額變動／重複不產生增額、二元聚合、樣本前後／缺值／日期衝突、來源及假設改動拒絕、唯讀資料庫、CSV可匯入與原頁同步。
- `./run.sh verify`退出0：190項前端、748項後端、lint、Python lint、typecheck、build及format通過。五個相關Python檔案Black檢查通過；未新增依賴。既有fontTools及大型bundle警告未使檢查失敗。
- 獨立唯讀SQLite逐列核對441筆原資料，另以日期清單直接找下一筆報價，核對360筆對齊及231個事件；未使用原事件整理函式自行證明結果。81筆缺口均為樣本前事件。
- HTML區塊及五個資料連結、三份CSV筆數、來源及程式雜湊通過。原`report.json`雜湊保持`74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`；NZD資料與540組基準成本輸出保留。證據存於`aud-output-check.json`。
- 本輪未做新報告目視／響應式檢查，既有瀏覽器`file:`政策限制仍保留；結構與連結核對不替代目視驗證。原始行情及生成產物仍由`.runtime`忽略規則排除。

判定為**verified with limitations**：發債日收盤可得假設、部分名單二元事件整理與時序驗證已完成；完整歷史宇宙、逐次增額、實際換匯及因果解釋未成立。

```sh
./run.sh research:fx-verify aud
./run.sh research:fx-verify report
./run.sh python -m unittest tests.unit.backend.test_fx_swap_aud_events tests.unit.backend.test_fx_swap_report_gates tests.unit.backend.test_fx_swap_verification tests.unit.backend.test_fx_swap_nzd tests.unit.backend.test_fx_swap_costs
./run.sh verify
```
