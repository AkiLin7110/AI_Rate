# 券商研究更新與錯誤處理

「每日更新研報」會執行 BofA、Barclays、JPM、Morgan Stanley、Nomura、ANZ、HSBC。更新採手動觸發，沒有自動排程。單家失敗不會停止其他券商。

## 抓取範圍

預設取得登入後首頁／訂閱列表中的所有原始研究 PDF，不限日報、週報或資產類別。頻率僅用於分類，不再作為下載白名單。未知頻率顯示「研究報告」；沒有官方資產類別的報告顯示「未分類研究」。

BofA 是使用者指定的例外：**只收 Liquid Insight → FX Swap（`fx_swap`）及 Global FX Weekly → FOREX（`forex`）**，來源統一為 **BofA**。Liquid Insight 不假設固定出刊頻率；Global FX Weekly 分類為週報。既有「外匯／EM」（`fx`）維持獨立篩選。

| 券商     | 首頁入口                                                         | 下載方式                                                                                           |
| -------- | ---------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| BofA | `https://markets.ml.com/researchlibrary/global-fx-strategy` | Microsoft Edge＋BofA 登入橋接；Periodic 中兩個指定系列的 read more reports、實際 Next page 分頁及官方原始 PDF；同列表的 Conference Call 等其他系列略過 |
| Barclays | `https://live.barcap.com/BU/`                                    | 首頁文章、原始 PDF 連結；官方 metadata 只輔助確認該文章 PDF ID，不用無法核對訂閱範圍的列表替代首頁 |
| JPM      | `https://markets.jpmorgan.com/jpmm/#homepage`                    | 首頁及 iframe 的研究連結，沿用 Selenium 文章 iframe 與原始 PDF 下載器                              |
| MS       | `https://ny.matrix.ms.com/eqr/research/portal/home/global`       | 首頁文章與 `/rendition/pdf/` 原件                                                                  |
| Nomura   | `https://www.nomuranow.com/research/m/Home`                      | 首頁 publication 卡片與官方 PDF                                                                    |
| ANZ      | `https://research.anz.com/all_research`                          | 當前列表的實際文章卡片、原始連結與預覽視窗下載                                                     |
| HSBC     | `https://www.research.hsbc.com/ibcom/in/reach/servlet/ReachHome` | 首頁研究及對應 View All 列表，官方 `/R/` 原件                                                      |

只跟隨頁面實際提供的分頁／載入更多／同範圍完整列表。沒有可驗證的歷史範圍、列表結尾或最新日期排序時，回報「涵蓋尚未完整」，不能將首頁有限快照視為完整回補。首頁標題如 LATEST RESEARCH 不足以證明列表按日期由新到舊。

## 補抓、登入與保存

