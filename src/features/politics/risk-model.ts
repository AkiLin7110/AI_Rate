export type PoliticalRiskDimension = 'governance' | 'fiscal' | 'autonomy';
export type MonitoringLevel = 0 | 1 | 2 | 3;
type PoliticalRiskSource = { name: string; url: string; period: string };
export type PoliticalRiskRegion = {
  levels: Record<PoliticalRiskDimension, MonitoringLevel>;
  topic: string;
  fact: string;
  trigger: string;
  transmission: string;
  sources: PoliticalRiskSource[];
  election?: { trump: number; harris: number; total: number; margin: number };
};

export const politicalRiskAsOf = '2026-10-12';
export const politicalRiskDimensions: Array<{
  key: PoliticalRiskDimension;
  label: string;
}> = [
  { key: 'governance', label: '治理與選舉' },
  { key: 'fiscal', label: '預算與財政' },
  { key: 'autonomy', label: '自治與中央協調' },
];
export const monitoringLevels: Record<
  MonitoringLevel,
  { label: string; color: string; style: string }
> = {
  0: {
    label: '待評估',
    color: '#cbd5e1',
    style: 'bg-slate-100 text-slate-600',
  },
  1: { label: '常規監測', color: '#93c5fd', style: 'bg-blue-50 text-blue-800' },
  2: {
    label: '加強監測',
    color: '#fbbf24',
    style: 'bg-amber-50 text-amber-900',
  },
  3: { label: '優先監測', color: '#f87171', style: 'bg-rose-50 text-rose-800' },
};

const source = (
  name: string,
  url: string,
  period = '制度資料；2026-10-12 查閱',
): PoliticalRiskSource => ({ name, url, period });
const fec = source(
  'FEC · 2024 總統大選官方結果',
  'https://www.fec.gov/resources/cms-content/documents/2024presgeresults.pdf',
  '2024-11-05 選舉；PDF 第 3、5、6 頁',
);
const stateBudgets = source(
  'NCSL · 州預算權限',
  'https://www.ncsl.org/about-state-legislatures/separations-of-powers-appropriation-powers',
);
const devolution = source(
  'UK Government · 權力下放',
  'https://www.gov.uk/government/collections/devolution-scotland-wales-and-northern-ireland',
);
const belfast = source(
  'UK Government · Belfast Agreement',
  'https://www.gov.uk/government/publications/the-belfast-agreement',
);
const bundesrat = source(
  'Bundesrat · 州政府與立法表決',
  'https://bundesrat.de/EN/organisation-en/stimmenverteilung-en/stimmenverteilung-en-node.html',
  '官方頁面生效日期 2026-09-09',
);
const sixVotes = source(
  'Baden-Württemberg · 聯邦參議院票數',
  'https://www.baden-wuerttemberg.de/de/regierung/baden-wuerttemberg-im-bund/bundesrat',
);
const frenchRegions = source(
  '法國政府 · 大區權限',
  'https://www.ecologie.gouv.fr/politiques-publiques/competences-collectivites-territoriales',
);
const corsica = source(
  '法國政府 · Corse 特殊地位',
  'https://www.collectivites-locales.gouv.fr/connaitre-les-acteurs-et-les-institutions/structures-territoriales/les-collectivites-statut-particulier/statut-particulier-la-corse',
);
const italianAutonomy = source(
  '義大利參議院 · 憲法第 116 條',
  'https://www.senato.it/istituzione/la-costituzione/parte-ii/titolo-v/articolo-116',
);
const spanishAutonomy = source(
  'BOE · 西班牙憲法第 156–158 條',
  'https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229',
);
const foral = source(
  '西班牙財政部 · Foral 財政制度',
  'https://www.hacienda.gob.es/en-GB/Areas%20Tematicas/Financiacion%20Autonomica/Paginas/Regimen%20foral.aspx',
);
const catalonia = source(
  'BOE · Cataluña 自治章程',
  'https://www.boe.es/buscar/pdf/2006/BOE-A-2006-13087-consolidado.pdf',
);
const edp = source(
  'EU Council · 過度赤字程序（EDP）',
  'https://www.consilium.europa.eu/en/policies/excessive-deficit-procedure/',
  '官方頁面最後檢視 2026-07-10；2026-10-12 查閱',
);
const tpi = source(
  'ECB · 傳導保護工具（TPI）',
  'https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr220721~973e6e7273.en.html',
  '2022-07-21 工具框架',
);

