// Verbatim excerpts from the internal research note
// "FX_Swap_Liquidity_5_Pairs_EUR_GBP_AUD_NZD_SGD_2026-11-10" (研究用途｜非即時可成交報價).
// Every sentence below is copied from the report; page references follow the PDF.
// Numeric cases are the report's own 90D teaching assumptions, not market quotes.

export const researchSource = {
  title: 'FX Swap 流動性研究｜五大美元貨幣對整合報告',
  file: 'FX_Swap_Liquidity_5_Pairs_EUR_GBP_AUD_NZD_SGD_2026-11-10.pdf',
  date: '2026-11-10',
  notice:
    '本報告僅供研究與交易風險管理，非報價、持倉建議或投資建議。資料時間點至 2026 年 11 月 10 日，不等於即時報價。',
} as const;

export const tradingPrinciple =
  'Points 變動 ≠ Funding stress；Basis 變動 ≠ 可成交深度惡化。先扣 OIS 利差、再找資金／避險 flow、最後看 bid-ask 與 executable size。';

export type ResearchPair = {
  pair: string;
  local: string;
  /** Local currency is the base (front) of the quote. USD/SGD is the exception. */
  localFront: boolean;
  /** Day-count denominator used by the report for the local leg. */
  localDayCount: 360 | 365;
  page: string;
  base: string;
  priority: string;
  overnight: string;
  cash: string;
  flow: string;
  p1: string;
  p2: string;
  pitfall: string;
  desk: string;
  study: string;
  factors: string[];
  calendar: [string, string, string];
  /** p.9 teaching case: spot, USD rate %, local rate %, and reported points. */
  example: {
    spot: number;
    usd: number;
    local: number;
    points: [number, number, number];
  };
};

