# 五幣別月底觸發成因檢查：2026-11-30

本輪完成可用資料的分組、時序與條件關聯檢查。EUR普通月底效果不只集中在季／年底；GBP反轉約在2023年接近零、2024起轉負；AUD／NZD／SGD尚未形成可靠的發債／央行操作成因證據。SGD合格1W曲線仍因傳輸失敗而未補齊。

此處所有bp均為**rolling-1W local funding basis未來變化的條件係數**，不是當期turn premium水準、原合約PnL或因果衝擊。SGD敏感度另用1M，絕不冒充1W。高持有日數亦可能涵蓋turn離開rolling tenor的機械變化。

## 方法與原研究的界線

獨立程式 `scripts/research/analyze_fx_swap_triggers.py` 讀取原panel、已保存官方事件及新取得BoE利率。主分析為1W、1／3／5／10共同銀行營業日；精確目標日缺行情即剔除，不取下一報價代替。共同控制包括本幣／USD OIS變動、DXY報酬、VIX及上一可得SOFR−EFFR；HAC至少10個日期，並擴展至實際重疊期。

本輪334個可估計的新係數／直接對比共同做BH FDR，與原研究的q值分開。年度／半年及事件lead／lag皆屬事後診斷，不稱乾淨樣本外，也未找出精確結構轉折日。事件支持原則至少8群集；半年普通月底約4次、2026年度普通月底7次，保留支持不足標記。月度D10另報80／79個月觀察，以月度HAC處理，不套日曆事件群集數。

原 `report.json` SHA256仍為 `74f05f67e9b3564e85dc9ef852fc3842210867a999b1803e396c42321e093a28`。原交易策略、backtest.json、九份交易CSV、金融引擎均未改；新結果不回填原統計、不升級成交／CSA／因果判定。

## EUR：普通月底、季底、年底分開

以互斥組別 `none / ordinary / quarter_ex_year / year_end` 估計，不能把季底與年底重複計入普通月底。採四幣別pool、幣別截距及幣別×組別，保留跨幣別同日共變異。下表係數均相對非turn，主列h5：

| 類型 | 2020–2023效果bp | 群集 | 2024起效果bp | 群集 |
| --- | ---: | ---: | ---: | ---: |
| 普通月底，排除季底 | +5.98 | 32 | +7.08 | 23 |
| 季底，排除年底 | +24.00 | 12 | +5.49 | 9 |
| 年底 | +159.80 | 3 | +43.85 | 2 |

普通月底前段95% CI [2.32,9.65]、q=0.00514；後段[5.07,9.09]、q約8.04e−10。**普通月底本身有同向關聯，不是只有報表日才有。**

直接檢驗「非年底季底−普通月底」：前段+18.02bp，q約1.72e−5；後段−1.59bp，95% CI [−4.24,+1.07]，q=0.369。近期沒有證據顯示季底較普通月底更強。年底群集僅3／2，不能因大係數或小p值宣稱穩定性；2026年年底尚未發生。

