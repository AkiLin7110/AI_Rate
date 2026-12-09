# 全球市場新聞與跨資產影響（2026-12-09）

「每日市場快訊」由央行公告擴充為全球市場新聞。原有來源與 Bloomberg 行情回執規則保留，新增公開媒體、亞洲分類、來源／主題篩選、每頁 12 則及條件式跨資產分析。

## 公開來源核對

以正式 `fetch_feed` 流程測試，10 個端點均取得 HTTP 200 並成功解析。以下則數為本次連線快照，不是展示用固定資料，亦不是近七日去重後則數。

| 來源 | 管道／端點 | 本次可解析則數 |
| --- | --- | ---: |
| Fed 公告 | `https://www.federalreserve.gov/feeds/press_all.xml` | 20 |
| Fed 演說與證詞 | `https://www.federalreserve.gov/feeds/speeches_and_testimony.xml` | 15 |
| BoE 公告 | `https://www.bankofengland.co.uk/rss/news` | 50 |
| BoE 演說 | `https://www.bankofengland.co.uk/rss/speeches` | 50 |
| ECB | `https://www.ecb.europa.eu/rss/press.html` | 15 |
| Reuters | Google News 公開 RSS，搜尋 `site:reuters.com (markets OR economy OR bonds OR currencies OR central bank) when:7d`，英文／美國版 | 100 |
| Bloomberg Markets | `https://www.bloomberg.com/feeds/markets/news.rss` | 20 |
| Bloomberg Economics | `https://www.bloomberg.com/feeds/economics/news.rss` | 20 |
| BBC Business | `https://feeds.bbci.co.uk/news/business/rss.xml` | 50 |
| BBC World | `https://feeds.bbci.co.uk/news/world/rss.xml`；保留市場相關文字線索 | 4 |

Bloomberg 舊 `feeds.bloomberg.com` 端點回傳轉址，改用實測成功的 `www.bloomberg.com/feeds/...` 固定端點；下載器仍拒絕轉址。Reuters 使用 Google News 收錄，逐則驗證 `<source>` 名稱及 HTTPS publisher 網域，僅接受 `news.google.com/rss/articles/` 連結。Google 描述會重複標題，因此清空摘要並標示「僅標題」，不冒充 Reuters 原生 RSS 或完整報導。Bloomberg、BBC 顯示 RSS 提供的摘要；不抓取付費全文。原文連結可能需要訂閱。

每個來源保留嘗試／成功時間、內容 SHA-256、可解析則數、最新發布時間及錯誤。只下載固定 HTTPS 端點，TLS 驗證、2 MB 上限、禁止 DTD／entity、純文字化與安全外連規則均延續。部分失敗仍保留先前新聞與成功回執；來源新增後會略過一次舊快取冷卻，避免更新部署後漏抓新來源。既有版本 1 央行快取可繼續讀取。

## 分類與條件分析

Global 顯示所有區域；UK、EUR、Asia 依標題／摘要關鍵字分類，跨區域新聞可多重歸屬。分類是文字線索，不是完整事件地點辨識。原文網址雜湊去重，保留台北發布日期；依日期、來源與主題篩選後每頁最多 12 則。上方跨資產整理使用整個篩選結果，不僅計算目前頁面。

逐則列出命中的原文關鍵字、資訊依據（僅標題或含 RSS 摘要）、成立條件及利率／債券／匯率傳導。主題涵蓋通膨／能源、央行政策、成長／就業、地緣風險、公債供給、流動性／信用、匯率干預。每則最多四項；總覽顯示則數最多的三項，其他主題可篩選或展開新聞查看。不因「降息」「通膨下降」等單字直接宣告政策驚喜，也不將多個衝擊相加成單一漲跌預測；沒有線索時明示資訊不足。這是可追溯的規則式情境分析，未使用模型生成完整新聞摘要。

一般傳導說明參考 [BoE 貨幣政策傳導機制](https://www.bankofengland.co.uk/quarterly-bulletin/2024/2024/about-a-rate-of-general-interest-how-monetary-policy-transmits)、[SEC 固定利率債與利率風險](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-86)、[RBA 債券與殖利率曲線](https://www.rba.gov.au/education/resources/explainers/bonds-and-the-yield-curve.html)。這些資料支持一般機制，不能證明個別新聞已造成市場波動。

## 同日行情的界線

原有公債／股市／匯率行情仍由本機 Bloomberg 有回執日線取得，與條件分析分開。官方新聞依來源當地日；媒體依文字分類選擇明示的參考日曆（紐約、倫敦、柏林、東京），不宣稱該時區是事件時區。Asia 目前僅有既有 USDJPY 日線，未新增亞洲公債或股市替代數字。

維持 bp／百分比單位、當日與基準日期、缺日／交易日缺口／週末／日期矛盾防護。缺資料不沿用舊漲跌，Fed 原文網址日期矛盾時仍停止行情配對。GET 不連外；POST 僅更新公開新聞，不啟動 Bloomberg 行情工作。沒有建立每日定時排程。

## 驗證

- 相關後端單元／API 測試 23 項：包括 Reuters publisher、連結路徑、直接媒體網域、多區域／參考日曆、BBC World 篩選、跨 feed 去重、快取日期驗證、新來源冷卻、部分失敗保留、亞洲回執行情，以及條件分析不推定驚喜；原有 16 項日期、XML、API 與行情測試持續通過。
- 前端全套 211 項通過，新增標題分析依據、媒體／官方連結區分、多區域、分頁及來源／主題控制驗證。
- 隔離資料庫、禁止真實新聞請求的瀏覽器驗證通過：Global／EUR／Asia 切換、來源／主題、12 則分頁、逐則分析文字線索、缺行情不產生數字、手動更新與單來源錯誤保留；1500px 桌面及 390px 手機無水平溢出與頁面例外。新套件加入 `tests/run_browser_tests.py`。
- 瀏覽器及真實公開來源核對分開執行，測試不依賴外部媒體可用性。截圖位於 `.runtime/workspace/docs/qa/global-market-news/`；快取、行情、日誌及截圖均受既有 `.gitignore` 排除。
- 完整 `./run.sh verify` 退出碼 0：前端 211 項、後端 877 項、前後端 lint、TypeScript、正式建置及格式檢查通過。HTTP 測試需允許本機連接埠；首次受沙箱限制的執行不作通過依據。最終紀錄：`.runtime/logs/global-market-news-verify-2026-12-09.log`。維持既有大型 chunk 建置提示，未擴大本次範圍。
- 重啟後正式 API 近七日快照為 90 則、43 則命中影響主題；九個端點更新成功。Reuters 的 Google News 在預檢成功取得 100 則後，正式更新及冷卻後一次重試均回傳 HTTP 429，當時尚無可沿用的 Reuters 快取，畫面如實列為失敗／零則；未以展示資料補齊，後續可待限流解除再按更新。這是外部來源可用性限制，不能宣稱 Reuters 在交付時已有最新新聞。
- 真實頁面已核對 Bloomberg 標題、RSS 摘要、逐則利率／債券／匯率分析、來源狀態及缺行情提示，並保留 Dashboard 的每日市場快訊分頁。Windows Bloomberg 尚未連線，當日行情維持待補狀態，不影響公開 RSS 更新。
