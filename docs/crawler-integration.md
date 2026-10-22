# 券商日報與週報更新

Dashboard「報告與 Commentary → 每日更新研報」執行六家券商背景任務。單家登入失效或下載失敗時會繼續處理其他券商，並顯示各家的實際結果。

## 操作

- 全部更新：點「每日更新研報」。
- 單家更新／登入：在爬蟲控制台選券商與模式。登入模式會開 Chrome，由使用者完成驗證並保存登入狀態。
- 日期留空：取得已設定系列的最新日報，以及近 14 天的週報；搜尋結果受券商列表可見範圍限制。
- 指定日期：以 PDF 的出版日期篩選。搜尋列表的上架日可能跨日，不能直接替代出版日期。
- 關鍵字：逗號分隔，任一符合。
- 掃描模式：驗證既有下載紀錄，不開瀏覽器。
- 報告庫：可分別篩選日報、週報、專題或全部；頻率與「旗艦」等編輯分類分開保存。

觸發方式為手動更新，目前沒有設定自動排程。

## 已驗證路徑與範圍

| 券商 | 日報 | 週報 | 2026-09-24 驗證狀態 |
| --- | --- | --- | --- |
| JPM | Daily Economic Briefing、US Treasury Market Daily | US Weekly Prospects、U.S. Fixed Income Markets Weekly | 已下載、驗證及入庫 |
| MS | Global Macro Commentary | European Economics Weekly、The Weekly Worldview、Sunday Start | 已下載、驗證及入庫；排除音訊附頁 |
| Nomura | US Daily Commentary | Japan / Europe Economic Weekly、FX and Rates Weekly Analytics、Macro Strategy Weekly 等實際搜尋命中系列 | 已下載、驗證及入庫 |
| HSBC | Precious Metals Daily | Global Credit Weekly、European and US Credit: Weekly Chartpack | 已下載、驗證及入庫 |
| Barclays | 原有驗證過的下載器介面 | 登入後才能核對目前週報清單 | 登入失效，未完成本輪實抓 |
| ANZ | Australian / NZ Morning Focus 介面 | 搜尋設定已加入週報 | 登入失效，週報路徑尚未實證 |

搜尋僅涵蓋設定系列與登入帳戶可見內容，不能解讀為已取得券商全部出版物。MS 使用四組實際系列搜尋；Nomura 使用官方 `q=weekly` 全文搜尋；HSBC 使用 Reach 的 `searchbox`；JPM 切入文章 iframe 後沿 Past Issues 與相關週報連結更新。

## 資料保護

- 每份原始 PDF 核對格式、可擷取文字、券商身分、標題及出版日期；權限頁、合規文件與錯檔不入庫。
- 不用要求日期或本機檔名替 PDF 推定日期；日期不明或在未來會拒收。
- 內容 SHA-256 決定入庫 ID；相同檔案重跑不新增記錄。同標題、同日期的不同內容不會被自動刪除。
- 重跑保留既有摘要；主題提煉限定於本次匯入的記錄與同一資料庫。
- 日報／週報篩選只影響新資料搜尋，不刪除已入庫的其他研究。
- 下載失敗、拒收與登入問題分開回報；成功數以通過驗證的入庫份數計算。
- API 與 PDF 擷取器使用獨立 Python 程序，系統 Python 不需直接安裝 pypdf。

## 檔案與 API

- `backend/crawlers/recurring_reports.py`：已登入研究列表與文章下載。
- `backend/crawlers/portal_worker.py`：隔離瀏覽器、日期與頻率處理。
- `backend/crawlers/crawler_jobs.py`：背景工作、驗證、入庫。
- `.runtime/workspace/data/crawlers/{broker}/inventory.json`：通過驗證的原檔來源。
- `.runtime/workspace/data/crawlers/{broker}/last_run.json`：最近執行狀態。
- `.runtime/workspace/data/crawlers/runs/`：背景任務 JSON、worker 記錄與下載檢查點。
- `.runtime/workspace/data/uploads/reports/`：dashboard 提供下載的原始 PDF。

`POST /api/crawler/run` 回傳 `job_id`，以 `GET /api/crawler/jobs/{job_id}` 追蹤。工作進行中再送任務會回 409，避免同時使用同一登入 profile。

## 測試

```sh
./run.sh python -m unittest tests.unit.backend.test_broker_adapters tests.unit.backend.test_anz_pdf_download tests.unit.backend.test_crawler_integration -v
./run.sh test:backend
./run.sh typecheck
./run.sh build
```

測試使用臨時 SQLite 快照。券商登入與實際下載需要該電腦的有效帳戶與網路，測試不會自動寄信或建立排程。
