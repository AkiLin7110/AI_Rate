import { useMemo, useState } from 'react';
import { countryNames } from '../../shared/workspace-helpers';
import { buildPolicyHistory } from './policy-history';
import { policyOutlook, policySignalStyles } from './policy-signals';
import { taipeiSnapshotDate, type MacroGuideSeries } from './regime-classifier';

const metrics = [
  ['outlook', '綜合判讀'],
  ['inflation', '通膨'],
  ['growth', '成長'],
  ['employment', '就業'],
  ['wages', '薪資'],
  ['surveys', '調查'],
] as const;
type Metric = (typeof metrics)[number][0];
const evidenceCategories = [
  'inflation',
  'growth',
  'employment',
  'wages',
  'surveys',
] as const;
type HistoryCell = ReturnType<
  typeof buildPolicyHistory
>['rows'][number]['cells'][number];

function presentation(cell: HistoryCell, metric: Metric) {
  const index = metrics.findIndex(([key]) => key === metric) - 1;
  const evidence = cell.regime?.evidence[index];
  const signal =
    metric === 'outlook'
      ? policyOutlook(cell.regime)
      : (evidence?.policySignal ?? 'unavailable');
  return {
    signal,
    value:
      metric === 'outlook'
        ? (cell.regime?.shortName ?? '尚無資料')
        : (evidence?.value ?? '—'),
    period:
      metric === 'outlook'
        ? `信心 ${signal === 'unavailable' ? '低' : cell.regime?.confidence}`
        : (evidence?.period.split(' · ')[0] ?? '無資料'),
    reason:
      metric === 'outlook'
        ? cell.regime?.evidence
            .slice(0, 2)
            .filter((item) => item.policySignal === 'unavailable')
            .map((item) => `${item.label}：${item.unavailableReason}`)
            .join('；')
        : evidence?.unavailableReason,
    evidence,
  };
}

