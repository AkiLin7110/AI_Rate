# FX Swap 參考資料整合 Dashboard 驗證

日期：2026-12-07（Asia/Taipei）。結論：**verified：研究內容與互動呈現已驗證；券商展望保留預測身分，不視為即時行情或已實現績效。**

## 需求、來源與實作範圍

使用者要求依 `FX SWAP/FX Swap_參考資料/` 修改 dashboard。原頁主要根據 2026-11-10 五幣對流動性報告；本次沿用原 React 工作台，補上三支柱、曲線傳導與季節性，沒有新增 API、資料遷移、行情擷取或回測計算。

本機來源：

- `XCCY_2.pdf`（Wells Fargo Macro Strategy，2026-11-23）：p.1–3／Figure 1 的三支柱、四幣別前端與長端框架。
- `XCCY_ 2027 Seasonality View.pdf`（同日）：p.2、4、6、8、10、12／Figure 1–6 的「Our call」，以及相鄰評論頁。
- `XCCY_FX_Swap_討論紀錄與接手摘要_2026-12-07.md` 與 `XCCY_FX_Swap_對話接手摘要.md`：補充五幣別監控機制、長短端傳導、Repo／MMF／準備金及口徑限制。

原件、擷取文字與頁面截圖維持在既有忽略路徑，不提交授權 PDF、行情資料庫或二進位產物。`.gitignore` 已涵蓋 `FX SWAP/`、`.runtime/`、資料庫、PDF、快取及測試產物，本次無須增加規則。

## 實作與相容性

| 區域 | 結果與依據 | 相容性／限制 |
| --- | --- | --- |
| `fx-xccy-research.ts` | 各來源日期、三支柱、四個短端傳導環節、天期邊界、四幣別框架、五幣對補充與六幣別月表 | 靜態研究資料；不連接交易或統計引擎 |
| `fx-xccy-panels.tsx` | 資金框架、幣別補充、全年／單月季節性與缺口提示 | 沿用 Panel／表單樣式；表格在窄螢幕內捲動 |
| `fx-liquidity-page.tsx` | 新增 XCCY 與季節性分頁，總覽按本幣帶入，補齊分頁 ARIA 與方向／Home／End 鍵 | 原有試算與分頁保留；來源說明改為區分原摘錄與補充摘要 |
| `fx-desk-note.tsx` | 商品旁研究卡加入同一份幣對機制與來源 | USD/JPY 仍不套用五幣對卡；JPY 的新增內容在 XCCY 分頁 |
| 測試 | 新增五項前端研究測試，擴充原 FX 流動性瀏覽器測試 | 缺 1M 行情案例只清除測試資料副本，避免受本機既有行情影響 |

季節性共 6 × 12 × 3 = 216 個方向。逐格視覺對照六份 PDF 表的「Our call」；未將相鄰的 2022–25 月均值符號當成 2027 觀點。1y1y／3y2y／5y5y 是 forward XCCY basis 天期，不能解讀成短端 FX Swap points 或即期匯率方向。單元測試另抽查各表觀點與歷史均值分歧的月份。

NZD、SGD 未有原報告逐月方向；從五幣對總覽進入時直接顯示其資料缺口，也可手動切換六個有資料的幣別。本幣資金機制仍可在總覽閱讀。

Local Funding Basis、CCS basis、tenor basis、AUD BoB 分開說明，並保留 USD/SGD 反向報價、CSA／抵押、日數與 value dates 的核對條件。RBNZ D12 雙向總額與 D10 月頻淨影響、MAS 沖銷效果及 LDI 傳導條件均明示。

## 執行檢查與驗收

| 檢查 | 命令／動作 | 結果 |
| --- | --- | --- |
| 全專案回歸 | `./run.sh verify` | exit 0；lint、Python lint、型別、前端 209／209、後端 856／856、建置及格式檢查通過 |
| 最後文字調整後 lint | `./run.sh lint` | exit 0 |
| 瀏覽器驗收 | `./run.sh python -m tests.e2e.test_fx_liquidity_browser` | exit 0；無 pageerror |
| 最後測試調整格式 | `.runtime/python/bin/python3 -B -m ruff check tests/e2e/test_fx_liquidity_browser.py` 與 `black --check` 同檔 | exit 0 |
| 差異檢查 | `git diff --check` | 通過 |
| 原文視覺核對 | Poppler 渲染主題 p.1–3 及六個季節性表 | 核對全部方向；發債／準備金評論以摘要保留條件 |
| UI 視覺檢查 | 桌面框架／季節性、dark 狀態、390px 手機及捲動後催化因素截圖 | 新內容可讀；手機無頁面水平溢出，表格可鍵盤捲動 |

瀏覽器另外驗證：六幣別各 12 列、AUD 一月三天期方向、五月篩選、NZD／SGD 無表格、總覽 NZD 帶入、分頁方向鍵與焦點、五組 CIP 教學案例一致、AUD 3M Bloomberg 預填與 Basis 修改、缺 1M 提示、Turn／情境／晨會頁面回歸。

開發過程修正了瀏覽器測試的正規表示式及狀態元素定位範圍。既有測試原先假設本機沒有 AUD 1M 行情；改為在隔離資料副本明確建立該缺口後，全流程通過。未刪除或修改正式行情。

## 證據與限制

- `.runtime/logs/fx-xccy-verify.log`：完整回歸紀錄；建置保留既有大型 bundle 提示。
- `.runtime/logs/fx-xccy-final-lint.log`：最後 lint。
- `.runtime/logs/fx-xccy-browser.log`：最終瀏覽器紀錄。
- `.runtime/workspace/docs/qa/fx-liquidity/results.json`：六幣別、篩選、缺口、鍵盤／手機及原試算的通過回條。
- 同目錄 `xccy-framework.png`、`xccy-seasonality.png`、`xccy-dark.png`、`xccy-mobile.png`、`xccy-mobile-catalysts.png`：視覺證據。
- `.runtime/tmp/fx-reference/`：本輪原文擷取與 PDF 頁面渲染。

原表與評論的個別 ES 金額、發債曲線敘述存在不一致，本頁不拼成精確現金流或即時訊號。政策、發債與選舉相關條件均作為 2026-11-23 報告假設，不代表已另行核實的官方 2027 行事曆。本次沒有改變歷史策略結果、成交假設或因果驗證等級。

回復可按相依順序撤銷本輪 UI、研究資料與測試／文件提交；無資料庫遷移或需要回填的數值。