- 新版首次回抓30天。各家之後從上次完整成功時間向前重疊兩天，補到本次任務開始時間；出版日期以台北日期判斷。
- 舊版 last_run 不作為完整成功基準。來源視圖改變時重新回抓30天。
- 優先使用列表上架／更新時間；只有出版日期時，畫面註明可能無法發現延遲上架資料。
- 指定出版日期或關鍵字只影響該次任務，不推進一般更新的基準。
- 每家上限15分鐘；瀏覽器連續3分鐘無進度也會結束該家並接續下一家。失敗、逾時與部分完成不推進基準。每份通過驗證的下載保存檢查點，執行期間約每5秒將新成果入庫；程序中斷或服務重啟後可取回已完成的報告。
- 原件依 SHA-256 入庫；同標題、同日期的不同內容會保留。沒有可靠版本資訊時，補抓窗口內重新核對原件。同內容重跑不改寫既有摘要，也不冒充新增或內容更新。
- 24小時內重試未完成任務時，沿用該次凍結的回查窗口，核對本機雜湊後接續未完成文件，避免大型列表每次都卡在前15分鐘。窗口完成後，下一次一般更新重新核對重疊區間內的無版本 PDF，補查凍結時間之後的資料。超過24小時、來源視圖改變或檔案損壞時不沿用這份快取。
- BofA 以外的券商使用各家獨立 profile；日常 Edge／Chrome 的登入不會自動共用。按結果卡的「登入券商」完成人工登入，再按「重試更新」。
- BofA 使用已安裝的 Microsoft Edge 引擎及獨立 `edge-profile`。安裝 [BofA Edge 登入橋接](../integrations/brokers/bofa/edge-bridge/README.md) 後，更新先驗證保存的登入；失效時自動從日常 Edge 同步 Cookie，仍失效則開啟 BofA 研究頁恢復既有 SSO，再驗證並接續抓取。按「登入券商」也會自動同步及驗證，不需再手動按保存按鈕。
- 自動同步只在任務需要時執行，沒有背景輪詢或新增網站權限。工作程序建立短效、單次請求；只有符合該請求的橋接回應可在更新中寫入登入狀態，且寫入時尚未啟動爬取瀏覽器。過期、重複或不符請求均拒絕，逾時會清除請求並顯示登入未完成。
- Edge 已自動填入帳密時，橋接只在本次任務開啟的 BofA 登入分頁提交一次；不讀取輸入值。沒有自動填入或 BofA 要求 MFA 時需在其分頁完成。程式不保存帳密或讀取密碼資料庫，不會將 Cookie 保存成功當成登入成功，必須實際讀取研究列表。網路及頁面格式錯誤不觸發自動登入重試。
- BofA 狀態存於 `state/browser-state.json`，明確保留沒有到期時間的 Session Cookie；後續爬取沿用既有保存及 localStorage 流程。狀態與短效請求檔僅本機使用者可讀寫（0600），不納入 Git、不進入報告資料庫或文件快照；不直接讀取 macOS 保護的 Cookie／密碼資料庫。擴充功能原有保存按鈕保留為備用。
- `POST /api/crawler/bofa/edge-session` 僅接受本機客戶端及固定橋接擴充功能的 Origin，限制資料大小與 BofA 網域，並阻止與執行中的更新競爭；回應僅含筆數及狀態，不包含 Cookie 值。一般網站或 LAN 客戶端無法使用此匯入端點。
- BofA 下載及入庫都核對指定系列；原始 PDF 的標題 metadata 必須對應系列，且內容須有券商身分、標題與出版日期。來源連結只保存報告識別碼 `q`，移除收件者 `e`、存取簽章 `h` 等參數；不將使用者提供的私人範例連結寫進程式。
- 無下載權限、影音附頁及明確非研究內容列為略過；找不到原始 PDF、驗證失敗及分頁錯誤列為待處理問題。

## 摘要與交易主題萃取

- 新增或內容更新的研報入庫後，自動萃取四大維度（核心結論、關鍵數據、交易建議、原文依據）與交易主題；內容未變的重複研報不重跑。
- 只擷取原文句子並標示 `[Page N]` 頁碼。交易建議限作者明確提出的建議（如 we recommend、Favour、Take profit），行情描述與經濟預測不列入；原文沒有的維度留空，畫面顯示「原文未提及」或「無策略建議」，不補任何預設建議。
- 交易主題只收利率、外匯與信用部位，個股評等不列入；期間、中文說明等原文沒有的欄位留空。
- `zero_inference_json` 記錄萃取版本。API 啟動時在背景補萃取未萃取或版本過舊的研報；也可執行 `./run.sh research:extract`（加 `--check` 只列出各家待萃取篇數）。
- 先前由自動萃取寫入的摘要會被覆寫；從未萃取過的研報只補空白欄位，保留人工摘要。萃取失敗不影響入庫。

## 更新結果與錯誤

研報庫及爬蟲控制台共用每家結果卡，顯示回查日期、涵蓋狀態與發現／新增／重複／略過／失敗數。可展開錯誤階段、中文原因、HTTP 狀態、來源及處理建議。重新整理仍可讀取最近任務。

失敗類別包含：登入失效、權限不足、限流、網路、憑證、頁面結構、接口格式、缺少 PDF、PDF 驗證、瀏覽器啟動或中斷、逾時、服務中斷及涵蓋不足。登入檢查失敗不能代替所有網路／格式錯誤。錯誤與日誌不得包含密碼、Cookie、Token 或授權標頭。

## API 與資料

