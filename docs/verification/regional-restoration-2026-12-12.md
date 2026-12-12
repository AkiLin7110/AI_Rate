# 區域與產業原內容核實與恢復

本次核實的是原內容保存與顯示狀態；恢復舊快照不等於逐筆重新核實為最新事實。

## 發現與修正

原 `legacy_inventory` 是跨七個市場共用的靜態清單，仍把已可顯示的人口、GDP 與逐區表格標為尚未恢復，並將法國以外六個市場的權重恢復狀態套用於法國。頁首另以「逐項審查完成」涵蓋缺少逐筆新證據的歷史快照。

現在依所選市場的實際資料建立八項清單，區分已恢復、歷史快照、Desk 計算與待核實，可直接開啟對應內容。頁首保留既有事實審閱日，不宣稱本次已完成所有數值核實。

| 原項目 | 本次結果 |
| --- | --- |
| 大型股產業權重 | 保留原已審閱發行商快照與資料期；法國 CAC 40 完整權重待核實 |
| 產業薪資／勞動成本 | 保留當地原量尺、期間與原來源 |
| 行政／參考地圖 | 保留七市場中性地圖及指紋驗證，區分實際邊界與統計分類 |
| 區域 GDP／GVA、產業與薪資 | 原逐區表格仍可查看，補明歷史快照及尚未逐列重新核實 |
| 全國人口及名目 GDP | 原總量、單位與期間仍可查看，修正清單的未恢復狀態 |
| 地方執政／反對黨 | 恢復 158 筆原文字與 2026-08-30 日期、原來源入口；標明待重新核實及代理標籤限制 |
| 公司營收／GDP proxy | 現存區域快照無可核對公司明細，待核實，不重建數值 |
| 原相對生產力 | 改稱 GDP／人口占比比值，顯示輸入與算式；分母為零顯示缺值，標明非官方勞動生產力 |

## 外部回查

- [BEA GDP by State](https://www.bea.gov/data/gdp/gdp-state)：頁面支持 2026 Q2 44 州與 DC 成長的既有來源說明；不代表逐筆核實原人口及 GDP 占比。
- [ONS Regional GVA by industry](https://www.ons.gov.uk/economy/grossvalueaddedgva/datasets/nominalandrealregionalgrossvalueaddedbalancedbyindustry)：2026-11-13 公告修復 ITL25 區域轉換缺口；2026-12-01 公告 ITL3／LA 及 CER 的 CVM 與隱含平減指數仍有錯誤、現價不受影響。已在英國頁補入公告與版本限制。
- [Eurostat Regional GDP/GVA](https://ec.europa.eu/eurostat/databrowser/view/nama_10r_2gvagr/default/table)：動態表沒有提供本次可直接逐列核對的文字資料，不升級原數值核實狀態。
- [NGA Governors](https://www.nga.org/governors/)：可供追查現任州長；入口存在不構成七國地方執政／反對黨逐筆證據，恢復的政治資料僅為歷史記錄。

## 驗證

以下最終檢查皆退出碼 0：

- `npm run typecheck`、`npm run lint`、`npm run build`。
- `npm run test:frontend`：251 項通過，含新增 5 項恢復清單、缺少快照、政治文字 escaping、歷史期間及零分母回歸測試。
- `./run.sh python -m tests.e2e.test_regional_restoration_browser`：七市場清單、法國待核實狀態、政治明細筆數、真實圖資指紋與地圖顯示、ONS 連結、390px 清單與政治表格、無頁面例外均通過。政治筆數為 US 51、UK 12、EA 21、DE 16、FR 18、IT 21、ES 19。先前測試 fixture 少了正式地圖投影欄位及用了錯誤 selector，已修正為正式 `reference_maps()` 及實際可及名稱。
- `git diff --check`。

## 執行同步與實際畫面

透過 `./run.sh python ...` 的 `manage.prepare_runtime()` 將來源同步至 `.runtime/workspace/`，並執行 `./run.sh build` 更新執行副本的靜態產物，退出碼 0。使用本機既有服務 `http://127.0.0.1:7110/`，以未攔截的真實 API 開啟「區域與產業」，操作清單與美國 51 筆地方政治明細，再重新載入並確認更新後清單仍可見。真實服務畫面截圖保存為 `live-inventory.png`。

已檢視桌面清單與手機政治表格截圖。截圖存於忽略的 `.runtime/workspace/docs/qa/regional-restoration/`，建置與截圖不提交；既有 `.gitignore` 足以涵蓋本次產物。未修改業務資料庫或原始快照，也未執行整套後端及全部瀏覽器測試；本次變動限於前端顯示與測試、文件。
