# FX Swap 五幣對流動性：2026-11-21

## 範圍

依使用者確認的「A＋B」呈現方案，把《FX Swap 流動性研究｜五大美元貨幣對整合報告》（2026-11-10，研究用途、非即時可成交報價）放進工作台。

- **A 行情面**：「商品反應 → FX Swap 市場」新增 AUD/USD、NZD/USD、USD/SGD 的 1W、1M、3M、6M、1Y Bloomberg 遠期點（`AUD|NZD|SGD{1W,1M,3M,6M,12M} Curncy`、`PX_LAST`、FWD_SCALE 4），FX Swap 商品由 15 增為 30，每日異常掃描與回測目錄同步增加 15 個。工作台沒有澳洲、紐西蘭、新加坡市場資料庫，三個幣對與 USD/JPY 一樣歸在美國，透過幣對選單篩選；來源線索國家分別為 US＋AU、US＋NZ、US＋SG，每日異常的市場辨識新增新加坡詞彙。
- **A 研究卡**：FX Swap 表格旁新增「研究重點 · Desk 判讀」，引用報告原句與頁碼；USD/JPY 不在研究範圍內，不顯示。USD/SGD 另外提示「本幣在後、反向解讀 points」。寬螢幕卡片在表格右側，較窄畫面移到表格上方，以免擠壓 3M 欄。
- **B 研究頁**：側欄新增「FX Swap 流動性」，分為五幣對總覽、CIP 定價試算、Local Funding Basis、Turn Premium、每日監控與情境診斷、晨會摘要模板。從 A 的研究卡可直接跳到同幣對。

## 計算契約

- CIP 採報告的單利近似：USD 腿 ACT/360，EUR 腿 ACT/360，GBP／AUD／NZD／SGD 腿 ACT/365F，1 pip = 0.0001；本幣在前時 F = S × USD 因子／本幣因子，USD/SGD 則為 S × SGD 因子／USD 因子。五組 90 天教學案例的基準、USD +20bp、Local +20bp 共 15 個數字都與報告 p.9 一致（容差 0.006 pip）。
- Local Funding Basis = FX-implied 本幣融資利率 − 本幣 OIS（報告自訂指標，不是 CCS basis 報價）。報價 points 預設帶入所選幣對與天期的最新 Bloomberg 遠期點，並依 FWD_SCALE 換算成 pips、消除二進位誤差；EUR/USD、GBP/USD 的 Spot 帶入工作台匯市行情。短天期 OIS 尚未擷取，預設為報告教學假設，畫面明示須以當日曲線覆寫。
- Turn Premium 將報告 p.9 的例示年化 premium 換算成該區間的絕對 pips（USD 腿 ACT/360），USD/SGD 為負號。
- 研究文字只取報告原句，沒有加入額外建議。每日監控的勾選只保存在瀏覽器、每天重新開始，逐筆 RFQ 欄位只列出報告建議。

## 驗證

- 新增 `tests/unit/frontend/test_fx_liquidity.ts` 共 9 個案例：CIP 重現報告案例、USD/SGD 反向、Basis 在公允點數為零且方向正確、Turn 換算、FWD_SCALE 換算、研究資料完整、研究頁／研究卡／FX 表格渲染。`test:frontend` 174 個測試全數通過。
- 後端新增三幣對 ticker／市場／尺度案例及新加坡來源線索案例，並把 FX 目錄、註冊、回測、每日掃描的數量由 15 更新為 30。完整 `test:backend` 跑 636 個測試，只有新加坡案例因範例句缺研究因素詞而失敗；修正範例句後，FX、每日異常、回測相關 52 個測試通過。
- lint、typecheck、build 通過；本次檔案的 oxfmt、ruff、black 檢查通過。
- 新增瀏覽器流程 `tests.e2e.test_fx_liquidity_browser`，並加入 `tests/run_browser_tests.py`：30 列 FX Swap、研究卡隨幣對切換、USD/JPY 不顯示研究卡、AUD/USD 3M 合成行情 −7.05 點與 +1.45 點日變動、跳到研究頁、CIP 五組一致、Basis 預填 −7.05 且教學 OIS 下為 +0.0 bp、改為 −12.05 後 +31.6 bp、1M 無行情提示、情境依幣對篩選、晨會模板、390px 無橫向溢出、無頁面錯誤，全部通過。既有 `tests.e2e.test_product_reactions_browser` 更新為 30 列後亦通過。
- 工作目錄另有其他尚未提交的爬蟲／研報改動，完整 `./run.sh verify` 的 Python lint 與 format 檢查因那些檔案中止；這些錯誤不在本次檔案範圍內，未一併處理或提交。

## 尚未完成

- Bloomberg 目前未連線（Parallels 檢查中），三個新幣對的 ticker 與 FWD_SCALE 尚未用實際 ReferenceDataRequest 核對，也還沒有歷史行情。連線後在「商品反應 → FX Swap 市場」按「更新 FX Swap 行情」即可補齊；若 USD/SGD 的 FWD_SCALE 不是 4，需調整商品定義。
- 正式服務未重新啟動，新商品須在重啟後才會出現在 8765。
- 證據與截圖位於本機 `.runtime/logs/fx-liquidity-*` 及 `.runtime/workspace/docs/qa/fx-liquidity/`，均由既有 `.gitignore` 排除。
