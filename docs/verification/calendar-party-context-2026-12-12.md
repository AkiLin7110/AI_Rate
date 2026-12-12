# Calendar、地方黨籍與全國政治架構核對

回查日：2026-12-12（Asia/Taipei）。本次延伸既有調薪參考頁及區域核實版本，保持經濟、公司營收、指數權重及政治舊快照資料不變。

## Calendar：只收錄核實日期

只有結構化 `confirmed_date`、合法日／月精度、已公布狀態、來源及回查日同時成立的協商程序或協約到期事件，才進入 Calendar。不從 `when` 的自由文字抽取日期，不將年度慣例自動推算為未來某日。

| 市場 | 已收錄排程 | 精度與來源 |
| --- | --- | --- |
| US | Ford 2028-04-30、UPS 2028-07-31 協約到期 | 確切日；[UAW Ford Article XI](https://uaw.org/wp-content/uploads/2023/11/Ford-Changed-Pages-2023.pdf)、[Teamsters 2026-04 公告](https://teamster.org/2026/04/teamsters-reach-strong-settlement-with-ups-on-driver-severance-packages/) |
| UK | NHS 2027/28 程序於 2026-07-15 啟動 | 確切日，歷史啟動日而非未來截止日；[DHSC remit](https://www.gov.uk/government/publications/nhs-pay-review-body-remit-letter-2027-to-2028/nhs-pay-review-body-remit-letter-2027-to-2028) |
| DE | 2026-12、2027-01／02／03／04／05／06／09 各列舉行業協約到期 | 僅月份；[WSI 2027 到期日曆](https://www.boeckler.de/de/pressemitteilungen-2675-tarifrunde-2027-79912.htm)，未填入每月 1 日或月底 |
| IT | 金屬工業／設備安裝 CCNL 2028-06-30 到期 | 確切日；[FIM-CISL 協約第 39 頁](https://www.fim-cisl.it/wp-content/uploads/2026/09/CCNL-FedermeccanicaAssistal-2025_28.pdf) |
| EA／FR／ES | 本次未取得可放入觀察清單的核實協商／到期日期 | 保留 Macro 制度及原來源；不把 ECB 待核日期、SMIC／SMI 慣例或統計發布日填成談判日 |

共 12 筆觀察事件：4 筆確切日、8 筆僅月份。月曆格只放確切日，月清單保留原月份；索引可跳轉來源月份，含歷史啟動日與未來到期日。到期日不等於談判完成、調薪生效或罷工日，本清單不是全球所有協約名冊。

## 地方／成員國黨籍逐筆核對

149 筆首長維持原行政層級，逐列保存職位、政治身份種類、來源與留存證據。原已有黨籍來源的 76 筆保留當日官方證據；美國 50 州另從原始留存 NGA 頁面重新比對 Party 欄位與 SHA-256，並非宣稱全數重新即時下載。新補資料優先使用政府、議會與政黨官方內容，官方資料不足時採近期可信媒體直接陳述，不以支持聯盟、候選名單或前任黨籍推定。

| 證據類別 | 筆數 | 展示規則 |
| --- | ---: | --- |
| 個人黨籍 | 135 | 可列為已核實黨籍 |
| 無黨籍 | 4 | 來源明確支持無黨籍，不由資料缺值推論 |
| 聯任首長各自黨籍 | 1 | 北愛 Michelle O’Neill／Emma Little-Pengelly 各屬 Sinn Féin／DUP，兩來源分列 |
| 議會組別 | 5 | Grand Est、Bretagne、PACA、Liguria、Lazio；不列為個人黨籍或著色 |
| 政治聯盟 | 1 | Bulgaria 的 Progressive Bulgaria，依來源保留 coalition 性質 |
| 政治運動 | 1 | Guadeloupe 的 Alliance guadeloupéenne，不直接沿用 GUSR |
| 本任選舉黨別 | 1 | DC Bowser 的 2022 認證選舉 DEM；不冒充 2026 黨員名冊 |
| 待核實 | 1 | Guyane 新主席 Jean-Paul Fereira；未將前任 Serville 的 PSG／Péyi Guyane 或維基複本的 AGEG 套入 |

個人／聯任黨籍或無黨籍合計 140 筆。Corse 個人黨籍依 [Journal de la Corse 2026-07-07](https://www.journaldelacorse.corsica/articles/4640/apres-le-vote-a-lassemblee-nationale) 的直接陳述核對；黨網站列公職名單本身不作為入黨證明。Martinique 的 PPM 身份依 [Ouest-France 官方新聞索引](https://www.ouest-france.fr/monde/antilles-francaises/) 所保留的 2026-12-04 訪問導語，明示原訪問正文工具受限。無黨籍與其他分類均保留逐筆來源。

Guyane 首長依 [CTG 正式當選公告](https://www.ctguyane.fr/seance-pleniere-extraordinaire-du-26-octobre-2026-jean-paul-fereira-elu-president-de-la-ctg/) 更正為 2026-10-26 就任的 Jean-Paul Fereira。完整黨籍來源與說明位於 `backend/reference_data/regional-review-2026-12-12.json` 各列 `party_source_url`、`party_sources`、`party_basis` 與 `note`。

## 政治風險地圖：架構及執政／在野

七市場各有核實面板，分列政治制度與機構、現任領導人、政府／支持政黨、主要在野或非政府黨團及逐項來源。這些名單不改寫原風險色階；原風險分級快照日期另行標示。

- US：聯邦總統制，Trump 政府、共和黨與民主黨角色分列；以 119 屆現任國會為準，不提前套用 2026 中期選舉當選結果。[國會現屆參院領導](https://www.senate.gov/senators/leadership.htm)
- UK：現任首相 Andy Burnham／Labour；下議院官方反對黨及其他非政府政黨分列，Sinn Féin 不就席另註明。[國會任職資料](https://members.parliament.uk/member/1427/career)
- EA：歐元區不是單一國家政府；EU 制度、Eurogroup、ECB 與歐洲議會合作平台分層顯示。EPP／S&D／Renew 與其他黨團不冒充 21 國國內朝野。[歐盟機構職責](https://european-union.europa.eu/institutions-law-budget/institutions-and-bodies/types-institutions-and-bodies_en)
- DE：Merz 的 CDU／CSU／SPD 聯邦政府與 AfD、Greens、Die Linke 主要在野黨團分列，不等同各邦聯盟。
- FR：Macron／Lecornu 及內閣主要政黨來源分列，不宣稱固定國會多數；RN 不倒閣不等於入閣。反對派使用正式議會宣告／不信任案逐項回查。
- IT：Mattarella／Meloni 與 FdI、Lega、Forza Italia、Noi Moderati；在野黨以明確來源及現行議會組別名稱呈現，保留來源時點限制。
- ES：Sánchez 仍領導看守內閣，原 PSOE／Sumar 背景與 PP／Vox 非內閣角色分開；勝選不等於已就職。[看守首相正式命令](https://www.boe.es/buscar/doc.php?id=BOE-A-2026-25185)

完整逐項來源保存在各市場 `national.sources` 與各 fact 的 `source_url`。全國資料及新增政治身份留存為明確標示的人工網頁核對筆記，與官方原始下載區分；本版共 278 份證據可回放校驗。缺少或遭竄改的全國證據將整段停止展示並列待核，不從地方首長黨籍推定政府。

## 驗證及執行同步

- `npm run test:frontend`：279／279 通過；另針對最終 Calendar、國家政治面板及分類色階重跑 12 項相關檢查通過。涵蓋自由文字不抽日期、無效／待核日期不入曆、跨年、月份不落在第 1 日、多於六種黨籍分類不重複用同一顏色、非個人政治身份不著色。
- `tests.unit.backend.test_regional_review`：3／3 通過，涵蓋來源及指紋、異常分類／空政治架構物件拒絕、缺少或竄改全國證據時停止展示。留存安裝校驗 278／278 通過，149 筆首長與七份全國架構均可讀。
- `npm run typecheck`、`npm run lint`、受影響 Python 檔案 `ruff check`、`./run.sh build` 及 `git diff --check` 通過。Calendar 的 UTC 月份計算移至資料函式，通過 React compiler 檢查。
- 真實 API `test_calendar_party_context_browser` 通過：12 筆索引、2026-12 僅月份事件不填 12 月 1 日、2028-04-30 Ford 確切日與原來源、七市場架構及政治名冊、Guyane 空黨籍與西班牙看守狀態，以及 390px 手機操作、無頁面水平溢出或頁面錯誤。
- 七市場 `test_regional_restoration_browser` 通過，包含已補核地區的黨籍著色、原 GDP／GVA、薪資、公司與歷史快照；另以結構比較確認全部公司、經濟與指數權重資料與本次修改前完全一致。
- 透過既有 `run.sh` 同步執行副本並建置，核實本專案 API listener 後重載服務，確認 `/api/ready` 正常。逐一開啟真實頁面操作並檢視桌面、手機截圖，未使用路由替身。截圖位於 `.runtime/workspace/docs/qa/calendar-party-context/`，證據原檔／筆記保存於本機文件庫；兩者均沿用既有 `.gitignore`，未加入大型或機密產物。
