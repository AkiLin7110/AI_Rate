import type { RegionalReviewMarket } from '../workspace/workspace-types';

// Reviewed administrative identities; these are not polygon/statistical-boundary equivalences.
// Exact map names fail closed if a future geometry release changes its unit inventory.
export const ukEnglishRegions = [
  'North East',
  'North West',
  'Yorkshire and The Humber',
  'East Midlands',
  'West Midlands',
  'East of England',
  'London',
  'South East',
  'South West',
];
export const mapStatisticalUnits: Record<
  string,
  Record<string, readonly string[]>
> = {
  US: {
    Alabama: ['01'],
    Arizona: ['04'],
    Arkansas: ['05'],
    California: ['06'],
    Colorado: ['08'],
    Connecticut: ['09'],
    Delaware: ['10'],
    'District of Columbia': ['11'],
    Florida: ['12'],
    Georgia: ['13'],
    Idaho: ['16'],
    Illinois: ['17'],
    Indiana: ['18'],
    Iowa: ['19'],
    Kansas: ['20'],
    Kentucky: ['21'],
    Louisiana: ['22'],
    Maine: ['23'],
    Maryland: ['24'],
    Massachusetts: ['25'],
    Michigan: ['26'],
    Minnesota: ['27'],
    Mississippi: ['28'],
    Missouri: ['29'],
    Montana: ['30'],
    Nebraska: ['31'],
    Nevada: ['32'],
    'New Hampshire': ['33'],
    'New Jersey': ['34'],
    'New Mexico': ['35'],
    'New York': ['36'],
    'North Carolina': ['37'],
    'North Dakota': ['38'],
    Ohio: ['39'],
    Oklahoma: ['40'],
    Oregon: ['41'],
    Pennsylvania: ['42'],
    'Rhode Island': ['44'],
    'South Carolina': ['45'],
    'South Dakota': ['46'],
    Tennessee: ['47'],
    Texas: ['48'],
    Utah: ['49'],
    Vermont: ['50'],
    Virginia: ['51'],
    Washington: ['53'],
    'West Virginia': ['54'],
    Wisconsin: ['55'],
    Wyoming: ['56'],
    Alaska: ['02'],
    Hawaii: ['15'],
  },
  UK: {
    'North East': ['UKC'],
    'North West': ['UKD'],
    'Yorkshire and The Humber': ['UKE'],
    'East Midlands': ['UKF'],
    'West Midlands': ['UKG'],
    'East of England': ['UKH'],
    London: ['UKI'],
    'South East': ['UKJ'],
    'South West': ['UKK'],
    'Northern Ireland': ['UKN'],
    Scotland: ['UKM'],
    Wales: ['UKL'],
  },
  DE: {
    'Baden-Württemberg': ['DE1'],
    Bayern: ['DE2'],
    Berlin: ['DE3'],
    Brandenburg: ['DE4'],
    Bremen: ['DE5'],
    Hamburg: ['DE6'],
    Hessen: ['DE7'],
    'Mecklenburg-Vorpommern': ['DE8'],
    Niedersachsen: ['DE9'],
    'Nordrhein-Westfalen': ['DEA'],
    'Rheinland-Pfalz': ['DEB'],
    Saarland: ['DEC'],
    Sachsen: ['DED'],
    'Sachsen-Anhalt': ['DEE'],
    'Schleswig-Holstein': ['DEF'],
    Thüringen: ['DEG'],
  },
  FR: {
    'Auvergne-Rhône-Alpes': ['FRK'],
    'Bourgogne-Franche-Comté': ['FRC'],
    Bretagne: ['FRH'],
    'Centre-Val de Loire': ['FRB'],
    Corse: ['FRM'],
    'Grand Est': ['FRF'],
    'Hauts-de-France': ['FRE'],
    Normandie: ['FRD'],
    'Nouvelle-Aquitaine': ['FRI'],
    Occitanie: ['FRJ'],
    'Pays de la Loire': ['FRG'],
    "Provence-Alpes-Côte d'Azur": ['FRL'],
    'Île-de-France': ['FR1'],
  },
  IT: {
    Abruzzo: ['ITF1'],
    Basilicata: ['ITF5'],
    Calabria: ['ITF6'],
    Campania: ['ITF3'],
    'Emilia-Romagna': ['ITH5'],
    'Friuli Venezia Giulia': ['ITH4'],
    Lazio: ['ITI4'],
    Liguria: ['ITC3'],
    Lombardia: ['ITC4'],
    Marche: ['ITI3'],
    Molise: ['ITF2'],
    Piemonte: ['ITC1'],
    Puglia: ['ITF4'],
    Sardegna: ['ITG2'],
    Sicilia: ['ITG1'],
    Toscana: ['ITI1'],
    'Trentino-Alto Adige': ['ITH1', 'ITH2'],
    Umbria: ['ITI2'],
    "Valle d'Aosta": ['ITC2'],
    Veneto: ['ITH3'],
  },
  ES: {
    Andalucía: ['ES61'],
    Aragón: ['ES24'],
    Canarias: ['ES70'],
    Cantabria: ['ES13'],
    'Castilla y León': ['ES41'],
    'Castilla-La Mancha': ['ES42'],
    'Cataluña/Catalunya': ['ES51'],
    'Ciudad Autónoma de Ceuta': ['ES63'],
    'Ciudad Autónoma de Melilla': ['ES64'],
    'Comunidad Foral de Navarra': ['ES22'],
    'Comunidad de Madrid': ['ES30'],
    'Comunitat Valenciana': ['ES52'],
    Extremadura: ['ES43'],
    Galicia: ['ES11'],
    'Illes Balears': ['ES53'],
    'La Rioja': ['ES23'],
    'País Vasco/Euskadi': ['ES21'],
    'Principado de Asturias': ['ES12'],
    'Región de Murcia': ['ES62'],
  },
  EA: {
    Austria: ['AT'],
    Belgium: ['BE'],
    Bulgaria: ['BG'],
    Croatia: ['HR'],
    Cyprus: ['CY'],
    Estonia: ['EE'],
    Finland: ['FI'],
    France: ['FR'],
    Germany: ['DE'],
    Greece: ['EL'],
    Ireland: ['IE'],
    Italy: ['IT'],
    Latvia: ['LV'],
    Lithuania: ['LT'],
    Luxembourg: ['LU'],
    Malta: ['MT'],
    Netherlands: ['NL'],
    Portugal: ['PT'],
    Slovakia: ['SK'],
    Slovenia: ['SI'],
    Spain: ['ES'],
  },
};

