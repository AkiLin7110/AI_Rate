# 英國九區地圖與 Macro 調薪協商資料

回查日：2026-12-12（Asia/Taipei）。本次只調整英國邊界及新增 Macro 參考頁；既有核實 GDP／GVA、薪資、公司營收與政治歷史資料不重算。

## 英國地圖

原本只有 England、Scotland、Wales、Northern Ireland 四個構成國，無法選取英格蘭九個 ITL1 區域。現在採 [ONS 2021 ITL1 BGC 2022 官方公開服務](https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/International_Territorial_Level_1_January_2021_UK_BGC_2022/FeatureServer/0)，共 12 區；[ONS 授權說明](https://www.ons.gov.uk/methodology/geography/licences/)所要求的 ONS／OS attribution 保留於頁面。

| 編號 | 地圖名稱 | ONS 邊界代碼 | 既有核實統計代碼 |
| --- | --- | --- | --- |
| 1 | North East | TLC | UKC |
| 2 | North West | TLD | UKD |
| 3 | Yorkshire and The Humber | TLE | UKE |
| 4 | East Midlands | TLF | UKF |
| 5 | West Midlands | TLG | UKG |
| 6 | East of England | TLH | UKH |
| 7 | London | TLI | UKI |
| 8 | South East | TLJ | UKJ |
| 9 | South West | TLK | UKK |
| — | Wales | TLL | UKL |
| — | Scotland | TLM | UKM |
| — | Northern Ireland | TLN | UKN |

地圖加深邊線並標出九區編號，名稱圖例可直接開啟各區 GVA；英格蘭九區沒有在本資料中對應的獨立權力下放首長，不用首相或 London 市長代理。政治風險圖共用新邊界，但九區仍使用英格蘭中央政策及地方預算協調的制度背景，不推論九個自治政府。全圖選區由 144 增為 152，151 個單一身份，只有義大利兩自治省仍須分列。

來源原檔 SHA-256：`9a5bc8d835583e1c2b4935bedf12a890644ef5f6b2ea783e22606d22406f0a4a`。地圖資產 SHA-256：`0054ebae985dd39e8358d819910c46b3c8b5e92a01c11a8671f7ad2547e528b8`。原檔、receipt、config 與地圖保存在本機文件庫；不把大型原始邊界加入 Git。

重建命令：`./run.sh python -m scripts.builders.generate_reference_region_maps --country UK`，僅重建英國並保留其他市場版本。採用可匿名下載且已驗證的 2021 邊界，畫面明示年份；不將其標為 2025 或與 2024 統計版本相同。

## Macro 調薪協商排程與慣例

新增「Macro → 調薪協商排程與慣例」，依所選市場呈現制度、參與者、慣例週期、已公布排程與觀察重點，附七市場比較與逐項來源。資料為本次人工核對的參考版本，不自動將往年日期推到下一年。

| 市場 | 本次核對範圍與來源 |
| --- | --- |
| US | [NLRB 合約通知](https://www.nlrb.gov/about-nlrb/rights-we-protect/the-law/collective-bargaining-section-8d-8b3)：分散協商、適用合約修訂／終止的 60／90 日通知期限；不當作全國固定談判日。 |
| UK | [Acas 薪酬調整](https://www.acas.org.uk/pay-rises)、[NHS 2027/28 remit](https://www.gov.uk/government/publications/nhs-pay-review-body-remit-letter-2027-to-2028/nhs-pay-review-body-remit-letter-2027-to-2028)、[最低工資年度節點](https://www.gov.uk/national-minimum-wage-rates)：NHS 信函沒有固定報告截止日，年度審查不保證年度加薪。 |
| EA | [ECB 2026-11-04 公告](https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.pr261104~caf181d7ac.en.html)：12 月版為統計更新預告，確切日期及完成狀態未核實，不列作談判日。 |
| DE | [BMAS 協約制度](https://www.bmas.de/DE/Arbeit/Arbeitsrecht/Tarifvertraege/Tarifregister/tarifregister-art.html)、[WSI 2027 到期日曆](https://www.boeckler.de/de/pressemitteilungen-2675-tarifrunde-2027-79912.htm)：2026-12、2027-03／05／09 的列舉行業是協約到期月份，不是談判完成或調薪生效。 |
| FR | [勞動部協商週期](https://code.travail.gouv.fr/fiche-ministere-travail/les-negociations-obligatoires-dans-lentreprise-theme-periodicite-et-deroulement)、[SMIC](https://www.service-public.gouv.fr/particuliers/vosdroits/F2300)：適用企業無方法協議時原則每年，方法協議週期最長 4 年；SMIC 另列。同步修正舊 builder 過度簡化的 annual 描述，未重建其他舊日曆。 |
| IT | [CNEL 協約檔案](https://www.cnel.it/archivio-contratti/entra-nell-archivio)、[Istat 契約薪資](https://www.istat.it/en/press-release/contractual-wages-and-salaries-july-september-2026/)：CCNL 各自續約；2027-01-28 是統計發布日。 |
| ES | [BOE 勞工法第 27／86 條](https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430)、[REGCON](https://expinterweb.mites.gob.es/regcon/pub/consultaPublicaEstat?language=es)、[MITES 月度統計](https://www.mites.gob.es/es/estadisticas/condiciones_trabajo_relac_laborales/CCT/welcome.htm)：期限依協約、SMI 年度諮詢訂定，不能保證每年 1 月 1 日實際公布。 |

## 英國地圖驗證

- `./run.sh python -m scripts.builders.generate_reference_region_maps --country UK` 成功取得並保存 ONS 原檔，產出 12 個非空且身份唯一的邊界。後端既有來源留存、指紋及 SVG 檢查通過。
- 後端 `WorkspaceProjectionTests.test_reference_maps_cover_seven_markets_without_political_proxies` 與 `test_reference_map_validation_rejects_wrong_scope_and_tampering`：2／2 通過，使用隔離資料庫。
- 七市場 `test_regional_restoration_browser` 通過，英國改選 London 的單筆 GVA，並保留公司營收、經濟資料、政治舊快照與手機回歸檢查。
- 真實 API 的 `test_uk_map_and_wage_calendar_browser` 通過：英國 12 筆 GVA、九個編號與九個可選區域，各區一筆 GVA，沒有虛構區域首長。手機使用直向地圖比例與 London 引線，London／South East 編號不重疊。已實際檢視桌面及手機畫面。

## Macro 調薪頁驗證

- 新增三項前端檢查：七市場制度、來源及速覽；協約到期與統計發布分類；各國日期與週期例外。`npm run test:frontend` 共 272／272 通過。
- 真實 API 的 `test_uk_map_and_wage_calendar_browser` 逐一切換七市場，驗證排程、來源連結、日期待核實狀態、七市場比較及返回指標資料；390px 手機可操作且頁面無水平溢出，無頁面錯誤。
- `npm run typecheck`、`npm run lint`、本次 Python 檔案 `ruff check`、`./run.sh build` 與 `git diff --check` 通過。最後的地圖比例調整後重跑型別、lint、建置及真實瀏覽器檢查。

## 執行同步及畫面證據

使用 `run.sh` 既有流程同步 `.runtime/workspace` 並建置；核實 8765 listener 為本專案後重載 API，消除舊地圖 metadata 快取，確認 `/api/ready` 回復正常。瀏覽器檢查依序執行，避免同步副本觸發 Vite 重載打斷另一個操作。真實 API 檢查等待初始頁面載入完成，不使用路由替身。

本機截圖位於 `.runtime/workspace/docs/qa/uk-map-wage-calendar/`，包含英國九區、桌面德國排程、手機英國排程及手機地圖。來源快取與截圖由既有 `.gitignore` 排除；沒有新增大型或機密產物。地圖與來源已寫入本機文件庫，重啟及執行副本同步後仍保留。
