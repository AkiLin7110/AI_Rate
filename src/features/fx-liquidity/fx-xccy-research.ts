// Desk summaries of the supplied references. Forecasts retain their publication
// date and quote/tenor scope; none of these values are live market observations.
export const xccySources = {
  thematic: {
    title: 'XCCY: The Foreign Bank USD Bid and Non-USD Term Demand',
    file: 'XCCY_2.pdf',
    date: '2026-11-23',
    scope:
      'Wells Fargo Macro Strategy · p.1–3、Figure 1：三支柱與四幣別曲線框架',
  },
  seasonal: {
    title: 'XCCY: 2027 Seasonality View',
    file: 'XCCY_ 2027 Seasonality View.pdf',
    date: '2026-11-23',
    scope:
      'Wells Fargo Macro Strategy · p.2–13、Figure 1–6：六幣別逐月方向與催化因素',
  },
  handoff: {
    title: 'XCCY／FX Swap 討論與交接摘要',
    file: 'XCCY_FX_Swap_討論紀錄與接手摘要_2026-12-07.md；XCCY_FX_Swap_對話接手摘要.md',
    date: '2026-12-07 彙整',
    scope: '機制補充、五幣別觀察方式及口徑限制；券商預測以 PDF 原文為準',
  },
} as const;

export const fundingPillars = [
  [
    '1 · USD Demand',
    '外國銀行的美元需求',
    '美元業務、清算與流動性緩衝使準備金需求具黏著性；美元總流動性下降時，邊際融資需求可能升高。',
  ],
  [
    '2 · Non-USD Term Demand',
    '本幣定期資金需求',
    '準備金供給轉向有抵押、需展期的央行 Repo 後，銀行內部穩定資金限制可能推升期限溢價，增加把本幣換出美元的機會成本。',
  ],
  [
    '3 · USD Avenue',
    '美元需求經由哪條管道？',
    '比較 FX Swap、USD Repo、美元債、CP 與美元存款。美元需求增加，仍須確認是否實際流入 FX Swap，才能判讀對 basis 的壓力。',
  ],
] as const;

export const transmissionChannels = [
  [
    'Treasury 調度',
    '銀行比較本幣 Repo、USD Repo 與 FX Swap 的融資成本，以短端交易銜接長端資金。',
  ],
  [
    'Dealer hedge',
    'Dealer 承接長端 CCS 後，可能先以短端 FX Swap 或貨幣市場對沖；傳導受資產負債表與信用額度限制。',
  ],
  [
    '集中展期',
    '海外資產或負債以 1M／3M 滾動避險；多筆合約集中於月底、季底、財年末或假日順延日續作，擠壓同日容量。',
  ],
  [
    '暫時資金缺口',
    'Spot lag、雙邊假日、支付 cut-off 與 margin call 造成交割錯配。長端發債量不能直接視為 1W FX Swap 成交量。',
  ],
] as const;

export const tenorBoundaries = [
  [
    'O/N–1W',
    '現金缺口、支付日、央行操作及逐日 turn；核對相同 near／far dates。',
  ],
  [
    '1M–3M',
    'OIS 路徑、期限資金、避險展期與 dealer balance sheet；先扣 OIS 再看 Local Funding Basis。',
  ],
  [
    '跨年／多年 CCS',
    '發債、長期避險、抵押曲線與 tenor basis；不得由短端線性外推，也不能拼接 LIBOR 與 SOFR 歷史曲線。',
  ],
] as const;

export const xccyProfiles = [
  {
    currency: 'EUR',
    avenue: '較多美元買盤經 FX Swap',
    front:
      '本幣 Repo 與銀行內部流動性限制可能提高向 FX Swap 的傳導；前端收緊與 belly tenor basis 上升須分開看。',
    long: 'Hyperscaler 長天期 EUR 發債與提前發債窗口，可能帶動長端 EUR 及 EURGBP XCCY 避險流。',
  },
  {
    currency: 'JPY',
    avenue: '美元債替代部分 FX Swap',
    front:
      '本幣存貸結構與準備金流失提高 JPY term demand；美元籌資管道轉移支撐前端，但不等於無限制突破零軸。',
    long: '壽險 ESR 與離岸發債可能減少傳統 receivers、增加換回 JPY 的 payer 流，形成長端趨陡壓力。',
  },
  {
    currency: 'AUD',
    avenue: '淨美元負債與本幣期限需求並存',
    front:
      'AONIA XCCY 與 BBSW–SOFR XCCY 必須拆開：較多超額 ESA 可抑制隔夜壓力，BoB 上升仍可能推高期限報價。',
    long: 'Kangaroo 與澳銀離岸發債的相反 flow，加上 Super funds 拉長避險，形成新的曲線季節性。',
  },
  {
    currency: 'GBP',
    avenue: '美元存款降低 FX Swap 籌美元需求',
    front:
      '外幣存款轉型、Gilt Repo 與資產負債表限制共同作用；不能把所有 turn 都預設成美元溢價。',
    long: '英國 LDI 參與長天期 EUR／USD 發債，再換回 GBP；須同看 Gilt ASW，發債窗口過後可能回吐。',
  },
] as const;