ECB的銀行報表日與美元中介機制支持季底假說，但不能作每個普通月底的因果解釋。[ECB 2024研究](https://www.ecb.europa.eu/press/financial-stability-publications/fsr/focus/2024/html/ecb.fsrbox202411_04~9a4d04b582.en.html)

## GBP：反轉時期、SONIA及壓力事件

每年獨立估計，控制季底／年底後的普通月底h5係數：

| 年份 | 效果bp | 普通月底群集 |
| --- | ---: | ---: |
| 2020 | +8.17 | 8 |
| 2021 | +4.32 | 8 |
| 2022 | +6.59 | 8 |
| 2023 | +0.09 | 8 |
| 2024 | −4.13 | 8 |
| 2025 | −11.37 | 8 |
| 2026截至11月 | −3.23 | 7，支持不足 |

2023接近零，2024起轉負，不能指稱某個精確交易日發生斷點。以2024為原研究切分，讓季底／年底斜率也能跨段改變，直接檢驗普通月底前後差：

| 規格 | 後段−前段bp | 結論 |
| --- | ---: | --- |
| 基準 | −10.93，CI [−15.12,−6.74]，q約4.36e−6 | 反轉差異成立 |
| 排除回應窗與2022/9/1–10/31重疊者 | −10.90 | 非只由該LDI壓力窗造成 |
| 排除回應窗與2020年3月重疊者 | −10.46 | 非只由2020年3月壓力窗造成 |
| 加入保守可得SONIA−Bank Rate | −10.94 | 此利率差控制未消除反轉 |

官方SONIA `IUDSOIA` 取得1,744筆（2020/1/2–2026/11/25），Bank Rate `IUDBEDR` 1,745筆至11/26。公開資料庫比授權首發更晚，分析採effective date後3個London銀行日作保守可得日代理，非已驗證歷史發布時刻。SONIA fixing不是1W OIS，也不是GC repo。[BoE定義及發布說明](https://www.bankofengland.co.uk/statistics/details/further-details-about-wholesale-interbank-sterling-market-data/)

APF交割現金流控制另限同一可用窗2022/11/1–2026/9/17：不加／加入APF現金控制的反轉差分別−7.136／−7.155bp，幾乎不變。不能拿此較短樣本直接和全樣本−10.93比較而歸因QT。

仍缺GBP GC repo及LDI實際保證金／避險流。美國TGCR不冒充GBP repo；APF售債本金亦不等於repo利率或全系統準備金。排除壓力窗不等於估計LDI因果效果。[BoE介入公告](https://www.bankofengland.co.uk/news/2022/september/bank-of-england-announces-gilt-market-operation)

## AUD：發債是否與月底重合

使用既有部分存續Kangaroo宇宙、發債日收盤已知假設，以首次交割日作issue proxy，嚴格下一個可用共同銀行報價日對齊。231筆二元事件合併為230個可配對日，其中49日在1W跨月底窗口，約21.3%；所有可估計日落在同窗口的比例約22.4%。**未見發債事件明顯集中月底的描述性現象。**這個分母是1W跨月窗口，不是「最後五個報價日」；不混用不同定義的重合數。

H5同模型估計發債事件、事件前／後5銀行日及發債×turn：

| 項目 | 效果bp | FDR q |
| --- | ---: | ---: |
| 已可得發債事件 | +1.12，CI [−0.57,+2.81] | 0.310 |
| 發債×月底交互作用 | −0.85，CI [−4.11,+2.41] | 0.734 |

Lead／lag亦未提供h5顯著證據。名單仍有存續偏誤，沒有逐次tranche金額、實際換匯方向、避險比例或Super交易時刻，因此不能判斷是發債換匯造成月底效應，也不能由二元事件重建有方向的FX流。

[RBA說明銀行海外借款與Kangaroo對手流](https://www.rba.gov.au/speeches/2018/sp-ag-2018-12-10.html)、[Super基金避險機制](https://www.rba.gov.au/speeches/2025/sp-ag-2025-04-29.html)僅支持市場機制存在，不是本樣本的逐筆避險證據。

## NZD：有方向現金流、發布延遲與內生性

分開三類：SRF repo本金交割／到期、SRF保守可得後的排程現金，以及D10月度淨FX與basis swaps會計值。SRF不是FX swap，D12雙向總額未轉作淨注入。

本輪直接重讀D12原檔辨認明示零與17筆allocation缺值；未知腿會遮蔽整個同日淨額，已知／未知日期都先投影至獨立quote日曆，再遮蔽當日、lag5及lead5三個讀取點。無覆蓋日期不填零。發布後分析用 `max(cash date, conservative available date)`，不把兩個不同交割日的腿放在同一公告日抵銷。

主列h5、正值代表每NZD10億元代理淨流入的basis變化關聯：

| 規格 | 效果bp | FDR q | 判讀 |
| --- | ---: | ---: | --- |
| SRF有方向交割日，回溯診斷 | +2.35 | 0.401 | 未通過 |
| SRF保守可得後排程 | +1.88 | 0.673 | 未通過；turn交互作用僅3群集 |
| D10保守發布代理日 | −0.46 | 0.477 | 未通過 |
| D10發布代理後5日的延遲項 | +1.04 | 0.0516 | 接近門檻，但未通過；前後分段q亦未通過 |
| D10同月會計值對月平均basis變化 | +0.75 | 0.200 | 回溯月度關聯未通過 |
| 同上，排除跨來源待查月份 | +0.84 | 0.130 | 未通過 |

同模型納入future5流量作預期／反應渠道診斷，h5沒有穩健證據；這不能證明央行沒有回應市場，也不能解決未觀測政府收支、其他工具及內生性。D10月度有向值不拆成每日新交易；即使發布後有關聯，也不等於交割日因果效果。[RBNZ工具](https://www.rbnz.govt.nz/financial-markets/domestic-markets/our-monetary-policy-implementation-framework/key-facilities)、[D10定義](https://www.rbnz.govt.nz/statistics/series/reserve-bank/influences-on-settlement-cash)

## SGD：1W缺口及分開的票券／MCB／假日敏感度

本輪實測候選 `SDSOA1Z`、`SDSO1Z` reference與no-fill history，均在Bloomberg／Parallels傳輸階段失敗；不能因此判定代碼無效或資料不存在。沒有取得合格1W OIS，故**主要1W檢查仍未完成**。SORA overnight fixing、已實現複利平均與1M節點均不充作前瞻1W曲線。

MAS官方文件中找到2008/8/28–9/10維持期起點；按14日規則推導後，假設沒有未記載phase reset，另做+7日錯相敏感度。這是規則日曆，不是已逐期核實的歷史archive。最後兩天為週二／週三，模型另控制weekday，以免把一般星期效果當準備金效果；兩相位在weekday控制下互為對照，並非獨立重現。假日不任意搬動準備金期末。[2022修訂含歷史過渡條款](https://www.mas.gov.sg/-/media/mas/notices/mas-notice-758amendment24062022.pdf)、[2026規則](https://www.mas.gov.sg/-/media/mas/notices/mas-notice-758_amendment-docs-9-june-26.pdf)

僅用既有1M basis作限定敏感度，分別加入MAS bills同日先淨額後對齊的現金代理、MCB末兩日、SG及US非週末假日數，並控制實際合約天數、月底最後5曆日、weekday及共同市場因素：

| 1M敏感度，h5 | 效果bp | FDR q |
| --- | ---: | ---: |
| MAS bills淨現金代理，每SGD10億元 | +0.22 | 0.438 |
| MCB末兩日 | +0.42 | 0.698 |
| 合約期間多一個SG非週末假日 | −0.05 | 0.933 |
| 合約期間多一個US非週末假日 | +0.16 | 0.850 |

均未通過。這不排除短到隔夜的效果；1M合約本來每日跨月，不能利用1M的常數`month_turn`識別月底效應，也不能把票券本金當MAS全部淨操作。

## 跨反應期與孤立顯著結果

| 檢查 | h1 | h3 | h5 | h10 |
| --- | ---: | ---: | ---: | ---: |
| EUR後段普通月底效果bp | +1.32 | +4.20 | +7.08 | +6.80 |
| GBP後段−前段普通月底差bp | −2.45 | −7.84 | −10.93 | −10.07 |
| AUD發債×turn效果bp | −1.11 | +0.29 | −0.85 | −0.48 |
| SGD 1M MCB末兩日效果bp | −0.12 | +0.35 | +0.42 | +0.29 |

EUR及GBP上述四個反應期皆通過本輪FDR，AUD交互項及SGD MCB皆未通過。反應期互相重疊，不是四份獨立重現證據。

不能把NZD說成「完全沒有任何顯著結果」：334項family中，SRF公布代理h3的lag5項為−8.61bp、q=0.0138；D10前段h10的lag5項為+2.03bp、q=0.0150。但前者是11群集的延後可得repo代理，後者只在前段出現，沒有跨反應期／前後段穩定支持，均非FX當日淨操作的外生訊號。主列h5的D10延後項q=0.0516，亦沒有被宣稱通過。這些保留為後續待獨立重現線索，未改成進場策略或因果結論。

## 重現、證據及驗證

```sh
./run.sh python -m scripts.research.analyze_fx_swap_triggers
./run.sh python -m unittest tests.unit.backend.test_fx_swap_triggers
./run.sh verify
```

本機新結果：`.runtime/logs/fx-trigger-analysis/trigger-analysis.json`，包含334係數／直接對比、1／3／5／10日、FDR、支持群集、事件重合、SHA256與限制；原檔及新資料均保留忽略區。

BoE原CSV與取得回條位於同路徑 `evidence/`；CSV SHA256 `74e3986153407035cb34567879e8504d44c4e679c0aa16d49aebd3d85aec98f0`。SGD補取、MCB核實與SRF缺值回條位於 `.runtime/tmp/fx-cause-audit/`。原資料、研究輸入、解析依賴應與結果JSON雜湊一起保存；目前版本仍屬下載當下的vintage，不能冒稱point-in-time資料庫。

新增10項邊界測試涵蓋互斥bucket、精確horizon、固定事件日、禁止樣本前事件搬移、signed netting、SRF分腿時序、假日後未知日遮蔽、MCB／weekday／假日、SONIA保守可得與缺秩拒絕。EUR／GBP h5係數另由獨立計算核對，誤差小於1e−8。完整測試與最終回條記錄於 `.runtime/logs/fx-trigger-analysis/`。

`./run.sh verify` exit 0：196項前端、802項後端，以及lint、Python lint、型別、建置與格式檢查全部通過。最後僅補來源依賴雜湊／套件版本後，另重跑實際分析、10項新測試與Python lint，皆通過。圖表與交易介面未修改，本輪沒有另聲稱新增瀏覽器驗收。建置仍有既有大型bundle提示。

目前判定：**資料及算術檢查完成但有限制；因果及扣成本交易結論未升級。**唯一明確未補成的主資料門檻是SGD合格1W曲線；GBP GC repo、AUD實際避險流、NZD逐日FX淨交割與歷史發布時刻仍限制各自成因歸因。
