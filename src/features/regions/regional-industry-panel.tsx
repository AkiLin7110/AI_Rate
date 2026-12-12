import { fetchWithTimeout } from '@/shared/api-client';
import { lazy, Suspense, useEffect, useState } from 'react';
import {
  Missing,
  Panel,
  Source,
  SourceLinks,
  button,
  countryNames,
  input,
} from '../../shared/workspace-helpers';
import type {
  ReferenceGeometry,
  ReferenceMap,
  RegionalDemographicRow,
  RegionalHeatmapMetric,
  RegionalMarketSnapshot,
  RegionalReviewMarket,
  RegionalSnapshotDetail,
  RegionalStructureSnapshot,
  VerifiedRegionalIndustry,
} from '../workspace/workspace-types';
import {
  regionalRestorationInventory,
  restorationLabels,
  type RegionalSection,
} from './regional-restoration';
import { ReviewedEconomics, ReviewPending } from './reviewed-regional-data';
import {
  mapRegionScope,
  mapReviewSummary,
  outsideMapUnits,
  reviewedMapRegion,
  reviewedStatisticalUnits,
  ukEnglishRegions,
} from './regional-map-data';
import { RegionalMapDetails } from './regional-map-details';
import { RegionalMapOverview } from './regional-map-overview';
import { regionalMapColors, type MapColorMetric } from './regional-map-colors';
import { RegionalMapLegend } from './regional-map-legend';