// FEC official counts: Trump, Harris, all presidential votes. These are historical
// statewide votes, not gubernatorial control, congressional results or polling.
export const usElectionVotes: Record<string, [number, number, number]> = {
  AL: [1462616, 772412, 2265090],
  AK: [184458, 140026, 338177],
  AZ: [1770242, 1582860, 3390161],
  AR: [759241, 396905, 1182676],
  CA: [6081697, 9276179, 15865475],
  CO: [1377441, 1728159, 3192745],
  CT: [736918, 992053, 1759010],
  DE: [214351, 289758, 512912],
  DC: [21076, 294185, 325869],
  FL: [6110125, 4683038, 10893752],
  GA: [2663117, 2548017, 5250905],
  HI: [193661, 313044, 516701],
  ID: [605246, 274972, 905057],
  IL: [2449079, 3062863, 5633310],
  IN: [1720347, 1163603, 2936677],
  IA: [927019, 707278, 1663506],
  KS: [758802, 544853, 1327591],
  KY: [1337494, 704043, 2074530],
  LA: [1208505, 766870, 2006975],
  ME: [377977, 435652, 831375],
  MD: [1035550, 1902577, 3038334],
  MA: [1251303, 2126518, 3473668],
  MI: [2816636, 2736533, 5664186],
  MN: [1519032, 1656979, 3253920],
  MS: [747744, 466668, 1228008],
  MO: [1751986, 1200599, 2995327],
  MT: [352079, 231906, 602990],
  NE: [564816, 369995, 952182],
  NV: [751205, 705197, 1484840],
  NH: [395523, 418488, 826189],
  NJ: [1968215, 2220713, 4272725],
  NM: [423391, 478802, 923403],
  NY: [3578899, 4619195, 8262495],
  NC: [2898423, 2715375, 5699141],
  ND: [246505, 112327, 368155],
  OH: [3180116, 2533699, 5767788],
  OK: [1036213, 499599, 1566173],
  OR: [919480, 1240600, 2244493],
  PA: [3543308, 3423042, 7058732],
  RI: [214406, 285156, 513386],
  SC: [1483747, 1028452, 2548140],
  SD: [272081, 146859, 428922],
  TN: [1966865, 1056265, 3063942],
  TX: [6393597, 4835250, 11388674],
  UT: [883818, 562566, 1488494],
  VT: [119395, 235791, 369422],
  VA: [2074097, 2333778, 4503288],
  WA: [1530923, 2245849, 3924243],
  WV: [533556, 214309, 762582],
  WI: [1697626, 1668229, 3422918],
  WY: [192633, 69527, 269048],
};

const euEdpMembers = new Set(['AT', 'BE', 'BG', 'FI', 'FR', 'IT', 'SK']);
const italianSpecialRegions = new Set([
  'Friuli Venezia Giulia',
  'Sardegna',
  'Sicilia',
  'Trentino-Alto Adige',
  "Valle d'Aosta",
]);
const germanSixVoteRegions = new Set([
  'Baden-Württemberg',
  'Bayern',
  'Niedersachsen',
  'Nordrhein-Westfalen',
]);
export const politicalRiskMarkets: Record<
  string,
  { name: string; summary: string; rules: string; transmission: string }
