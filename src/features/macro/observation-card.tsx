import {
  bloombergBadge,
  isMichiganMedian,
  referenceLabel,
} from '@/shared/bloomberg-observations';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { countryNames, Source } from '../../shared/workspace-helpers';
import type { WorkspacePoint } from '../workspace/workspace-types';

export function PointCard({
  point,
  history,
}: {
  point: WorkspacePoint;
  history?: WorkspacePoint[];
}) {
  const monthlySurvey =
    isMichiganMedian(point.series_id) &&
    point.verification_kind === 'bloomberg';
  const prior = monthlySurvey ? history?.at(-2) : undefined;
  const priorDate = prior && new Date(prior.period + '-01T00:00:00Z');
  if (priorDate) priorDate.setUTCMonth(priorDate.getUTCMonth() + 1);
  const previous =
    priorDate &&
    Number.isFinite(priorDate.valueOf()) &&
    priorDate.toISOString().slice(0, 7) === point.period
      ? prior
      : undefined;
  const change =
    point.value != null && previous?.value != null
      ? point.value - previous.value
      : null;
  const badge =
    point.status === 'official_missing'
      ? '官方確認缺值'
      : point.verification_kind === 'bloomberg'
        ? bloombergBadge(point.series_id)
        : point.verification_kind === 'calculated'
          ? '官方輸入／計算已驗算'
          : '官方已核實';
  return (
    <article
      data-observation-id={point.id}
      className={`desk-metric min-w-0 rounded-xl border p-4 ${point.update ? 'border-amber-400 bg-amber-50' : 'bg-white'}`}
    >
      <div className="flex flex-wrap justify-between gap-2">
        <h3 className="font-semibold">
          {countryNames[point.country]} · {point.label}
        </h3>
        {point.update && (
          <span className="text-xs font-semibold text-amber-800">
            本日{point.update.change_type === 'new' ? '新增' : '更新'}
          </span>
        )}
      </div>
      {monthlySurvey && point.value != null ? (
        <dl className="my-3 grid grid-cols-2 gap-2 text-slate-700">
          <div className="rounded-lg bg-cyan-50 px-3 py-2">
            <dt className="text-xs">
              最新月值 · {point.period} {point.source_flags}
            </dt>
            <dd className="mt-1 font-mono text-2xl font-semibold text-cyan-900">
              {point.value.toFixed(1)}%
            </dd>
          </div>
          <div className="rounded-lg bg-slate-50 px-3 py-2">
            <dt className="text-xs">
              前月{previous && ' · ' + previous.period}
            </dt>
            <dd className="mt-1 font-mono text-2xl font-semibold">
              {previous?.value != null
                ? previous.value.toFixed(1) + '%'
                : '缺值'}
            </dd>
          </div>
          {change != null && (
            <div className="col-span-2 flex gap-2 text-sm">
              <dt>較前月</dt>
              <dd className="font-medium">
                {change === 0
                  ? '持平'
                  : (change > 0 ? '上升 ' : '下降 ') +
                    Math.abs(change).toFixed(1) +
                    ' 個百分點'}
              </dd>
            </div>
          )}
        </dl>
      ) : (
        <p className="my-3 break-words font-mono text-2xl font-bold">
          {point.value === null
            ? '缺值'
            : point.value.toLocaleString('en-US', {
                maximumFractionDigits: 4,
              })}{' '}
          <span className="text-sm font-normal">{point.unit}</span>
        </p>
      )}
      <p className="desk-verification text-xs text-emerald-800">{badge}</p>
      {!monthlySurvey && (
        <p className="mt-2 text-sm">統計期間：{point.period}</p>
      )}
      <p className="mt-1 text-xs text-slate-500">
        {point.version_label}：{point.release_vintage} · 核對：
        {point.verified_at}
      </p>
      <div className="mt-2 text-xs">
        <Source url={point.source_url} label={point.source_name} />
        {monthlySurvey && point.reference_url && (
          <div className="mt-1">
            <Source url={point.reference_url} label="密西根大學調查公告" />
          </div>
        )}
      </div>
      {point.official_series && (
        <section
          data-cpi-source={point.official_series.series_id}
          aria-label={`${point.label} 官方來源與計算口徑`}
          className="mt-3 space-y-2 rounded-lg border border-cyan-100 bg-cyan-50/50 p-3 text-sm leading-6"
        >
          <p className="font-semibold">{point.official_series.agency}</p>
          <p>
            {point.official_series.scope} · {point.official_series.adjustment} ·{' '}
            {point.official_series.frequency}
          </p>
          <p className="break-all font-mono text-xs">
            系列代碼：{point.official_series.series_id}
          </p>
          <p>年增率：{point.official_series.formula}</p>
          <p className="text-xs text-slate-600">
            API 版本取得日：{point.official_series.snapshot_date}
            ，不是原始公告日。年增率採未季調指數，不與季調月增率混用。
          </p>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            <Source url={point.official_series.data_url} label="BLS 歷史數據" />
            <Source url={point.official_series.api_url} label="BLS 原始 API" />
            <Source
              url={point.official_series.release_url}
              label="BLS CPI 新聞公報"
            />
          </div>
        </section>
      )}
      {monthlySurvey && (
        <p className="mt-3 text-xs font-medium text-slate-500">
          近 12 個月走勢
        </p>
      )}
      {history &&
        history.filter((p) => !p.period.includes('YTD')).length > 1 && (
          <div
            className="desk-sparkline h-24 min-w-0"
            aria-label={`${point.label} 已核實歷史趨勢`}
          >
            <ResponsiveContainer
              width="100%"
              height="100%"
              initialDimension={{ width: 300, height: 96 }}
            >
              <LineChart
                data={history
                  .filter((p) => !p.period.includes('YTD'))
                  .slice(-12)}
                margin={{ top: 12, right: 8, bottom: 0, left: 8 }}
              >
                <XAxis
                  dataKey="period"
                  tick={{ fontSize: 10, fill: '#8193a9' }}
                  axisLine={false}
                  tickLine={false}
                  minTickGap={45}
                />
                <YAxis hide domain={['auto', 'auto']} />
                <Tooltip
                  formatter={(v) => [
                    `${Array.isArray(v) ? v.join(', ') : String(v ?? '')} ${point.unit}`,
                    '觀測值',
                  ]}
                />
                <Line
                  dataKey="value"
                  stroke="#0891b2"
                  strokeWidth={2.5}
                  dot={{ r: 2 }}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      {point.observation_notes && (
        <details className="mt-3 text-xs text-slate-600">
          <summary className="cursor-pointer">指標定義與核對範圍</summary>
          <p className="mt-2 leading-relaxed">{point.observation_notes}</p>
        </details>
      )}
      {point.calculation && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer font-semibold">
            公式與官方輸入 · 截止 {point.calculation.cutoff_period}
          </summary>
          <p className="mt-2 leading-relaxed">{point.calculation.definition}</p>
          <p className="mt-2">
            公式：
            {point.calculation.formula === 'mean'
              ? '已列輸入的等權算術平均'
              : point.calculation.formula === 'same_period_ratio'
                ? '（本期合計 ÷ 去年同期合計 − 1）× 100'
                : point.calculation.formula}
            ，四捨五入至小數一位
          </p>
          {point.calculation.inputs.map((s, i) => (
            <p key={i} className="mt-1 break-all">
              {s.artifact}：{s.periods.join('、')}；值 {s.values.join('、')}
            </p>
          ))}
        </details>
      )}
      {history && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer font-semibold">
            已核實歷史（{history.length} 期）
          </summary>
          <div className="mt-3 h-44 w-full min-w-0">
            <ResponsiveContainer
              width="100%"
              height="100%"
              initialDimension={{ width: 300, height: 176 }}
            >
              <LineChart
                data={history.filter((p) => !p.period.includes('YTD'))}
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="period" tick={{ fontSize: 9 }} />
                <YAxis tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                <Tooltip
                  formatter={(value) => [
                    value === null
                      ? '缺值'
                      : `${Array.isArray(value) ? value.join(', ') : String(value ?? '')} ${point.unit}`,
                    '觀測值',
                  ]}
                />
                <Line
                  dataKey="value"
                  stroke="#0891b2"
                  connectNulls={false}
                  isAnimationActive={false}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          {history.some((p) => p.period.includes('YTD')) && (
            <p className="text-slate-500">
              缺值保留斷點，YTD 另列，不與完整年度連線。
            </p>
          )}
          <div className="mt-2 max-h-64 overflow-y-auto">
            {(monthlySurvey ? [...history].reverse() : history).map((p) => (
              <div
                key={p.id}
                className={`my-1 rounded border p-2 ${p.update ? 'bg-amber-50' : ''}`}
              >
                <p>
                  {p.period} · {p.value ?? '缺值'} {p.unit}
                  {monthlySurvey && p.source_flags
                    ? ' · ' + p.source_flags
                    : ''}
                </p>
                <p>
                  版本 {p.release_vintage} · 核對 {p.verified_at}
                </p>
                <Source
                  url={p.source_url}
                  label={
                    p.verification_kind === 'bloomberg'
                      ? 'Bloomberg 歷史資料'
                      : '原始來源'
                  }
                />
                {p.reference_url && (
                  <div>
                    <Source
                      url={p.reference_url}
                      label={referenceLabel(p.series_id, p.period)}
                    />
                  </div>
                )}
              </div>
            ))}
          </div>
        </details>
      )}
    </article>
  );
}

export const refreshStateLabels: Record<string, string> = {
  running: '正在刷新',
  completed: '刷新完成',
  failed: '刷新失敗',
};
