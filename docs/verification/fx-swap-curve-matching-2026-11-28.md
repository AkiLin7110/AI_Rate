# FX Swap同起訖日曲線與CSA情境：2026-11-28

使用者要求處理「OIS與FX swap都叫1M，但日期／計息可能不同」，並先採常見CSA做法研究。本輪新增按實際Near／Far查DF的流程，與未核實的CSA情境分開；沒有改寫原事件統計、補造曲線或宣稱真實交易成立。

## 實際執行結果

| 項目 | 證據及限制 |
|---|---|
| 日期配對 | 165組已取得的回溯日期中，6組EUR/USD具備同曲線日EUR €STR及USD SOFR節點；159組缺日期／幣別曲線，列入`curve-gaps.csv` |
| 原始曲線 | 1,488筆回條記錄包含20筆完全相同日期／DF的期限別名，對應1,468個唯一日期節點；合併運算，原始檔不變，衝突DF拒絕 |
| FX配對 | 6組有同日PX_LAST，可計算USD抵押情境的期間DF比率與指示性basis；每日收盤同步時間未核實 |
| 狀態 | 日期配對算術已核對；全期間CSA曲線、扣成本交易、因果效果均未成立 |
| 原研究 | `report.json` SHA256仍為`74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`，7項重現比較及所有空值淨PnL保留 |

2026-06-26的EUR/USD 1M：Near為2026-06-30，Far為2026-07-31，共31日。USD的Near／Far DF分別為0.99959556與0.99647494，期間比率0.9968781174，等價單利3.6367656%；EUR同日期等價單利2.1870536%。同日FX的情境basis約−3.0147bp，只是未同步／未核實CSA的診斷，不能當成可成交收益。

演算法為log-linear DF插值、拒絕外插與補前值。檢查負利率、DF大於1、34個日曆天及360／365年化、USD/SGD反向報價、重複／衝突／跨日期曲線、缺值不升級，以及已簽CSA條款保持待核實。實際12個幣別／期限區間DF與另一套QuantLib實作相符，最大差異0；這只證明計算一致，並非獨立市場估值對帳。

## CSA假設及市場證據

基準情境為USD現金、SOFR抵押利息、每日雙向VM、零門檻；MTA=0、補繳延遲0、現金haircut0與完美VM屬理想化設定，IM／IA未建模，不表示實際為0。獨立輸出`csa-scenario.json`，不改寫`contract-status.json`。使用者已確認簽署ISDA／CSA，但抵押資產、利息、補繳及適用交易範圍仍待核實。

[ISDA於2026-04-29公布的調查](https://www.isda.org/2026/04/29/isda-margin-survey-shows-leading-derivatives-firms-collected-record-1-6-trillion-of-margin-in-2025/)顯示2025年底樣本已收取VM金額的67.6%為現金；該數據沒有證明USD、SOFR或特定條款的合約數／FX swap占比，不能宣稱整組假設是「最多人簽的CSA」。實際若採EFFR、容許抵押幣別選擇或非現金抵押，須另取曲線及估計影響。方法見[曲線與CSA核實](../fx-swap-verification.md#同起訖日ois及csa基準試算)。

## 重現及輸出

```sh
./run.sh research:fx-verify report
./run.sh python -m unittest tests.unit.backend.test_fx_swap_curves tests.unit.backend.test_fx_swap_report_gates tests.unit.backend.test_fx_swap_verification tests.unit.backend.test_fx_swap_event_study tests.unit.backend.test_bloomberg_bridge
```

原頁：`.runtime/workspace/docs/research/fx-swap-five-pairs/report.html#curve-matching`，同目錄另有`verification.html`、`matched-curves.csv`、`curve-gaps.csv`、`csa-scenario.json`及含程式／回條雜湊的`verification.json`。原始行情、假設輸出及測試回條皆留於忽略目錄，不提交Git。

56項相關測試通過；桌面1440px及手機390px下，原報告與核實報告共4種頁面／尺寸組合皆無頁面錯誤或整頁溢出，表格與檔案連結通過檢查並目視確認桌面內容。原統計雜湊與已簽CSA待查狀態保持不變。測試紀錄位於`.runtime/logs/fx-verification/curve-matching-*.log`、`curve-quantlib-check.json`，版面紀錄位於報告同目錄的`curve-matching-browser-check.json`。

完整`./run.sh verify`首次在限制沙盒內因無法綁定127.0.0.1及啟動瀏覽器而出現23個環境錯誤；允許隔離本機測試服務後重跑退出0，190項前端、718項後端、lint、Python lint、typecheck、build與format均通過。五個相關Python檔案亦通過Black檢查。既有fontTools與大型bundle提示為非阻斷警告，未因此安裝依賴或更改無關程式。

判定為**verified with limitations**：日期配對流程及有限樣本的數學一致性已驗證；實際CSA適用性、全期間曲線及同步報價、可成交成本和因果識別尚未驗證。
