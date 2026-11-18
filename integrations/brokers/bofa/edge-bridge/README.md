# BofA Edge 登入橋接

此擴充功能在 Rates Desk 發起短效自動登入請求，或使用者按下「保存 BofA 登入至本機」時，讀取 BofA 研究／登入網域 Cookie，傳送至本機 `http://127.0.0.1:8765/api/crawler/bofa/edge-session`。沒有背景輪詢、不讀取密碼或歷史、不要求所有網站權限，也不將 Cookie 存在擴充功能內。

1. 在 Edge 開啟 `edge://extensions`，經使用者確認授權後，開啟開發人員模式，選「載入解壓縮」，選擇本目錄。
2. 確認名稱「Rates Desk · BofA 登入橋接」，識別碼 `kidcciggidahjblaahncmhgkhbppbama`。
3. 升級至 1.1.0 時，在擴充功能卡按「重新載入」，權限維持不變。
4. 在 Rates Desk 更新 BofA 或按「登入券商」。系統會自動沿用保存的登入，必要時同步日常 Edge Cookie，並嘗試透過 BofA 研究頁恢復 SSO。每一步都會重新驗證研究列表，成功後接續更新。
5. 若 Edge 已自動填入帳密，橋接會在任務開啟的 BofA 登入分頁提交一次，不讀取輸入值。沒有自動填入或 BofA 要求 MFA 時，請在該分頁完成；逾時後重新按更新即可自動同步。原本手動保存按鈕仍可備用。日常 Edge 設定檔及密碼資料庫不會被複製或讀取。

API 僅接受此擴充功能來源與本機連線；拒絕非 BofA Cookie。登入資料原子寫入忽略追蹤的 `data/crawlers/bofa/state/browser-state.json`（權限 0600），不進入報告資料庫、操作重播紀錄或文件快照。任務中的同步另需單次請求識別碼，使用後或逾時即失效；識別碼不寫入操作紀錄。保存成功僅代表接收成功，不能代替實際登入／原始 PDF 下載驗收。

Cookie 與主機權限依據 [Chrome 官方 Cookie API](https://developer.chrome.com/docs/extensions/reference/api/cookies)。Manifest 的 `key` 是固定擴充功能識別碼使用的公開金鑰，非登入憑證；不含私人金鑰。