> = {
  US: {
    name: '美國',
    summary: '州選舉競爭、預算協商與聯邦政策傳導。',
    rules:
      '治理圖層依 2024 總統大選兩大候選人州級得票差：≤2 個百分點優先監測、>2 至 ≤5 加強監測、>5 常規監測。財政圖層為州預算制度的常規監測。歷史得票差不代表 2026 選舉預測或州政府黨派。',
    transmission:
      '政策平台改變 → 稅收／支出與聯邦政策預期 → 市政債信用、Treasury 期限溢價；州級事件需經全國政策或財政渠道才傳到美債。',
  },
  UK: {
    name: '英國',
    summary: '英格蘭九區與三個權力下放構成國的預算協調及共享治理背景。',
    rules:
      '英格蘭九個 ITL1 區域共用中央政策及地方預算協調的常規監測背景，不視為九個自治政府；Scotland、Wales 的權力下放與財政協調採加強監測；Northern Ireland 的共享治理採優先監測。分級反映制度協調層次，並非當前政局穩定度。',
    transmission:
      '中央與構成國預算／權限協調 → 公共支出與英國財政預期 → Gilt 期限溢價及 GBP；地方選舉不直接決定 BoE 利率。',
  },
  EA: {
    name: '歐元區',
    summary: '21 個成員國的財政治理與主權利差傳導。',
    rules:
      'EU Council 公開的進行中 EDP 名單內成員，財政圖層採優先監測；其他成員採常規監測。治理與自治圖層尚未逐國評估，顯示灰色。EDP 反映財政程序，不代表違約機率。',
    transmission:
      '預算落實與 EU 財政程序 → 主權供給／信用溢價 → 各國對 Bund 利差；ECB TPI 依多項條件評估，不能視為自動保證。',
  },
  DE: {
    name: '德國',
    summary: '16 個邦的聯邦參議院影響與財政協調。',
    rules:
      'Baden-Württemberg、Bayern、Niedersachsen、Nordrhein-Westfalen 各有 6 票，治理圖層採加強監測；其他邦採常規監測。票數是立法影響指標，不是聯盟分裂或極端政治風險評分。',
    transmission:
      '邦政府立場與 Bundesrat 表決 → 財政／稅制立法進度 → Bund 供給預期及 Länder 債利差。',
  },
  FR: {
    name: '法國',
    summary: '本土 13 大區的中央財政傳導與區域治理。',
    rules:
      'France 在 EDP 程序內，所有大區共用加強財政監測；此為中央層級的共同傳導背景。Corse 的特殊行政地位加強自治監測；其他大區採常規治理監測，自治圖層待評估。',
    transmission:
      '中央預算／移轉與大區投資計畫 → 地方融資和公共支出 → OAT-Bund 與地方信用利差。',
  },
  IT: {
    name: '義大利',
    summary: '20 個行政大區的財政傳導與特殊自治制度。',
    rules:
      'Italy 在 EDP 程序內，所有大區共用加強財政監測；憲法第 116 條列出的 5 個特殊自治大區，加強自治監測。特殊自治地位不等同分離危機。',
    transmission:
      '中央財政整頓／大區支出協調 → 融資需求與政策落實 → BTP-Bund 和地方債利差。',
  },
  ES: {
    name: '西班牙',
    summary: '17 個自治區與 2 自治市的財政與中央協調。',
    rules:
      'País Vasco、Navarra 的 Foral 財政制度與 Cataluña 的自治章程，採加強自治／協調監測；其他區域採常規治理與財政監測，自治圖層待評估。章程本身不證明當前獨立運動強度。',
    transmission:
      '自治融資與中央預算協商 → 稅收分配／地方融資 → Bonos-Bund、區域債與銀行信用渠道。',
  },
};

export function politicalRiskLevel(
  region: PoliticalRiskRegion,
  dimension: PoliticalRiskDimension | 'overall',
): MonitoringLevel {
  return dimension === 'overall'
    ? (Math.max(...Object.values(region.levels)) as MonitoringLevel)
    : region.levels[dimension];
}

