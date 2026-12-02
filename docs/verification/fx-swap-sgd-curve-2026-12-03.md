# SGD 1W 曲線補足與 MCB 回測核實（2026-12-03）

已補足 **1,673／1,673 個 SGD／USD 共同銀行日**的 Bloomberg SGD SORA 曲線推導 1W 利率，涵蓋 2020-01-02–2026-11-25。請求終點為 2026-11-26，該日是美國假日，故最後共同銀行日為 11/25。

SGD MCB 原規則已能執行模型回測，但**訓練兩個方向扣成本後均虧損，未通過正訓練收益門檻**。以下後段績效是固定較少虧損方向的診斷，不能稱為訓練選出的可交易策略。本輪沒有因此新增合格交易機會。

## 資料身分與範圍

| 項目 | 已取得證據／判定 |
| --- | --- |
| API 恢復 | 使用者重啟 BBComm 後，reference 與歷史日期覆寫請求成功 |
| `SDSOA1Z Curncy` | Bloomberg 明確回覆 Unknown/Invalid Security；只判定此候選無效，不推論全市場沒有 1W 報價 |
| `YCSW0527 Index` | 原生 reference 回應 `NAME=SGD OIS SORA`、`CRNCY=SGD`、類型 Yield Curve |
| 歷史日期 | 每日使用 `REFERENCE_DATE`，逐日以 1D 節點日期等於請求日＋1 驗證覆寫 |
| 覆蓋 | 1,673 日，缺日 0；保留短端 107,072 個節點，以及每個日期的完整壓縮原生回應 |
| Near／Far 配對 | 1,673 日均找到原生曲線同日期 DF，不需額外插值或外推 |
| 資料性質 | Bloomberg 目前版本的歷史曲線 analytics，**不是獨立 1W 可成交報價，也不是歷史 point-in-time 曲線存檔** |

Bloomberg 日網格的 DF 本身是曲線建模輸出。Near／Far 不需我們額外插值，並不代表兩個 DF 各自是直接成交的市場商品。`SDSOAA` 1M 報價與已實現的 SORA 複利平均均未被直接當成本輪的前瞻 1W 報價。

API 啟動及失敗回條在 `.runtime/logs/fx-sgd1w/`；正式原檔、身分證據與逐檔 SHA256 在 `history/identity.json`、`history/curves/*.json.gz`、`history/manifest.json`。原始授權資料不提交 Git。批次下載核對每個 response correlation 與請求日期，對暫時傳輸錯誤有限重試並保留 nonce／失敗回條；重試不移動日期，也不以前後日數值補缺。

## 1W 計算方法

對每個交易日 t，使用 FX swap 原 Near 與 Far：

```text
實際天數 d = Far − Near
r_SGD = [DF_SGD(t, Near) / DF_SGD(t, Far) − 1] × 365 / d
百分比利率 = r_SGD × 100
```

ACT/365F 是本研究的等效單利率口徑；使用 DF 比值計算，沒有把 ZERO RATE 欄位當成同起訖日利率，也沒有固定用 7、30 天代替實際日數。

例如交易日 2026-11-25，聯合日曆模型給 Near=11/30、Far=12/07，實際 7 天；Bloomberg DF 分別為 0.99977901、0.99946971，得到 **1.613634%** 的配對利率。日期仍是模型／既有 reference recalculation 優先，沒有升級為歷史交易確認。

`results/matched-rates.csv` 保存每日 Near／Far、DF、實際天數、推導利率與指示性 local funding basis，1,673 日均可估。Basis 的 USD 腿仍用同日短 OIS 平坦代理，故此處不是完整 USD-CSA 多曲線估值；basis bp 也不當成美元損益。

## 固定交易規則與訓練判定

沿用原有 SGD MCB 規則：14 個日曆日週期、2008-08-28 錨點，第一次進入維持期末兩日窗口時觸發；每組只容許一個未平部位，持有五個共同銀行日。這份 MCB 日曆仍為規則重建，未逐期核對歷史變更。

