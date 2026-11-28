# 五幣別事件研究實跑：2026-11-28

## 範圍與已完成

依使用者採用的方法執行五幣別 FX swap 研究。隔離的新行情資料庫為 `data/fx_swap_research.sqlite3`，不修改 Dashboard、正式部位或舊 AUD 套件重現回測。

- 請求期間：2020-01-01 至 2026-11-26，以已結束的紐約交易日為上限。
- Bloomberg：82 組 security／field，共146,922筆觀測，全部新擷取、不補值，沒有使用舊庫 fallback。
- 1M basis：EUR／GBP／AUD／NZD 自2020-01-01起；SGD 自2020-05-07起，皆到2026-11-26。SGD 1W 無已核實 OIS，未估計。
- 逐日 panel：24,382筆；828個事件×幣別估計、1,512個直接幣別對比，另有932筆年度凍結方向診斷。
- 2024年後驗證樣本：26個對比通過 FDR<5% 及兩幣別至少8個事件群集；其中7個在2020–2023與2024起兩段同向，且兩段均通過 FDR及群集門檻。
- 7個對比集中在 EUR 短端跨月相對 AUD／NZD，以及部分跨季差異。不同持有期不代表不同獨立交易策略；這是 calendar-model 條件關聯，不是可成交損益。

報告與全部係數位於 `.runtime/workspace/docs/research/fx-swap-five-pairs/`；行情、報告、截圖與資料回條皆忽略 Git。方法及重跑命令見 [fx-swap-research.md](../fx-swap-research.md)。

## 擷取失敗與修正證據

原歷史腳本接近 Parallels 的命令長度限制：單一 security 的 quoted loader 約3866字元，四檔約3918字元，出現逾時或無回應。較短的 reference 請求可連線，且五幣別1M `FWD_SCALE=4` 成功。

新增預設關閉的 `compact_worker`，只移除可信 PowerShell 腳本的整行註解及空白；金融請求參數不變。精簡後四檔及二十檔真實批次成功。重試只改傳輸 nonce，不移動起訖日期。成功回條可續用，也能以較大 batch 補足尚未涵蓋的 security。

最終資料稽核 `unresolved_requests=0`。早期失敗仍有本機日誌，不將失敗改稱成功，也不以參考資料回填歷史。

## 尚未通過的門檻

- 歷史 vendor-confirmed near/far dates 為0筆；目前用 QuantLib聯合日曆、T+2、Modified Following、EOM重建，明示為模型。
- 短 OIS 單利近似不能代表與 FX 起訖日期／CSA完全匹配的折現曲線。
- 日資料 bid/ask 不代表同時可成交的 RFQ、size、時間戳或信用額度。
- RBNZ D12 XLSX回應403，未取得完整 settlement cash事件；雙向FX swap總量不等同淨注入。
- 舊 Kangaroo 名單有存續與增額偏誤，缺歷史 known-at；沒有把它用於本次可交易績效。
- 尚無經核實的 GBP／SGD操作事件歷史，也沒有完整 funding、roll、capital cost及已融資near-leg帳。

因此 `net_pnl_status=blocked_missing_inputs`。勝率、Sharpe、淨損益、最大回撤、同時占用本金、損益兩平成本保持 null；不聲稱已完成可成交策略回測或得到無風險獲利。

## 已執行驗證

| 命令／檢查 | 結果 |
|---|---|
| `./run.sh research:fx-swap run --start 2020-01-01 --end 2026-11-26` | 退出0，完整輸出HTML／JSON／CSV與SHA256 |
| `./run.sh research:fx-swap audit` | 退出0，146,922筆，不補值來源，未解決請求0 |
| `./run.sh python -m unittest tests.unit.backend.test_fx_swap_event_study tests.unit.backend.test_bloomberg_bridge` | 34項全數通過（含完整管線已知效果回復、空資料績效及事件／日期雜湊案例） |
| 五組研究／Bloomberg／監控／AUD相關模組專項測試 | 63項全數通過（新增外部事件案例前執行） |
| `./run.sh verify` | 退出0；190項前端、694項後端、lint、Python lint、typecheck、build、format均通過 |
| `./run.sh lint:python` | 最後變更後重跑通過 |
| `./run.sh format:check` | 通過 |
| Python black check（8個變更相關檔案） | 全部通過 |
| `./run.sh test:e2e` | 序列重跑退出0，12組瀏覽器套件全部通過；主流程82項檢查，無頁面錯誤 |
| `./run.sh python -m tests.e2e.test_fx_swap_analytics_browser` | 退出0，額外FX Swap分析／回測／資金占用瀏覽器檢查通過 |
| `./run.sh python -m pip check` | 無依賴衝突 |
| Playwright本機報告檢查 | 桌面1440px及手機390px均通過；5張表、沒有頁面錯誤或整頁橫向溢出，截圖已目視核對 |

完整後端測試首次因sandbox禁止本機socket發生環境錯誤，允許本機測試連接埠後得以執行。既有 `test_home_crawlers.HomeDOMTests.test_full_feed_pages_validate_and_checkpoint_original_pdfs` 使用固定2026-10-23的報告，會隨當天日期超出初次爬取30日視窗。僅固定該離線測試的HomeRun時鐘，保留原本下載數、原版PDF與checkpoint斷言，未改正式爬蟲。修正後單項及694項完整後端測試全數通過。另新增的兩個研究回歸案例在最終34項專項中通過。

GBP參考工作簿以唯讀方式檢查，未執行巨集或改檔。可找到日期、即時Bloomberg公式、CF現金流與Broker Fee頁，但它們尚未核實為2020年至本次樣本截止日逐日完整的殘餘期限曲線、可成交RFQ、避險與融資現金帳。原有短期BDH查詢亦不能替代五幣別全期間資料，因此淨損益門檻維持未通過。

瀏覽器套件前兩次曾因共識載入逾時，以及其他並行run.sh同步設定觸發Vite重新載入而中斷。從dev.log確認tsconfig／vite.config／index.html重載後，停止同步檔案，以單一流程完整執行12組套件，全部通過；沒有延長測試逾時、刪除案例或改弱斷言。

最終HTML／JSON的程式SHA256已逐項與交付原始碼核對相符。輸入SHA256包含行情、匯入value dates與events；缺資料的績效欄位均為null。

綜合判定：**verified with limitations**。資料擷取與有明示假設的事件診斷已運行；可成交淨損益與缺失的本地事件策略尚未驗證。
