# Rates Desk｜利率交易與風險工作台

本機利率交易工作台，整合美國、英國與歐元區市場、目前部位、Trade Sheet、報告及每日複盤。市場資料透過本機 Bloomberg Desktop API 取得，並保存至各國 SQLite 資料庫。

## 啟動

| 平台 | 啟動 | 關閉 |
| --- | --- | --- |
| Windows（Bloomberg Terminal 已登入） | `.\launch_dashboard.ps1` | `.\stop_dashboard.ps1` |
| macOS（Bloomberg 透過 Parallels） | `./launch_dashboard.sh` | `./stop_dashboard.sh` |

Dashboard：`http://localhost:7110/`  
本機 API：`http://127.0.0.1:8765/api/health`

關閉瀏覽器分頁不會停止背景服務，請使用上表的關閉指令。

## 國家市場地圖

- 各國頁內新增「央行預測路徑」Tab，以發布版本、預測情境與政策觀察年度追蹤核心通膨、GDP成長、產出缺口／失業率及利率假設。路徑圖與表格並列本次、上次及修正（百分點）；只對同期間、同口徑、同情境相減。DE、FR、IT、ES標明共用ECB的EA aggregate預測。
- 預測庫初始收錄2026年Fed 6月／9月、BoE 4月／7月、ECB 6月／9月。BoE保留情境並明示摘要表未列核心CPI；Fed點陣圖和ECB的EURIBOR市場假設分別標示，不混作政策承諾。更早版本尚未回補。
- 新增官方發布時，在 `.runtime/workspace/config/central_bank_forecast_sources.json` 加入日期、名稱、官方網址及利率資訊截止日，執行 `./run.sh python -m scripts.builders.generate_central_bank_forecasts --fetch`。產生的 `.runtime/workspace/config/central_bank_forecasts.json` 保留歷次發布，原HTML依SHA-256保存；不加 `--fetch` 則只從快照重建。工作台經 `GET /api/trader-workspace` 讀取此版本庫，查不到或校驗不符的來源不展示。

