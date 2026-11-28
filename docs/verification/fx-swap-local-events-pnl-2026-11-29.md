# GBP／SGD操作事件及貨幣PnL核實：2026-11-29

本輪接續使用者要求，先拆開GBP／SGD的公告、交易結果與交割，再處理basis不能直接視為收益的問題。成交與成本沿用原授權：按bid／ask全額成交，初步費用只估買賣價差。沒有產生真實訂單、補造交易帳或提升因果／獲利判定。

## 官方原檔與日期

BoE直接HTTP仍403；一般瀏覽器成功下載gilt sales XLSX，780,383 bytes，SHA256為`6e93c615a3d57a667dbb3489e379cdba8529844f06cd38b3d990053447a027c0`。Short-Term Repo檔下載逾時，未當作已取得。原檔1,499列債券，按Operation date與Settlement date彙整120次銷售，2022-11-01至2026-09-14，保留零配售列。

MAS官方公開下載表單POST查詢2011-01至2026-11，取得202,466 bytes CSV，SHA256為`4ccb534d6a215a632b7a26617c4c4d90e144fd632fd5cd0049caec29ee73e68e`。1,808筆票券的發行日2011-04-25至2026-11-27，直接使用Auction／Issue／Maturity date。主站HTTP 200返回的是存取提示頁，未當作資料；真正來源是eServices下載CSV。取得途徑與失敗回條存於`local-operations-acquisition.json`。

原檔按雜湊保存為`ops-boe-<sha>.xlsx`與`ops-mas-<sha>.csv`，未改寫官方工作簿。派生資料保存列級來源與解析程式雜湊，程式或來源變更時拒絕沿用舊推導。當前下載不是歷史publication／vintage資料庫。

## 分階段與現金範圍

BoE交易結果與交割各一個事件，以sales proceeds在交割日作市場現金流出；nominal與APF初始購入成本口徑的存量不代替實付現金。另列官方2026-09-17暫停拍賣的政策公告，不生成假想後續拍賣。逐次日程公告及歷史精確發布時間仍缺；不能因此識別repo、SONIA、美元壓力或LDI保證金／避險渠道。

MAS各票券分拍賣、發行及到期。發行現金代理＝Auction Amount×Cut-off Price／100，對市場為負；到期本金代理為正，同日先合併。Auction Amount未獨立核實實際配售／付款，故不是已驗證資金帳。缺價格時淨額保持null，不用已知部分冒充完整淨額；零金額保持0。原term欄保留，日數由Issue／Maturity日期相減，沒有將匯出欄位誤讀成週數。

共5,665個階段事件、3,736腿現金流及1,272組同日彙總。GBP只涵蓋APF銷售，SGD只涵蓋此CSV的MAS bills；其他票券、repo、政府收支及FX swaps不在範圍，`system_net_injection_m=null`。歷史公告不以當前提前一日規則回填；歷史交割不以固定T+3重建。`as_of`之後尚未公布的操作不加入事件，已公布票券的未來到期現金流則標記未到期。

階段日與最早資訊日之後的spot報價日只是候選時點代理；缺歷史發布時刻，`verified_trade_signal=false`。事件及現金流未自動匯入原研究，沒有新增策略績效。

## Basis、PV與PnL

100萬USD×0.001×7／360約19.44 USD，是10bp年化利差的利息量級示意，不是FX swap損益或basis變動的交易方向。模型日期例：2026-06-26的1M Near為06-30、Far為07-31；第5個聯合銀行日07-06估值時，原Far仍為07-31，新1M Far則為08-10。日期為QuantLib模型示例，非成交確認。

`ledger_mark`新增必填`curve_maturity_date`及`curve_valuation_date`，分別須等於原Far及估值日；缺值回null，不匹配即拒絕。`components_quote`分列兩幣融資現金帳、原Far兩腿PV與未嵌入費用。舊呼叫需補正確日期標籤，不可以新1M曲線節點直接代替原Far。

`trade_pnl`另比對原合約幣對、Near／Far與遠端兩幣金額，再把組合估值減明確的期初帳面價值，分清單筆PV與研究會計PnL。現金帳須包括適用融資／投資、抵押品利息、避險及已付費用；本金融資帳不因初步費率排除而省略。明示費用已嵌入現金流卻又要求另扣時拒絕。參數匯率與折現必須保持同一估值及抵押口徑；這些輸入的真實市場對帳尚未完成。

內部資本計價另列`capital_adjusted_pnl_quote`；未提供時保持null，不阻擋研究會計PnL。若內部資本已混入費用，必須先拆分，即使沒有再加資本費，也不將其冒充會計成本。這不是自動認定任何法定會計分類。

EUR仍缺原合約帳、完整剩餘日期曲線與真實交易對帳，淨PnL保持null。原7項比較、231個AUD事件、6,958筆NZD日資料與540組價差成本保留；原`report.json`雜湊仍為`74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`。

## 驗證與輸出

新增8項操作測試與7項PnL測試，相關回歸58項通過。最終資本拆分檢查補強後，`./run.sh verify`完整重跑退出0：190項前端、763項後端、lint、Python lint、typecheck、build及format通過。八個相關Python檔案Black檢查通過，未新增依賴；既有字型與大型bundle警告未使檢查失敗。

交付按行切分PnL與操作功能，先將PnL-only暫存狀態匯出至獨立目錄，針對該版本執行PnL／原交易帳／成交假設／報告共28項測試通過；五個暫存Python檔案亦通過Black格式一致檢查，避免功能拆分後出現不可用中間狀態。

獨立XML／CSV讀取配合Decimal逐列核對原檔與1,272個同日彙總，並核對5,665個事件ID唯一、時序代理、未到期旗標、六份CSV筆數、程式與來源雜湊、原統計及既有輸出，均通過。19.44量級亦獨立重算，未用原計算函式自行證明結果。證據存於`local-pnl-output-check.json`。

原頁新增`#local-operations`及`#ledger-pnl`，另輸出分階段事件、現金流、同日彙總、缺口、BoE操作與MAS逐票券六份CSV。HTML區塊與七個資料連結通過結構檢查；新報告目視／響應式檢查仍受既有`file:`政策限制，未聲稱通過。原檔、行情與生成產物仍在`.runtime`忽略範圍。

來源：[BoE定義及原檔](https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data)、[BoE暫停公告](https://www.bankofengland.co.uk/markets/market-notices/2026/asset-purchase-facility-gilt-sales-market-notice-17-september-2026)、[MAS欄位與下載](https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx)、[MAS工具與拍賣規則](https://www.mas.gov.sg/bonds-and-bills/mas-bills-information-for-institutions)、[BIS basis研究](https://www.bis.org/publications/qr-201609/covered-interest-parity-lost-understanding-cross-currency-basis)。