保留 `POST /api/crawler/run`、`POST /api/brokers/sync`、`GET /api/crawler/jobs/{job_id}`、`GET /api/crawler/status`。執行入口仍接受 `broker_id`、`mode`、`keyword`、`target_date`；背景執行回202，已有任務回409。

結果新增相容欄位：`results`、`issues`、`counts`、`coverage_complete`、`window`、`source_view`、`stage`。`issues` 包含 `broker_id`、`stage`、`code`、`message`、`action`、`title`、已去除敏感參數的 `url`、`http_status`、`retryable`、`skipped`。`GET /api/crawler/status` 另提供 `last_job` 與各家 `last_success`。

`documents` 逐篇保存文章 ID、版本、來源、上架時間、出版日期、PDF 雜湊，以及下載／重複／略過／失敗／待處理狀態與原因。未解析出 PDF 連結是待處理失敗；官方明確標示無 PDF 版本則略過。

同步基準與最近結果存入 `data/rates_workspace.sqlite3` 的 `crawler_sync_state`。原始 PDF 仍由 `data/document_library.sqlite3` 保存；登入 profile、下載檢查點及工作日誌位於 `.runtime/workspace/data/crawlers/`。既有報告與人工摘要不需要資料遷移。

## 驗證

```sh
./run.sh python -m unittest tests.unit.backend.test_home_crawlers tests.unit.backend.test_crawler_integration tests.unit.backend.test_crawler_browser tests.unit.backend.test_broker_adapters tests.unit.backend.test_anz_pdf_download -v
./run.sh verify
```

離線測試使用暫存資料庫與明確標示的合成頁面，不能代替各家有效帳戶的實站驗證。只有清單範圍完整、窗口內原件取得或明確略過且驗證成功，才能標記完整成功；缺登入或權限者維持「待實站驗證」。

BofA 隔離測試：`./run.sh python -m unittest tests.unit.backend.test_bofa_crawler tests.unit.backend.test_bofa_edge_session -v`。涵蓋白名單／分類、私人參數移除、PDF 系列不符拒絕、同內容重跑去重、DOM 分頁、登入／涵蓋失敗、Cookie 重啟保存及橋接來源限制。

已安裝 Edge 的環境可執行 `./run.sh python -m tests.e2e.test_bofa_edge_bridge_browser`：使用全新設定檔及合成 Cookie 驗證擴充功能，不接觸日常瀏覽資料。實站驗收仍需登入後完成兩系列自動下載及重跑核對，不能以 Edge 手動開啟 PDF 或合成頁面測試代替。

## Citi 指定研究來源

Citi 更新入口沿用每日券商更新、登入狀態、結果清單及重跑去重機制。只收錄：

| 來源 | 資產分類 | 頻率 |
| --- | --- | --- |
| FX Wire / Quants 的 Recent Quant and Flows Publications | 外匯／EM（`fx`） | 依原文 |
| Rates Overview → Global Desk Strategy | 債券利率（`bond`） | 依原文 |
| Rates Overview → Rates Weekly | 債券利率（`bond`） | 週報 |

FX 不包含一般新聞串流的其他文章；Rates 不包含 Videos、Knowledge Blocks 等其他區塊。使用實際頁面成員與官方發布中繼資料，保留可重新開啟的文章連結；移除帳號、追蹤參數及可能含帳號資訊的 rendition 路徑。

登入使用已授權的 [Citi Edge 登入橋接](../integrations/brokers/citi/edge-bridge/README.md)。爬蟲以獨立 Edge 設定檔重用 Cookie；失效時要求重新登入，不讀取密碼資料庫。

有官方原始 PDF 時下載並驗證 PDF；官方網頁型短評保存完整文字及發布時間。官方 PDF 連結回覆 404／410 的研究文章，可改由已登入的官方完整閱讀頁保存全文，標示「網頁原文已保存」，不製造 PDF、不顯示缺少 PDF 的重試提示。網頁快照另存 `.web.json`，以 `original_format=html` 區別附件；後續真正上傳 PDF 可切換格式。