export const researchPairs: ResearchPair[] = [
  {
    pair: 'EUR/USD',
    local: 'EUR',
    localFront: true,
    localDayCount: 360,
    page: 'p.4',
    base: '€STR、EUR Repo、ECB／歐洲銀行與 USD 資金供需',
    priority: '1W–3M basis、USD Repo、年末 turn',
    overnight: '€STR',
    cash: 'EUR GC Repo、€STR–DFR、Euribor–OIS',
    flow: '歐洲機構美元資產避險；銀行融資',
    p1: '€STR–DFR、EUR Repo',
    p2: 'ECB 操作、美元 Repo、1W–3M basis',
    pitfall: '把 Fed/ECB 利差變動當 USD shortage',
    desk: '若 points 上升但 SOFR–€STR OIS 利差幾乎不變，先檢查 USD implied premium 與 EUR local basis；只有在 bid-ask 擴大、dealer size 下降或 RFQ fill 轉差時，才把它視作成交流動性惡化。',
    study:
      '3M basis vs USD Repo；year-end broken date premium；機構 USD hedge rolls',
    factors: [
      'USD funding',
      'Fed / ECB 政策利差',
      'FX basis',
      'Dealer balance sheet',
      'Quarter / year-end',
      'EUR / USD 現金供給',
      '機構避險',
      'Market hours',
    ],
    calendar: [
      'Eurozone TARGET / quarter-end',
      'EUR + US 假日；London / NY',
      '歐洲銀行 balance sheet、year-end USD turn',
    ],
    example: { spot: 1.1, usd: 4, local: 2, points: [54.73, 60.2, 49.23] },
  },
  {
    pair: 'GBP/USD',
    local: 'GBP',
    localFront: true,
    localDayCount: 365,
    page: 'p.5',
    base: 'SONIA、Gilt Repo、BoE、退休基金／LDI',
    priority: 'GBP GC–SONIA、GBP FX-implied funding',
    overnight: 'SONIA',
    cash: 'GBP GC Repo–SONIA、BoE liquidity',
    flow: 'Pension / LDI、Gilt Repo 倉位',
    p1: 'GBP GC Repo–SONIA',
    p2: 'BoE STR / ILTR、Gilt、LDI',
    pitfall: '假設 GBP repo ↑ 必令 points 單向移動',
    desk: '同時觀察 GBP GC Repo–SONIA、GBP/USD FX-implied USD funding–SOFR、dealer bid/ask。若只有 Repo stress，可能屬局部抵押融資問題；若 FX basis 和成交深度同步惡化，應更謹慎估算 rollover cost。',
    study:
      'GBP GC–SONIA vs FX-implied GBP / USD；Gilt Repo、BoE operations、LDI shocks',
    factors: [
      'GBP funding',
      'USD funding',
      'BoE / Fed',
      'Gilt Repo',
      'Dealer balance sheet',
      'Quarter / year-end',
      'Pension / LDI',
      'Settlement / hours',
    ],
    calendar: [
      'UK 月季底；Gilt 發行日',
      'UK + US 假日；London / NY',
      'GBP repo / LDI cash 與 dealer capacity',
    ],
    example: { spot: 1.3, usd: 4, local: 3, points: [33.59, 40.04, 27.21] },
  },
  {
    pair: 'AUD/USD',
    local: 'AUD',
    localFront: true,
    localDayCount: 365,
    page: 'p.6',
    base: 'AONIA、BBSW、ES balances；Bank CCS / Super / Kangaroo',
    priority: 'BBSW–AONIA、AUD basis curve / carry',
    overnight: 'AONIA',
    cash: '3M BBSW–AONIA OIS、ES balances',
    flow: 'Offshore USD issuance、Kangaroo、Super',
    p1: 'BBSW–AONIA OIS、ES',
    p2: 'Offshore/Kangaroo、Super、carry',
    pitfall: '把 AUD basis 異動都解讀成 USD 缺錢',
    desk: 'AUD FX-implied funding–AONIA OIS + 3M BBSW–AONIA OIS + 3M–1M basis slope；basis 異動時先檢查 Offshore / Kangaroo issuance、Super rolls、carry unwinding，再看 USD Repo 與 dealer depth。',
    study:
      '1M–3M basis curve carry/roll；Offshore + Kangaroo 供需；Super hedge rolls',
    factors: [
      'Bank offshore bonds',
      'Kangaroo bonds',
      'AUD cash / ES',
      'Bank term funding',
      'USD funding',
      'Super funds',
      'Basis carry trades',
      'Year-end / AU FY',
      'Execution',
    ],
    calendar: [
      '澳洲 6/30 財政年度末',
      'AU + US 假日；Sydney / Asia',
      'ES balances、super rolls、basis carry',
    ],
    example: { spot: 0.65, usd: 4, local: 4.5, points: [-7.05, -3.83, -10.21] },
  },
  {
    pair: 'NZD/USD',
    local: 'NZD',
    localFront: true,
    localDayCount: 365,
    page: 'p.7',
    base: 'RBNZ settlement cash、OCR / NZONIA、BKBM',
    priority: 'NZD FX-implied OCR、RBNZ FX Swap 操作',
    overnight: 'OCR / NZONIA',
    cash: 'BKBM–OIS、settlement cash',
    flow: 'RBNZ swaps、銀行離岸融資、出口',
    p1: 'Settlement cash、NZONIA',
    p2: 'RBNZ swap、BKBM、export rolls',
    pitfall: '把 OCR path 與 swap funding 混在一起',
    desk: '先看 RBNZ settlement cash + NZD FX-implied OCR / NZONIA premium；再核對 BKBM–OIS、央行 swaps、offshore issuance 與 dealer 跨日可成交 size。',
    study:
      'RBNZ settlement cash shock vs NZD implied OCR / NZONIA；bank offshore issuance',
    factors: [
      'RBNZ FX swaps',
      'Settlement cash',
      'OCR / NZONIA',
      'BKBM',
      'Offshore funding',
      'Exporter flows',
      'Dealer depth',
      'Calendar',
    ],
    calendar: [
      '紐西蘭 3/31 財政年度末',
      'NZ + US 假日；NZ / London',
      'RBNZ cash operations、較薄的 broken dates',
    ],
    example: { spot: 0.6, usd: 4, local: 3, points: [15.5, 18.48, 12.56] },
  },
  {
    pair: 'USD/SGD',
    local: 'SGD',
    localFront: false,
    localDayCount: 365,
    page: 'p.8',
    base: 'SORA、MAS 匯率政策及 Money Market Operations',
    priority: 'SORA–SOFR、MAS 操作、反向 points',
    overnight: 'SORA',
    cash: 'SORA OIS、SGD repo、SGS / MAS bills',
    flow: 'MAS money-market ops、區域銀行資金',
    p1: 'SORA、MAS ops、SGD repo',
    p2: 'SGS、Regional flows、USD Repo',
    pitfall: '把 USD/SGD 當 SGD/USD 讀 points',
    desk: '以 USD/SGD OIS-implied points + FX-implied SGD funding–SORA OIS 作核心；同步檢查 MAS money-market ops、SGS supply、SGD repo、dealer depth。SGD 變貴 → USD/SGD points 上行；USD 變貴 → points 下行。',
    study:
      'SORA–SOFR fair points vs quoted points；MAS money market ops vs SGD Repo',
    factors: [
      'MAS S$NEER',
      'MAS FX swaps',
      'SORA / OIS',
      'SGS / MAS Bills',
      'SOFR / USD funding',
      'Regional banks / corporates',
      'SGD regulations',
      'Local hours / turns',
    ],
    calendar: [
      'SGS auctions / MAS ops',
      'SG + US 假日；Singapore / NY',
      '支付 cut-off、SGD local cash、反向 points',
    ],
    example: { spot: 1.3, usd: 4, local: 2, points: [-65.24, -71.64, -58.89] },
  },
];