export function PolicyHistoryHeatmap({
  countries,
  series,
  asOf,
  onOpenCategory,
}: {
  countries: string[];
  series: MacroGuideSeries[];
  asOf: string;
  onOpenCategory: (country: string, category: string) => void;
}) {
  const [metric, setMetric] = useState<Metric>('outlook');
  const [selection, setSelection] = useState<{
    country: string;
    month: string;
  } | null>(null);
  const history = useMemo(
    () => buildPolicyHistory(countries, series, asOf),
    [countries, series, asOf],
  );
  const activeCountry =
    selection && countries.includes(selection.country)
      ? selection.country
      : countries[0];
  const activeMonth =
    selection && history.months.includes(selection.month)
      ? selection.month
      : history.months.at(-1);
  const selected = history.rows
    .find((row) => row.country === activeCountry)
    ?.cells.find((cell) => cell.month === activeMonth);
  const selectedPresentation = selected ? presentation(selected, metric) : null;
  const metricLabel = metrics.find(([key]) => key === metric)![1];
  const available = history.rows
    .flatMap((row) => row.cells)
    .filter(
      (cell) => presentation(cell, metric).signal !== 'unavailable',
    ).length;
  const evidence =
    selected?.regime?.evidence
      .map((item, index) => ({ ...item, category: evidenceCategories[index] }))
      .filter((item) => metric === 'outlook' || item.category === metric) ?? [];

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <fieldset
          aria-label="年度 Heatmap 指標"
          className="min-w-0 flex flex-wrap gap-1.5"
        >
          {metrics.map(([key, label]) => (
            <button
              type="button"
              key={key}
              aria-pressed={metric === key}
              onClick={() => setMetric(key)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-cyan-600 ${metric === key ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'}`}
            >
              {label}
            </button>
          ))}
        </fieldset>
        <p className="text-xs text-slate-500">
          {history.months[0] ?? '—'} — {history.months.at(-1) ?? '—'} ·{' '}
          {available}/{countries.length * history.months.length} 格可判讀
        </p>
      </div>
      <p className="text-xs leading-5 text-slate-500">
        依目前核實版本按統計期間回看，不代表當時已公布或可取得的資料。各月可能採不同可用主指標，請依明細口徑比較。季資料沿用該月以前最近一季並標明原季度；缺值與歷史不足保留灰色。本月截至{' '}
        {taipeiSnapshotDate(asOf) ?? '日期待確認'}。點選色塊查看完整依據。
      </p>
      {history.months.length > 0 && history.rows.length > 0 ? (
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table
            aria-label={`過去12個月${metricLabel}矩陣`}
            className="w-full min-w-[1104px] table-fixed border-separate border-spacing-0 text-center text-xs"
          >
            <colgroup>
              <col className="w-24" />
              <col span={12} />
            </colgroup>
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th
                  scope="col"
                  className="sticky left-0 z-10 bg-slate-50 p-3 text-left"
                >
                  國家／地區
                </th>
                {history.months.map((month) => (
                  <th
                    scope="col"
                    key={month}
                    className="px-1 py-2.5"
                    title={
                      month === history.months.at(-1)
                        ? `截至 ${taipeiSnapshotDate(asOf)}`
                        : month
                    }
                  >
                    <span className="block text-[9px] font-normal text-slate-400">
                      {month.slice(0, 4)}
                    </span>
                    <span className="mt-0.5 block font-semibold">
                      {month.slice(5)}月
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {history.rows.map(({ country, cells }) => (
                <tr key={country} data-policy-history-country={country}>
                  <th
                    scope="row"
                    className="sticky left-0 z-10 border-t border-slate-200 bg-white p-3 text-left align-top"
                  >
                    <span className="block font-semibold text-slate-900">
                      {countryNames[country] ?? country}
                    </span>
                    <span className="mt-1 block text-[10px] font-normal text-slate-400">
                      {country}
                    </span>
                  </th>
                  {cells.map((cell) => {
                    const item = presentation(cell, metric);
                    const selectedCell =
                      country === activeCountry && cell.month === activeMonth;
                    return (
                      <td
                        key={cell.month}
                        className="border-t border-slate-200 p-1"
                      >
                        <button
                          type="button"
                          data-policy-history-cell={cell.month}
                          aria-pressed={selectedCell}
                          aria-label={`${countryNames[country] ?? country} ${cell.month} ${metricLabel}：${policySignalStyles[item.signal].label}`}
                          title={[
                            countryNames[country] ?? country,
                            cell.month,
                            item.evidence?.indicator,
                            item.value,
                            item.evidence?.period,
                            item.reason,
                            item.evidence?.statusNote,
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                          onClick={() =>
                            setSelection({ country, month: cell.month })
                          }
                          className={`grid h-24 w-full content-center grid-rows-[16px_32px_16px] place-items-center gap-y-1 overflow-hidden rounded-lg border p-2 text-center transition-shadow hover:shadow-md focus-visible:outline-2 focus-visible:outline-cyan-600 ${policySignalStyles[item.signal].tone} ${selectedCell ? 'ring-2 ring-cyan-600 ring-offset-1' : ''}`}
                        >
                          <span className="max-w-full truncate rounded bg-white/60 px-1 text-[9px] leading-4">
                            {policySignalStyles[item.signal].label}
                          </span>
                          <span
                            className={`line-clamp-2 self-center ${metric === 'outlook' ? 'text-[10px] font-semibold leading-4' : 'font-mono text-base font-semibold tabular-nums'}`}
                          >
                            {item.value}
                          </span>
                          <span className="max-w-full truncate text-[8px] leading-4 opacity-70">
                            {item.period}
                          </span>
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="rounded-xl border border-slate-200 p-5 text-sm text-slate-500">
          尚無可用國家或有效快照日期，無法建立12個月矩陣。
        </p>
      )}
      {selected && selectedPresentation && (
        <section
          aria-label="歷史格子明細"
          className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-bold text-slate-900">
              {countryNames[activeCountry] ?? activeCountry} · {activeMonth} ·{' '}
              {metricLabel}
            </h4>
            <span
              className={`rounded-md border px-2 py-1 text-xs font-semibold ${policySignalStyles[selectedPresentation.signal].tone}`}
            >
              {policySignalStyles[selectedPresentation.signal].label}
            </span>
          </div>
          <p className="mt-2 text-xs leading-5 text-slate-600">
            {(metric === 'outlook'
              ? selected.regime?.summary
              : selectedPresentation.signal === 'unavailable'
                ? selectedPresentation.reason
                : selectedPresentation.evidence?.reading) ??
              '該月尚無可用的已核實原生頻率資料，保留真實缺口。'}
          </p>
          <div
            className={`mt-3 grid gap-3 ${metric === 'outlook' ? 'sm:grid-cols-2 xl:grid-cols-3' : ''}`}
          >
            {evidence.map((item) => (
              <div
                key={item.label}
                className="min-w-0 rounded-xl border border-slate-200 bg-white p-3 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="font-semibold text-slate-800">
                    {item.label} · {item.indicator}
                  </p>
                  <p className="shrink-0 font-mono font-semibold tabular-nums">
                    {item.value}
                  </p>
                </div>
                <p className="mt-2 leading-5 text-slate-500">
                  統計期間：{item.period}
                </p>
                {item.releaseVintage && (
                  <p className="leading-5 text-slate-500">
                    目前核實的官方版本：{item.releaseVintage}
                  </p>
                )}
                <p className="mt-1 leading-5 text-slate-600">
                  {item.policySignal === 'unavailable'
                    ? '方向尚無法判定'
                    : item.reading}
                </p>
                {item.unavailableReason && (
                  <p className="mt-1 leading-5 text-amber-800">
                    {item.unavailableReason}
                  </p>
                )}
                {item.statusNote && (
                  <p className="mt-1 leading-5 text-slate-600">
                    {item.statusNote}
                  </p>
                )}
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
                  {item.sourceUrl && (
                    <a
                      className="font-semibold text-cyan-800 underline underline-offset-2"
                      href={item.sourceUrl}
                      target="_blank"
                      rel="noreferrer"
                    >
                      官方來源 ↗
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => onOpenCategory(activeCountry, item.category)}
                    className="font-semibold text-slate-600 underline underline-offset-2"
                  >
                    查看原始系列與完整歷史
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
