# BofA Edge 登入橋接

此擴充功能僅在使用者按下「保存 BofA 登入至本機」後，讀取 BofA 研究／登入網域 Cookie，傳送至本機 `http://127.0.0.1:8765/api/crawler/bofa/edge-session`。沒有背景輪詢、不讀取密碼或歷史、不要求所有網站權限，也不將 Cookie 存在擴充功能內。

1. 在 Edge 開啟 `edge://extensions`，經使用者確認授權後，開啟開發人員模式，選「載入解壓縮」，選擇本目錄。
2. 確認名稱「Rates Desk · BofA 登入橋接」，識別碼 `kidcciggidahjblaahncmhgkhbppbama`。
3. 在 Edge 登入 BofA，啟動 Rates Desk 本機服務，再點擴充功能按鈕保存登入。
4. 在 Rates Desk 更新 BofA，爬蟲使用已安裝的 Microsoft Edge、獨立 `edge-profile` 及已保存 Cookie。Cookie 到期時重新在 Edge 登入並保存。日常 Edge 設定檔及密碼資料庫不會被複製或讀取。

API 僅接受此擴充功能來源與本機連線；拒絕非 BofA Cookie。登入資料原子寫入忽略追蹤的 `data/crawlers/bofa/state/browser-state.json`（權限 0600），不進入報告資料庫、操作重播紀錄或文件快照。保存成功僅代表接收成功，不能代替實際登入／原始 PDF 下載驗收。

Cookie 與主機權限依據 [Chrome 官方 Cookie API](https://developer.chrome.com/docs/extensions/reference/api/cookies)。Manifest 的 `key` 是固定擴充功能識別碼使用的公開金鑰，非登入憑證；不含私人金鑰。
