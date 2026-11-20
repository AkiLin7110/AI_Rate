# BNP Markets360

爬蟲入口為 `backend/crawlers/portal_worker.py --broker bnp`，由「報告與 Commentary」的爬蟲面板手動更新。登入方式與安裝範圍見 [Edge 登入橋接](edge-bridge/README.md)。Cookie 僅保存於本機，登入失效或要求 MFA 時須回到 Edge 完成登入，再保存一次。

從官方 Markets360 研究介面取得英文研究與 Commentary，預設首次回查 30 天，成功後回查上次完成時間並重疊兩天。指定出版日期會擴大查詢至前一天及本次更新時間，再核對原始 PDF 的出版日期，以涵蓋跨日與延後上架。

Asset Class 與 Publication Type 各自保留官方原值，可在研報資料庫獨立複選、交叉篩選；未知的新分類仍顯示。Publication Type 不等於每日／每週頻率。原檔以內容雜湊去重，同一原檔跨類別刊載時合併分類；分類更正不覆寫人工摘要。

只入庫通過券商、標題、日期及 PDF 檢查的原始報告。沒有取得原檔、權限不足或分頁未完整時，保留已完成下載並列明缺漏，不以網頁標題代替原文。Markets360 個人簽章連結只在下載時使用，來源引用改用不含帳戶簽章的官方連結；已下載原檔可直接在資料庫開啟。
