# FX swap價差成本估算驗證：2026-11-29

使用者指定「扣成本交易以買賣價差估算」，並要求繼續及完整測試。延續按bid／ask全額成交的研究假設，本輪只估swap points進出場價差，不要求實際費用紀錄才啟用估算；未向券商送單。

## 方法與適用範圍

相對mid的來回成本為`N_base × 0.0001 × multiplier × (entry_ask−entry_bid + exit_ask−exit_bid) / 2`，進出場各計半個價差。例：100萬基準幣、進場2點及出場4點，成本300報價幣，原合約mid毛利500時扣價差估計為200。已按bid／ask計算的現金流不能再扣一次同樣價差。此為未折現的成本近似，非獨立PV對帳。

本金100萬基準幣僅為標準化，不證明市場容量。EUR／GBP／AUD／NZD成本為USD，USD/SGD成本為SGD，不直接相加。1／2／3倍價差分開，負點數不等於負成本，零價差保留。融資、roll、資本、抵押、額外避險及費用不計入本輪估算，相當於估算式設0，不是實際已核實為0。

按既有165組指定日期／幣別／期限，前推1／3／5／10個聯合銀行日，以當日同tenor價差作出場成本代理，沒有拿新tenor遠匯價格當作原合約平倉價。模型出場spot日期已達原far時，標記需roll或另訂日期；額外交易價差仍排除。出場價差是事後成本預算，不能當進場已知資訊。這些抽樣不是策略進出場，也不是獨立交易樣本。

## 實際輸出

檢查660組日期／持有期，540組有有效進出場報價；三種價差情境共1,620筆，彙整60組幣別／期限／持有期成本摘要。120組缺指定日進場或出場bid／ask，不補前值或mid，不用下一筆代替。明細保存四個原bid／ask、近遠端日期、模型出場spot日期、價差側成本與輸入雜湊。

`costs`指令保存`cost-assumption.json`；`report`更新原研究頁`#spread-costs`與核實頁，輸出`spread-costs.csv`、`spread-cost-summary.csv`及`spread-cost-gaps.csv`。來源回條與產物均在`.runtime`且已核對忽略規則，不提交原始行情。原始`report.json`的SHA256保持`74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`，原7項比較不改寫。

## 驗證

- 7項新增測試及相關回歸，共43項通過；涵蓋兩次半價差、不得重複扣費的基準算術、負點數／0、五幣別單位、本金及1／2／3倍情境、授權與缺值、非有限／倒掛資料、精確目標日與假日、出場spot日期越過原far、原頁同步及不提升獲利／因果判定。
- `./run.sh verify`最終退出0：190項前端、740項後端、lint、Python lint、typecheck、build及format通過。五個相關Python檔案Black檢查通過。未新增依賴；既有fontTools與大型bundle警告沒有使驗證失敗。
- 初次完整後端在沙箱內因本機HTTP bind及Chromium啟動權限失敗，沒有當作通過；在核准的測試環境重跑完整驗證成功。直接Python首次讀到舊runtime的匯入問題，改用`./run.sh python`同步後驗證。
- 獨立唯讀SQLite單次讀取原報價，以Decimal逐筆重算1,620筆成本，原報價／四個側別、報價幣別、到期旗標及原統計均核對通過。兩份HTML的區塊與四個資料連結、CSV筆數、來源副本及程式雜湊也通過。記錄於`spread-output-check.json`；未使用原估算函式自行證明其結果。
- 本機報告目視檢查仍受既有瀏覽器`file:`政策限制，本輪只有結構／連結核對，未宣稱完成新報告的視覺或響應式驗證。

判定為**verified with limitations**：價差成本估算已執行，缺實際費用不再阻擋此估算情境；目前候選只有basis係數，尚缺原合約mid毛損益，`spread_adjusted_estimated_pnl_quote`及`net_pnl`保持null。完整交易成立與因果解釋仍未成立；這不是已證明無利可圖。

```sh
./run.sh research:fx-verify costs
./run.sh research:fx-verify report
./run.sh python -m unittest tests.unit.backend.test_fx_swap_costs tests.unit.backend.test_fx_swap_execution tests.unit.backend.test_fx_swap_report_gates tests.unit.backend.test_fx_swap_nzd tests.unit.backend.test_fx_swap_verification tests.unit.backend.test_fx_swap_curves
./run.sh verify
```