export const pairResearchUpdates: Record<
  string,
  { focus: string; checks: string; caution: string; source: string }
> = {
  'EUR/USD': {
    focus:
      '從 USD shortage 擴充到 EUR Repo → FX Swap 的傳導與銀行穩定資金限制。',
    checks:
      '€STR–DFR、EUR GC Repo、SOFR–IORB；分開追蹤前端 FX basis、belly tenor basis 與長端發債避險。',
    caution:
      '報告對 2027 年中流動性轉折的判斷屬預測；先核對 Repo beta 與實際 turn，再判斷制度是否轉變。',
    source: 'XCCY_2 p.2–3；Seasonality p.2–3',
  },
  'GBP/USD': {
    focus: '美元存款結構、Gilt Repo 與 BoE 操作共同決定 GBP turn。',
    checks:
      'GBP GC–SONIA、STR／ILTR、APF、TFSME 到期；操作日與交割日分開。LDI margin call 先看 GBP 現金，再看是否伴隨海外資產及 FX 避險調整。',
    caution:
      'LDI 壓力不必然傳入 FX Swap；GBP 資金溢價也不能直接等同 GBP/USD points 上行。',
    source: 'XCCY_2 p.2–3；Seasonality p.6–7；12/07 討論摘要 §7',
  },
  'AUD/USD': {
    focus:
      '區分隔夜 AUD 現金與銀行期限資金，並追蹤發債、Super rolls 與 carry unwind。',
    checks:
      'AONIA XCCY、BBSW–AONIA／BoB、ES balances；離岸 USD CP 換回 AUD 的相對成本、Kangaroo 與 offshore issuance 的日期及天期。',
    caution:
      'BBSW–SOFR XCCY = AONIA–SOFR XCCY + BoB（對齊合約口徑）；不等於自訂 Local Funding Basis。ES 下降不能單獨證明錢荒。',
    source: 'XCCY_2 p.1–3；Seasonality p.12–13；12/07 討論摘要 §7',
  },
  'NZD/USD': {
    focus:
      'RBNZ 以 FX Swap 調節 settlement cash；出口與銀行融資 flow 應與利率預期分開。',
    checks:
      'Settlement cash、OCR／NZONIA、BKBM–OIS；D12 是日頻雙向總額，D10 才提供月頻淨影響。Exporter flow 核對報價 skew、GDT／財年日曆及 B4。',
    caution:
      'D12 不能直接當日頻淨注入；兩份 Wells Fargo 報告未提供 NZD 2027 逐月方向，不由 AUD 外推。',
    source: '12/07 討論摘要 §4、§7；原五幣對報告 p.7',
  },
  'USD/SGD': {
    focus: '以 S$NEER、SORA 與 MAS 淨流動性操作拆解本幣資金。',
    checks:
      'MAS 外匯干預與 FX swaps／SGS Repo／MAS Bills 的沖銷效果；SORA OIS、SGD repo、雙邊 cut-off 與非居民融資條件。',
    caution:
      'SOR／SIBOR 歷史序列不能接作現行 SORA；新加坡整體 FX 成交量不等於 USD/SGD 深度。兩份報告未提供 SGD 月度方向。',
    source: '12/07 討論摘要 §7；原五幣對報告 p.8',
  },
};

export type SeasonalCurrency = 'EUR' | 'JPY' | 'GBP' | 'CAD' | 'CHF' | 'AUD';
export type SeasonalDirection = 'up' | 'down';
type SeasonalMonth = readonly [
  number,
  SeasonalDirection,
  SeasonalDirection,
  SeasonalDirection,
  string,
];
type SeasonalView = {
  currency: SeasonalCurrency;
  page: number;
  figure: number;
  months: readonly SeasonalMonth[];
};