- 市場地圖頂層預設開啟「今日更新內容」，並以US、UK、Euro Area三個市場分頁切割；Euro Area頁內再分EA Aggregate、DE、FR、IT、ES，四個歐元區主權國顯示本國HICP及共用ECB政策框架。
- US、UK、EA、DE、FR、IT、ES各自的國家分頁頂端顯示該市場Macro Heatmap，不另設跨國總表；每頁並列通膨、實質GDP、失業率與薪資成長，顏色表示對政策利率的邊際偏鷹／偏鴿壓力，同時保留官方統計口徑、期間、公告日與來源。
- Macro Heatmap的通膨格補充PPI、PCE或RPI等當地適用指標，成長格補充PMI及官方／主要景氣調查；每個延伸指標都保留Trailing 12M歷史。詳細通膨區顯示六個component過去12個月heatmap，DE、FR、IT、ES使用各自國家統計機關及本國component分類，不沿用EA aggregate分類。
- 每個國家頁面包含左右分欄的Macro & Political Calendar：左側月份日期格直接在日期下顯示事件title，右側依日期排列Upcoming Event rows，並以小型Weekly／Monthly計數保留重大事件概覽；另有薪資協商制度與時程，以及逐步列明提出者、審核者及時點的預算流程。
- 股市產業組成可展開查看代表公司、總部行政區、指數權重與Revenue/GDP規模proxy；該proxy不是國內增加值或官方GDP貢獻。
- US、UK、EA、DE、FR、IT、ES各國頁面均保存官方來源的主權債市場快照：發債機構與年度／季度供給計畫、主要承銷與持有人群、官方債務存量／GDP口徑，以及國會、元首、政府首長、選制與rates傳導管道。
- 左側導覽在「國家市場地圖」上方設置獨立的「國際政治與互動」工作區，以摘要指標、風險register、rates傳導、下一催化劑及緊湊型會議Calendar分層呈現；Calendar左側日期格直接顯示事件、右側列出Upcoming rows。工作區追蹤EU-US貿易、Ukraine／歐洲國防融資、UK-EU互動、NATO支出、EU共同發債，以及俄羅斯伊爾庫茨克疑似鼠疫事件的跨境公衛通報與資訊透明度；另納入Jackson Hole、UN、IMF／World Bank、European Council及G20國際會議。供給數字保留原始gross／net／cash requirement口徑，避免錯誤跨國相加。
- FED、BOE、ECB 的 Mandate、決策委員組成、最近投票與官方發言保存在各國資料庫。
- 每則央行發言／政策訊號連結發言當時可取得的最近一版官方 forecast vintage，顯示通膨與薪資路徑、發布日及來源；Fed SEP未發布官方薪資預測時明確標示 unavailable，避免以後來資料回填舊發言。
- US國家頁顯示CPI、PCE與components、非農／失業／勞參及名目／實質薪資，以及BLS PPI final demand拆解；資料保存於 `data/markets/market_us.sqlite3`。
- UK國家頁顯示CPI、CPIH、core／services與components、就業／失業／PAYE／vacancies及名目／實質AWE，以及ONS input／output PPI拆解；資料保存於 `data/markets/market_uk.sqlite3`。
- 官員「鷹派／中性／鴿派」是交易台依最近投票與公開溝通所作的主觀分類，不是央行官方標籤；畫面會同時顯示 evidence date 與官方來源。
- ECB 區塊顯示 Eurostat all-items HICP 年增率與最新月增率，涵蓋EA整體與EA21全部成員國；圖表聚焦EA、DE、FR、IT、ES。
- ECB HICP 額外顯示統計期間、公告日期與四大Component的年增、月增、權重及通膨貢獻度。
- ECB市場地圖包含Euro Area失業率、失業人數、青年／性別失業率、季度就業成長，以及PPI headline與主要產業Component；每項均標示統計期間與公告日期。
- HICP 同步計算EA21中 `>=2%` 的國家數，以及依ECB當月輪值、只計15個有投票權國家央行總裁的加權數量與占比；六名ECB執行委員因無國別HICP而排除。
- NCB輪值名單同時列出當月15個有投票權國家與6個無投票權／輪休國家，逐國表格保留相同狀態標記。
- 另提供研究用的21票版本：將六名ECB執行委員依加入ECB前的主要所屬國家映射HICP，再與15張輪值國家央行票合併；此映射不代表執委在ECB代表原屬國立場。
- 第四個通膨廣度版本再加入6個當月無投票權NCB國家，以15張有票NCB、6張執委原屬國票及6個輪休NCB國家組成27個觀察單位；此結果不是ECB正式投票權重。
- 經審閱的基礎資料位於 `.runtime/workspace/config/central_banks.json`。

## 每日刷新

在「國家市場地圖」按「每日刷新內容」，背景工作會刷新可用的 Bloomberg 市場資料、重新載入本機已核對的官方統計資料，並依序執行已設定的券商日報與週報爬蟲。工作執行期間顯示進度；需要登入的券商會列出狀態，其他券商繼續處理。

「今日更新內容」只列刷新前後確實新增或內容變更的項目，並區分刷新日與原始統計／發布期間。未變資料不列入，也不在各國頁標亮；各國資料庫的總覽、官方統計與曲線卡片只標亮對應的實際變更。刷新紀錄儲存在本機 SQLite，重開頁面後仍可查看。Bloomberg 離線或券商需要登入時，不會把舊快取宣稱為新資料。

## 商品反應

沿用工作台七個市場：美國、英國、歐元區、德國、法國、義大利與西班牙。可依市場及利率／股市／匯市篩選，或一次查看全部市場。

公債涵蓋 1、2、3、5、7、10、20、30Y，交換利率提供 USD SOFR OIS、GBP SONIA OIS 與 EUR IRS；歐元區及其成員國共用 EUR IRS 和歐元匯率。股市使用各市場主要指數，匯市列出報價方向。