export const researchPairFor = (pair: string | undefined) =>
  researchPairs.find((item) => item.pair === pair);

export const researchFlow = [
  [
    '第一層',
    '比對 USD SOFR OIS 與本幣 OIS，同日期換算理論 forward points，排除政策利率預期變動。',
    'cip',
  ],
  [
    '第二層',
    '計算 FX-implied 本幣 funding − 本幣 OIS（本報告自訂的 Local Funding Basis），觀察 1W、1M、3M 和 turn 期限結構。',
    'basis',
  ],
  [
    '第三層',
    '核對 USD / 本幣 repo、銀行融資利差、央行公開市場操作及機構／企業避險流量。',
    'monitor',
  ],
  [
    '第四層',
    '檢查 dealer 可成交 Bid/Ask、RFQ size、成交率、信用額度與 settlement cut-off。',
    'monitor',
  ],
] as const;

export const pricingFormula =
  'F = S × [1 + r_quote × t_quote] / [1 + r_base × t_base]；Swap Points = F − S。';
export const pricingSensitivity =
  '敏感度：四組「本幣/USD」pair，在 USD premium 上升時 points 上升、本幣 premium 上升時 points 下降；USD/SGD 剛好反向。在判斷 funding 壓力前，先把當日 OIS curve 的自然變化扣除。';
export const basisDefinition =
  'Local Funding Basis = FX-implied local funding rate − local OIS rate。此為報告用於比較的自訂監控指標，而非 Bloomberg/LSEG CCS basis 的標準報價；正值代表 FX Swap 取得本幣資金較本幣 OIS 昂貴。';
export const basisFormulaFront =
  '本幣在前（EUR / GBP / AUD / NZD）  1 + r_local,FX × t_local = (S / F) × (1 + r_USD × t_USD)';
export const basisFormulaBack =
  '本幣在後（USD/SGD）  1 + r_SGD,FX × t_SGD = (F / S) × (1 + r_USD × t_USD)';
export const sgdReading =
  '若 USD/SGD points 下行，要先看 USD rate 是否上升或 SGD rate 是否下降，不能直接斷言 SGD funding 緊縮。';