// The three directions transcribe the PDF's "Our call" column, NOT the
// adjacent 2022–25 historical monthly averages. Each row has its own catalyst.
export const seasonalViews: readonly SeasonalView[] = [
  {
    currency: 'EUR',
    page: 2,
    figure: 1,
    months: [
      [
        1,
        'up',
        'up',
        'down',
        '歐洲 SSA 離岸發債旺季；報告假設法國選舉風險可能使供給提前。',
      ],
      [2, 'up', 'up', 'down', 'SSA 發債延續；長端 Hyperscaler 發債可能提前。'],
      [
        3,
        'down',
        'down',
        'down',
        'March IMM 檢驗美元溢價；觀察 Hyperscaler EUR 供給。',
      ],
      [
        4,
        'down',
        'down',
        'down',
        '報告假設選舉壓低當月發債；關注 APP／PEPP 到期與 3 月 turn 結果。',
      ],
      [
        5,
        'up',
        'up',
        'down',
        'APP／PEPP runoff 與選後發債窗口；長端供給可能恢復。',
      ],
      [
        6,
        'up',
        'down',
        'down',
        'Jun／Jul turn 可能重估年底 turn；核對 EUR 流動性溢價。',
      ],
      [
        7,
        'up',
        'down',
        'down',
        '銀行內部資金限制可能漸具約束力；前端與長端分化。',
      ],
      [8, 'up', 'up', 'up', '夏季發債淡季與準備金流失；留意 EUR 現金條件。'],
      [
        9,
        'down',
        'up',
        'down',
        'Sep／Oct turn 與發債恢復；方向取決於年中 turn 的實現。',
      ],
      [
        10,
        'up',
        'up',
        'up',
        '反向 Yankee 供給減慢；加拿大年末可能增加資產負債表限制。',
      ],
      [
        11,
        'up',
        'up',
        'up',
        'APP／PEPP 到期較多；觀察 MRO 使用與銀行流動性緩衝。',
      ],
      [12, 'up', 'up', 'up', '年底 turn；檢驗 EUR 現金壓力是否壓過美元溢價。'],
    ],
  },
  {
    currency: 'JPY',
    page: 4,
    figure: 2,
    months: [
      [
        1,
        'down',
        'up',
        'up',
        'T-bill／TGA 影響前端；金融、企業與壽險長端離岸發債。',
      ],
      [2, 'up', 'up', 'down', '金融發債集中前端至 belly，壽險供給較慢。'],
      [
        3,
        'up',
        'up',
        'up',
        'JPY 準備金流失與企業供給；報告假設債限期間 TGA 下降。',
      ],
      [4, 'down', 'up', 'down', '離岸供給偏慢；美國繳稅可能增加美元資金壓力。'],
      [
        5,
        'up',
        'up',
        'down',
        '離岸供給與 JPY 準備金流失較小；TGA 路徑影響美元資金。',
      ],
      [6, 'up', 'up', 'up', '企業發債與 JPY 準備金流失並存。'],
      [7, 'down', 'up', 'up', 'TGA 回升風險影響前端，金融與企業長端發債回升。'],
      [8, 'down', 'down', 'down', '發債淡季；美元資金與 TGA 回升風險較突出。'],
      [
        9,
        'up',
        'up',
        'up',
        '強發債窗口與季底 JPY 準備金流失；關注壽險長端供給。',
      ],
      [
        10,
        'down',
        'down',
        'down',
        '離岸供給放緩，TGA 重建與年底資金壓力漸受關注。',
      ],
      [11, 'down', 'down', 'down', '離岸發債持續放緩；觀察年底美元資金。'],
      [12, 'up', 'down', 'down', 'JPY 年末準備金流失影響前端；離岸供給偏低。'],
    ],
  },
  {
    currency: 'GBP',
    page: 6,
    figure: 3,
    months: [
      [
        1,
        'down',
        'down',
        'down',
        'SSA 與加拿大省份發債供給；觀察 Gilt 到期現金。',
      ],
      [2, 'down', 'down', 'up', 'UK 金融離岸發債窗口與 Hyperscaler 長端供給。'],
      [
        3,
        'up',
        'up',
        'up',
        'TFSME 到期與 H1 準備金流失；報告估計到期約 £180 億。',
      ],
      [4, 'down', 'up', 'up', 'BoE／APF 操作與 DMO 現金；留意供給提前的影響。'],
      [5, 'down', 'up', 'up', 'UK 金融離岸發債旺季，觀察換回 GBP 的比例。'],
      [6, 'down', 'down', 'down', '加拿大省份 GBP 供給可能壓低曲線。'],
      [7, 'up', 'down', 'up', 'Gilt 到期與 APF 持有量影響現金，離岸供給偏淡。'],
      [8, 'up', 'down', 'up', 'UK 金融與企業夏季發債窗口。'],
      [
        9,
        'down',
        'down',
        'down',
        'UK 企業離岸供給旺季，並觀察 Sep／Oct turn。',
      ],
      [10, 'up', 'up', 'down', '季底過後仍受資產負債表限制影響。'],
      [11, 'up', 'up', 'up', 'Hyperscaler EUR 供給可能傳導至長端 GBP XCCY。'],
      [12, 'up', 'up', 'down', '年底 turn 的 GBP 容量限制；同看 Gilt 到期。'],
    ],
  },
  {
    currency: 'CAD',
    page: 8,
    figure: 4,
    months: [
      [1, 'up', 'up', 'up', '省份與金融離岸供給旺季，belly／長端較受影響。'],
      [2, 'up', 'down', 'up', '首批 GoC 到期與 RC 拍賣波動；離岸供給偏低。'],
      [3, 'up', 'up', 'up', '銀行 Q1 後恢復發債；GoC 到期及省份提前發債。'],
      [4, 'down', 'down', 'up', '省份 4–6 月供給窗口；政治風險可能改變時點。'],
      [5, 'up', 'down', 'up', '省份長天期供給與私人持有 GoC 到期。'],
      [
        6,
        'down',
        'up',
        'up',
        'BoC 持有的 GoC 到期與 Repo 操作轉換是前端測試。',
      ],
      [7, 'down', 'up', 'up', '銀行供給恢復；可能的 BoC 購債訊息影響曲線。'],
      [8, 'down', 'up', 'up', '大額私人持有 GoC 到期，夏季流動性偏薄。'],
      [9, 'up', 'up', 'down', 'GoC 到期與銀行供給旺季。'],
      [
        10,
        'down',
        'down',
        'up',
        '年底 turn 漸受關注；銀行 Q3 後供給與省份 10y USD 發債。',
      ],
      [11, 'up', 'up', 'up', 'GoC 到期；長端取決於省份 10y USD 發債。'],
      [
        12,
        'down',
        'down',
        'down',
        '供給淡季；報告預期 BoC 可能開始購債，仍屬條件式預測。',
      ],
    ],
  },
  {
    currency: 'CHF',
    page: 10,
    figure: 5,
    months: [
      [
        1,
        'down',
        'down',
        'down',
        '歐洲 SSA CHF 供給高峰，主要在 10y 以上並影響 belly。',
      ],
      [2, 'down', 'down', 'up', '業績後避險窗口；較近年度的 5y5y 季節性偏正。'],
      [3, 'down', 'down', 'down', 'March IMM 與季底的美元資金壓力。'],
      [4, 'up', 'up', 'up', '季底過後恢復。'],
      [5, 'down', 'down', 'up', '10y+ SSA 供給恢復；同看長端淨投資避險。'],
      [6, 'up', 'up', 'up', '較近年度 5y5y 偏正；TGA 下降可能緩和 USD Repo。'],
      [7, 'up', 'up', 'down', 'Jun／Jul turn 後；較近年度 5y5y 季節性偏負。'],
      [
        8,
        'down',
        'down',
        'down',
        '兩側發債均高於平均；夏季 CHF XCCY 走闊風險。',
      ],
      [
        9,
        'down',
        'down',
        'up',
        '瑞士發行人非 CHF 供給高峰；Sep／Oct turn 與美元溢價。',
      ],
      [10, 'up', 'up', 'up', '5y5y 季節性偏正；核對實際 TGA 路徑。'],
      [11, 'up', 'up', 'up', '長端季節性收緊；TGA 重建是年底風險。'],
      [12, 'down', 'down', 'up', '年底 turn 與長端避險流可能分化。'],
    ],
  },
  {
    currency: 'AUD',
    page: 12,
    figure: 6,
    months: [
      [
        1,
        'down',
        'down',
        'up',
        '澳銀離岸與 Kangaroo 雙向發債旺季；核對各天期供給。',
      ],
      [
        2,
        'up',
        'down',
        'down',
        'Kangaroo 供給延續、澳銀離岸供給較慢；ES 下降。',
      ],
      [3, 'up', 'down', 'down', '繳稅抽走 ES，澳銀離岸發債仍活躍。'],
      [4, 'up', 'down', 'down', '供給較淡，ES 回升可能提供短端現金。'],
      [5, 'up', 'up', 'up', '年度繳稅與較強澳銀離岸發債，belly 供給較突出。'],
      [
        6,
        'up',
        'down',
        'down',
        '財年末 ES 下降；澳銀及加拿大省份供給分布不同天期。',
      ],
      [
        7,
        'down',
        'down',
        'down',
        '澳銀離岸發債放緩，短端 Kangaroo 供給仍活躍。',
      ],
      [8, 'up', 'down', 'down', 'Kangaroo 長端供給增強；繳稅抽走 ES。'],
      [9, 'up', 'down', 'up', '澳銀離岸發債回升，ES 背景大致中性。'],
      [10, 'down', 'down', 'down', '主要銀行全年業績期間，發債放緩。'],
      [11, 'up', 'up', 'up', '業績後澳銀離岸發債回升，集中 5y 以上。'],
      [
        12,
        'up',
        'down',
        'down',
        '兩側發債均偏淡，ES 下降使年末現金條件更重要。',
      ],
    ],
  },
];

export function seasonalViewFor(currency: string) {
  return seasonalViews.find((view) => view.currency === currency);
}
