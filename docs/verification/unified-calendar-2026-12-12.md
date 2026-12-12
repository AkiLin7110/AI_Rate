# 統一 Calendar：七市場事件排程

回查日：2026-12-12（Asia/Taipei）。本次擴充國家工作區的 Calendar，保留既有 Macro 調薪制度頁；以人工逐項核對的官方日曆／公告整合發布及事件日期。

## 事件範圍與來源

| 類型 | 筆數 | 收錄與核對範圍 |
| --- | ---: | --- |
| 經濟數據發布 | 65 | 七市場；US CPI／PPI／就業涵蓋已公布2027全年，其他來源以本次可核對的近期日期為準 |
| 央行會議／決議 | 19 | ECB 2026-12與2027全年9場跨日會議、BoE同期間9個confirmed決議日、Fed 2026-12-09歷史決議 |
| 財政 | 4 | UK公共財政發布及歷史Budget、DE發債計畫預定發布、EU理事會2027年度預算歷史程序 |
| 標售 | 9 | US三筆正式國庫券公告、FR正式BTF公告、UK兩筆歷史實際結果、ES一筆歷史正式公告及2027-01兩筆已公布日程 |
| 選舉與選後程序 | 14 | US期中及Louisiana地方／第二輪、UK英格蘭地方、DE五州、FR本土及指定海外兩輪、ES選舉及新國會成立 |
| 調薪協商與協約到期 | 12 | 沿用原12筆核實觀察事件；4筆確切日、8筆德國僅月份到期排程 |

總計123筆，115筆確切日、8筆僅月份。事件原屬市場：US50、UK20、EA14、DE18、FR6、IT6、ES9。ECB和EU預算共通事件可在適用國家篩選出現，全部市場不重複計算；所以各國篩選結果不應相加當作全球事件數。

