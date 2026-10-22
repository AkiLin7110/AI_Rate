import { useState } from 'react';
import { button, Panel, Source } from '../../shared/workspace-helpers';
import type {
  EuroAreaHicpBreadth,
  SovereignGdpAnalysis,
  WorkspacePoint,
} from '../workspace/workspace-types';
import { PointCard } from './observation-card';

export function EuroAreaHicpBreadthPanel({
  data,
}: {
  data: EuroAreaHicpBreadth;
}) {
  const [filter, setFilter] = useState<
    'above' | 'below' | 'voting' | 'resting' | 'all'
  >('above');
  const [expanded, setExpanded] = useState(true);
  const belowCount = data.country_count - data.above_threshold_count;
  const restingCount = data.country_count - data.voting_country_count;
  const filters = [
    ['above', `≥${data.threshold.toFixed(1)}%`, data.above_threshold_count],
    ['below', `<${data.threshold.toFixed(1)}%`, belowCount],
    ['voting', '當月有票', data.voting_country_count],
    ['resting', '當月輪休', restingCount],
    ['all', '全部成員國', data.country_count],
  ] as const;
  const rows = data.countries
    .filter((row) => {
      if (filter === 'above') return row.annual_rate >= data.threshold;
      if (filter === 'below') return row.annual_rate < data.threshold;
      if (filter === 'voting') return row.has_vote;
      if (filter === 'resting') return !row.has_vote;
      return true;
    })
    .sort((a, b) => b.annual_rate - a.annual_rate);

  return (
    <Panel title="歐元區成員國 HICP ≥2% 檢視">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm text-slate-700">
            {data.reference_period} · 門檻含剛好 {data.threshold.toFixed(1)}% ·
            Eurostat all-items HICP y/y
          </p>
          <p className="mt-1 text-xs text-slate-500">
            這是成員國通膨廣度觀測；ECB 政策目標仍以歐元區整體 HICP 為準。公告{' '}
            {data.released_at}。
          </p>
        </div>
        <button
          type="button"
          className={button}
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? '收合各國' : '查看各國'}
        </button>
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
          <p className="text-xs font-medium text-amber-800">
            成員國 ≥{data.threshold.toFixed(1)}%
          </p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">
            {data.above_threshold_count} / {data.country_count}
          </p>
        </div>
        <div className="rounded-lg border border-cyan-200 bg-cyan-50 p-3">
          <p className="text-xs font-medium text-cyan-800">佔成員國比例</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">
            {data.country_count
              ? (
                  (data.above_threshold_count / data.country_count) *
                  100
                ).toFixed(0)
              : '0'}
            %
          </p>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
          <p className="text-xs font-medium text-emerald-800">當月有票 NCB</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">
            {data.voting_country_count} / {data.country_count}
          </p>
        </div>
      </div>
      {expanded && (
        <>
          <fieldset
            className="mt-4 flex flex-wrap gap-2"
            aria-label="篩選歐元區成員國 HICP"
          >
            {filters.map(([value, label, count]) => (
              <button
                key={value}
                type="button"
                className={`${button} ${filter === value ? 'border-cyan-700 bg-cyan-700 text-white hover:bg-cyan-800' : ''}`}
                aria-pressed={filter === value}
                onClick={() => setFilter(value)}
              >
                {label} <span className="ml-1 tabular-nums">{count}</span>
              </button>
            ))}
          </fieldset>
          <div className="mt-4 overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[600px] text-left text-sm">
              <thead className="bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">國家／地區</th>
                  <th className="px-3 py-2 font-medium">HICP y/y</th>
                  <th className="px-3 py-2 font-medium">門檻</th>
                  <th className="px-3 py-2 font-medium">NCB 投票輪值</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((row) => {
                  const above = row.annual_rate >= data.threshold;
                  return (
                    <tr key={row.country}>
                      <td className="px-3 py-2 font-medium">
                        {row.country} · {row.name}
                      </td>
                      <td
                        className={`px-3 py-2 font-mono font-semibold ${above ? 'text-amber-700' : 'text-slate-700'}`}
                      >
                        {row.annual_rate.toFixed(1)}%
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`rounded-full px-2 py-1 text-xs font-medium ${above ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-600'}`}
                        >
                          {above
                            ? `≥${data.threshold.toFixed(1)}%`
                            : `<${data.threshold.toFixed(1)}%`}
                        </span>
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`rounded-full px-2 py-1 text-xs font-medium ${row.has_vote ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'}`}
                        >
                          {row.has_vote ? '當月有票' : '當月輪休'}
                        </span>
                      </td>
                    </tr>
                  );
                })}
                {!rows.length && (
                  <tr>
                    <td
                      colSpan={4}
                      className="px-3 py-8 text-center text-slate-500"
                    >
                      沒有符合此條件的成員國。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap gap-3 text-xs">
            <Source url={data.source_url} label={data.source_name} />
            <Source url={data.voting_source_url} label="ECB 投票輪值表" />
          </div>
        </>
      )}
    </Panel>
  );
}

export function GdpAnnualHistory({
  analysis,
}: {
  analysis?: SovereignGdpAnalysis;
}) {
  const history = analysis?.annual_history ?? [];
  if (!analysis || !history.length) return null;
  const points: WorkspacePoint[] = history.map((item) => ({
    id: `US:GDP_US_ANNUAL:${item.period}`,
    entity_key: `macro:GDP_US_ANNUAL:${item.period}`,
    country: 'US',
    series_id: 'GDP_US_ANNUAL',
    label: 'GDP歷年',
    category: 'growth',
    period: item.period,
    value: item.real_growth_pct,
    unit: '% real GDP annual change',
    status: 'verified',
    verification_kind: 'published',
    verification_scope: 'published_observation',
    release_vintage: analysis.annual_history_release_vintage ?? '',
    verified_at: analysis.annual_history_verified_at ?? '',
    version_label: 'BEA年度發布版本',
    source_url: analysis.annual_history_source_url ?? analysis.source_url,
    source_name: 'BEA NIPA Table 1.1.1',
    observation_notes: `${history[0].period}–${history[history.length - 1].period} 實質GDP年度成長率。`,
    calculation: null,
    update: null,
  }));
  return <PointCard point={points[points.length - 1]} history={points} />;
}