選擇「利率」後，可在「公債殖利率」、「IRS／OIS 交換利率」與「Swap Spread 交換利差」三個分頁切換，每次只顯示一類表格；預設為公債殖利率，切換市場或返回利率時保留所選分頁。歐元區沒有獨立公債曲線，公債分頁會顯示無此類商品，可切至 IRS／OIS 或 Swap Spread。

「利率」下的 Swap Spread 交換利差使用同日、同天期的 IRS／OIS 減公債殖利率，再乘 100，水準與 Daily／Weekly／Monthly／3M 變動皆為 bp。美國採 USD SOFR OIS、英國採 GBP SONIA OIS，歐洲採 EUR IRS；各國配對本國公債，歐元區以德國公債為基準。只計算兩邊都有行情的日期，不補值；來源明細保留兩邊的 ticker、數值、資料日、擷取時間與版本。按「更新 Bloomberg 行情」更新原始兩邊後會自動重算利差。

按「更新 Bloomberg 行情」補齊最近約六個月日頻資料，Mac 與 Windows 使用相同計算及本機保存方式。離開頁面不影響背景更新，返回可繼續查看進度。來源未提供或未獲授權的商品保留缺值，其他商品繼續更新。

每列同時顯示 Daily、Weekly、Monthly、3M 變動及各自的趨勢小圖。Daily 比前一交易日；其餘期間比一週、一個曆月、三個曆月前，非交易日取之前最近一筆，最多容許七日缺口。利率差以 bp 表示；股匯以報價變動百分比表示，股市不含股息。各列依自己的最新資料日計算，非即時或同時點行情；超過七日會標示資料偏舊。

最新值旁列出資料日，各期間下方列出實際比較日期；展開「Bloomberg 來源」可查看代碼、欄位、擷取時間及來源版本。紅色表示上升、綠色表示下降；各小圖獨立縮放，不以線的斜率比較不同商品。

先在上方選擇國家／地區，再點「匯市」右側的「Credit」，即可查看該區信用行情：美國 5 個、英國 2 個、歐元區 6 個指標。德國、法國、義大利與西班牙共用歐洲區域指數，標題明確標示「歐洲指數」。選「全部市場」時，Credit 按美國、歐洲、英國分成三個區塊。各區可再切換其有資料的公司債利差 OAS、CDX／iTraxx 與公司債總報酬。涵蓋 USD／EUR 的 IG、HY 及 GBP IG 公司債，並提供 CDX IG、iTraxx Europe Main、Crossover 的 Generic 5Y 信用指數。

Credit 沿用 Daily／Weekly／Monthly／3M 與各期間趨勢圖。OAS 原始百分點先換算成 bp；OAS 與 CDS 的期間變動是利差絕對差（bp），上升表示利差擴大或保護成本增加。總報酬使用含息指數的百分比變動，按指數計價幣別呈現。Generic CDS 在換券時會切換系列，跨換券日的變動包含成分與到期日差異。按上方「更新 Bloomberg 行情」會一併更新 Credit；各列依自身資料日計算，發布落後的指數保留其實際日期。

## 回測與機會

在左側選「回測與機會」，選擇國家、單一或全部利率商品，以及「利率動能」或「利率均值回歸」。設定日期、回看筆數、持有筆數、觸發門檻與來回成本，按「執行回測與機會掃描」。全部商品會逐一回測並依淨損益排序；點選商品可查看累積損益曲線、逐筆交易、已實現損益、勝率與逐日最大回撤。

「機會觀察清單」顯示本次期間最後一筆行情觸發的方向、訊號日期、距結束日天數與樣本量；不是即時報價。尚有持倉的商品先追蹤，不重複進場。可另選未參與調參的期間重新回測，檢查策略是否只適用於原本的樣本。