- US：[BLS CPI](https://www.bls.gov/schedule/news_release/cpi.htm)、[PPI](https://www.bls.gov/schedule/news_release/ppi.htm)、[就業報告](https://www.bls.gov/schedule/news_release/empsit.htm)、[2027全年表](https://www.bls.gov/schedule/2027/home.htm)、[BEA](https://www.bea.gov/news/schedule)、[Fed歷史決議](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm)。Treasury三筆正式公告保留各自CUSIP及PDF，核對標售日與交割日；例如[13週國庫券公告](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2026/A_20261210_2.pdf)。
- UK：[BoE已確認MPC日期](https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates)、[ONS勞動市場事件頁](https://www.ons.gov.uk/releases/uklabourmarketdecember2026)、[公共財政事件頁](https://www.ons.gov.uk/releases/publicsectorfinancesuknovember2026)、[HMRC Budget2026文件](https://www.gov.uk/government/collections/budget-2026-tax-related-documents)、DMO實際標售結果及[英格蘭2027日期專屬選舉時程](https://www.electoralcommission.org.uk/guidance-returning-officers-administering-local-government-elections-england/planning-election/developing-plans-election/election-timetable)。
- EA：[ECB會議日曆](https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html)、[ECB週表](https://www.ecb.europa.eu/press/calendars/weekly/html/index.en.html)、Eurostat公告明列的下一次同類發布日、[EU預算官方時序](https://www.consilium.europa.eu/en/policies/eu-annual-budget/budget-2027/)。EU預算是歐盟制度事件，不稱歐元區獨立預算。
- DE：[Destatis週預告](https://www.destatis.de/EN/Press/Dates/Weekly-Preview/_node.html)、[Finanzagentur發債計畫發布預告](https://www.deutsche-finanzagentur.de/en/)、[聯邦選舉官已公布州選日期](https://www.bundeswahlleiterin.de/service/wahltermine.html)。發債計畫發布日不當作當天標售。
- FR：[Insee下次CPI初值日期](https://www.insee.fr/fr/statistiques/9161375)、[AFT正式BTF公告](https://www.aft.gouv.fr/fr/publications/communiques-presse/11-decembre-2026-prochaine-emission-btf)、[政府公告的總統選舉日期](https://www.service-public.gouv.fr/particuliers/actualites/A15053)。本土4/18、5/2與指定海外4/17、5/1分列；尚未生效的媒體改期討論不覆蓋官方日期。
- IT：[Istat年度發布表11月修訂版第6頁](https://www.istat.it/wp-content/uploads/2026/01/CALENDARIO-COMUNICATI-2026_10.11.pdf)。
- ES：[INE已公布2027日曆](https://www.ine.es/dynt3/Calendario/es/calenHTML.htm?q=2027)（官方搜尋回傳表可讀、直接開啟受工具限制，保留核對範圍）、[正式標售年度日曆](https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-929)、[12月修訂公告](https://www.boe.es/buscar/doc.php?id=BOE-A-2026-25722&lang=es)、[選舉及國會成立正式命令](https://www.boe.es/buscar/doc.php?id=BOE-A-2026-20742)。1月標售個券／金額仍須後續公告，不把日程確認擴張成供給量確認。

完整逐筆來源、日期與人工核對說明保存在 `src/features/calendar/calendar-schedule.ts`；調薪排程仍由原 `wage-bargaining-data.ts` 經驗證轉接，不複製第二份協約日期。人工核對說明不是聲稱已保存官方原始bytes；本功能未改動既有區域證據庫或宣稱日常刷新會自動重核本日程。

## 日期准入及排除

只有published狀態、已核實日期、合法精度、核對日不晚於本版回查日，以及至少一個合法HTTPS來源與日期證據說明的事件可入曆。衝突版本、取消、暫定、無日期或無來源一律不入曆；相同ID的完全相同資料合併為一筆，衝突則停止展示。不從敘述、統計期、年度慣例或預算法定時限抽取／推算日期。跨日事件保留明列的起迄日，僅月份排程不放入任何單日。

另保留8組有來源的排除紀錄：新版2027 FOMC仍標tentative、未正式公告Treasury標售、附國會核准條件的北愛合併安排、ONS provisional發布、西班牙已取消12月17日標售、FR年底optional場次、IT未能取得可核對原始日期的標售，以及原財政頁的季節窗口／TBC。這不是全部未知事件清單，未列出亦不代表已核實。義大利日期查詢入口使用實際可讀的[Banca d’Italia代MEF公告頁](https://www.bancaditalia.it/compiti/operazioni-mef/annunci-operazioni/index.html)。

## 國家、類型及畫面行為

國家／地區與六種事件類型交叉篩選，同時更新月曆、單日卡片、僅月份清單及索引。上方國家切換會重設Calendar至該市場；清除篩選可回全部市場／類型。各類事件有文字及顏色圖例，日期格只預覽前兩筆、另列剩餘筆數，點日可查看當日全部事件。日期格標題限制兩行，整月明細與索引各有捲動區，避免大量事件拉長整頁。

## 經濟發布核對

統計期與發布日分開保留，例：US2026-12 CPI發布日為2027-01-13；ES2027-01-29的GDP、EPA、CPI初值是三筆不同發布。Eurostat部分動態日曆搜尋摘要日期有差異，採前一期正式公告的Next release欄，不將GDP各種發布版本混同。

## 央行、財政與標售核對

ECB同一場會議在起、迄兩天顯示，但索引與總數算一筆；BoE日期是決議／會議紀錄公布日，不推算多日開會起日。FOMC2027舊版12月會議已修訂，且新版仍暫定，沒有將舊版或新版暫定日填入格子。標售以實際標售／決標日期入曆，並保留交割日不同的說明；西班牙12月17日取消公告優先於年度表。

## 驗證及執行同步

- `npm run test:frontend`：285／285通過；新6項測試涵蓋六種類型、七市場、交叉篩選、共通事件、衝突／取消／暫定排除、來源與核對日、日月精度及跨年多日事件；原3項調薪日期測試通過。
- `./run.sh typecheck`、`./run.sh lint`、受影響Python檔案 `ruff check`、`git diff --check`、`./run.sh build`通過。建置沿用既有大型bundle提示，無編譯錯誤。
- `tests.e2e.test_unified_calendar_browser` 於真實API服務操作七市場／六種類型、ECB共通跨日、ES同日三個經濟發布、UK公共財政、取消標售、FR本土／海外選舉、僅月份協約、空篩選及390px手機；確認來源href、數量、篩選重設與無水平溢出／頁面錯誤。
- `tests.e2e.test_calendar_party_context_browser` 回歸通過：原12筆調薪事件仍可篩選，七市場政治架構與149筆首長列表及手機操作正常；最終畫面修正後另重跑9項Calendar相關單元檢查通過。
- 透過 `run.sh` 既有同步機制更新 `.runtime/workspace` 並建置，實際重新載入7110服務操作，不使用路由替身。沒有後端程式／資料庫變更，無須重啟API。桌面與手機畫面位於 `.runtime/workspace/docs/qa/unified-calendar/`，沿用 `.gitignore` 不提交建置產物、PDF原檔或截圖。