type EconomicRelease = RegionalReviewMarket['economics'][number];
export type RegionalMapObservation = {
  row: EconomicRelease['rows'][number];
  release: EconomicRelease;
  missingPeriods: string[];
};
export type RegionalMapReview = {
  codes: readonly string[];
  income: RegionalMapObservation[];
  wages: RegionalMapObservation[];
  politics: RegionalReviewMarket['politics'];
};

function incomeKind(release: EconomicRelease) {
  if (/^(bea-state-gdp-current-|eurostat-gdp-)/.test(release.id)) return 0;
  if (/^(ons-itl1-gva-cp-|eurostat-gva-)/.test(release.id)) return 1;
  return null;
}

function isWage(release: EconomicRelease) {
  return /^(bls-qcew-wages-|eurostat-compensation-)/.test(release.id);
}

function observations(codes: readonly string[], releases: EconomicRelease[]) {
  return codes.flatMap((code) => {
    const release = releases.find((candidate) =>
      candidate.rows.some((row) => row.code === code),
    );
    const row = release?.rows.find((candidate) => candidate.code === code);
    if (!release || !row) return [];
    return [
      {
        row,
        release,
        missingPeriods: [
          ...new Set(
            releases
              .filter(
                (candidate) =>
                  (candidate.period || '') > (release.period || '') &&
                  candidate.missing_rows?.some(
                    (missing) => missing.code === code,
                  ),
              )
              .map((candidate) => candidate.period || '未註明'),
          ),
        ],
      },
    ];
  });
}

export function reviewedStatisticalUnits(
  codes: readonly string[],
  review?: RegionalReviewMarket,
): RegionalMapReview {
  const releases = review?.economics ?? [];
  const latest = (a: EconomicRelease, b: EconomicRelease) =>
    (b.period || '').localeCompare(a.period || '');
  const income = releases
    .filter((release) => incomeKind(release) !== null)
    .sort((a, b) => incomeKind(a)! - incomeKind(b)! || latest(a, b));
  const wages = releases.filter(isWage).sort(latest);
  return {
    codes,
    income: observations(codes, income),
    wages: observations(codes, wages),
    politics: (review?.politics ?? []).filter((row) =>
      codes.includes(row.code),
    ),
  };
}

export function reviewedMapRegion(
  country: string,
  name: string,
  review?: RegionalReviewMarket,
) {
  return reviewedStatisticalUnits(
    mapStatisticalUnits[country]?.[name] ?? [],
    review,
  );
}

export function mapRegionScope(country: string, name: string) {
  if (country === 'UK' && ukEnglishRegions.includes(name))
    return '此為英格蘭 ITL1 區域；地圖使用 ONS 2021 邊界與明確代碼對照，不代表獨立權力下放政府，也不以英國首相或 London 市長代理區域首長。';
  if (country === 'IT' && name === 'Trentino-Alto Adige')
    return '此地圖大區包含 Bolzano/Bozen 與 Trento 兩個自治省；以下分列 GDP、工時報酬及省首長，不平均薪資或將兩省首長標成大區首長。';
  return '';
}

export function outsideMapUnits(
  country: string,
  review?: RegionalReviewMarket,
) {
  const mapped = new Set(
    Object.values(mapStatisticalUnits[country] ?? {}).flat(),
  );
  const available = new Map<string, string>();
  for (const release of review?.economics ?? []) {
    if (incomeKind(release) === null && !isWage(release)) continue;
    for (const row of release.rows) available.set(row.code, row.name);
  }
  for (const row of review?.politics ?? []) available.set(row.code, row.name);
  return [...available]
    .filter(([code]) => !mapped.has(code))
    .map(([code, name]) => ({ code, name }));
}

export function mapReviewSummary(review: RegionalMapReview) {
  const income =
    review.income.length === 1
      ? `${review.income[0].release.title} ${review.income[0].row.value.toLocaleString('en-US')} ${review.income[0].release.unit}（${review.income[0].release.period}）`
      : review.income.length
        ? `經濟總量分列 ${review.income.length} 個統計區`
        : 'GDP／GVA 待核實';
  const wage =
    review.wages.length === 1
      ? `${review.wages[0].release.title} ${review.wages[0].row.value.toLocaleString('en-US')} ${review.wages[0].release.unit}（${review.wages[0].release.period}）`
      : review.wages.length
        ? `薪資分列 ${review.wages.length} 個統計區`
        : '逐區薪資待核實';
  const politics =
    review.politics.map((row) => `${row.office}：${row.holder}`).join('；') ||
    '地方首長待核實或無對應職位';
  return `${income}；${wage}；${politics}`;
}
