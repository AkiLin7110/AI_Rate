# FX Swap核實證據：2026-11-28

## 驗證目標與結果

依使用者指定順序，先核實交割日、曲線及成交成本，再評估NZD／AUD及GBP／SGD事件。使用者後續確認已簽署ISDA及CSA；尚未提供適用CSA估值條款，以及內部RFQ、成交確認與融資／費用原始紀錄。本輪完成公開／Bloomberg資料的抽樣核實、機械交易帳與缺資料邊界驗證，不能升級為真實淨收益或因果證明。

| 項目 | 本輪證據 | 資料已核實 | 扣成本交易成立 | 因果解釋成立 |
|---|---|---|---|---|
| 交割日 | 11個指定日期×五幣別×三天期，共165組near／far；Bloomberg回算與QuantLib模型全部一致，缺失0 | 限樣本部分核實 | 未成立 | 未成立 |
| 曲線 | 2020-03-16及2026-06-26，EUR €STR與USD SOFR合計1,488筆歷史節點；1D日期校驗通過 | 歷史獨立OIS樣本已取得，CSA估值仍未核實 | 未成立 | 未成立 |
| ISDA／CSA | 使用者確認兩份文件已簽署；適用範圍、抵押幣別、利息及補繳條款待核實 | 已確認簽署；條款未核實 | 未成立 | 未成立 |
| 成交／成本 | 使用者確認缺原始紀錄；本機position_executions為0筆 | 未核實 | 未成立 | 未成立 |
| NZD | 官方定義已查核；D12直接下載仍403，瀏覽器下載未確認完成 | 歷史序列未取得 | 未成立 | 未成立 |
| AUD | 既有Kangaroo表441筆，為存續名單；缺歷史known-at／已到期與增額完整性 | 部分核實 | 未成立 | 未成立 |
| EUR候選帳 | 原研究7項重現比較已列入缺口清單；所有net PnL保持null | 僅行情／比較輸出及機械算術 | 未成立 | 未成立 |
| GBP／SGD | 官方日期定義已查核；BoE原檔直接下載403，缺完整逐日操作輸入 | 定義層核實 | 未成立 | 未成立 |

「未成立」表示證據不足或尚未完成檢驗，並非已證明無效果。165組日期僅為當前vendor規則的reference-date回算，未寫入舊研究的vendor歷史日期表，也未改寫原7項比較結果。

## 可重現核實

```sh
./run.sh research:fx-verify dates
./run.sh research:fx-verify curves
./run.sh research:fx-verify report
```

報告：`.runtime/workspace/docs/research/fx-swap-five-pairs/verification.html`。同目錄含JSON、日期／曲線CSV、EUR候選缺口CSV及原始回條副本。每個證據檔、程式與來源研究報告皆記SHA256；原始資料與回條不提交Git。方法見[核實流程](../fx-swap-verification.md)。

實際取得的欄位證據：

- `SETTLE_DT`說明列出`REFERENCE_DATE` override。指定2020-03-16，EUR spot／1W分別回傳2020-03-18／2020-03-25；指定2026-06-29則為2026-07-01／2026-07-08。
- 直接`HistoricalDataRequest`查`SETTLE_DT`回傳`NOT_APPLICABLE_TO_HIST_DATA`。transport成功不代表欄位可用，錯誤保留於回條。
- 曲線名稱回條確認`YCSW0514 Index`為EUR OIS ESTR、`YCSW0490 Index`為USD SOFR (vs. FIXED RATE)。`INTEREST_RATE_CURVE_ANALYTICS`配合reference date取得指定歷史日期及折現因子；未將default當前曲線作歷史使用。
- 另外核對`YCSW0159 Index`為AUD、`YCSW0141 Index`為GBP、`YCSW0234 Index`為CHF。這些幣別回條不能單獨證明其基準／CSA適用性；沒有用CHF曲線取代NZD。
- 欄位服務確認`SWAP_CURVE_NODES`為未知欄位；沒有依未核實代碼填入資料。`SW_CURVE_DT`文件亦非通用OIS歷史日期保證。

## 交易帳及因果邊界

機械交易帳使用剩餘日期現金流、兩幣別已融資現金帳、提供的抵押／basis一致DF及quote-currency成本。合成covered package可核對到0，增加成本後淨值降低；缺成本來源或funded account時返回null。未來可得時間、無時區資料、不合法日期或非有限金額拒絕。這只能驗證程式契約，沒有真實成交核對或策略獲利證據。

進一步因果檢驗仍需完整known-at事件、公告／結果／交割分離、共同美元因素、固定原合約與相鄰期限對照、前趨勢／placebo，以及可辯護的外生識別。兩條獨立OIS歷史曲線不等同真實CSA下的跨幣別估值；跨市場報價時間亦尚未對齊。

## 執行檢查

| 命令／檢查 | 結果 |
|---|---|
| `research:fx-verify dates` | 退出0；165組、0缺失、0模型差異 |
| `research:fx-verify curves` | 退出0；1,488節點、0缺失，重跑使用原請求回條 |
| `research:fx-verify report` | 退出0；三層狀態、原始回條、JSON／CSV及雜湊齊備 |
| 研究核實／研究核心／Bloomberg三模組 | 44項全數通過 |
| `./run.sh verify` | 退出0；190項前端、706項後端、lint、Python lint、typecheck、build及format通過 |
| Black check | 6個相關Python檔案通過 |
| 報告Playwright與目視檢查 | 1440px及390px通過，無頁面錯誤或整頁橫向溢出；手機表格保留可讀欄寬並在容器內水平捲動 |
| 檔案完整性 | 程式／來源研究／每個回條SHA256相符；7個候選net PnL全部null |

簽署狀態澄清後，新增「已簽署不等於估值條款、執行及淨收益已核實」回歸案例，相關三模組共45項通過；Python lint及Black通過。重新產生報告，核對簽署已確認、三項條款待查、淨交易狀態維持未成立，並完成桌面顯示及程式／回條雜湊檢查。前述190／706項為前版完整核實記錄，本次小範圍澄清未重跑全套。

原研究頁更新：使用者指定的「尚未通過的交易與因果資料門檻」已直接顯示165組日期、1,488筆曲線與ISDA／CSA狀態，並加入near／far查詢、Bloomberg Excel寫法、7天及34天的回條範例，以及`Far−Near`與ACT/360／ACT/365F年化分母說明。核實輸出後自動同步原頁；僅來源計算JSON雜湊相符才載入，過期／不合法回條不升級狀態。新增匹配與過期回條、計息範例、原統計不變及同步命令的回歸案例，四模組共48項與Python lint通過；桌面1440px及手機390px檢查無頁面錯誤或整頁溢出。`refresh-report`退出0、未重算統計；原7項比較及計算JSON保持不變，本頁狀態與版本另存`report.view.json`。

本輪未重跑舊Dashboard的全站E2E；其前端程式未修改，新報告另外做雙尺寸瀏覽器驗證。既有build的大型chunk提示仍為警告，未阻擋建置。

綜合判定：**verified with limitations**。程式及有限範圍資料核實已完成；全期間交易可執行性、真實成本損益及因果效果仍未成立。