回測只讀取已儲存的 Bloomberg／官方百分比利率行情，排除示範行情與價格型期貨。資料不足會明確顯示，不以零損益代替有效回測。沒有行情時，先選單一商品，展開「貼入歷史利率 CSV」，使用以下格式（示例只說明格式，不是市場資料）：

```text
date,value
2026-01-02,4.25
2026-01-05,4.20
```

`value` 為百分比利率；CSV 最多 20,000 筆、2 MB，不可含重複日期或無效數值，可包含開始日期前的暖身行情。貼入資料只用於本次回測，不寫入資料庫，結果標示為使用者 CSV（未核實）。macOS 可直接使用此入口或已儲存行情。

動能以利率相對 N 筆前的變化判斷趨勢，均值回歸以利率相對前 N 筆平均的偏移反向交易；達到門檻後於下一筆行情進場，同商品不重疊持倉。持有時間按可用行情筆數計，缺漏不補值。每次進出各扣一半成本；未平倉以最後行情評價並只扣進場成本，勝率與平均每筆只計已平倉。

損益為每單位 DV01 的 bp 估算，不是投資報酬率，不含債息、融資、凸性與實際成交限制。使用目前儲存的歷史行情，沒有當時資料版本保證；不同資料期間的商品績效不宜直接比較。

## 交易計畫與目前部位

Trade Sheet 保存策略假說、市場觀察、催化事件、失效條件與退出計畫。交易腿中的方向、數量、本金與進場價格均為「預計」參數；可先從研報帶入主題，再補上交易計畫。

成交後，在已保存計畫按「確認成交並轉入部位」。系統帶入商品、方向與預計規模；逐腿核對實際數量／本金、交易簿與交易日期，並填入實際成交價格／利率後，按「確認成交並建立部位」。每腿建立一筆部位，保留來源連結及原計畫。這是人工成交紀錄，不會送單。已有來源部位的計畫請按「查看已建立部位」管理，避免重新轉入覆寫成交資料或重開已關閉部位。

「目前部位」預設顯示持倉清單，可切換持倉中、已關閉與全部。新增、編輯與 CSV 匯入在需要時展開；部位的「查看原始交易計畫」會定位來源計畫，計畫的「查看已建立部位」則僅顯示該計畫的部位。需要跨計畫查看時，按「顯示所有來源」。

修改計畫不會同步改寫實際部位，請分別維護。人工紀錄目前不提供已核實的即時 P&L、DV01、估值或情境風險，關閉部位也不會自動產生損益。

## 部位 CSV

在「目前部位」匯入 CSV，第一列為欄位名稱；`external_position_id` 是冪等鍵，重複匯入會更新既有部位。匯入前會先預覽並列出每列錯誤。

五種 `asset_class`：`cash`、`bond`、`irs`、`future`、`fx_swap`。`direction=1` 表示 long/receive，`direction=-1` 表示 short/pay。

## 資料庫

- `data/rates_workspace.sqlite3`：部位、Trade Sheets、報告、複盤與刷新紀錄。
- `data/markets/market_us.sqlite3`、`market_uk.sqlite3`、`market_ea.sqlite3`、`market_de.sqlite3`、`market_fr.sqlite3`、`market_it.sqlite3`、`market_es.sqlite3`：各國市場與總經資料。
- `data/document_library.sqlite3`：原始報告、官方證據、地圖與設定。

## 測試

```sh
./run.sh test:backend
./run.sh test:frontend
```

Windows 使用 `.\run.ps1`。測試使用資料庫副本，不會呼叫 Bloomberg 或券商網站。

設定與原始文件由 `data/document_library.sqlite3` 持久保存。維護工具請經 `./run.sh python -m ...`／`.\run.ps1 python -m ...` 執行。Mac 的 Bloomberg 擷取透過 Parallels 的 Windows；請先啟動 Windows 並登入 Bloomberg。Windows 原生啟動仍使用本機 SDK。設定與診斷見 [執行環境說明](environment/local-environment.md)。