export const turnNote =
  '同樣的年化 premium，如果實際只有 1–4 天，絕對換匯點數仍受 spot、日數及 quote convention 限制。對 broken-date，應計算相鄰區間的 implied overnight funding，而非把整個 1M rate 平均看待。';
/** p.9 "例示期間" table: label, calendar days, annualised premium bp, reading. */
export const turnExamples: Array<[string, number, number, string]> = [
  ['12/28–12/29', 1, 8, '一般資金調度日'],
  ['12/29–12/30', 1, 12, '開始反映年底調整'],
  ['12/30–12/31', 1, 35, '接近報表日'],
  ['12/31–01/04', 4, 150, '跨年資金 premium'],
  ['01/04–01/05', 1, 15, '特殊日後回落'],
];

export const monitorItems = [
  [
    'P1',
    'ON / TN / 1W / 1M / 3M Swap Points',
    '短端資金 premium 或異常 turn？',
    'points',
  ],
  ['P1', 'SOFR OIS vs Local OIS', 'Points 是否僅因政策利差移動？', 'ois'],
  [
    'P1',
    'Local FX-implied funding − Local OIS',
    '本幣融資成本相對 OIS 的 premium？',
    'basis',
  ],
  [
    'P1',
    'Bid/Ask、Dealer Size、RFQ Hit/Fills',
    '是否真正缺乏 executable liquidity？',
    'rfq',
  ],
  ['P2', 'USD GC Repo、SOFR–IORB', '美元現金／抵押融資是否趨緊？', 'usdrepo'],
  [
    'P2',
    'Local Repo、Bank term spread',
    '本幣 cash、期限與信用溢價？',
    'localrepo',
  ],
  [
    'P2',
    'Broken-date、quarter/year-end turn',
    '是否集中在單一特殊結算日？',
    'turn',
  ],
  [
    'P3',
    'Bank issuance、Investor hedge、basis carry',
    '是否為單向 flow／槓桿減倉？',
    'research',
  ],
] as const;

/** p.11 情境診斷: phenomenon, first explanation, verification, applicable pairs. */
const localFront = ['EUR/USD', 'GBP/USD', 'AUD/USD', 'NZD/USD'];
const allPairs = researchPairs.map((item) => item.pair);
export const scenarios: Array<[string, string, string, string[]]> = [
  [
    '四組 Local/USD points ↑，basis 不變',
    'USD−local OIS 利差走高',
    'Meeting-date OIS、SOFR／local curves',
    localFront,
  ],
  [
    '四組 Local/USD points ↑，Local basis ↓',
    'USD FX funding 相對昂貴',
    'USD Repo、FX-implied USD、dealer funding',
    localFront,
  ],
  [
    'USD/SGD points ↓',
    '可能 USD 變貴或 SGD 變便宜',
    'SOFR、SORA、normalized SGD basis',
    ['USD/SGD'],
  ],
  [
    'GBP GC−SONIA ↑、FX basis 穩定',
    '局部 Gilt Repo／抵押融資壓力',
    'BoE operations、GBP repo depth',
    ['GBP/USD'],
  ],
  [
    'AUD basis ↑、USD Repo 正常',
    'AUD funding premium／carry unwind',
    'BBSW、offshore／Kangaroo、AFXC',
    ['AUD/USD'],
  ],
  [
    'NZD implied cash ↑、settlement cash ↓',
    'NZD 現金供應可能趨緊',
    'RBNZ D12、BKBM、RBNZ swaps',
    ['NZD/USD'],
  ],
  [
    'SGD SORA 波動、MAS 操作放大',
    'SGD money-market net operations',
    'MAS ops、SGS、SGD repo',
    ['USD/SGD'],
  ],
  [
    'Basis 異動但 Bid/Ask 正常',
    'Hedge flow 或 carry repricing',
    'Client flows、basis curve、size',
    allPairs,
  ],
  [
    'Basis 異動且 Bid/Ask 惡化',
    'Funding + dealing liquidity 壓力',
    'RFQ size、hit rate、credit limits',
    allPairs,
  ],
  [
    '只有特殊日期 broken swap 異常',
    'Year-end / quarter-end turn',
    '逐日 implied premium 與付款日',
    allPairs,
  ],
];