首次更新檢查最近 30 天；一般後續更新沿用成功游標與重疊視窗。Rates 依實際兩區塊及原生滾動分頁，FX 依指定 Quant／Flows 列表核對來源與時間邊界。只有覆蓋成立才推進游標；登入、權限、來源改版或下載失敗會保留成果及待處理明細。單一來源失敗不阻擋其他來源的可用成果，登入失效與限流則停止。封面日期優先，無封面日期的 Citi 文件採官方列表絕對發布時間；日界線以台北時區判斷。

Citi 網頁原文只擷取出版本文、圖表文字、註腳與揭露段落，排除晚載入的作者側欄及相關文章。相同官方文章與發布日期維持同一筆資料；原文修訂更新本文並保留人工筆記，下載目錄仍保留各版完整快照。

隔離驗證：`./run.sh python -m unittest tests.unit.backend.test_citi_session tests.unit.backend.test_citi_reports tests.unit.backend.test_citi_originals -v`。Edge 橋接與閱讀器：`./run.sh python -m tests.e2e.test_citi_edge_bridge_browser`、`./run.sh python -m tests.e2e.test_citi_reports_browser`。合成測試不代替實站驗收；實際更新須核對來源範圍、全文完整性與重跑新增數。

## 渣打 FX／Rates

渣打（Standard Chartered）更新官方 [FX](https://research.sc.com/research/api/application/static/fx) 與 [Rates](https://research.sc.com/research/api/application/static/rates) 的 View All 清單。沿用清單原生英文／繁體中文篩選，依官方發布時間排序、凍結回查窗口並使用官方 continuation marker 分頁；不保留 marker、作者聯絡資料或權限欄位。首次回查 30 天，後續重疊兩天；頁面重複、總數改變、日期／排序不符或提前空頁，均不推進成功游標。

FX 分類為外匯／EM（`fx`），Rates 為債券利率（`bond`）。跨列於兩來源的報告保留 FX、Rate 兩個來源分類，可從任一資產篩選找到同一份報告。渣打 PDF 每次下載含不同時間浮水印，因此研報庫依官方文章編號去重，下載目錄仍以雜湊保存各版原檔；只忽略已確認的下載浮水印來比較內容修訂，正文變更仍更新並保留人工筆記。Publication Type 另行保存。Webinar、Video Views、Podcast 略過並列明原因；Top Weekly Reads 依官方原生查詢排除。

使用已授權的[渣打 Edge 登入橋接](../integrations/brokers/sc/edge-bridge/README.md)保存 `research.sc.com` 適用 Cookie（包含 `.sc.com` 共享 Cookie），不讀取密碼或僅根網站適用的 Cookie。爬蟲使用獨立 Edge 設定檔；登入驗證須實際讀取兩來源。官方 HTTP 200 的登入失效 JSON 亦會提示重新登入。Cookie、PDF、資料庫與測試產物均不納入 Git。

下載官方原檔，驗證 PDF 格式、Standard Chartered 身分、標題與出版日期；登入頁、錯誤頁不算成功。日期採封面優先，無封面日期時採官方 UTC 發布日，避免台北午夜造成日期錯位。重跑保留人工摘要與筆記，更新官方分類。閱讀器「更新券商報告」僅觸發渣打。

隔離測試：`./run.sh python -m unittest tests.unit.backend.test_sc_session tests.unit.backend.test_sc_sources tests.unit.backend.test_sc_reports`。瀏覽器驗證：`./run.sh python -m tests.e2e.test_sc_reports_browser`、`./run.sh python -m tests.e2e.test_sc_edge_bridge_browser`；橋接測試只使用全新 Edge 設定檔和合成 Cookie。

2026-11-22 實站驗收：以既有 Edge 橋接重新保存 9 個 Cookie 後，兩個獨立爬蟲工作程序連續完成一般增量更新。每次 FX、Rates 各回傳 5 筆，來源覆蓋完整；取得並驗證 6 份不同文章原檔，入庫結果均為新增 0、更新 0、重複 6、失敗 0。研報庫維持 74 筆、官方文章無重複，原有分類及筆記未變；從真實 API 開啟 FX 6 頁與 Rates 8 頁原始 PDF，均回覆 HTTP 200。修正下載時間浮水印後的真實增量去重與保存登入跨程序沿用，已通過外部驗收。
