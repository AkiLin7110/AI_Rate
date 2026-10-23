# 券商研究更新與錯誤處理

「每日更新研報」會依序執行 Barclays、JPM、Morgan Stanley、Nomura、ANZ、HSBC。更新採手動觸發，沒有自動排程。單家失敗不會停止其他券商。

## 抓取範圍

預設取得登入後首頁／訂閱列表中的所有原始研究 PDF，不限日報、週報或資產類別。頻率僅用於分類，不再作為下載白名單。未知頻率顯示「研究報告」；沒有官方資產類別的報告顯示「未分類研究」。

| 券商     | 首頁入口                                                         | 下載方式                                                                                           |
| -------- | ---------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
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
- 瀏覽器登入使用各家獨立 profile。Edge／日常 Chrome 的登入不會自動共用。按結果卡的「登入券商」完成人工登入，再按「重試更新」。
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

離線測試使用暫存資料庫與明確標示的合成頁面，不能代替六家有效帳戶的實站驗證。只有清單範圍完整、窗口內原件取得或明確略過且驗證成功，才能標記完整成功；缺登入或權限者維持「待實站驗證」。
