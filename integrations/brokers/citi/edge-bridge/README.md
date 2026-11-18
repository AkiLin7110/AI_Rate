# Citi Edge 登入橋接

在日常 Edge 完成 Citi Velocity 登入後，按「保存 Citi 登入至本機」，僅將 `citivelocity.com`、`www.citivelocity.com`、`content.citivelocity.com` 的 Cookie 傳至本機 `http://127.0.0.1:8765/api/crawler/citi/edge-session`。不讀取密碼、歷史、其他網站，也不在擴充功能內保存 Cookie。

1. 經使用者授權後，在 `edge://extensions` 開啟開發人員模式，選「載入解壓縮」，選本目錄。
2. 核對名稱「Rates Desk · Citi 登入橋接」及識別碼 `kkpkpepafboicgenahcpnfmebakaalhm`。
3. 在 Edge 登入 Citi，開啟擴充功能並保存登入。Rates Desk API 須在本機 8765 埠執行。
4. 在「報告與 Commentary」更新 Citi。後續沿用爬蟲專用 Edge 與保存的登入；若登入過期，重新在日常 Edge 登入並保存一次。

API 僅接受固定擴充功能來源及本機連線，拒絕其他網域 Cookie。資料原子保存於忽略追蹤的 `data/crawlers/citi/state/browser-state.json`，權限 0600，不進入報告資料庫、操作重播或文件快照。更新 Citi 或其他券商任務執行中時不覆寫登入檔。保存成功不能代替實際來源與原文下載驗證。

Manifest 的 `key` 為固定識別碼使用的公開金鑰，非登入憑證。擴充功能不含私人金鑰、背景輪詢或自動提交帳密。