export const rfqFields =
  'Pair｜Near Date｜Far Date｜Notional｜Base Buy/Sell｜Dealer｜Bid／Ask Points｜Executable Size｜Timestamp｜OIS-implied Mid｜Local Funding Basis｜Turn Flag｜Trade / No Trade｜Fill / Slippage'.split(
    '｜',
  );
export const rfqNote =
  '對同一日期與 side 留存多家 dealer 的可成交價及 size，才可以區分價格重估（funding）與做市深度惡化（liquidity）。';

export const morningBrief: Record<string, string> = {
  'EUR/USD':
    'EUR/USD：1W–3M basis 相對 €STR / SOFR OIS 的偏離 [升／降][x]bp；USD GC Repo [變化]；歐洲機構避險和跨年底 turn [狀態]；dealer size / bid-ask [變化]。',
  'GBP/USD':
    'GBP/USD：GBP GC Repo–SONIA [變化]；GBP FX-implied funding [變化]；BoE STR／ILTR、Gilt financing 或 LDI cash [情況]；需關注 [日期] broken-date。',
  'AUD/USD':
    'AUD/USD：3M AUD Local Funding Basis [升／降][x]bp；BBSW–AONIA [變化]；Offshore / Kangaroo issuance、Super rolls、basis carry [狀態]；[天期] 可成交深度。',
  'NZD/USD':
    'NZD/USD：NZD implied funding 相對 OCR / NZONIA [升／降][x]bp；RBNZ settlement cash [變化]、BKBM–OIS [擴／縮]；[日期] 央行 swaps 或 roll 的影響。',
  'USD/SGD':
    'USD/SGD：1M points [升／降][x] pips，控制 SOFR–SORA 後 SGD Local Funding Basis [變化]；MAS 操作、SGS cash supply 與 Singapore dealing liquidity [狀態]。',
};
export const briefConclusion =
  'EUR：看 USD 資金與歐元銀行；GBP：看 Gilt Repo／BoE；AUD：看銀行發債 + Kangaroo + Super / carry；NZD：看 RBNZ cash + swap ops；SGD：看 MAS + SORA。每一個 pair 都須以 OIS-adjusted basis 配合 dealer executable depth 驗證。';

// Section 4.2 (p.6) verbatim, with the 4.1 rows for the two issuance factors.
export const audIssuanceFlow = {
  heading: '4.2 Offshore USD Funding 與 Kangaroo 相反 flow',
  page: 'p.6',
  refs: [
    'R7 RBA｜The Road to Australian Dollar Funding',
    'R8 RBA｜How Important is the Corporate AUD Bond Market? (2026/10)',
    'R9 RBA｜Bank Funding and the Recent Tightening of Monetary Policy',
  ],
  paragraphs: [
    '澳洲銀行發行美元等外幣債後，通常透過 Cross-Currency Swap 將所得轉換為 AUD，形成結構性 AUD funding demand。相對地，境外機構發行以澳幣計價的 Kangaroo Bonds、再將 AUD 換回原幣，可能形成對手盤。RBA 2026 年 10 月研究認為 Kangaroo 發行增加使長端供需趨向平衡。［R7–R9］',
    '發債 flow 首先更貼近長天期 CCS 的 basis；短天期 FX Swap 受到的影響通常經由銀行 Treasury 資金調度、dealer hedge、借貸到期集中或暫時資金缺口傳導，不能直接把長端發債規模當作 1W 成交量。',
  ],
  factors: [
    [
      'Bank offshore bonds',
      '澳洲銀行發 USD 等外幣債換回 AUD',
      'Offshore issuance、AUD CCS basis',
    ],
    [
      'Kangaroo bonds',
      '境外發行人發 AUD 債再換回外幣',
      'AUD bond issuance、long-end basis',
    ],
  ],
} as const;
