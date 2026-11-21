# 渣打 Edge 登入橋接

在 Edge 開發人員模式載入本目錄，識別碼為 `nklcobninlobcpcbndoomekjlepdjipg`。僅在使用者同意後安裝並按「保存渣打登入至本機」。

只查詢 `https://research.sc.com/` 的適用 Cookie（含 `.sc.com` 共享 Cookie），傳至本機 `127.0.0.1:8765/api/crawler/sc/edge-session`。根網域權限供 Chrome 辨識共享 Cookie；不查詢根網站，也不匯出僅根網站適用的 Cookie。不讀取密碼、瀏覽紀錄或其他網站資料。

伺服器驗證固定擴充功能來源與 loopback，禁止工作進行時覆寫，並以 0600 原子保存於忽略追蹤的 `data/crawlers/sc/state/browser-state.json`。Cookie 不進入文件重播或回傳內容。Manifest 僅含固定識別碼的公開金鑰。
