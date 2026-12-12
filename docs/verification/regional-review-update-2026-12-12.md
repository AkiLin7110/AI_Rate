# 區域資料補核與政治快照移置

回查日期為 2026-12-12。先前恢復的舊快照保留原版，本次以有來源、期間與留存證據的補充版本呈現最新可取得資料；不宣稱未公布或仍缺證據的內容已完成。

## 法國產業權重與公司營收

[Amundi CAC 40 UCITS ETF Dist 官方月報](https://www.amundietf.lu/pdfDocuments/monthly-factsheet/FR0007052782/ENG/LUX/INSTITUTIONNEL/ETF)直接下載原檔日期為 2026-11-30，第 3 頁完整 benchmark sector 表為 11 類，合計 99.99%。採原始權重，不補一個 0.01% Other，也不改成追蹤基金持倉權重。網頁工具同 URL 曾顯示九月快取，搜尋索引另顯示十月；本次使用保存指紋的十一月 PDF，已實際看圖核對。原檔 SHA-256：`c612472a42bf9c76692ce255080658f38c10bc5d1c80e853166cdaad08f3b63e`。

| 市場 | 代表公司 |
| --- | --- |
| US | Apple、Microsoft |
| UK | AstraZeneca、Unilever |
| EA | ASML、SAP |
| DE | SAP、Siemens |
| FR | LVMH、Schneider Electric |
| IT | Enel |
| ES | Inditex、Amadeus IT Group |

共 12 家不同公司，SAP 在兩個市場重複顯示，禁止跨市場相加。8 家有同期間、同單位的分項營收（含負的消除分錄），分項與總額核對。每筆資料保留官方 IR／監管發布連結、發布日、數值、原幣別、million 單位與合併營收範圍。ASML 季度結束日為 2026-09-27；Microsoft 為 FY2027 Q1，未冒充自然年全年。Schneider 的新官方企業登記列 Nanterre 註冊地，營運總部仍另待核實，未拿舊 Rueil-Malmaison 地址代替。

公司總部／註冊地另有來源，不據此推算當地 GDP。完整指數成分、個股指數權重、營收／GDP proxy、IT 第二家候選公司仍未納入已核對範圍。

## 區域經濟的發布版本

| 市場 | 發布組數 | 有效數值 | 口徑與範圍 |
| --- | ---: | ---: | --- |
| US | 4 | 1,032 | 2026 Q2 州 GDP／20 類 NAICS 產業 GDP、QCEW 週薪、V2025 州人口 |
| UK | 3 | 253 | 2024 ITL1 現價 GVA／20 類 SIC 分解、2026-06-30 全國人口暫估 |
| EA | 7 | 210 | EA21 當前成員的歷史 GDP／GVA、人口、工時報酬與產業；缺 2024 者另列 2023 |
| DE | 6 | 160 | 16 邦 GDP／GVA、人口；工時報酬與產業最新可用 2023；2024 產業缺值另保留 |
| FR | 5 | 180 | 13 本土大區與 5 海外區，使用不重疊的 NUTS1／NUTS2 對應 |
| IT | 5 | 210 | 21 NUTS2 單位，Bolzano/Bozen 與 Trento 分列；工時報酬最新可用 2023 |
| ES | 5 | 190 | 19 自治區／自治市統計單位的總量、人口、產業與工時報酬 |
| 合計 | 35 | 2,235 | 259 個缺值位置保留來源原因，未補零 |

來源採 [BEA 州 GDP ZIP](https://apps.bea.gov/regional/zip/SQGDP.zip)、[BLS QCEW 2026 Q2 CSV](https://data.bls.gov/cew/data/api/2026/2/industry/10.csv)、[Census V2025 人口 CSV](https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv)、[ONS 區域 GVA 資料集](https://www.ons.gov.uk/economy/grossvalueaddedgva/datasets/nominalandrealregionalgrossvalueaddedbalancedbyindustry)及 Eurostat 的 `nama_10r_2gdp`、`nama_10r_3gva`、`demo_r_pjanaggr3`、`nama_10r_2lp10` 原始 API 回應。

美國 GDP 為現價季調年率，非單季現金流或實質成長率。GVA 不含產品淨稅，未改標成 GDP。雇員報酬含雇主社會提撥，非到手工資；各國薪資量尺不互換。Eurostat 發布／更新日與統計期分欄，p／e 旗標保留。EA21 是目前成員範圍回看歷史，2024 年保加利亞尚未採歐元。ONS ITL1 現價資料不受其 2026-12-01 ITL3／LA／CER CVM 與平減指數錯誤影響，原修訂公告仍可查看。

英國新版地域人口 Excel 兩種官方 URI 均 403，仍待補核；本次全國人口暫估沒有地域拆分，沒有拿全國人口填入各 ITL1。2024 無值的薪酬、產業以獨立 2023 發布組保留最新可用年份，不冒充 2024。

## 地方政治與移置

149 筆本次首長資料：US 51、UK 3、EA 21、DE 16、FR 18、IT 21、ES 19。76 筆有黨籍證據（US 50、UK 1、DE 8、ES 17），其他黨籍、完整執政聯盟及反對黨待核實。NGA 現任名冊及 50 州個人頁、各邦／大區政府與議會、義大利 State–Regions 名冊、西班牙 Senado、European Council 為主要來源。EA 的 FR／LT／CY 列總統職位，不冒充總理。

已按有日期的新任職公告處理 Alaska、Sachsen-Anhalt、PACA、Corse、Wales；部分舊官方名冊或首頁較慢更新，差異寫在個別記錄。英格蘭九個 ITL1 是統計區，未以 UK 首相作代理；London 市長屬 GLA 行政層級，需另建對照。新任資料不自動改寫原政治風險的顏色與制度評分。

原「地方政治舊快照」已從區域與產業分頁移除，移至政治風險地圖內的「地方政治歷史快照」展開區，158 筆原文字、2026-08-30 日期及來源完整保留。區域與產業清單只提供前往政治地圖的入口；新舊資料不混表。

## 證據保存與可重現核對

補充資料及 manifest 位於 `backend/reference_data/regional-review-2026-12-12.json`，約 0.71 MB，僅含公共事實與來源索引。149 項證據（72 項原始下載、77 項人工網頁核對筆記）保存在忽略的 `.runtime/workspace/data/official_sources/regional-review-2026-12-12/`，並經既有 DocumentLibrary 保存。未將 PDF、XLSX、ZIP 或業務資料庫提交 Git。人工核對筆記明列其證據種類，未冒充官方原始 bytes。

`install_regional_review_evidence` 在複製前檢查全部檔名與 SHA-256。API 每次讀取檢查留存證據，缺少或指紋不符時不展示對應新增數值／首長，法國權重退回原待核實狀態。`verify_regional_review_observations` 可離線重新解析 BEA／BLS／Census／ONS／Eurostat 原檔，逐筆比對 2,235 個有效數值與 259 個缺值位置；全數通過。

## 驗證與執行同步

- 前端全套 254 項通過；型別及 lint 通過。
- 後端工作區與新資料測試共 46 項通過，包含證據遺失／竄改、來源與證據不符、錯誤口徑、公司分項不平衡、缺值與有效值互斥。
- 七市場瀏覽器操作通過：法國十一月權重、各市場公司與資料期、所有經濟表格筆數、149 筆新政治資料及 158 筆歷史資料的位置、手機版不外溢，沒有頁面例外。
- `./run.sh python -m scripts.source_review.verify_regional_review_observations` 及 `install_regional_review_evidence` 通過。
- `./run.sh build` 通過；既有大型 bundle 警示仍在，沒有建置錯誤。

執行同步使用 `run.sh`／`manage.prepare_runtime()` 將來源複製到 `.runtime/workspace/`，並重建該目錄靜態產物。先確認 8765 listener 屬於本專案且無進行中更新，再只重啟該 API；真實回應確認法國權重為 2026-11-30、政治 149 筆、經濟有效數值 2,235 筆。在 `http://127.0.0.1:7110/` 使用未攔截的真實 API 操作法國權重及兩家公司、政治新舊資料位置、英國三政府範圍、德國 2023／2024 缺值版本，再重新載入確認新入口仍可用，無頁面例外。已實際檢視桌面與手機截圖；本機截圖位於忽略的 `.runtime/workspace/docs/qa/regional-review-update/` 與原 `regional-restoration/`。

原始快照保持不變；本次未重核所有既有風險色階、歷史人口／GDP 占比或完整指數個股。日常數據刷新不會自動重核本補充版本。
