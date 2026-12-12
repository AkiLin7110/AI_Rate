import type { OfficialSource } from '../workspace/workspace-types';

type FundingFigure = {
  label: string;
  value: string;
  period: string;
  status: '實際' | '計畫' | '官方估計';
  source: OfficialSource;
};

type Operation = {
  instrument: string;
  date: string;
  maturity: string;
  amount?: string;
  source: OfficialSource;
};

type PurchasePlan = {
  summary: string;
  period: string;
  source: OfficialSource;
};

type FundingMarket = {
  issuer: string;
  issuance: FundingFigure[];
  redemption: FundingFigure[];
  operations: Operation[];
  maturities: OfficialSource;
  centralBank: PurchasePlan;
  buybacks?: PurchasePlan;
};

export const fundingCheckedAt = '2026-12-12';

const usBorrowing = {
  name: 'U.S. Treasury · 季度融資估計',
  url: 'https://home.treasury.gov/news/press-releases/sb0675/',
};
const usRefunding = {
  name: 'U.S. Treasury · 季度再融資公告',
  url: 'https://home.treasury.gov/news/press-releases/sb0678',
};
const ukRemit = {
  name: 'UK DMO · 2026/27 秋季預算後發債計畫',
  url: 'https://www.dmo.gov.uk/media/kqpmscb0/sa281026.pdf#page=4',
};
const euPlan = {
  name: '歐盟執委會 · 融資計畫',
  url: 'https://commission.europa.eu/strategy-and-policy/eu-budget/eu-borrower-investor-relations/funding-plans_en',
};
const ecbPlan = {
  summary: 'APP、PEPP 持有債券到期後停止本金再投資，投資組合持續縮減。',
  period: '2026-10-29 決議',
  source: {
    name: 'ECB · 貨幣政策決議',
    url: 'https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp261029~9a493adf17.en.html',
  },
};
const dePlan = {
  name: '德國財政代理署 · 2026 年發債展望',
  url: 'https://www.deutsche-finanzagentur.de/fileadmin/user_upload/Pressemitteilung/en/2025/2025_12_18_pm_10_Emissionsplanung_Bund_2026_en.pdf',
};
const frPlan = {
  name: 'Agence France Trésor · 2026 融資及 2027 預算估計',
  url: 'https://www.aft.gouv.fr/fr/publications/communiques-presse/29092026-besoins-et-ressources-financement-letat-en-2027-et-point',
};
const italyOutlook = {
  name: '義大利國會預算辦公室 · 2026 DFPF 聽證，頁 73',
  url: 'https://www.upbilancio.it/wp-content/uploads/2026/11/UPB-Audizione-DPFP-2026-en-GB.pdf#page=73',
};
const italyResult = {
  name: '義大利央行 · 12 月 11 日 BTP 標售結果',
  url: 'https://www.bancaditalia.it/media/comunicati/documenti/2026-02/cs_aste_BTP_11122026.pdf#page=1',
};
const spainPlan = {
  name: 'Tesoro Público · 2026 融資策略，表 3',
  url: 'https://tesoro.es/sites/default/files/estrategia/Estrategia_Tesoro_Publico_2026_eng.pdf#page=13',
};