export function getPoliticalRiskRegion(
  country: string,
  id: string,
  name: string,
): PoliticalRiskRegion {
  const market = politicalRiskMarkets[country];
  const row: PoliticalRiskRegion = {
    levels: { governance: 1, fiscal: 1, autonomy: 0 },
    topic: '區域治理與預算',
    fact: '',
    trigger: '地方預算案、政策表決與中央財政協調的正式公告。',
    transmission: market?.transmission ?? '尚未評估市場傳導。',
    sources: [],
  };
  if (country === 'US') {
    const votes = usElectionVotes[id];
    if (!votes)
      return {
        ...row,
        levels: { governance: 0, fiscal: 0, autonomy: 0 },
        fact: '此區域尚無選舉資料對照。',
      };
    const [trump, harris, total] = votes;
    const margin = (Math.abs(trump - harris) / total) * 100;
    row.election = { trump, harris, total, margin };
    row.levels.governance = margin <= 2 ? 3 : margin <= 5 ? 2 : 1;
    row.topic = margin <= 5 ? '歷史選舉競爭敏感區' : '州預算與政策執行';
    row.fact = `2024 總統大選兩大候選人得票差 ${margin.toFixed(2)} 個百分點；州級歷史結果。`;
    row.trigger =
      '新的州級正式選舉結果、州預算通過／否決、聯邦稅制與支出法案。';
    row.sources = [fec, stateBudgets];
    return row;
  }
  if (country === 'UK') {
    row.sources = [devolution];
    if (name === 'Northern Ireland') {
      row.levels = { governance: 3, fiscal: 2, autonomy: 2 };
      row.topic = '共享治理與中央協調';
      row.fact =
        'Belfast Agreement 建立共享治理安排；協調涉及自治行政與 UK／Ireland 關係。';
      row.trigger = '行政機構運作、跨社群表決與中央預算協議的官方更新。';
      row.sources.push(belfast);
    } else if (name === 'Scotland' || name === 'Wales') {
      row.levels = { governance: 2, fiscal: 2, autonomy: 2 };
      row.topic = '權力下放與財政協調';
      row.fact = 'UK 法定權力下放安排賦予構成國議會與政府部分政策權限。';
      row.trigger = '構成國預算、中央移轉安排及法定權限變更的正式公告。';
    } else {
      row.fact = '以 UK 中央政策及英格蘭地方治理的預算協調作為常規監測背景。';
    }
    return row;
  }
  if (country === 'EA') {
    const activeEdp = euEdpMembers.has(id);
    row.levels = { governance: 0, fiscal: activeEdp ? 3 : 1, autonomy: 0 };
    row.topic = activeEdp ? 'EDP 財政整頓與預算落實' : '共同財政框架監測';
    row.fact = activeEdp
      ? 'EU Council 進行中 EDP 名單列有本國。'
      : 'EU Council 本次進行中 EDP 名單未列本國；仍需追蹤預算與財政路徑。';
    row.trigger =
      'Council 程序更新、正式預算與中期財政計畫；按原始公告日期更新。';
    row.sources = [edp, tpi];
    return row;
  }
  if (country === 'DE') {
    const influential = germanSixVoteRegions.has(name);
    row.levels.governance = influential ? 2 : 1;
    row.topic = influential ? '6 票邦的立法協調' : '邦政府與聯邦立法';
    row.fact = influential
      ? '此邦在 Bundesrat 有 6 票；邦政府立場能透過聯邦參議院影響立法。'
      : 'Bundesrat 由邦政府代表組成；邦選舉會間接改變參議院組成。';
    row.trigger = '邦選舉後的正式組閣、Bundesrat 涉財政法律表決與協調結果。';
    row.sources = influential ? [sixVotes, bundesrat] : [bundesrat];
    return row;
  }
  if (country === 'FR') {
    row.levels.fiscal = 2;
    row.fact =
      '大區具經濟發展、交通與公共服務等權限；中央 France 的 EDP 背景共用於各區。';
    row.sources = [frenchRegions, edp];
    if (name === 'Corse') {
      row.levels.autonomy = 2;
      row.topic = 'Corse 特殊地位與中央協調';
      row.fact = 'Corse 為特殊地位的地方行政實體，與一般大區的制度安排有別。';
      row.sources.push(corsica);
    }
    return row;
  }
  if (country === 'IT') {
    row.levels.fiscal = 2;
    const special = italianSpecialRegions.has(name);
    row.levels.autonomy = special ? 2 : 0;
    row.topic = special ? '特殊自治與財政協調' : '普通大區與中央財政';
    row.fact = special
      ? '憲法第 116 條列明本區享有特殊自治章程。'
      : '本區不在憲法第 116 條列出的 5 個特殊自治大區名單內。';
    row.trigger = '大區預算、中央財政整頓與自治權限／移轉機制變更。';
    row.sources = [italianAutonomy, edp];
    return row;
  }
  if (country === 'ES') {
    row.fact = '自治區財政權限須與中央財政協調；本圖常規追蹤預算與融資安排。';
    row.sources = [spanishAutonomy];
    if (
      name === 'País Vasco/Euskadi' ||
      name === 'Comunidad Foral de Navarra'
    ) {
      row.levels.autonomy = 2;
      row.topic = 'Foral 財政安排';
      row.fact =
        'País Vasco 與 Navarra 適用 Foral 財政制度，需單獨追蹤與中央的財政關係。';
      row.sources.push(foral);
    } else if (name === 'Cataluña/Catalunya') {
      row.levels.autonomy = 2;
      row.topic = '自治章程與中央協調';
      row.fact =
        'Cataluña 自治章程規定其自我治理制度；本圖追蹤制度與財政協調。';
      row.sources.push(catalonia);
    } else if (name.startsWith('Ciudad Autónoma')) {
      row.topic = '自治市預算協調';
      row.fact = '本地圖單位為自治市；常規監測中央財政與地方預算安排。';
    }
    return row;
  }
  return {
    ...row,
    levels: { governance: 0, fiscal: 0, autonomy: 0 },
    fact: '此市場尚未完成區域評估。',
  };
}