每筆 USD 100 萬名目額；研究資本 USD 1,000 萬。只用 2020–2023 的相同 103 個完整進場事件比較兩方向。兩方向 mid 毛損益相反、合計淨損益不為正的方向／成本檢查通過。

| 訓練方向 | 近端 | 遠端 | 交易數 | 累計毛損益 USD | 價差拖累 USD | 累計淨損益 USD | 每筆平均淨損益 USD |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| +1 | 收 USD／付 SGD | 付 USD／收 SGD | 103 | 854.41 | 2422.90 | -1568.49 | -15.23 |
| -1 | 收 SGD／付 USD | 付 SGD／收 USD | 103 | -854.41 | 2422.91 | -3277.33 | -31.82 |

`direction=+1` 的基礎幣是 USD，因此近端收 USD、付 SGD；與 EUR/USD 等本幣在前的幣對不能用同一句「+1＝買本幣」解讀。

既有訓練 helper 的 `status=ready` 只表示資料完整、可比較方向。新結果另明列 `train_edge_positive=false`、`direction_role=diagnostic_only_no_positive_training_edge`、`model_opportunity_passed=false`。**遵守正訓練門檻的策略在此應停止，不應開倉。** 為了解後段穩定性，以下只診斷固定 +1 的反事實交易帳，沒有看完 2026 再改方向。

## 後段診斷結果

兩段獨立由研究資本起算；2024–2025 及 2026 資料以前已看過，均屬探索診斷。MDD 是負向百分比，Sharpe 是包含空倉日、零基準的日 NAV 252 年化值。

| 期間 | 交易數 | 毛損益 USD | 價差拖累 USD | 淨損益 USD | MDD % | Sharpe | FDR q |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2024–2025 | 52 | 1188.34 | 957.25 | 231.09 | -0.003734 | 0.338 | 0.714 |
| 2026 至 11/26 | 22 | 189.40 | 204.97 | -15.57 | -0.002246 | -0.080 | 1.000 |

2024–2025 的毛利尚能覆蓋基準價差，但 2026 的價差已超過毛利；訓練期亦未覆蓋成本。因此後段單一期間正利不能修復訓練門檻失敗。未把多情境重複模擬算成更多獨立事件；後段基準共 74 筆，與含訓練／壓力的 872 筆模型紀錄分開。

在 stub basis 不變時，價差敏感度如下：

| 價差倍數 | 2024–2025 淨損益 USD | 2026 淨損益 USD |
| --- | ---: | ---: |
| 1 | 231.09 | -15.57 |
| 2 | -726.16 | -220.53 |
| 3 | -1683.41 | -425.50 |

另外保留原預定 cash→spot stub basis 0／±25bp，合計 18 個後段成本情境；沒有全部維持正收益。Stub 敏感度只作用在短現金段，沒有把它說成完整曲線平移。

交易帳仍沿用兩幣融資現金帳、原 Far 的同日期退出及必要時續作；價差已在交易現金流內，未重複扣費。為維持舊研究方法可比較，SGD 配對 1W 曲線利率在帳內仍作平坦短端融資／折現代理，**尚非所有剩餘現金流逐一套完整 CSA 曲線重估**。Spot 額外價差、手續費、IM、真實 CSA 及內部資本計價仍未完整核實。

## 統計與原研究的關係

原七組規則的交易與 NAV 不修改，讀取原雜湊核對後的每日帳，再加入 SGD，重做共同日期、20 日期區塊、999 次固定 seed 的聯合 bootstrap。每期間八組基準加兩組 EUR 配對增益，共 **20 個檢定**統一做 BH FDR。共同日期為 2024–2025 的 457 日、2026 的 205 日；不把幣別假日或缺價填成零。

SGD 的日均診斷損益 95% 區間兩段均含零，FDR q 分別為 0.714、1.000。原報告的 18 檢定 FDR 表保留原樣；新 20 檢定表獨立存於 `joint-bootstrap.csv`，沒有把新舊 q 值混接。增加 SGD 後共同日期集合不同，其他規則的 q 亦可能改變，但它們原本的交易損益沒有改寫。