export const sovereignFunding: Record<string, FundingMarket> = {
  US: {
    issuer: '美國財政部 · 可流通美債',
    issuance: [
      {
        label: '民間持有可流通國債淨融資',
        value: 'USD 742 十億',
        period: '2026 Q3',
        status: '實際',
        source: usBorrowing,
      },
      {
        label: '民間持有可流通國債淨融資',
        value: 'USD 618 十億',
        period: '2026 Q4',
        status: '官方估計',
        source: usBorrowing,
      },
      {
        label: '民間持有可流通國債淨融資',
        value: 'USD 800 十億',
        period: '2027 Q1',
        status: '官方估計',
        source: usBorrowing,
      },
    ],
    redemption: [
      {
        label: '民間持有到期票債（本次季度再融資）',
        value: '約 USD 97 十億',
        period: '2026-11-15',
        status: '官方估計',
        source: usRefunding,
      },
    ],
    operations: [
      {
        instrument: '3 年期 Treasury Note',
        date: '2026-11-09',
        maturity: '2029-11-15',
        amount: '公告 USD 58 十億',
        source: usRefunding,
      },
      {
        instrument: '10 年期 Treasury Note',
        date: '2026-11-10',
        maturity: '2036-11-15',
        amount: '公告 USD 42 十億',
        source: usRefunding,
      },
      {
        instrument: '30 年期 Treasury Bond',
        date: '2026-11-12',
        maturity: '2056-11-15',
        amount: '公告 USD 25 十億',
        source: usRefunding,
      },
    ],
    maturities: {
      name: 'U.S. Treasury · 逐券到期日及流通餘額（MSPD）',
      url: 'https://fiscaldata.treasury.gov/datasets/monthly-statement-public-debt/detail-of-treasury-securities-outstanding',
    },
    centralBank: {
      summary:
        '紐約聯儲交易台預計再投資約 USD 12.4 十億，另做準備金管理購債約 USD 10 十億。',
      period: '2026-12-14 至 2027-01-14',
      source: {
        name: 'New York Fed · Treasury Operations',
        url: 'https://www.newyorkfed.org/markets/domestic-market-operations/monetary-policy-implementation/treasury-securities/treasury-securities-operational-details',
      },
    },
    buybacks: {
      summary:
        '財政部預計流動性支持買回上限 USD 70 十億，另有現金管理買回上限 USD 25 十億。實際金額依各次結果。',
      period: '2026-11 至 2027-01',
      source: usRefunding,
    },
  },
  UK: {
    issuer: '英國 DMO · Gilts',
    issuance: [
      {
        label: 'Gilts 銷售計畫',
        value: 'GBP 250.6 十億',
        period: '2026/27 財政年度',
        status: '計畫',
        source: ukRemit,
      },
      {
        label: 'T-bills 淨融資貢獻',
        value: 'GBP 8.0 十億',
        period: '2026/27 財政年度',
        status: '計畫',
        source: ukRemit,
      },
    ],
    redemption: [
      {
        label: 'Gilts 到期償還',
        value: 'GBP 140.2 十億',
        period: '2026/27 財政年度',
        status: '官方估計',
        source: ukRemit,
      },
    ],
    operations: [
      {
        instrument: '4⅝% Treasury Gilt 2030',
        date: '2026-12-10',
        maturity: '2030-05-22',
        amount: '標售 GBP 4.75 十億',
        source: {
          name: 'UK DMO · 標售結果',
          url: 'https://www.dmo.gov.uk/media/fn4e0bex/pr101226.pdf',
        },
      },
    ],
    maturities: {
      name: 'UK DMO · 逐券到期日與未來年度贖回',
      url: 'https://www.dmo.gov.uk/data/gilt-market/gilts-in-issue/',
    },
    centralBank: {
      summary:
        'MPC 決議持續縮減 APF。計畫每年主動出售 GBP 20 十億，以購入成本口徑計，另隨到期自然縮減。',
      period: '2026-09-17 決議，預計 2034 年底前完成',
      source: {
        name: 'Bank of England · MPC 會議紀錄',
        url: 'https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/september-2026',
      },
    },
    buybacks: {
      summary:
        '財政部與 DMO 公布將由政府承接 APF 主動出售的 Gilts 模式。逐次購買安排依後續公告。',
      period: '2026 秋季預算',
      source: {
        name: 'HM Treasury · Budget 2026',
        url: 'https://www.gov.uk/government/publications/budget-2026-document/budget-2026-html',
      },
    },
  },
  EA: {
    issuer: '歐盟執委會共同發債 · EU-Bonds，成員國國債各自發行',
    issuance: [
      {
        label: 'EU-Bonds 長債發行目標',
        value: 'EUR 180 十億',
        period: '2026 年',
        status: '計畫',
        source: euPlan,
      },
      {
        label: 'EU-Bonds 長債發行目標',
        value: 'EUR 80 十億',
        period: '2026 下半年',
        status: '計畫',
        source: euPlan,
      },
    ],
    redemption: [],
    operations: [
      {
        instrument: 'EU-Bond · EU000A3L1CN4',
        date: '2026-12-07',
        maturity: '2029-10-05',
        amount: '競標配售 EUR 2.178 十億',
        source: {
          name: '歐盟執委會 · 12 月 7 日標售',
          url: 'https://commission.europa.eu/news-and-media/news/results-07-12-2026-auction-eu-bonds-2026-12-07_en',
        },
      },
    ],
    maturities: {
      name: '歐盟執委會 · 投資人簡報及到期分布',
      url: 'https://commission.europa.eu/document/download/9cbfa1da-2198-4ad7-9846-233eca7397a8_en?filename=EU+Investor+Presentation+May+2026.pdf#page=29',
    },
    centralBank: ecbPlan,
  },
  DE: {
    issuer: '德國財政代理署 · 聯邦證券',
    issuance: [
      {
        label: '聯邦證券標售與綠債發行展望',
        value: '約 EUR 512 十億',
        period: '2026 年',
        status: '計畫',
        source: dePlan,
      },
    ],
    redemption: [
      {
        label: '聯邦證券到期償還',
        value: '約 EUR 362.4 十億',
        period: '2026 年',
        status: '官方估計',
        source: dePlan,
      },
    ],
    operations: [
      {
        instrument: 'Schatz 3.00% · DE000BU22155',
        date: '2026-12-08',
        maturity: '2028-12-13',
        amount: '發行 EUR 4 十億',
        source: {
          name: '德國財政代理署 · 債券資料及標售',
          url: 'https://www.deutsche-finanzagentur.de/bundeswertpapiere/factsheet/isin/DE000BU22155',
        },
      },
    ],
    maturities: {
      name: '德國財政代理署 · 聯邦債償還結構',
      url: 'https://www.deutsche-finanzagentur.de/en/federal-funding/debt-statistics/redemptions',
    },
    centralBank: ecbPlan,
  },
  FR: {
    issuer: 'Agence France Trésor · OAT／BTF',
    issuance: [
      {
        label: '中長期發行額扣除買回',
        value: 'EUR 310 十億',
        period: '2026 年',
        status: '計畫',
        source: {
          name: 'AFT · 2026 發債計畫',
          url: 'https://www.aft.gouv.fr/fr/programme-indicatif-financement-letat',
        },
      },
      {
        label: '中長期發行額扣除買回',
        value: 'EUR 340 十億',
        period: '2027 年預算版本',
        status: '官方估計',
        source: frPlan,
      },
    ],
    redemption: [
      {
        label: '中長期國債到期本金（面額）',
        value: 'EUR 179.5 十億',
        period: '2027 年預算版本',
        status: '官方估計',
        source: {
          name: '法國預算司 · 2027 年預算案融資表',
          url: 'https://www.budget.gouv.fr/documentation/file-download/33478#page=191',
        },
      },
    ],
    operations: [
      {
        instrument: 'BTF 14 週 · FR0129886158',
        date: '2026-12-07',
        maturity: '2027-03-17',
        amount: '標售 EUR 3 十億',
        source: {
          name: 'AFT · 12 月標售結果',
          url: 'https://www.aft.gouv.fr/fr/dernieres-adjudications',
        },
      },
      {
        instrument: 'BTF 25 週 · FR0129886182',
        date: '2026-12-07',
        maturity: '2027-06-02',
        amount: '標售 EUR 2 十億',
        source: {
          name: 'AFT · 12 月標售結果',
          url: 'https://www.aft.gouv.fr/fr/dernieres-adjudications',
        },
      },
    ],
    maturities: {
      name: 'AFT · OAT 逐券到期日及流通餘額',
      url: 'https://www.aft.gouv.fr/fr/encours-detaille-oat',
    },
    centralBank: ecbPlan,
    buybacks: {
      summary:
        'AFT 將買回納入中長期發行淨額。2025 年曾買回 2026 年到期債券 EUR 43.5 十億和 2027 年到期債券 EUR 4.1 十億。',
      period: '歷史實績 · 2025 年',
      source: {
        name: 'AFT · 發債計畫與買回實績',
        url: 'https://www.aft.gouv.fr/fr/programme-indicatif-financement-letat',
      },
    },
  },
  IT: {
    issuer: '義大利財政部 · 公債',
    issuance: [
      {
        label: '中長期公債已發行',
        value: '約 EUR 290 十億',
        period: '截至 2026-09-30',
        status: '實際',
        source: italyOutlook,
      },
      {
        label: '短期公債已發行',
        value: '約 EUR 144 十億',
        period: '截至 2026-09-30',
        status: '實際',
        source: italyOutlook,
      },
      {
        label: '市場總發行',
        value: '約 EUR 533 十億',
        period: '2027 年',
        status: '官方估計',
        source: italyOutlook,
      },
    ],
    redemption: [
      {
        label: '政府債券償還',
        value: '約 EUR 423 十億',
        period: '2027 年',
        status: '官方估計',
        source: italyOutlook,
      },
    ],
    operations: [
      {
        instrument: 'BTP 3.00%',
        date: '2026-12-11',
        maturity: '2029-09-15',
        amount: '標售 EUR 2 十億',
        source: italyResult,
      },
      {
        instrument: 'BTP 3.35%',
        date: '2026-12-11',
        maturity: '2033-09-15',
        amount: '標售 EUR 3 十億',
        source: italyResult,
      },
    ],
    maturities: {
      name: '義大利央行 · 逐次標售結果及到期日',
      url: 'https://www.bancaditalia.it/compiti/operazioni-mef/risultati-aste/',
    },
    centralBank: ecbPlan,
  },
  ES: {
    issuer: '西班牙 Tesoro Público · 國家債務',
    issuance: [
      {
        label: '市場總發行',
        value: 'EUR 285.677 十億',
        period: '2026 年',
        status: '官方估計',
        source: spainPlan,
      },
      {
        label: '市場淨發行',
        value: 'EUR 55 十億',
        period: '2026 年',
        status: '計畫',
        source: spainPlan,
      },
    ],
    redemption: [
      {
        label: '中長期公債償還',
        value: 'EUR 126.935 十億',
        period: '2026 年',
        status: '官方估計',
        source: spainPlan,
      },
      {
        label: 'Letras 到期',
        value: 'EUR 103.742 十億',
        period: '2026 年',
        status: '官方估計',
        source: spainPlan,
      },
    ],
    operations: [
      {
        instrument: 'Bono 2.35% · ES0000012P90',
        date: '2026-12-10',
        maturity: '2029-03-30',
        amount: '標售 EUR 1.78332 十億',
        source: {
          name: 'Tesoro · 最近標售結果',
          url: 'https://www.tesoro.es/es/deuda-publica/subastas/resultado-ultimas-subastas/bonos-del-estado',
        },
      },
    ],
    maturities: {
      name: 'Tesoro · 逐券到期日及流通餘額',
      url: 'https://www.tesoro.es/es/deuda-publica/valores-del-tesoro/valores-en-circulacion',
    },
    centralBank: ecbPlan,
  },
};
