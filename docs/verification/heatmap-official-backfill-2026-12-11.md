# Heatmap 官方資料補齊與核實（2026-12-11）

以交付前工作台 API 的資料與原始版本 `c2a805d` 為基準，原有 35 個分類格中 15 格顯示資料不足，5 個綜合欄無法判讀。補齊後 35 格及 7 個綜合欄均有可用訊號；這表示資料符合既定時效與判讀規則，不代表各國訊號一致或未來行情確定。

## 官方來源與口徑

| 項目 | 來源／代碼 | 最新有效期間 | 核實與限制 |
| --- | --- | --- | --- |
| 英國實質 GDP 月增率 | ONS ECYX / MGDP | 2026-10 | CVM、季調；0.0%，已納入本日07:00 UTC／台北15:00發布版本 |
| 英國失業率 | ONS MGSX / LMS | 截至2026-09的Jul–Sep三月期 | 16歲以上LFS、季調；4.6%；ONS日期為中間月，依官方label轉成期末月 |
| 英國常態薪資 | ONS KAI9 / LMS | 截至2026-09的三月平均年增率 | Great Britain、季調、排除獎金與欠薪；3.5%，不由年度薪資水準推算 |
| 德法義西整體／核心HICP | Eurostat prc_hicp_minr，RCH_A、TOTAL／TOT_X_NRG_FOOD | 2026-11 | 8條本國月頻年增率；最新值帶e旗標，格子明列官方估計值 |
| 歐元區薪資 | Eurostat lc_lci_r2_q，EA21、D11、B-S、CA、PCH_SM | 2026-Q3 | 每小時工資薪金年增率3.6%，含獎金、日曆調整、非季調；官方估計值。全段EA21，不混接舊年度EA20 |
| 德法義西薪資 | Eurostat同上，各自本國geo | 2026-Q2 | DE2.9%、FR2.1%、IT2.1%、ES4.3%；FR／ES為初值。Q3無值不補造，Q2仍在季資料6個月門檻內 |
| 官方景氣調查 | DG ECFIN MONTHLY工作表各國ESI欄 | 2026-11 | 60筆逐格重解析；FR／IT／ES既有資料原未被classifier辨識，現依自身連續月趨勢判讀 |

原始官方端點：

- [ONS GDP JSON](https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ecyx/mgdp/data)
- [ONS本日GDP公告與修訂說明](https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpmonthlyestimateuk/october2026)
- [ONS LFS失業率 JSON](https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms/data)
- [ONS常態薪資 JSON](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms/data)
- [Eurostat本國核心HICP範例](https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?freq=M&unit=RCH_A&coicop18=TOT_X_NRG_FOOD&geo=DE&sinceTimePeriod=2024-01)
- [Eurostat EA21季度薪資](https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/lc_lci_r2_q?freq=Q&s_adj=CA&unit=PCH_SM&nace_r2=B-S&lcstruct=D11&geo=EA21&sinceTimePeriod=2023-Q1)
- [ECFIN官方2026年11月工作簿](https://ec.europa.eu/economy_finance/db_indicators/surveys/documents/series/nace2_ecfin_2611/main_indicators_sa_nace2.zip)

## 可重現證據

首次匯入16條序列共172筆觀測，另重核60筆ESI；本日GDP公告發布後，再核實英國三條序列36筆，保留先前版本並採用10月GDP。每條序列保存原始回應bytes、SHA-256、明確官方端點與維度、發布版本、觀測期、單位、官方旗標及核實日期。`reviewed_numeric_heatmap_*`載入稽核器時會重新解碼原始回應，逐欄比較manifest；不只檢查檔案存在或hash字串。

ONS本日公告另說明建築業歷史deflator修正將於12月22日完整納入GDP；目前一位小數GDP成長率不受影響。保留原文與這項修訂說明，不自行調整官方數值。

本機紀錄（依 `.runtime/workspace/` 解析相對路徑）：

- `data/audits/heatmap_capture_20261211T065637100281.json`：擷取結果，16條來源均成功。
- `data/official_sources/reviewed_numeric_heatmap_20261211T065637100281_*.json`：按國家保存核實觀測，引用內容定址的`raw_<SHA256>`原始檔。
- `data/audits/heatmap_before_20261211T065637100281_*.json`：同鍵更新前的紀錄；資料庫不刪除其他發布版本。
- `data/audits/heatmap_final_ons_20261211T070245013114.json`及相對應UK manifest：納入本日新發布的10月GDP。
- `data/audits/heatmap_ons_gdp_october_notice_20261211.json`：本日公告原文hash與修訂說明。
- `data/audits/heatmap_verification_20261211.json`：逐國實際判讀結果、來源與前後不足格數。
- `docs/qa/heatmap-official-backfill/{desktop,mobile}.png`：真實資料畫面驗收。

資料庫、原始回應及大型工作簿依既有`.gitignore`留在本機；版本庫提交匯入程式、解碼／完整性測試及核實方法，不包含業務資料。

## 已執行驗證

- 24項新來源、manifest重播及非破壞性匯入測試：包括錯國別／口徑、未來版本、缺值斷期、非有限值、原始檔竄改、重複匯入與保留舊版本。
- 加上既有工作台投影及原始證據保留測試，共57項後端測試通過。
- 全部232項前端測試、TypeScript、lint及正式建置通過；建置保留既有大bundle提示。
- 真實API重算：35分類格、7綜合欄均可用；28個選用數值格皆為verified且原始證據檔存在。
- 真實瀏覽器：七國35格、估計值／初值、EA21範圍、來源點選、桌面與390px手機排版皆通過，無頁面錯誤。

本次核實範圍是Heatmap的缺口及所選官方序列，未將其他未核實歷史、年度背景或非本次範圍的全站稽核問題標為完成。
