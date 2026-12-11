AI_Rates｜交易室 AI 應用與推廣提案

交付：presentation.html（14 頁、10 分鐘主報告＋25 頁 backup）
      speaker-notes.html（逐頁配時講稿、備用問答與報告者備註）

定位：減少 BBG 重複查詢，以及券商報告的翻找與初讀，支持有權限的同仁試用。
文字、備用問答、配時與依據存於 slides.json。
已實作、使用限制與推廣建議分開表達；未自行填造省時、ROI 或交易增益。

重新產生（repository 根目錄）：
  .runtime/python/bin/python3 docs/presentations/ai-rates-adoption/build_deck.py

必要本機素材：
  local-assets/macro.png、reports.png：實際介面截圖。
  local-assets/fonts.css：選配，內嵌 Google Fonts 字元子集以支援完全離線。
  缺少 fonts.css 時改為 Google Fonts 網路載入。
  截圖、內嵌字型、生成 HTML 與驗證截圖不進 Git。
  不含本機素材的 checkout 無法重建含實際截圖的版本，會明確報錯。

導覽：左右方向鍵、空白、PageUp／PageDown、滑動與滾輪。
  G：頁面索引。B：第一張 backup。P：另開對應講稿。F：全螢幕。
  Home／End：第一頁／最後頁。
  E 或滑鼠移到左上角：文字編輯；Ctrl+S／Cmd+S：下載修改後的 HTML。
  編輯內容暫存於此瀏覽器，下載檔為獨立 HTML；講稿不會隨文字編輯自動改寫。

外觀：deck.css 的 :root 設定色彩與字型；.reveal 設定換頁動態。
  固定 1920×1080 舞台整體縮放，手機不重排內容。
  列印樣式提供每頁 16:9 與動態最終狀態；未交付 PDF。

截圖：本次交付採隔離 API 與資料副本，阻擋更新及 AI 生成。
  畫面為功能展示，非當日即時行情或外部服務可用性證明。
  不對外部署含行情或券商內容的檔案；多人推廣須確認資料與訂閱權限。
