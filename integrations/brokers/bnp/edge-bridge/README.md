# BNP Edge 登入橋接

經使用者同意後，在 Edge 的 `edge://extensions` 開啟開發人員模式，載入本目錄。核對識別碼 `hjofjfojelcegcjjljebooidbmbjnepj`，在已登入的 Markets360 按「保存 BNP 登入至本機」。

僅查詢 `markets360.bnpparibas.com`、`ssologin.bnpparibas.com` 的適用 Cookie（含 BNP 共用 `.bnpparibas.com` Cookie），傳至 `http://127.0.0.1:8765/api/crawler/bnp/edge-session`。不讀取密碼、歷史或其他網站資料，不在擴充功能保存 Cookie。根網域權限供 Chrome 辨識共享 Cookie；程式不查詢根網站，也不匯出僅根網站適用的 Cookie。

伺服器限定固定擴充功能來源與本機連線；登入檔原子保存於忽略追蹤的 `data/crawlers/bnp/state/browser-state.json`，權限 0600，且不進入操作重播。任務執行中拒絕覆寫登入。登入失效時重新在 Edge 登入並保存。

Manifest 的 key 僅是固定識別碼使用的公開金鑰；不含私鑰。保存成功仍須以實際來源讀取與原文下載驗證。
