import { RegionalPoliticalSnapshot } from './regional-political-snapshot';
import { NationalPoliticalContext } from './national-political-context';
import type {
  RegionalMarketSnapshot,
  RegionalReviewMarket,
} from '../workspace/workspace-types';
import { CurrentRegionalGovernance } from './regional-political-snapshot';
import { fetchWithTimeout } from '@/shared/api-client';
import {
  getPoliticalRiskRegion,
  monitoringLevels,
  politicalRiskAsOf,
  politicalRiskDimensions,
  politicalRiskLevel,
  politicalRiskMarkets,
  type MonitoringLevel,
  type PoliticalRiskDimension,
  type PoliticalRiskRegion,
} from '@/features/politics/risk-model';
import {
  MapPinned,
  RotateCcw,
  Search,
  ShieldAlert,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { mapStatisticalUnits } from '../regions/regional-map-data';
import { regionalMapColors } from '../regions/regional-map-colors';
import { verifiedPersonalParty } from '../regions/regional-party-data';

type MapMetadata = {
  asset: string;
  asset_sha256: string;
  unit_count: number;
  classification: string;
  vintage: string;
  scope: string;
  attribution: string;
  license_url: string;
  sources: Array<{ name: string; url: string }>;
};
type GeometryRegion = {
  id: string;
  name: string;
  path: string;
  label_x: number;
  label_y: number;
};
type Geometry = {
  country: string;
  regions: GeometryRegion[];
  panels: Array<{ name: string; x: number; y: number }>;
};
type RiskRow = GeometryRegion & { risk: PoliticalRiskRegion };
const control =
  'rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-600 disabled:cursor-not-allowed disabled:opacity-40';

function RiskBadge({ level }: { level: MonitoringLevel }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${monitoringLevels[level].style}`}
    >
      <span
        className="h-2 w-2 rounded-full"
        style={{ backgroundColor: monitoringLevels[level].color }}
      />
      {monitoringLevels[level].label}
    </span>
  );
}

export function PoliticalRiskMap({
  country,
  map,
  snapshot,
  review,
  initialRegion = '',
}: {
  country: string;
  map?: MapMetadata;
  snapshot?: RegionalMarketSnapshot;
  review?: RegionalReviewMarket;
  initialRegion?: string;
}) {
  const [geometry, setGeometry] = useState<Geometry | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState(initialRegion);
  const [layer, setLayer] = useState<
    PoliticalRiskDimension | 'overall' | 'party'
  >(initialRegion ? 'party' : 'overall');
  const partyLayer = layer === 'party';
  const dimension = partyLayer ? 'overall' : layer;
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [zoom, setZoom] = useState(1);
  const market = politicalRiskMarkets[country];

  const asset = map?.asset,
    assetSha256 = map?.asset_sha256,
    unitCount = map?.unit_count;
  useEffect(() => {
    const abort = new AbortController();
    queueMicrotask(() => {
      setGeometry(null);
    });
    queueMicrotask(() => {
      setError('');
    });
    queueMicrotask(() => {
      setSelected(initialRegion);
    });
    if (!asset) return () => abort.abort();
    async function load() {
      try {
        const response = await fetchWithTimeout(asset!, {
          signal: abort.signal,
        });
        if (!response.ok)
          throw new Error(
            `政治風險地圖暫時無法載入（HTTP ${response.status}）。`,
          );
        const raw = await response.arrayBuffer();
        const digest = await crypto.subtle.digest('SHA-256', raw);
        const fingerprint = Array.from(new Uint8Array(digest))
          .map((b) => b.toString(16).padStart(2, '0'))
          .join('');
        if (fingerprint !== assetSha256)
          throw new Error('地圖版本不一致，請重新載入資料。');
        const data: Geometry = JSON.parse(new TextDecoder().decode(raw));
        if (
          data.country !== country ||
          data.regions.length !== unitCount ||
          new Set(data.regions.map((r) => r.id)).size !== unitCount
        ) {
          throw new Error('地圖的國家或區域範圍不一致。');
        }
        if (!abort.signal.aborted) setGeometry(data);
      } catch (reason) {
        if (!abort.signal.aborted)
          setError(reason instanceof Error ? reason.message : '地圖讀取失敗。');
      }
    }
    void load();
    return () => abort.abort();
  }, [country, asset, assetSha256, unitCount, retry, initialRegion]);

  const rows = useMemo<RiskRow[]>(
    () =>
      (geometry?.regions ?? [])
        .map((region) => ({
          ...region,
          risk: getPoliticalRiskRegion(country, region.id, region.name),
        }))
        .sort(
          (a, b) =>
            politicalRiskLevel(b.risk, dimension) -
              politicalRiskLevel(a.risk, dimension) ||
            a.name.localeCompare(b.name),
        ),
    [country, geometry, dimension],
  );
  const visible = rows.filter(
    (row) =>
      partyLayer ||
      ((filter === 'all' ||
        String(politicalRiskLevel(row.risk, dimension)) === filter) &&
        `${row.name} ${row.id} ${row.risk.topic}`
          .toLowerCase()
          .includes(query.trim().toLowerCase())),
  );
  const visibleIds = new Set(visible.map((row) => row.id));
  const active = rows.find((row) => row.id === selected);
  const mappedCodes = mapStatisticalUnits[country] ?? {};
  const politics = review?.politics ?? [];
  const outside = politics.filter(
    (row) =>
      !Object.values(mappedCodes).some((codes) => codes.includes(row.code)),
  );
  const outsideActive = partyLayer
    ? outside.find((row) => `stat:${row.code}` === selected)
    : undefined;
  const selection = active
    ? { name: active.name, codes: mappedCodes[active.name] ?? [] }
    : outsideActive
      ? { name: outsideActive.name, codes: [outsideActive.code] }
      : undefined;
  const partyColors =
    partyLayer && geometry
      ? regionalMapColors(
          geometry.regions.map((region) => ({
            codes: mappedCodes[region.name] ?? [],
            income: [],
            wages: [],
            politics: politics.filter((row) =>
              mappedCodes[region.name]?.includes(row.code),
            ),
          })),
          'politics',
        )
      : undefined;
  const topicGroups = new Map<string, { row: RiskRow; count: number }>();
  for (const row of visible) {
    const group = topicGroups.get(row.risk.topic);
    if (group) group.count++;
    else topicGroups.set(row.risk.topic, { row, count: 1 });
  }
  const layerLabel = partyLayer
    ? '已核實黨籍'
    : dimension === 'overall'
      ? '綜合監測'
      : politicalRiskDimensions.find((item) => item.key === dimension)?.label;
  const changeLayer = (key: typeof layer) => {
    setLayer(key);
    setFilter('all');
    if (key !== 'party' && selected.startsWith('stat:')) setSelected('');
  };

  if (!market || !map)
    return (
      <div className="rounded-xl border bg-white p-5 text-sm text-slate-600">
        此市場的政治風險地圖資料尚未提供。
      </div>
    );

  return (
    <section className="space-y-4" data-testid={`political-risk-${country}`}>
      <header className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-rose-700">
              <ShieldAlert className="h-4 w-4" />
              REGIONAL POLITICAL RISK
            </p>
            <h2 className="mt-2 text-xl font-semibold text-slate-950">
              {market.name} · 各區政治風險地圖
            </h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              {market.summary}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <p>風險分級快照：{politicalRiskAsOf}</p>
            <p className="mt-1">
              {map.classification} · 邊界 {map.vintage}
            </p>
          </div>
        </div>
        <p className="mt-4 rounded-lg border border-amber-100 bg-amber-50 px-3 py-2.5 text-xs leading-5 text-amber-950">
          Desk 分析 ·
          顏色表示監測優先度；依公開紀錄與制度敏感度分級。全國政治架構、執政／主要在野關係與地方首長黨籍另列來源；地方完整聯盟、在野名單、民調與事件機率不由首長黨籍推定。
        </p>
        <details className="mt-3 text-xs leading-6 text-slate-600">
          <summary className="cursor-pointer font-semibold text-slate-800">
            查看本國分級依據與資料口徑
          </summary>
          <p className="mt-2">{market.rules}</p>
          <p className="mt-1">
            綜合監測取三個圖層中最高優先度；灰色表示尚未評估。各國使用不同制度指標，顏色不適合直接跨國排名。資料為有日期的快照，每日數據刷新不會自動重新評估政治圖層。
          </p>
        </details>
      </header>

      <NationalPoliticalContext country={country} review={review} />

      <div
        className="flex max-w-full gap-2 overflow-x-auto pb-1"
        aria-label="政治風險圖層"
      >
        {[
          { key: 'overall' as const, label: '綜合監測' },
          ...politicalRiskDimensions,
          { key: 'party' as const, label: '已核實黨籍' },
        ].map(({ key, label }) => (
          <button
            key={key}
            type="button"
            aria-pressed={layer === key}
            onClick={() => changeLayer(key)}
            className={`${control} shrink-0 ${layer === key ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-800' : ''}`}
          >
            {label}
          </button>
        ))}
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm"
        >
          <p>{error}</p>
          <button
            type="button"
            className={`${control} mt-3`}
            onClick={() => setRetry((n) => n + 1)}
          >
            重新載入地圖
          </button>
        </div>
      ) : !geometry ? (
        <output className="block rounded-xl border bg-white p-10 text-center text-sm text-slate-500">
          正在載入政治風險地圖…
        </output>
      ) : (
        <>
          {partyColors ? (
            <section
              aria-label="黨籍圖例"
              className="rounded-xl border bg-white p-4"
            >
              <p className="text-sm font-semibold">
                黨籍著色 · {partyColors.colored}/{partyColors.paints.length}{' '}
                個地圖選區
              </p>
              <p className="mt-1 text-xs leading-5 text-slate-600">
                依已核實首長政治身份分類。不同顏色區分黨籍，監測等級請見綜合監測圖層。
              </p>
              <ul className="mt-2 flex flex-wrap gap-2 text-xs">
                {partyColors.legend.map((item) => (
                  <li
                    key={item.label}
                    className="inline-flex items-center gap-1.5 rounded-md border px-2 py-1"
                  >
                    <span
                      aria-hidden="true"
                      className="h-2.5 w-2.5 rounded-sm"
                      style={{ backgroundColor: item.fill }}
                    />
                    {item.label}（{item.count} 區）
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <div
              aria-label="監測分級分布"
              className="grid grid-cols-2 gap-3 lg:grid-cols-4"
            >
              {([3, 2, 1, 0] as MonitoringLevel[]).map((level) => (
                <button
                  key={level}
                  type="button"
                  aria-pressed={filter === String(level)}
                  onClick={() =>
                    setFilter(filter === String(level) ? 'all' : String(level))
                  }
                  className={`rounded-xl border bg-white p-3 text-left shadow-sm focus-visible:ring-2 focus-visible:ring-cyan-600 ${filter === String(level) ? 'border-slate-700 ring-1 ring-slate-700' : 'border-slate-200'}`}
                >
                  <RiskBadge level={level} />
                  <p className="mt-2 font-mono text-2xl font-semibold text-slate-900">
                    {
                      rows.filter(
                        (r) => politicalRiskLevel(r.risk, dimension) === level,
                      ).length
                    }
                    <span className="ml-2 font-sans text-xs font-normal text-slate-500">
                      區
                    </span>
                  </p>
                </button>
              ))}
            </div>
          )}
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(280px,1fr)]">
            <div className="min-w-0 rounded-2xl border bg-white p-3 shadow-sm md:p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                  <MapPinned className="h-4 w-4 text-cyan-700" />
                  {layerLabel} · {map.unit_count} 區
                </h3>
                <div
                  className="flex items-center gap-1"
                  aria-label="政治地圖縮放控制"
                >
                  <button
                    type="button"
                    className={`${control} p-2`}
                    aria-label="縮小政治地圖"
                    disabled={zoom === 1}
                    onClick={() => setZoom(Math.max(1, zoom - 0.25))}
                  >
                    <ZoomOut className="h-4 w-4" />
                  </button>
                  <span className="min-w-10 text-center font-mono text-xs text-slate-600">
                    {Math.round(zoom * 100)}%
                  </span>
                  <button
                    type="button"
                    className={`${control} p-2`}
                    aria-label="放大政治地圖"
                    disabled={zoom === 2.5}
                    onClick={() => setZoom(Math.min(2.5, zoom + 0.25))}
                  >
                    <ZoomIn className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    className={`${control} p-2`}
                    aria-label="重設政治地圖縮放"
                    disabled={zoom === 1}
                    onClick={() => setZoom(1)}
                  >
                    <RotateCcw className="h-4 w-4" />
                  </button>
                </div>
              </div>
              <div className="max-h-[560px] w-full overflow-auto rounded-xl border bg-slate-50">
                <svg
                  viewBox="0 0 640 360"
                  aria-label={`${market.name}${layerLabel}政治風險地圖`}
                  className="block max-w-none"
                  style={{ width: `${zoom * 100}%` }}
                  data-political-map={country}
                >
                  <title>
                    {market.name} · {layerLabel}政治風險地圖
                  </title>
                  <desc>
                    {partyLayer
                      ? '顏色依首長已核實黨籍分類。'
                      : '顏色依監測優先度分級。'}
                    可點選區域或使用選單查看資料。
                  </desc>
                  {geometry.regions.map((region, index) => {
                    const risk = getPoliticalRiskRegion(
                      country,
                      region.id,
                      region.name,
                    );
                    const level = politicalRiskLevel(risk, dimension);
                    const chosen = active?.id === region.id;
                    const paint = partyColors?.paints[index];
                    return (
                      <path
                        key={region.id}
                        d={region.path}
                        fill={paint?.fill ?? monitoringLevels[level].color}
                        fillRule="evenodd"
                        stroke={chosen ? '#0f172a' : '#ffffff'}
                        strokeWidth={chosen ? 2.2 : 0.8}
                        vectorEffect="non-scaling-stroke"
                        opacity={visibleIds.has(region.id) ? 1 : 0.25}
                        role="graphics-symbol"
                        tabIndex={0}
                        aria-label={`${region.name} · ${paint?.label ?? monitoringLevels[level].label}`}
                        aria-current={chosen ? true : undefined}
                        data-political-region={region.id}
                        data-monitoring-level={partyLayer ? undefined : level}
                        data-party-status={paint?.status}
                        className="cursor-pointer transition-opacity hover:opacity-80 focus:outline-none focus:stroke-cyan-800 focus:stroke-[2.5]"
                        onClick={() => setSelected(region.id)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            setSelected(region.id);
                          }
                        }}
                      >
                        <title>
                          {region.name} ·{' '}
                          {paint?.label ??
                            `${monitoringLevels[level].label} · ${risk.topic}`}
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
                      fontSize="9"
                      pointerEvents="none"
                    >
                      {panel.name}
                    </text>
                  ))}
                  {active && (
                    <g pointerEvents="none">
                      <circle
                        cx={active.label_x}
                        cy={active.label_y}
                        r="3"
                        fill="#0f172a"
                        stroke="white"
                        strokeWidth="1"
                      />
                      <text
                        x={Math.max(65, Math.min(active.label_x, 575))}
                        y={Math.max(16, active.label_y - 9)}
                        textAnchor="middle"
                        fill="#0f172a"
                        stroke="white"
                        strokeWidth="3"
                        paintOrder="stroke"
                        fontSize="10"
                        fontWeight="700"
                      >
                        {active.name}
                      </text>
                    </g>
                  )}
                </svg>
              </div>
              <label className="mt-4 block text-xs font-semibold text-slate-700">
                選擇區域
                <select
                  aria-label="政治地圖區域"
                  value={active?.id ?? (outsideActive ? selected : '')}
                  onChange={(event) => setSelected(event.target.value)}
                  className="mt-2 w-full rounded-lg border bg-white px-3 py-2 text-sm"
                >
                  <option value="">全部區域概覽</option>
                  {rows.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                      {!partyLayer &&
                        ` · ${
                          monitoringLevels[
                            politicalRiskLevel(row.risk, dimension)
                          ].label
                        }`}
                    </option>
                  ))}
                  {partyLayer && !!outside.length && (
                    <optgroup label="地圖範圍外">
                      {outside.map((row) => (
                        <option key={row.code} value={`stat:${row.code}`}>
                          {row.name}
                        </option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </label>
              <p className="mt-3 text-[11px] leading-5 text-slate-500">
                {map.scope} 放大後可在地圖內捲動；點選或以
                Enter／空白鍵選擇區域。
              </p>
            </div>

            {partyLayer ? (
              <aside className="min-w-0 rounded-2xl border bg-white p-4">
                <h3 className="text-sm font-semibold">地方／成員國政治身份</h3>
                <p className="mt-2 text-xs leading-5 text-slate-600">
                  名冊有 {politics.filter(verifiedPersonalParty).length}/
                  {politics.length} 筆已核實個人或聯任黨籍或無黨籍。
                </p>
                <a
                  href="#political-governance"
                  className="mt-2 inline-block text-sm text-cyan-800 underline"
                >
                  {selection
                    ? `查看 ${selection.name} 首長與來源`
                    : '查看完整首長名冊'}
                </a>
              </aside>
            ) : active ? (
              <aside
                className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:p-5"
                aria-live="polite"
                data-political-detail={active.id}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-xs text-slate-500">區域風險檔案</p>
                    <h3 className="mt-1 text-lg font-semibold text-slate-900">
                      {active.name}
                    </h3>
                  </div>
                  <RiskBadge
                    level={politicalRiskLevel(active.risk, dimension)}
                  />
                </div>
                <button
                  type="button"
                  className={`${control} mt-2`}
                  onClick={() => setSelected('')}
                >
                  返回全部區域概覽
                </button>
                <p className="mt-3 text-sm font-semibold text-cyan-800">
                  {active.risk.topic}
                </p>
                <div className="mt-4 space-y-3">
                  {politicalRiskDimensions.map(({ key, label }) => (
                    <div
                      key={key}
                      className="flex items-center justify-between gap-2 border-b border-slate-100 pb-2 text-xs"
                    >
                      <span className="text-slate-600">{label}</span>
                      <RiskBadge level={active.risk.levels[key]} />
                    </div>
                  ))}
                </div>
                <dl className="mt-4 space-y-4 text-xs leading-6">
                  <div>
                    <dt className="font-semibold text-slate-900">
                      公開紀錄／制度依據
                    </dt>
                    <dd className="mt-1 text-slate-600">{active.risk.fact}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-900">
                      下一個監測觸發
                    </dt>
                    <dd className="mt-1 text-slate-600">
                      {active.risk.trigger}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-cyan-100 bg-cyan-50 p-3">
                    <dt className="font-semibold text-cyan-900">
                      Desk 情境分析 · Rates 傳導
                    </dt>
                    <dd className="mt-1 text-slate-700">
                      {active.risk.transmission}
                    </dd>
                  </div>
                </dl>
                {active.risk.election && (
                  <details className="mt-4 rounded-lg border p-3 text-xs leading-5">
                    <summary className="cursor-pointer font-semibold">
                      2024 得票差計算與原始數字
                    </summary>
                    <p className="mt-2">
                      Trump：
                      {active.risk.election.trump.toLocaleString('en-US')} 票
                      <br />
                      Harris：
                      {active.risk.election.harris.toLocaleString('en-US')} 票
                      <br />
                      全體候選人合計：
                      {active.risk.election.total.toLocaleString('en-US')} 票
                    </p>
                    <p className="mt-2">
                      |Trump − Harris| ÷ 全體票數 × 100 ={' '}
                      {active.risk.election.margin.toFixed(2)}{' '}
                      個百分點。Maine／Nebraska
                      使用州級票數，未套用國會選區的選舉人分配。
                    </p>
                  </details>
                )}
                <div className="mt-4 border-t pt-3">
                  <p className="text-xs font-semibold text-slate-900">
                    依據來源與日期
                  </p>
                  <ul className="mt-2 space-y-3">
                    {active.risk.sources.map((s) => (
                      <li key={s.url}>
                        <a
                          href={s.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs leading-5 text-blue-700 underline underline-offset-2"
                        >
                          {s.name} ↗
                        </a>
                        <p className="mt-0.5 text-[10px] leading-5 text-slate-500">
                          {s.period}
                        </p>
                      </li>
                    ))}
                  </ul>
                </div>
              </aside>
            ) : (
              <aside
                aria-label="政治風險概況"
                className="min-w-0 rounded-2xl border bg-white p-4 shadow-sm md:p-5"
              >
                <h3 className="text-sm font-semibold">主要監測議題</h3>
                <ul className="mt-3 space-y-3 text-xs">
                  {[...topicGroups.values()]
                    .slice(0, 3)
                    .map(({ row, count }) => (
                      <li key={row.risk.topic} className="border-b pb-2">
                        <p className="font-semibold">
                          {row.risk.topic} · {count} 區
                        </p>
                        <button
                          type="button"
                          className="mt-1 text-cyan-800 underline"
                          onClick={() => setSelected(row.id)}
                        >
                          查看 {row.name}
                        </button>
                      </li>
                    ))}
                </ul>
                {visible.length === 0 && (
                  <p className="mt-2 text-xs text-slate-500">
                    此篩選沒有符合的區域。
                  </p>
                )}
                <p className="mt-3 text-xs leading-5 text-slate-600">
                  {market.transmission}
                </p>
              </aside>
            )}
          </div>

          {!partyLayer && (
            <details className="min-w-0 overflow-hidden rounded-2xl border bg-white shadow-sm">
              <summary className="cursor-pointer p-4 text-sm font-semibold">
                展開各區監測清單與搜尋
              </summary>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b p-4">
                <h3 className="text-sm font-semibold">
                  各區政治風險清單{' '}
                  <span className="ml-1 font-mono text-xs font-normal text-slate-500">
                    {visible.length} / {rows.length}
                  </span>
                </h3>
                <div className="flex w-full flex-wrap gap-2 sm:w-auto">
                  <label className="relative min-w-0 flex-1 sm:w-56">
                    <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                    <input
                      aria-label="搜尋政治風險區域"
                      type="search"
                      placeholder="搜尋區域或議題"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      className="w-full rounded-lg border py-2 pl-9 pr-3 text-xs"
                    />
                  </label>
                  <select
                    aria-label="政治風險監測等級"
                    className="rounded-lg border bg-white px-2 py-2 text-xs"
                    value={filter}
                    onChange={(event) => setFilter(event.target.value)}
                  >
                    <option value="all">全部優先度</option>
                    {([3, 2, 1, 0] as MonitoringLevel[]).map((level) => (
                      <option key={level} value={level}>
                        {monitoringLevels[level].label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[650px] text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-3">區域</th>
                      <th className="px-4 py-3">{layerLabel}</th>
                      <th className="px-4 py-3">主要監測議題</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {visible.map((row) => (
                      <tr
                        key={row.id}
                        className={
                          active?.id === row.id
                            ? 'bg-cyan-50/60'
                            : 'hover:bg-slate-50'
                        }
                      >
                        <td className="px-4 py-3">
                          <button
                            type="button"
                            onClick={() => setSelected(row.id)}
                            aria-pressed={active?.id === row.id}
                            className="text-left font-semibold text-cyan-800 underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-cyan-600"
                          >
                            {row.name}
                          </button>
                        </td>
                        <td className="px-4 py-3">
                          <RiskBadge
                            level={politicalRiskLevel(row.risk, dimension)}
                          />
                        </td>
                        <td className="px-4 py-3 leading-5">
                          {row.risk.topic}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!visible.length && (
                <output className="block p-6 text-center text-sm text-slate-500">
                  沒有符合條件的區域。
                  <button
                    type="button"
                    onClick={() => {
                      setQuery('');
                      setFilter('all');
                    }}
                    className="ml-2 text-cyan-800 underline"
                  >
                    清除篩選
                  </button>
                </output>
              )}
            </details>
          )}
        </>
      )}
      <details
        key={partyLayer ? 'party-roster' : 'risk-roster'}
        open={partyLayer}
        id="political-governance"
        className="rounded-xl border bg-white p-4"
      >
        <summary className="cursor-pointer text-sm font-semibold text-slate-800">
          首長與政治身份名冊 · {politics.length} 筆
        </summary>
        <div className="mt-3">
          <CurrentRegionalGovernance
            review={review}
            selection={partyLayer ? selection : undefined}
            onShowAll={() => setSelected('')}
          />
        </div>
      </details>
      {snapshot && (
        <details className="rounded-xl border bg-white p-4">
          <summary className="cursor-pointer text-sm font-semibold text-slate-800">
            地方政治歷史快照 ·{' '}
            {snapshot.administration.politics_as_of || '日期未註明'}
          </summary>
          <div className="mt-4">
            <RegionalPoliticalSnapshot snapshot={snapshot} />
          </div>
        </details>
      )}
      <details className="rounded-xl border bg-white p-4 text-xs text-slate-500">
        <summary className="cursor-pointer font-semibold text-slate-700">
          地圖邊界、來源與授權
        </summary>
        <p className="mt-2 leading-5">
          {map.attribution} · 邊界年份 {map.vintage}
        </p>
        <div className="mt-2 flex flex-wrap gap-3">
          {map.sources.map((s) => (
            <a
              key={s.url}
              href={s.url}
              target="_blank"
              rel="noreferrer"
              className="text-blue-700 underline"
            >
              {s.name} ↗
            </a>
          ))}
          <a
            href={map.license_url}
            target="_blank"
            rel="noreferrer"
            className="text-blue-700 underline"
          >
            圖資授權 ↗
          </a>
        </div>
      </details>
    </section>
  );
}