function RegionReferenceMap({
  country,
  map,
  review,
  onOpenPolitics,
}: {
  country: string;
  map: ReferenceMap;
  review?: RegionalReviewMarket;
  onOpenPolitics?: (region?: string) => void;
}) {
  const [geometry, setGeometry] = useState<ReferenceGeometry | null>(null);
  const [selected, setSelected] = useState('');
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [colorMetric, setColorMetric] =
    useState<Exclude<MapColorMetric, 'politics'>>('income');
  const [colorCohort, setColorCohort] = useState('');
  useEffect(() => {
    const abort = new AbortController();
    async function load() {
      try {
        setError('');
        setGeometry(null);
        const response = await fetchWithTimeout(map.asset, {
          signal: abort.signal,
        });
        if (!response.ok)
          throw new Error(`區域地圖暫時無法載入（HTTP ${response.status}）。`);
        const raw = await response.arrayBuffer();
        const fingerprint = Array.from(
          new Uint8Array(await crypto.subtle.digest('SHA-256', raw)),
        )
          .map((b) => b.toString(16).padStart(2, '0'))
          .join('');
        if (fingerprint !== map.asset_sha256)
          throw new Error('地圖版本不一致，請重新載入頁面。');
        const data: ReferenceGeometry = JSON.parse(
          new TextDecoder().decode(raw),
        );
        if (data.country !== country || data.regions.length !== map.unit_count)
          throw new Error('地圖的國家或區域範圍不一致。');
        if (!abort.signal.aborted) {
          setGeometry(data);
          setSelected((current) =>
            data.regions.some((region) => region.id === current) ? current : '',
          );
        }
      } catch (reason) {
        if (!abort.signal.aborted)
          setError(reason instanceof Error ? reason.message : '地圖讀取失敗。');
      }
    }
    void load();
    return () => abort.abort();
  }, [country, map.asset, map.asset_sha256, map.unit_count, retry]);
  const active = geometry?.regions.find((region) => region.id === selected);
  const outsideUnits = outsideMapUnits(country, review);
  const outside = selected.startsWith('stat:')
    ? outsideUnits.find((unit) => unit.code === selected.slice(5))
    : undefined;
  const activeReview = outside
    ? reviewedStatisticalUnits([outside.code], review)
    : reviewedMapRegion(country, active?.name ?? '', review);
  const coverage = (geometry?.regions ?? []).map((region) =>
    reviewedMapRegion(country, region.name, review),
  );
  const colors = regionalMapColors(coverage, colorMetric, colorCohort);
  const leadingRegions = coverage
    .flatMap((row, index) =>
      colors.paints[index].status === 'value' && geometry
        ? [
            {
              region: geometry.regions[index],
              value: row[colorMetric][0].row.value,
            },
          ]
        : [],
    )
    .sort((a, b) => b.value - a.value)
    .slice(0, 3);
  return (
    <Panel title={map.title}>
      <div data-region-map={country} className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p className="text-sm text-slate-700">
            {map.classification} · {map.unit_count} 區
          </p>
          <span className="rounded-full border bg-cyan-50 px-3 py-1 text-xs text-cyan-800">
            邊界年份 {map.vintage}
          </span>
        </div>
        <p className="text-xs leading-5 text-slate-600">
          點選地圖、使用選單或鍵盤查看逐區 GDP／GVA、薪資與工時報酬。
          行政單位對照供資料查閱；地圖邊界年份與官方統計分類可能不同，數值範圍以各來源為準。
        </p>
        {error ? (
          <div>
            <Missing reason={error} />
            <button
              className={button}
              onClick={() => setRetry((value) => value + 1)}
            >
              重新讀取地圖
            </button>
          </div>
        ) : !geometry ? (
          <output className="block py-10 text-center text-sm text-slate-500">
            正在載入區域地圖…
          </output>
        ) : (
          <>
            <RegionalMapLegend
              metric={colorMetric}
              onMetric={(metric) => {
                setColorMetric(metric);
                setColorCohort('');
              }}
              colors={colors}
              onCohort={setColorCohort}
            />
            {!!leadingRegions.length && colors.cohort && (
              <section
                aria-label="同版本區域前三"
                className="rounded-lg border bg-slate-50 p-3"
              >
                <h3 className="text-sm font-semibold">
                  {colors.cohort.title} · 前三個可比較選區
                </h3>
                <ol className="mt-2 grid gap-2 text-xs sm:grid-cols-3">
                  {leadingRegions.map(({ region, value }) => (
                    <li key={region.id} className="min-w-0">
                      <button
                        type="button"
                        className="text-left font-semibold text-cyan-800 underline"
                        onClick={() => setSelected(region.id)}
                      >
                        {region.name}
                      </button>
                      <p className="mt-1 font-mono">
                        {value.toLocaleString('en-US', {
                          maximumFractionDigits: 3,
                        })}{' '}
                        {colors.cohort?.unit}
                      </p>
                    </li>
                  ))}
                </ol>
              </section>
            )}
            <svg
              viewBox={country === 'UK' ? '200 0 240 360' : '0 0 640 360'}
              aria-label={`${countryNames[country]}可點選的區域地圖`}
              className={`w-full rounded-xl border bg-slate-50 ${country === 'UK' ? 'max-h-[700px]' : ''}`}
              data-map-geometry={country}
              data-map-layer={colorMetric}
              data-map-cohort={colors.cohort?.id}
            >
              <title>{map.title}</title>
              <desc>
                {map.scope}
                。可透過下方選單或點選區域查看已核對資料、期間與來源。
              </desc>
              {geometry.regions.map((region, index) => (
                <path
                  key={region.id}
                  d={region.path}
                  role="graphics-symbol"
                  tabIndex={0}
                  aria-label={region.name}
                  aria-current={selected === region.id ? true : undefined}
                  data-region-id={region.id}
                  fill={colors.paints[index].fill}
                  data-color-status={colors.paints[index].status}
                  fillRule="evenodd"
                  stroke={
                    selected === region.id
                      ? '#0f172a'
                      : country === 'UK'
                        ? '#64748b'
                        : '#ffffff'
                  }
                  strokeWidth={selected === region.id ? 2.5 : 0.8}
                  vectorEffect="non-scaling-stroke"
                  className="cursor-pointer outline-none transition-colors hover:stroke-slate-900 focus:stroke-slate-900"
                  onClick={() => setSelected(region.id)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      setSelected(region.id);
                    }
                  }}
                >
                  <title>
                    {region.name} · {colors.paints[index].label} ·{' '}
                    {mapReviewSummary(
                      reviewedMapRegion(country, region.name, review),
                    )}
                  </title>
                </path>
              ))}
              {country === 'UK' &&
                geometry.regions
                  .filter((region) => ukEnglishRegions.includes(region.name))
                  .map((region) => (
                    <g
                      key={`label-${region.id}`}
                      aria-hidden="true"
                      pointerEvents="none"
                    >
                      {region.name === 'London' && (
                        <line
                          x1={region.label_x}
                          y1={region.label_y}
                          x2={region.label_x + 16}
                          y2={region.label_y - 5}
                          stroke="#475569"
                          strokeWidth="0.7"
                        />
                      )}
                      <text
                        key={`label-${region.id}`}
                        x={region.label_x + (region.name === 'London' ? 18 : 0)}
                        y={
                          region.label_y +
                          (region.name === 'London'
                            ? -6
                            : region.name === 'South East'
                              ? 8
                              : 0)
                        }
                        textAnchor="middle"
                        dominantBaseline="middle"
                        fontSize="8"
                        fontWeight="700"
                        fill="#0f172a"
                        stroke="white"
                        strokeWidth="2"
                        paintOrder="stroke"
                        pointerEvents="none"
                        aria-hidden="true"
                        data-uk-region-label={region.id}
                      >
                        {ukEnglishRegions.indexOf(region.name) + 1}
                      </text>
                    </g>
                  ))}
              {geometry.panels.map((panel) => (
                <text
                  key={panel.name}
                  x={panel.x}
                  y={panel.y}
                  fill="#64748b"
                  fontSize="10"
                >
                  {panel.name}
                </text>
              ))}
            </svg>
            {country === 'UK' && (
              <div
                aria-label="英格蘭九區圖例"
                className="rounded-lg border bg-slate-50 p-3"
              >
                <p className="mb-2 text-xs text-slate-600">
                  英格蘭九區（ITL1
                  區域，非九個自治政府）；數字對照圖上邊界，點選名稱查看資料。
                </p>
                <div className="grid gap-2 sm:grid-cols-3">
                  {ukEnglishRegions.map((name, index) => (
                    <button
                      key={name}
                      type="button"
                      className={`${button} text-left`}
                      onClick={() =>
                        setSelected(
                          geometry.regions.find(
                            (region) => region.name === name,
                          )?.id || '',
                        )
                      }
                    >
                      {index + 1}. {name}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="flex flex-wrap items-end gap-3">
              <label className="w-full max-w-lg text-sm font-medium text-slate-700">
                選擇區域
                <select
                  aria-label="地圖區域"
                  className={`${input} mt-2`}
                  value={selected}
                  onChange={(event) => setSelected(event.target.value)}
                >
                  <option value="">請選擇區域</option>
                  {geometry.regions.map((region) => (
                    <option key={region.id} value={region.id}>
                      {region.name}
                    </option>
                  ))}
                  {!!outsideUnits.length && (
                    <optgroup label="地圖範圍外的已核對地區">
                      {outsideUnits.map((unit) => (
                        <option key={unit.code} value={`stat:${unit.code}`}>
                          {unit.name}（未繪入地圖）
                        </option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </label>
              {(active || outside) && (
                <button
                  type="button"
                  className={button}
                  onClick={() => setSelected('')}
                >
                  返回區域概覽
                </button>
              )}
            </div>
            {active || outside ? (
              <RegionalMapDetails
                title={active?.name ?? outside!.name}
                review={activeReview}
                scopeNote={
                  active ? mapRegionScope(country, active.name) : undefined
                }
                outsideMap={Boolean(outside)}
                onOpenPolitics={
                  onOpenPolitics ? () => onOpenPolitics(selected) : undefined
                }
              />
            ) : (
              <RegionalMapOverview
                countryName={countryNames[country] || country}
                rows={[
                  ...geometry.regions.map((region, index) => ({
                    id: region.id,
                    name: region.name,
                    review: coverage[index],
                  })),
                  ...outsideUnits.map((unit) => ({
                    id: `stat:${unit.code}`,
                    name: unit.name,
                    review: reviewedStatisticalUnits([unit.code], review),
                    outsideMap: true,
                  })),
                ]}
                onSelect={setSelected}
              />
            )}
          </>
        )}
        <p className="text-xs leading-5 text-slate-600">{map.scope}</p>
        <p className="text-xs leading-5 text-slate-500">
          {map.note.replace('顏色不代表政黨或經濟數值。', '')}{' '}
          著色依上方已核實資料與圖例，僅用於本頁概覽。
        </p>
        <p className="text-xs text-slate-600">
          <a
            href={
              country === 'US'
                ? 'https://www.census.gov/'
                : country === 'UK'
                  ? 'https://www.ons.gov.uk/methodology/geography/licences/'
                  : 'https://www.geoboundaries.org/'
            }
            target="_blank"
            rel="noreferrer"
            className="text-cyan-700 underline"
          >
            {map.attribution}
          </a>{' '}
          · <Source url={map.license_url} label="圖資授權" />
        </p>
        <details className="text-xs">
          <summary className="cursor-pointer font-semibold text-slate-600">
            邊界來源與年份
          </summary>
          <SourceLinks sources={map.sources} />
        </details>
      </div>
    </Panel>
  );
}

function SnapshotValue({
  value,
}: {
  value?:
    | string
    | { total: number; unit: string; period?: string; source?: string };
}) {
  if (!value) return <span>—</span>;
  if (typeof value === 'string') return <span>{value}</span>;
  return (
    <>
      <span>
        {value.total} {value.unit}
      </span>
      {value.period && (
        <span className="mt-1 block text-xs font-normal text-slate-500">
          {value.period}
          {value.source ? ` · ${value.source}` : ''}
        </span>
      )}
    </>
  );
}

const regionalNameAliases: Record<string, Record<string, string>> = {
  UK: {
    'greater london': 'london',
    'yorkshire humber': 'yorkshire and the humber',
    'yorkshire and humber': 'yorkshire and the humber',
  },
  DE: {
    bavaria: 'bayern',
    hesse: 'hessen',
    'lower saxony': 'niedersachsen',
    'north rhine westphalia': 'nordrhein westfalen',
  },
  FR: {
    paca: 'provence alpes cote d azur',
    'ile de france': 'ile de france',
    'centre val de loire': 'centre val de loire',
  },
  IT: {
    'valle d aosta vallee d aoste': 'valle d aosta',
    'friuli venezia giulia': 'friuli venezia giulia',
  },
  ES: {
    andalusia: 'andalucia',
    'basque country': 'pais vasco',
    'pais vasco euskadi': 'pais vasco',
    catalonia: 'cataluna',
    'cataluna catalunya': 'cataluna',
    'ciudad autonoma de ceuta': 'ciudad de ceuta',
    'ciudad autonoma de melilla': 'ciudad de melilla',
    'community of madrid': 'comunidad de madrid',
    'valencian community': 'comunitat valenciana',
  },
};

function normalizeRegionalName(value: string) {
  return value
    .split(/\s+\(/)[0]
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/&/g, ' and ')
    .replace(/[’']/g, ' ')
    .replace(/[^a-zA-Z0-9]+/g, ' ')
    .trim()
    .toLowerCase();
}

function regionalKey(country: string, value: string) {
  const normalized = normalizeRegionalName(value);
  return regionalNameAliases[country]?.[normalized] ?? normalized;
}

function mixHex(from: string, to: string, amount: number) {
  const start = from
    .match(/[a-f\d]{2}/gi)
    ?.map((hex) => Number.parseInt(hex, 16)) ?? [226, 232, 240];
  const end = to
    .match(/[a-f\d]{2}/gi)
    ?.map((hex) => Number.parseInt(hex, 16)) ?? [14, 116, 144];
  const normalizedAmount = Math.max(0, Math.min(amount, 1));
  const channel = (index: number) =>
    Math.round(start[index] + (end[index] - start[index]) * normalizedAmount)
      .toString(16)
      .padStart(2, '0');
  return `#${channel(0)}${channel(1)}${channel(2)}`;
}

const heatmapMetricConfig: Record<
  Exclude<RegionalHeatmapMetric, 'industry'>,
  { label: string; low: string; high: string; suffix: string }
> = {
  population: {
    label: '人口占比',
    low: '#cffafe',
    high: '#0e7490',
    suffix: '%',
  },
  gdp: { label: 'GDP 占比', low: '#e0e7ff', high: '#4338ca', suffix: '%' },
  productivity: {
    label: 'GDP／人口占比比值',
    low: '#d1fae5',
    high: '#047857',
    suffix: 'x',
  },
  wage: { label: '薪資水準', low: '#fef3c7', high: '#b45309', suffix: '' },
};

const industryColors: Record<string, string> = {
  '金融、地產與專業服務': '#4f46e5',
  製造與工業: '#ea580c',
  '貿易、運輸與數位': '#0891b2',
  公共與個人服務: '#64748b',
  農業: '#65a30d',
  營造: '#b45309',
  其他: '#7c3aed',
};

function industryGroup(value?: string) {
  const normalized = value?.toLowerCase() ?? '';
  if (
    normalized.includes('finance') ||
    normalized.includes('real estate') ||
    normalized.includes('professional')
  )
    return '金融、地產與專業服務';
  if (normalized.includes('industry') || normalized.includes('manufactur'))
    return '製造與工業';
  if (
    normalized.includes('trade') ||
    normalized.includes('transport') ||
    normalized.includes('digital')
  )
    return '貿易、運輸與數位';
  if (normalized.includes('public') || normalized.includes('personal service'))
    return '公共與個人服務';
  if (normalized.includes('agricultur')) return '農業';
  if (normalized.includes('construction')) return '營造';
  return value ? '其他' : '';
}

function RegionalSnapshotHeatmap({
  country,
  map,
  snapshot,
}: {
  country: string;
  map: ReferenceMap;
  snapshot: RegionalMarketSnapshot;
}) {
  const [geometry, setGeometry] = useState<ReferenceGeometry | null>(null);
  const [metric, setMetric] = useState<RegionalHeatmapMetric>('population');
  const [selected, setSelected] = useState('');
  const [selectedDetail, setSelectedDetail] = useState('');
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const demographics = snapshot.demographics;
  const demographicRows = demographics?.regions ?? [];
  const details = (snapshot.administration?.regions ?? []).filter(
    (region): region is RegionalSnapshotDetail => typeof region !== 'string',
  );

  useEffect(() => {
    const abort = new AbortController();
    async function load() {
      try {
        setError('');
        const response = await fetchWithTimeout(map.asset, {
          signal: abort.signal,
        });
        if (!response.ok)
          throw new Error(`區域地圖暫時無法載入（HTTP ${response.status}）。`);
        const raw = await response.arrayBuffer();
        const fingerprint = Array.from(
          new Uint8Array(await crypto.subtle.digest('SHA-256', raw)),
        )
          .map((byte) => byte.toString(16).padStart(2, '0'))
          .join('');
        if (fingerprint !== map.asset_sha256)
          throw new Error('地圖版本不一致，請重新載入頁面。');
        const data: ReferenceGeometry = JSON.parse(
          new TextDecoder().decode(raw),
        );
        if (data.country !== country || data.regions.length !== map.unit_count)
          throw new Error('地圖的國家或區域範圍不一致。');
        if (!abort.signal.aborted) setGeometry(data);
      } catch (reason) {
        if (!abort.signal.aborted)
          setError(reason instanceof Error ? reason.message : '地圖讀取失敗。');
      }
    }
    void load();
    return () => abort.abort();
  }, [country, map.asset, map.asset_sha256, map.unit_count, retry]);

  const demographicByRegion = new Map<string, RegionalDemographicRow>();
  demographicRows.forEach((row) =>
    demographicByRegion.set(regionalKey(country, row.name), row),
  );
  const detailByRegion = new Map<string, RegionalSnapshotDetail>();
  details.forEach((row) =>
    detailByRegion.set(regionalKey(country, row.name), row),
  );
  const datumFor = (name: string) => {
    const key = regionalKey(country, name);
    const demographic = demographicByRegion.get(key);
    const detail = detailByRegion.get(key);
    const productivity =
      demographic && demographic.pop_share_pct > 0
        ? demographic.gdp_share_pct / demographic.pop_share_pct
        : null;
    const industry = detail?.dominant_industry ?? demographic?.main_industries;
    return {
      demographic,
      detail,
      productivity,
      industry,
      industryGroup: industryGroup(industry),
    };
  };
  const numericValue = (name: string) => {
    const datum = datumFor(name);
    if (metric === 'population')
      return datum.demographic?.pop_share_pct ?? null;
    if (metric === 'gdp') return datum.demographic?.gdp_share_pct ?? null;
    if (metric === 'productivity') return datum.productivity;
    if (metric === 'wage') return datum.detail?.wage_level ?? null;
    return null;
  };
  const numericValues =
    metric === 'wage'
      ? details.map((row) => row.wage_level)
      : (geometry?.regions
          .map((region) => numericValue(region.name))
          .filter((value): value is number => value !== null) ?? []);
  const minimum = numericValues.length ? Math.min(...numericValues) : 0;
  const maximum = numericValues.length ? Math.max(...numericValues) : 0;
  const fillFor = (name: string) => {
    const datum = datumFor(name);
    if (metric === 'industry')
      return datum.industryGroup
        ? industryColors[datum.industryGroup]
        : '#e2e8f0';
    const value = numericValue(name);
    if (value === null) return '#e2e8f0';
    const config = heatmapMetricConfig[metric];
    const scale =
      maximum === minimum
        ? 0.7
        : 0.18 + ((value - minimum) / (maximum - minimum)) * 0.82;
    return mixHex(config.low, config.high, scale);
  };
  const activeGeometry = geometry?.regions.find(
    (region) => region.id === selected,
  );
  const activeDetail = selectedDetail
    ? detailByRegion.get(selectedDetail)
    : undefined;
  const activeDatum = activeGeometry
    ? datumFor(activeGeometry.name)
    : activeDetail
      ? datumFor(activeDetail.name)
      : null;
  const activeName = activeGeometry?.name ?? activeDetail?.name;
  const coveredRegions =
    geometry?.regions.filter((region) =>
      metric === 'industry'
        ? Boolean(datumFor(region.name).industryGroup)
        : numericValue(region.name) !== null,
    ).length ?? 0;
  const metrics: Array<[RegionalHeatmapMetric, string]> = [
    ['population', '人口占比'],
    ['gdp', 'GDP 占比'],
    ['productivity', 'GDP／人口占比比值'],
    ['wage', '薪資水準'],
    ['industry', '主導產業'],
  ];
  const wageUnit = details.find((row) => row.wage_unit)?.wage_unit ?? '';
  const formatNumericValue = (value: number) =>
    metric === 'wage'
      ? `${value.toLocaleString('en-US', { maximumFractionDigits: 1 })}${wageUnit ? ` ${wageUnit}` : ''}`
      : `${value.toFixed(metric === 'productivity' ? 2 : 1)}${heatmapMetricConfig[metric as Exclude<RegionalHeatmapMetric, 'industry'>].suffix}`;
  const sortedWageDetails = [...details].sort(
    (left, right) => right.wage_level - left.wage_level,
  );
  const visibleIndustries = Array.from(
    new Set(
      geometry?.regions
        .map((region) => datumFor(region.name).industryGroup)
        .filter(Boolean) as string[],
    ),
  );

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 sm:p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-900">區域熱度地圖</p>
          <p className="mt-1 text-xs leading-5 text-slate-500">
            顏色深淺代表同一國家內的相對高低；灰色為沒有同版次數值。
          </p>
        </div>
        <span className="rounded-full border bg-white px-3 py-1 text-xs text-slate-600">
          {metric === 'wage'
            ? `${details.length}/${details.length} 個薪資行政區`
            : `${coveredRegions}/${geometry?.regions.length ?? map.unit_count} 區有資料`}
        </span>
      </div>
      <div
        className="mt-3 flex max-w-full gap-2 overflow-x-auto"
        role="tablist"
        aria-label="區域熱度地圖指標"
      >
        {metrics.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={metric === key}
            className={`${button} shrink-0 ${metric === key ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-800' : 'bg-white'}`}
            onClick={() => setMetric(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {error ? (
        <div className="mt-4">
          <div>
            <Missing reason={error} />
            <button
              className={button}
              onClick={() => setRetry((value) => value + 1)}
            >
              重新讀取地圖
            </button>
          </div>
        </div>
      ) : !geometry ? (
        <output className="block py-12 text-center text-sm text-slate-500">
          正在載入熱度地圖…
        </output>
      ) : (
        <>
          <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_260px]">
            <div>
              <svg
                viewBox="0 0 640 360"
                aria-label={`${countryNames[country]}${metrics.find(([key]) => key === metric)?.[1] ?? ''}熱度地圖`}
                className="max-h-[520px] w-full rounded-xl border bg-white shadow-inner"
                data-regional-heatmap={country}
              >
                <title>
                  {snapshot.name} ·{' '}
                  {metrics.find(([key]) => key === metric)?.[1]} heatmap
                </title>
                <desc>
                  點選區域可查看人口、GDP
                  與主要產業資料。灰色區域為沒有同版次數值。
                </desc>
                {geometry.regions.map((region) => {
                  const datum = datumFor(region.name);
                  const value = numericValue(region.name);
                  const display =
                    metric === 'industry'
                      ? datum.industryGroup || '無同版次資料'
                      : value === null
                        ? '無同版次資料'
                        : formatNumericValue(value);
                  return (
                    <path
                      key={region.id}
                      d={region.path}
                      role="graphics-symbol"
                      tabIndex={0}
                      aria-label={`${region.name}，${metrics.find(([key]) => key === metric)?.[1]}：${display}`}
                      aria-current={selected === region.id ? true : undefined}
                      data-region-id={region.id}
                      fill={fillFor(region.name)}
                      fillRule="evenodd"
                      stroke={selected === region.id ? '#0f172a' : '#ffffff'}
                      strokeWidth={selected === region.id ? 2.25 : 0.9}
                      vectorEffect="non-scaling-stroke"
                      className="cursor-pointer outline-none transition-opacity hover:opacity-80 focus:opacity-80"
                      onClick={() => {
                        setSelected(region.id);
                        setSelectedDetail('');
                      }}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          setSelected(region.id);
                          setSelectedDetail('');
                        }
                      }}
                    >
                      <title>
                        {region.name} · {display}
                      </title>
                    </path>
                  );
                })}
                {geometry.panels.map((panel) => (
                  <text
                    key={panel.name}
                    x={panel.x}
                    y={panel.y}
                    fill="#64748b"
                    fontSize="10"
                  >
                    {panel.name}
                  </text>
                ))}
              </svg>
              {metric === 'industry' ? (
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[11px] text-slate-600">
                  {visibleIndustries.map((label) => (
                    <span
                      key={label}
                      className="inline-flex items-center gap-1.5"
                    >
                      <span
                        className="size-2.5 rounded-sm"
                        style={{ backgroundColor: industryColors[label] }}
                      />
                      {label}
                    </span>
                  ))}
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2.5 rounded-sm bg-slate-200" />
                    無同版次資料
                  </span>
                </div>
              ) : (
                <div className="mt-3 flex items-center gap-3 text-[11px] text-slate-500">
                  <span>{formatNumericValue(minimum)}</span>
                  <div
                    className="h-2 flex-1 rounded-full"
                    style={{
                      background: `linear-gradient(90deg, ${heatmapMetricConfig[metric].low}, ${heatmapMetricConfig[metric].high})`,
                    }}
                  />
                  <span>{formatNumericValue(maximum)}</span>
                  <span className="inline-flex items-center gap-1">
                    <span className="size-2.5 rounded-sm bg-slate-200" />
                    無資料
                  </span>
                </div>
              )}
            </div>
            <aside
              aria-live="polite"
              className="rounded-xl border bg-white p-4"
            >
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">
                區域快照
              </p>
              <h3 className="mt-2 text-lg font-semibold text-slate-950">
                {activeName ?? '點選地圖或行政區'}
              </h3>
              {!activeName ? (
                <p className="mt-2 text-xs leading-5 text-slate-500">
                  可用滑鼠、觸控或鍵盤 Enter／空白鍵查看詳情。
                </p>
              ) : !activeDatum?.demographic && !activeDatum?.detail ? (
                <p className="mt-3 rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-600">
                  此地圖區域尚無同版次的人口、GDP 或產業快照。
                </p>
              ) : (
                <div className="mt-4 space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded-lg bg-cyan-50 p-2.5">
                      <p className="text-cyan-800">人口占比</p>
                      <p className="mt-1 font-mono text-base font-bold">
                        {activeDatum.demographic
                          ? `${activeDatum.demographic.pop_share_pct.toFixed(1)}%`
                          : '—'}
                      </p>
                    </div>
                    <div className="rounded-lg bg-indigo-50 p-2.5">
                      <p className="text-indigo-800">GDP 占比</p>
                      <p className="mt-1 font-mono text-base font-bold">
                        {activeDatum.demographic
                          ? `${activeDatum.demographic.gdp_share_pct.toFixed(1)}%`
                          : '—'}
                      </p>
                    </div>
                  </div>
                  <div className="rounded-lg border p-3">
                    <p className="text-slate-500">人口數</p>
                    <p className="mt-1 font-mono font-semibold text-slate-900">
                      {activeDatum.demographic?.population || '—'}
                    </p>
                  </div>
                  <div className="rounded-lg border p-3">
                    <p className="text-slate-500">GDP／人口占比比值</p>
                    <p className="mt-1 font-mono font-semibold text-slate-900">
                      {activeDatum.productivity === null
                        ? '—'
                        : `${activeDatum.productivity.toFixed(2)}x`}
                    </p>
                  </div>
                  <div className="rounded-lg border border-amber-100 bg-amber-50/60 p-3">
                    <p className="text-amber-800">薪資快照</p>
                    <p className="mt-1 font-mono font-semibold text-slate-900">
                      {activeDatum.detail
                        ? activeDatum.detail.wage_level.toLocaleString(
                            'en-US',
                            { maximumFractionDigits: 1 },
                          )
                        : '—'}
                    </p>
                    {activeDatum.detail && (
                      <p className="mt-1 text-[10px] leading-4 text-slate-500">
                        {activeDatum.detail.wage_unit} ·{' '}
                        {activeDatum.detail.economic_period}
                      </p>
                    )}
                  </div>
                  <div className="rounded-lg border p-3">
                    <p className="text-slate-500">主導產業</p>
                    <p className="mt-1 font-semibold leading-5 text-slate-900">
                      {activeDatum.detail?.dominant_industry ??
                        activeDatum.demographic?.main_industries ??
                        '—'}
                    </p>
                  </div>
                </div>
              )}
            </aside>
          </div>
          {metric === 'wage' && (
            <div className="mt-5 rounded-xl border bg-white p-3 sm:p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    完整行政區薪資熱度矩陣
                  </h3>
                  <p className="mt-1 text-xs leading-5 text-slate-500">
                    由高至低排列；當薪資統計分類比地圖邊界更細時，以此矩陣呈現全部資料。
                  </p>
                </div>
                <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-900">
                  {details.length}/{details.length} 已顯示
                </span>
              </div>
              {coveredRegions < details.length && (
                <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs leading-5 text-amber-950">
                  現有地圖可精確套合 {coveredRegions} 個區域；其餘{' '}
                  {details.length - coveredRegions}{' '}
                  個較細分類或海外區已完整列在下方，不強行配對到錯誤邊界。
                </p>
              )}
              <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {sortedWageDetails.map((row) => {
                  const rowKey = regionalKey(country, row.name);
                  const midpoint = minimum + (maximum - minimum) * 0.58;
                  const foreground =
                    row.wage_level >= midpoint ? '#ffffff' : '#0f172a';
                  return (
                    <button
                      key={row.code}
                      type="button"
                      aria-pressed={selectedDetail === rowKey}
                      className={`rounded-lg border p-3 text-left shadow-sm transition-transform hover:-translate-y-0.5 focus:outline-none focus:ring-2 focus:ring-slate-900 ${selectedDetail === rowKey ? 'ring-2 ring-slate-950' : ''}`}
                      style={{
                        backgroundColor: fillFor(row.name),
                        color: foreground,
                      }}
                      onClick={() => {
                        setSelected('');
                        setSelectedDetail(rowKey);
                      }}
                    >
                      <span className="block text-xs font-semibold leading-5">
                        {row.name}
                      </span>
                      <span className="mt-1 block font-mono text-base font-bold">
                        {row.wage_level.toLocaleString('en-US', {
                          maximumFractionDigits: 1,
                        })}
                      </span>
                      <span className="mt-1 block text-[10px] opacity-80">
                        {row.wage_unit} · {row.economic_period}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}
      <p className="mt-3 text-[11px] leading-5 text-slate-500">
        {map.classification} · 邊界年份 {map.vintage} · {map.scope}
      </p>
    </div>
  );
}

export function RestoredRegionalTables({
  snapshot,
  country,
  map,
}: {
  snapshot?: RegionalMarketSnapshot;
  country: string;
  map: ReferenceMap;
}) {
  if (!snapshot) return <Missing reason="找不到原始區域資料快照。" />;
  const demographics = snapshot.demographics;
  const regions = demographics?.regions ?? [];
  const details = (snapshot.administration?.regions ?? []).filter(
    (region): region is RegionalSnapshotDetail => typeof region !== 'string',
  );
  return (
    <div className="space-y-4">
      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-950">
        原工作區歷史快照已恢復，尚未逐列重新核實。GDP／人口占比比值為 Desk
        計算： GDP 占比 ÷ 人口占比；不是官方勞動生產力，原始期間及版次可能不同。
      </p>
      {demographics && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-cyan-100 bg-cyan-50 p-4">
              <p className="text-xs font-medium text-cyan-800">全國人口</p>
              <p className="mt-1 text-xl font-semibold text-slate-950">
                <SnapshotValue value={demographics.national_population} />
              </p>
            </div>
            <div className="rounded-xl border border-indigo-100 bg-indigo-50 p-4">
              <p className="text-xs font-medium text-indigo-800">名目 GDP</p>
              <p className="mt-1 text-xl font-semibold text-slate-950">
                <SnapshotValue
                  value={demographics.national_gdp ?? demographics.nominal_gdp}
                />
              </p>
            </div>
          </div>
          {!!regions.length && (
            <RegionalSnapshotHeatmap
              country={country}
              map={map}
              snapshot={snapshot}
            />
          )}
          {!!regions.length && (
            <details className="rounded-xl border bg-white">
              <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-slate-800">
                查看 {regions.length} 個重點區域的完整數據表
              </summary>
              <div className="overflow-x-auto border-t">
                <table className="w-full min-w-[880px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs text-slate-600">
                    <tr>
                      <th className="px-4 py-3">區域／行政區</th>
                      <th className="px-4 py-3">人口數</th>
                      <th className="px-4 py-3">人口占比</th>
                      <th className="px-4 py-3">GDP 占比</th>
                      <th className="px-4 py-3">GDP／人口占比比值</th>
                      <th className="px-4 py-3">核心支柱產業</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {regions.map((region) => {
                      const ratio =
                        region.pop_share_pct > 0
                          ? region.gdp_share_pct / region.pop_share_pct
                          : null;
                      return (
                        <tr key={region.name} className="align-top">
                          <td className="px-4 py-3 font-semibold text-slate-900">
                            {region.name}
                          </td>
                          <td className="px-4 py-3 font-mono text-xs">
                            {region.population || '—'}
                          </td>
                          <td className="px-4 py-3">
                            <span className="font-mono font-semibold">
                              {region.pop_share_pct.toFixed(1)}%
                            </span>
                            <div className="mt-1 h-1.5 w-24 overflow-hidden rounded-full bg-slate-100">
                              <div
                                className="h-full rounded-full bg-cyan-500"
                                style={{
                                  width: `${Math.min(region.pop_share_pct * 2, 100)}%`,
                                }}
                              />
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <span className="font-mono font-semibold text-indigo-800">
                              {region.gdp_share_pct.toFixed(1)}%
                            </span>
                            <div className="mt-1 h-1.5 w-24 overflow-hidden rounded-full bg-slate-100">
                              <div
                                className="h-full rounded-full bg-indigo-500"
                                style={{
                                  width: `${Math.min(region.gdp_share_pct * 2, 100)}%`,
                                }}
                              />
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <span
                              className={`rounded-full px-2 py-1 font-mono text-xs ${ratio !== null && ratio >= 1.2 ? 'bg-emerald-50 text-emerald-800' : ratio !== null && ratio <= 0.85 ? 'bg-amber-50 text-amber-900' : 'bg-slate-100 text-slate-700'}`}
                            >
                              {ratio === null ? '—' : `${ratio.toFixed(2)}x`}
                            </span>
                            <p className="mt-1 font-mono text-[10px] text-slate-500">
                              {region.gdp_share_pct}% ÷ {region.pop_share_pct}%
                            </p>
                          </td>
                          <td className="max-w-[300px] px-4 py-3 text-xs leading-5 text-slate-600">
                            {region.main_industries || '—'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}
      {!!details.length && (
        <details className="rounded-xl border bg-white" open={!regions.length}>
          <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-slate-800">
            查看 {details.length} 個行政區的產業與薪資快照
          </summary>
          <div className="overflow-x-auto border-t">
            <table className="w-full min-w-[800px] text-left text-sm">
              <thead className="bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-3">行政區</th>
                  <th className="px-4 py-3">主要產業</th>
                  <th className="px-4 py-3">產業結構</th>
                  <th className="px-4 py-3 text-right">薪資 level</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {details.map((region) => (
                  <tr key={region.code} className="align-top">
                    <td className="px-4 py-3">
                      <p className="font-semibold">{region.name}</p>
                      <p className="font-mono text-[10px] text-slate-400">
                        {region.code}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs font-medium">
                      {region.dominant_industry}
                    </td>
                    <td className="max-w-[440px] px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {region.industry_mix
                          .filter((item) => item.value >= 5)
                          .map((item) => (
                            <span
                              key={item.label}
                              className="rounded border bg-slate-50 px-2 py-1 text-[10px] text-slate-600"
                            >
                              {item.label} {item.value.toFixed(1)}%
                            </span>
                          ))}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <p className="font-mono font-semibold">
                        {region.wage_level.toLocaleString('en-US', {
                          maximumFractionDigits: 1,
                        })}
                      </p>
                      <p className="text-[10px] text-slate-500">
                        {region.wage_unit} · {region.economic_period}
                      </p>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}

const IndexRevenuePanel = lazy(() => import('./index-revenue-panel'));

export function RegionalIndustryWorkspace({
  data,
  snapshotData,
  country,
  onOpenPolitics,
  review,
}: {
  data: VerifiedRegionalIndustry;
  snapshotData: RegionalStructureSnapshot;
  country: string;
  onOpenPolitics?: (region?: string) => void;
  review?: RegionalReviewMarket;
}) {
  const [section, setSection] = useState<RegionalSection>('map');
  const market = data.markets[country];
  const snapshot = snapshotData.markets[country];
  if (!market) return <Missing reason="此國家尚無完成核實的區域與產業資料。" />;
  const inventory = regionalRestorationInventory(market, snapshot, review);
  const leadingSectors =
    market.equity.status === 'unverified'
      ? []
      : [...(market.equity.sectors ?? [])]
          .sort((a, b) => b.value - a.value)
          .slice(0, 3);
  const sections: Array<[typeof section, string]> = [
    ['map', '區域地圖'],
    ['equity', '股市產業結構'],
    ['companies', '指數成分股營收'],
    ['labor', '產業薪資'],
    ['regional', '區域經濟帳'],
  ];
  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 shadow-sm md:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="mt-1 text-xl font-semibold text-slate-950">
              {market.name} · 區域與產業
            </h2>
            <p className="mt-2 text-sm text-slate-700">
              區域經濟分布、指數產業權重與薪資。
            </p>
          </div>
          <span className="rounded-full border border-emerald-300 bg-white px-3 py-1 text-xs font-medium text-emerald-800">
            {review?.companies[0]?.checked_at
              ? `本次補充回查 · ${review.companies[0].checked_at}；既有資料審閱 ${data.verified_at}`
              : `既有事實審閱日 · ${data.verified_at}；舊快照另列核實狀態`}
          </span>
        </div>
        <nav
          className="mt-4 flex max-w-full gap-2 overflow-x-auto"
          aria-label="區域與產業內容"
        >
          {sections.map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={section === key}
              className={`${button} shrink-0 ${section === key ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-800' : 'bg-white'}`}
              onClick={() => setSection(key)}
            >
              {label}
            </button>
          ))}
        </nav>
      </div>

      {section === 'map' && (
        <>
          <section
            aria-label="市場產業重點"
            className="grid gap-3 md:grid-cols-3"
          >
            <article className="min-w-0 rounded-xl border bg-white p-4">
              <h3 className="text-sm font-semibold">
                {market.equity.benchmark} · 主要產業
              </h3>
              {leadingSectors.length ? (
                <dl className="mt-2 space-y-1 text-xs">
                  {leadingSectors.map((row) => (
                    <div key={row.label} className="flex justify-between gap-3">
                      <dt>{row.label}</dt>
                      <dd className="font-mono">{row.value.toFixed(2)}%</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="mt-2 text-xs text-slate-600">完整權重待核實</p>
              )}
              <p className="mt-2 text-xs text-slate-500">
                {market.equity.period}
              </p>
              <button
                type="button"
                className={`${button} mt-2`}
                onClick={() => setSection('equity')}
              >
                查看產業權重
              </button>
            </article>
            <article className="min-w-0 rounded-xl border bg-white p-4">
              <h3 className="text-sm font-semibold">產業薪資</h3>
              <p className="mt-2 text-sm">{market.labor.headline}</p>
              <p className="mt-2 text-xs text-slate-500">
                {market.labor.period}
              </p>
              <button
                type="button"
                className={`${button} mt-2`}
                onClick={() => setSection('labor')}
              >
                查看產業薪資
              </button>
            </article>
            <article className="min-w-0 rounded-xl border bg-white p-4">
              <h3 className="text-sm font-semibold">指數成分股營收</h3>
              <p className="mt-2 text-sm">
                {market.equity.benchmark} · 公司年度財報
              </p>
              <button
                type="button"
                className={`${button} mt-2`}
                onClick={() => setSection('companies')}
              >
                查看公司營收
              </button>
            </article>
          </section>
          <RegionReferenceMap
            key={country}
            country={country}
            map={market.map}
            review={review}
            onOpenPolitics={onOpenPolitics}
          />
          {onOpenPolitics && (
            <button
              type="button"
              className={button}
              onClick={() => onOpenPolitics()}
            >
              查看政治風險地圖
            </button>
          )}
        </>
      )}
      {section === 'companies' && (
        <Suspense
          fallback={
            <p className="text-sm text-slate-600">正在載入指數成分股營收…</p>
          }
        >
          <IndexRevenuePanel
            key={country}
            country={country}
            benchmark={market.equity.benchmark}
            review={review}
          />
        </Suspense>
      )}

      {section === 'equity' && (
        <Panel title={`${market.equity.benchmark} · 產業權重`}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm text-slate-600">{market.equity.scope}</p>
              <p className="mt-1 text-xs text-slate-500">
                資料期：{market.equity.period}
              </p>
            </div>
            <span
              className={`rounded-full border px-3 py-1 text-xs ${market.equity.status === 'unverified' ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-violet-200 bg-violet-50 text-violet-800'}`}
            >
              {market.equity.status === 'unverified'
                ? '權重待核實'
                : '發行商資料已核實'}
            </span>
          </div>
          {market.equity.status === 'unverified' ? (
            <div className="mt-4">
              <Missing
                reason={market.equity.reason ?? '尚無已核實的完整產業權重。'}
              />
            </div>
          ) : (
            <>
              <div className="mt-5 space-y-3">
                {market.equity.sectors.map((row) => (
                  <div
                    key={row.label}
                    className="grid grid-cols-[minmax(0,1fr)_minmax(30px,1fr)_58px] items-center gap-3"
                  >
                    <span className="break-words text-sm text-slate-700">
                      {row.label}
                    </span>
                    <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-violet-500"
                        style={{ width: `${Math.min(row.value, 100)}%` }}
                      />
                    </div>
                    <span className="text-right font-mono text-xs font-semibold">
                      {row.value.toFixed(2)}%
                    </span>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-xs leading-5 text-slate-500">
                保留來源產業分類及原始權重；完整產業表可能因四捨五入而略偏離
                100%。 既有 Other
                列依原快照的合併餘額口徑顯示，不另調整發行商原始權重。
              </p>
            </>
          )}
          <div className="mt-4 text-xs">
            <Source
              url={market.equity.source_url}
              label={market.equity.source_name}
            />
          </div>
          <ReviewPending review={review} topic="equity" />
        </Panel>
      )}

      {section === 'labor' && (
        <Panel title={market.labor.title}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xl font-semibold text-slate-950">
                {market.labor.headline}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                統計期間：{market.labor.period}
              </p>
            </div>
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs text-emerald-800">
              官方統計已核實
            </span>
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {market.labor.observations.map((observation) => (
              <div
                key={observation}
                className="rounded-lg border bg-slate-50 p-3 text-sm font-medium text-slate-800"
              >
                {observation}
              </div>
            ))}
          </div>
          <p className="mt-4 rounded-lg border border-cyan-100 bg-cyan-50 p-3 text-xs leading-5 text-slate-700">
            量尺不混用：美國是美元時薪、英國是 PAYE
            月薪、歐元區是每小時勞動成本年增率；不能直接比較數值高低。
          </p>
          <div className="mt-3 text-xs">
            <Source
              url={market.labor.source_url}
              label={market.labor.source_name}
            />
          </div>
        </Panel>
      )}

      {section === 'regional' && (
        <div className="space-y-4">
          <ReviewedEconomics review={review} />
          <div className="grid gap-4 xl:grid-cols-2">
            <article className="rounded-xl border bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs text-slate-500">
                    {market.regional.period}
                  </p>
                  <h3 className="mt-1 font-semibold text-slate-950">
                    {market.regional.title}
                  </h3>
                </div>
                <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs text-emerald-800">
                  歷史快照已恢復 · 待逐列核實
                </span>
              </div>
              <p className="mt-3 text-sm leading-6 text-slate-700">
                {market.regional.coverage}
              </p>
              <p className="mt-3 text-xs text-slate-500">
                下方數值為原工作區保留的快照（as-of{' '}
                {snapshotData.as_of || '未註明'}
                ）；最新資料口徑以本卡片與官方連結為準。
              </p>
              <SourceLinks sources={market.regional.sources} />
              {snapshot?.administration.source_url && (
                <div className="mt-3 text-xs">
                  <Source
                    url={snapshot.administration.source_url}
                    label={
                      snapshot.administration.source_name ||
                      '原快照統計來源入口'
                    }
                  />
                </div>
              )}
              {country === 'UK' && (
                <p className="mt-3 text-xs leading-5 text-amber-900">
                  ONS 2026-11-13 公告 ITL25 區域轉換缺口已修復；2026-12-01
                  另公告 ITL3／地方政府及城市區域的 CVM／隱含平減指數仍待修正，
                  現價估計不受該項錯誤影響。原工作區快照尚未同步新版本。{' '}
                  <Source
                    url="https://www.ons.gov.uk/economy/grossvalueaddedgva/datasets/nominalandrealregionalgrossvalueaddedbalancedbyindustry"
                    label="ONS 修訂公告（2026-12-12 回查）"
                  />
                </p>
              )}
            </article>
            <article className="rounded-xl border bg-white p-4 shadow-sm">
              <div className="flex items-start justify-between gap-3">
                <h3 className="font-semibold text-slate-950">行政／統計邊界</h3>
                <span className="rounded-full border border-cyan-200 bg-cyan-50 px-2.5 py-1 text-xs text-cyan-800">
                  來源已核實
                </span>
              </div>
              <p className="mt-3 text-sm leading-6 text-slate-700">
                {market.regional.boundary}
              </p>
              <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-900">
                地圖形狀與區域統計必須使用同一版地理分類；快照小計與最新公告可能有版次差異。
              </p>
            </article>
          </div>
          <details className="rounded-xl border bg-white p-4">
            <summary className="cursor-pointer text-sm font-semibold">
              展開區域人口、GDP 與產業歷史快照
            </summary>
            <Panel
              title={`${snapshot?.name ?? market.name} · 區域人口、GDP 與產業快照`}
            >
              <RestoredRegionalTables
                snapshot={snapshot}
                country={country}
                map={market.map}
              />
            </Panel>
          </details>
        </div>
      )}
      <button
        type="button"
        aria-pressed={section === 'inventory'}
        onClick={() =>
          setSection(section === 'inventory' ? 'map' : 'inventory')
        }
        className="text-xs text-slate-500 underline-offset-2 hover:text-slate-800 hover:underline"
      >
        歷史資料索引
      </button>
      {section === 'inventory' && (
        <>
          <Panel title="原先放在「區域與產業」的內容">
            <p className="mb-3 text-xs leading-5 text-slate-600">
              {data.methodology}
            </p>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {inventory.map((item) => {
                const [label, style] = restorationLabels[item.status];
                return (
                  <article key={item.title} className="rounded-lg border p-3">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">
                        {item.title}
                      </h3>
                      <span
                        className={`shrink-0 rounded-full border px-2 py-1 text-[11px] ${style}`}
                      >
                        {label}
                      </span>
                    </div>
                    <p className="mt-2 text-xs leading-5 text-slate-600">
                      {item.detail}
                    </p>
                    {(item.section || (item.destination && onOpenPolitics)) && (
                      <button
                        type="button"
                        className={`${button} mt-3`}
                        onClick={() => {
                          if (item.destination) onOpenPolitics?.();
                          else if (item.section) setSection(item.section);
                        }}
                        aria-label={`查看${item.title}`}
                      >
                        查看內容
                      </button>
                    )}
                  </article>
                );
              })}
            </div>
          </Panel>
          <details className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm shadow-sm">
            <summary className="cursor-pointer font-semibold text-amber-950">
              未恢復為已核實事實的舊欄位（{data.excluded_claims.length}）
            </summary>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              {data.excluded_claims.map((item) => (
                <div
                  key={item.title}
                  className="rounded-lg border border-amber-200 bg-white p-3"
                >
                  <p className="font-semibold">{item.title}</p>
                  <p className="mt-1 text-xs leading-5 text-slate-600">
                    {item.reason}
                  </p>
                </div>
              ))}
            </div>
          </details>
        </>
      )}
    </div>
  );
}
