import { useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

type Point = {
  horizon: string;
  value: number;
  previous_value: number | null;
  revision_pp: number | null;
  comparison_status: string;
};
type Metric = {
  metric_id: string;
  label: string;
  category: string;
  unit: string;
  definition: string;
  status: string;
  note: string;
  points: Point[];
};
type Scenario = { scenario: string; scenario_key: string; paths: Metric[] };
type Release = {
  bank: string;
  country: string;
  forecast_date: string;
  name: string;
  publisher: string;
  source_url: string;
  verified_at: string;
  cutoff_date: string;
  previous_date: string | null;
  rate_assumption: string;
  scenarios: Scenario[];
};
export type CentralBankForecastData = {
  as_of: string;
  coverage_note: string;
  countries: Record<string, string>;
  banks: Record<
    string,
    { bank: string; scope_country: string; releases: Release[] }
  >;
  excluded_releases: Array<{
    bank: string;
    forecast_date: string;
    reason: string;
  }>;
};
const reasons: Record<string, string> = {
  no_previous_release: '無可用前版',
  scenario_changed: '情境改變，未直接相減',
  previous_not_in_source_table: '前版未列此指標',
  definition_changed: '口徑不同',
  horizon_not_in_previous: '前版無同期間',
};
const pct = (v: number | null | undefined) =>
  v == null ? '—' : `${v.toFixed(1)}%`;
const delta = (v: number | null | undefined) =>
  v == null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(1)} pp`;
const panel =
  'desk-panel rounded-xl border border-slate-200 bg-white p-4 sm:p-5';
const input = 'rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm';

export function CentralBankForecastPaths({
  data,
  country,
}: {
  data?: CentralBankForecastData;
  country: string;
}) {
  const [selectedDate, setSelectedDate] = useState('');
  const [selectedScenario, setSelectedScenario] = useState('');
  const [selectedYear, setSelectedYear] = useState('');
  const [selectedMetric, setSelectedMetric] = useState('');
  const scope =
    data?.countries[country] ??
    (['DE', 'FR', 'IT', 'ES'].includes(country) ? 'EA' : country);
  const bank = data?.banks[scope];
  const releases = bank?.releases ?? [];
  const release =
    releases.find((r) => r.forecast_date === selectedDate) ?? releases[0];
  if (!release)
    return (
      <section className={panel}>
        <h3 className="font-semibold">央行預測路徑</h3>
        <p className="mt-3 text-sm text-slate-600">
          此市場尚無可用的官方預測版本。
        </p>
        {data?.excluded_releases.map((r) => (
          <p
            key={r.bank + r.forecast_date}
            className="mt-2 text-xs text-amber-800"
          >
            {r.bank} · {r.forecast_date}：{r.reason}
          </p>
        ))}
      </section>
    );
  const scenario =
    release.scenarios.find((s) => s.scenario_key === selectedScenario) ??
    release.scenarios.find((s) => s.scenario_key === 'baseline') ??
    release.scenarios.find((s) => s.scenario_key === 'Scenario B') ??
    release.scenarios[0];
  const years = [
    ...new Set(
      scenario.paths
        .flatMap((m) => m.points.map((p) => p.horizon.slice(0, 4)))
        .filter((y) => /^\d{4}$/.test(y)),
    ),
  ].sort();
  const year = years.includes(selectedYear)
    ? selectedYear
    : (years.find(
        (y) => Number(y) === Number(release.forecast_date.slice(0, 4)) + 1,
      ) ?? years[0]);
  const metric =
    scenario.paths.find((m) => m.metric_id === selectedMetric) ??
    scenario.paths.find(
      (m) => m.metric_id === 'core_inflation' && m.points.length,
    ) ??
    scenario.paths.find(
      (m) => m.metric_id === 'headline_inflation' && m.points.length,
    ) ??
    scenario.paths[0];
  const chartPoints = metric.points
    .filter((p) => /^\d{4}/.test(p.horizon))
    .map((p) => ({
      horizon: p.horizon,
      本次: p.value,
      上次: p.previous_value,
    }));
  const focus = ['core_inflation', 'gdp', 'output_gap', 'unemployment']
    .map((id) => scenario.paths.find((m) => m.metric_id === id))
    .filter((m): m is Metric => !!m);
  return (
    <div className="space-y-4" data-testid={`forecast-paths-${country}`}>
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-cyan-800">
              {bank?.bank} · {release.publisher}
            </p>
            <h3 className="mt-1 text-lg font-semibold">
              央行預測路徑與歷次修正
            </h3>
            <p className="mt-2 text-xs leading-5 text-slate-500">
              {data?.coverage_note}
            </p>
          </div>
          <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs text-emerald-800">
            官方表格核對 · {release.verified_at}
          </span>
        </div>
        {scope !== country && (
          <p className="mt-3 rounded-lg border border-cyan-200 bg-cyan-50 p-3 text-sm text-cyan-900">
            {country} 共用ECB政策框架。下列為歐元區整體預測，非{country}
            本國GDP、通膨或失業率預測。
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-4">
          <label className="flex flex-col gap-1 text-xs text-slate-600">
            發布版本
            <select
              aria-label="預測發布版本"
              className={input}
              value={release.forecast_date}
              onChange={(e) => {
                setSelectedDate(e.target.value);
                setSelectedScenario('');
              }}
            >
              {releases.map((r) => (
                <option key={r.forecast_date} value={r.forecast_date}>
                  {r.forecast_date} · {r.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-slate-600">
            預測情境
            <select
              aria-label="預測情境"
              className={input}
              value={scenario.scenario_key}
              onChange={(e) => setSelectedScenario(e.target.value)}
            >
              {release.scenarios.map((s) => (
                <option key={s.scenario_key} value={s.scenario_key}>
                  {s.scenario}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-slate-600">
            政策觀察年度
            <select
              aria-label="政策觀察年度"
              className={input}
              value={year}
              onChange={(e) => setSelectedYear(e.target.value)}
            >
              {years.map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          觀察年度預設為發布次年，可切換；比較前次發布{' '}
          {release.previous_date ?? '尚無前版'}
          。同期間、同指標、同口徑與同情境才計算修正，單位為百分點（pp）。
        </p>
        <a
          className="mt-3 inline-block text-xs text-blue-700 underline"
          href={release.source_url}
          target="_blank"
          rel="noreferrer"
        >
          {release.name} 官方原文 ↗
        </a>
      </section>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {focus.map((m) => {
          const points = m.points.filter((p) => p.horizon.startsWith(year));
          return (
            <section key={m.metric_id} className={panel}>
              <h4 className="text-xs font-semibold text-slate-500">
                {year} · {m.label}
              </h4>
              {points.length ? (
                points.map((p) => (
                  <div key={p.horizon} className="mt-2">
                    <p className="font-mono text-2xl font-semibold text-slate-900">
                      {pct(p.value)}
                    </p>
                    <p className="mt-1 text-xs text-slate-600">
                      {p.horizon} · 前版 {pct(p.previous_value)} ·{' '}
                      {p.revision_pp == null
                        ? (reasons[p.comparison_status] ?? '無可比值')
                        : delta(p.revision_pp)}
                    </p>
                  </div>
                ))
              ) : (
                <p className="mt-3 text-sm text-amber-800">
                  {m.note || '此年度未列預測'}
                </p>
              )}
              <p className="mt-3 text-xs leading-5 text-slate-500">
                {m.definition || m.unit}
              </p>
            </section>
          );
        })}
      </div>
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h4 className="font-semibold">本次／上次預測路徑</h4>
          <select
            aria-label="路徑圖指標"
            className={input}
            value={metric.metric_id}
            onChange={(e) => setSelectedMetric(e.target.value)}
          >
            {scenario.paths.map((m) => (
              <option key={m.metric_id} value={m.metric_id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          {metric.unit} · {metric.definition}
        </p>
        {chartPoints.length ? (
          <figure
            className="mt-4 h-64 min-w-0"
            aria-label={`${metric.label}本次及上次路徑；完整數值見下方表格`}
          >
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={chartPoints}
                margin={{ top: 10, right: 15, left: 0, bottom: 10 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="horizon" tick={{ fontSize: 11 }} />
                <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} />
                <Tooltip
                  formatter={(v) => pct(typeof v === 'number' ? v : null)}
                />
                <Legend />
                <Line
                  type="linear"
                  dataKey="本次"
                  stroke="#0891b2"
                  strokeWidth={2.5}
                  dot={{ r: 4 }}
                  connectNulls={false}
                />
                <Line
                  type="linear"
                  dataKey="上次"
                  stroke="#94a3b8"
                  strokeWidth={2}
                  strokeDasharray="5 5"
                  dot={{ r: 3 }}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </figure>
        ) : (
          <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
            {metric.note || '此版本未列路徑'}
          </p>
        )}
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[580px] text-left text-xs">
            <caption className="sr-only">
              各指標、預測期間、本次、上次與修正幅度
            </caption>
            <thead className="bg-slate-50 text-slate-500">
              <tr>
                {['指標／口徑', '預測期間', '本次', '上次', '修正（pp）'].map(
                  (h) => (
                    <th key={h} className="p-3 font-medium">
                      {h}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {scenario.paths.flatMap((m) =>
                m.points.length
                  ? m.points.map((p) => (
                      <tr
                        key={m.metric_id + p.horizon}
                        className="border-t border-slate-100"
                      >
                        <td className="p-3">
                          <p className="font-semibold">{m.label}</p>
                          <p className="mt-1 text-slate-500">{m.unit}</p>
                        </td>
                        <td className="p-3 font-mono">{p.horizon}</td>
                        <td className="p-3 font-mono">{pct(p.value)}</td>
                        <td className="p-3 font-mono">
                          {pct(p.previous_value)}
                        </td>
                        <td
                          className={`p-3 ${p.revision_pp == null ? 'text-slate-500' : p.revision_pp > 0 ? 'text-violet-700' : p.revision_pp < 0 ? 'text-cyan-700' : 'text-slate-600'}`}
                        >
                          {p.revision_pp == null
                            ? (reasons[p.comparison_status] ?? '無可比值')
                            : delta(p.revision_pp)}
                        </td>
                      </tr>
                    ))
                  : [
                      <tr key={m.metric_id} className="border-t">
                        <td className="p-3 font-semibold">{m.label}</td>
                        <td colSpan={4} className="p-3 text-amber-800">
                          {m.note}
                        </td>
                      </tr>,
                    ],
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className={`${panel} border-indigo-200 bg-indigo-50/40`}>
        <h4 className="font-semibold">預測採用的利率假設</h4>
        <p className="mt-2 text-sm leading-6">{release.rate_assumption}</p>
        <p className="mt-2 text-xs text-slate-500">
          利率資訊截止日：{release.cutoff_date}
        </p>
        {scenario.paths
          .filter((m) => m.category === 'rates')
          .map((m) => (
            <div key={m.metric_id} className="mt-3">
              <p className="text-xs font-semibold">
                {m.label} · {m.definition}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {m.points.map((p) => (
                  <span
                    key={p.horizon}
                    className="rounded-lg border bg-white px-3 py-2 font-mono text-xs"
                  >
                    {p.horizon} · {pct(p.value)}{' '}
                    <span className="text-slate-500">
                      Δ {delta(p.revision_pp)}
                    </span>
                  </span>
                ))}
              </div>
              {!m.points.length && (
                <p className="mt-2 text-xs text-amber-800">{m.note}</p>
              )}
            </div>
          ))}
      </section>
      <section className={panel}>
        <h4 className="font-semibold">歷次發布紀錄</h4>
        <div className="mt-3 divide-y">
          {releases.map((r) => (
            <button
              key={r.forecast_date}
              aria-pressed={r.forecast_date === release.forecast_date}
              onClick={() => {
                setSelectedDate(r.forecast_date);
                setSelectedScenario('');
              }}
              className={`flex w-full flex-wrap items-center justify-between gap-2 px-3 py-3 text-left text-sm ${r.forecast_date === release.forecast_date ? 'rounded-lg bg-cyan-50 text-cyan-900' : 'hover:bg-slate-50'}`}
            >
              <span>
                <span className="mr-3 font-mono text-xs">
                  {r.forecast_date}
                </span>
                {r.name}
              </span>
              <span className="text-xs text-slate-500">
                {r.scenarios.length} 個情境 · 查看路徑 →
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