| 核實層級 | 本輪狀態 |
| --- | --- |
| SGD 1W 曲線模型資料 | 身分、1673 日覆蓋、歷史日期覆寫、Near／Far DF 及計算通過 |
| 獨立 1W 可成交報價／歷史 PIT／完整 CSA | 尚未核實；曲線 analytics 不升級為上述證據 |
| 扣成本交易成立 | 未通過：兩方向訓練淨收益皆負，後段亦未通過全部統計及成本壓力 |
| MCB 因果解釋 | 未通過：日曆仍需核實，亦未識別真正準備金需求、票券與其他操作的個別因果影響 |

## 重現與輸出

```sh
./run.sh python -m scripts.research.capture_sgd_curve
./run.sh python -m scripts.research.backtest_sgd_mcb
./run.sh python -m scripts.research.audit_sgd_mcb
./run.sh python -m unittest tests.unit.backend.test_fx_swap_sgd_curve tests.unit.backend.test_bloomberg_bridge tests.unit.backend.test_fx_swap_curves tests.unit.backend.test_fx_swap_backtest -v
./run.sh verify
```

擷取命令會核實現有快取，僅下載缺少的日期；傳輸最多三次有限重試，日期錯位或無效曲線資料直接拒絕。原生 response 雜湊不符時不把快取重新標成正確。所有資料留在 `.runtime/logs/fx-sgd1w/`：

- `history/`：曲線身分、逐日原生回應、短端節點及 manifest。
- `results/matched-rates.csv`：日期配對 1W 利率及指示性 basis。
- `results/summary.csv`、`trades.csv`、`daily.csv`、`monthly.csv`：訓練兩方向及後段固定情境的模型績效。
- `results/contracts.csv`、`ledger.csv`、`gaps.csv`、`skipped.csv`：原近遠端合約、現金帳、缺口與事前略過原因。
- `results/joint-bootstrap.csv`、`results.json`：20 檢定及完整假設、來源／程式雜湊。

原 `report.json`、原逐筆回測及原因子 11 份 CSV 均未修改，新結果另存。舊 Dashboard 仍是舊快照，最新 SGD 結果以本報告及以上明細為準。

## 驗證證據

兩次新回測的 **10 份 CSV 雜湊完全一致**，訓練、摘要、檢定、覆蓋及輸入／程式雜湊亦一致。獨立稽核通過：1673 日由原生 DF 重算配對利率、872 筆毛利／價差／淨利、8267 日 NAV 差額、411 個月度末 NAV 差額、全部 20 個帳的 MDD／Sharpe，以及 20 個 BH FDR 值。壓力情境進出場日期一致，價差增加沒有改善淨利；負訓練門檻確實阻擋交易資格。

新增 14 項自動測試（曲線 13、bridge 1），涵蓋身分、日期錯位、負利率、實際日數、外推阻擋、舊 1M 不回退、vendor 日期優先、USD/SGD 收付、快取竄改、有限重試與不補值。針對性測試 **57／57** 通過。另在暫存副本注入錯誤：檔案雜湊竄改、1W 利率單位放大 100 倍（並重新計算檔案雜湊）、把負訓練結果改標為交易資格通過；三者均被獨立稽核拒絕，原輸出不變，回條為 `fault-injection.json`。

2026-12-03 完整 `./run.sh verify` 通過（exit 0）：前端 **196／196**、後端 **839／839**、lint、TypeScript、格式及正式建置通過。新增獨立稽核程式另做 lint／Black 與實際資料執行檢查。既有 chunk 過大提示仍在，未阻擋建置。

前輪共識 PDF API 曾逾時，已記在前報告；本輪回歸通過，但未修改該路徑，不能據此聲稱其效能問題已修復。SGD 本輪結論為 **verified with limitations**：曲線模型與帳務通過，交易資格、實際可成交、PIT、CSA 及因果仍有上述限制。
