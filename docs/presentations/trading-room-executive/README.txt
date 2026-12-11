AI_Rates｜金控交易室長官簡報（2026-12-11）

內容：content.json 保存 9 頁／10 分鐘主報告與 33 頁備援。
功能與來源依目前程式、使用手冊及既有經查核簡報整理；
未填造省時、採用率、交易績效或成本數字。
主報告先談效益、展示功能，再解釋 AI、資料流程、SOP、驗收及試用決策。
備援含來源、公式、功能限制、逐步 SOP 與量測設計。

建置（需 Node.js 22.18+、pptxgenjs、sharp 及 pptx skill）：
  PPTX_SKILL_DIR=/path/to/pptx node docs/presentations/trading-room-executive/build_deck.ts
若依賴由其他環境供應，以 NODE_PATH 指定其 node_modules。
不修改專案套件或產品程式；建置工具只讀 JSON 與本機截圖。

預設素材：../ai-rates-adoption/local-assets/{macro,reports,news}.png。
可用 RATES_DECK_ASSETS 指向另一個含相同檔名的資料夾。
缺圖或內容參照的來源路徑不存在時直接報錯，不產生假畫面。

輸出（全部為本機檔案，不提交 Git）：
  output/AI_Rates_長官報告_10分鐘_含備援.pptx（42 頁）
  output/AI_Rates_長官報告_10分鐘_主報告.pptx（9 頁）
  output/AI_Rates_逐頁講稿與追問手冊.txt
兩份 PPTX 各自使用獨立實例，均為 16:9，可編輯文字與圖形、主題、
共用版型、命名物件、章節與逐頁講者備註。截圖為點陣圖。
生成時只做局部裁切放大，原始截圖不變。

主要解說使用 22–28 pt，備援內文 21–24 pt，標題 36 pt；
來源完整路徑放在講者備註和手冊，截圖標示日期與隔離展示限制。
主報告配時含看圖及換頁停頓，報告前請試講並檢查常用來源的資料日。
講稿手冊另含「老闆可能喜歡的原因」，未承諾喜好、獎金或交易報酬。

驗證（Python 3.10+，需 python-pptx、lxml、Pillow、defusedxml）：
  python3 "$PPTX_SKILL_DIR/scripts/slide_text.py" output/AI_Rates_長官報告_10分鐘_含備援.pptx
  python3 "$PPTX_SKILL_DIR/scripts/office/validate.py" output/AI_Rates_長官報告_10分鐘_含備援.pptx
  python3 "$PPTX_SKILL_DIR/scripts/office/validate.py" output/AI_Rates_長官報告_10分鐘_主報告.pptx
  python3 "$PPTX_SKILL_DIR/scripts/office/soffice.py" --headless --convert-to pdf --outdir output output/AI_Rates_長官報告_10分鐘_含備援.pptx
PDF 與逐頁圖片僅供本機檢視；須檢查全部 42 頁內容及版面。
素材包含已授權市場／研報畫面，不對外發布或提交遠端。
