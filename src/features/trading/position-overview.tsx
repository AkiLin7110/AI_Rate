import { useState } from 'react';
import { input } from '@/shared/workspace-helpers';
import { pnlMoney, taipeiDate, type PnlPeriod } from './position-pnl-types';
import {
  PositionPerformance,
  type PerformanceAmount,
} from './position-performance';

export type PositionOverviewData = {
  position_count: number;
  active_count: number;
  closed_count: number;
  period_starts: Record<PnlPeriod, string>;
  amounts: (PerformanceAmount & {
    currency: string;
    metrics: Record<
      PnlPeriod,
      {
        value: number | null;
        available: number;
        total: number;
      }
    >;
  })[];
};
const periods = [
  ['day', 'Daily'],
  ['week', 'Weekly'],
  ['month', 'Monthly'],
  ['year', 'Yearly'],
] as const;

export function PositionOverview({
  data,
  asOf,
  source,
  api,
}: {
  data: PositionOverviewData | null;
  asOf: string;
  source: string;
  api?: string;
}) {
  const [selected, setSelected] = useState('');
  const [period, setPeriod] = useState<PnlPeriod>('week');
  const amount =
    data?.amounts.find((a) => a.currency === selected) ?? data?.amounts[0];
  return (
    <section
      aria-label="部位期間總覽"
      className="space-y-3 rounded-xl bg-slate-50 p-3"
    >
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h4 className="font-semibold">全體部位損益</h4>
          <p className="text-xs text-slate-500">
            {asOf === taipeiDate() ? '今天' : '統計日'} {asOf} ·
            含未分組及已關閉部位 ·{' '}
            {source === 'manual' ? '人工帳本' : 'BBG 估算'}
          </p>
          {amount?.latest_data_date && (
            <p className="text-xs text-slate-500">
              最近資料日 {amount.latest_data_date}
            </p>
          )}
          {data && (
            <p className="mt-1 text-xs text-slate-500">
              共 {data.position_count} 筆 · 持倉 {data.active_count} 筆 · 已關閉{' '}
              {data.closed_count} 筆
            </p>
          )}
        </div>
        <label className="text-xs">
          幣別
          <select
            aria-label="部位總覽幣別"
            className={input}
            value={amount?.currency ?? ''}
            disabled={!data?.amounts.length}
            onChange={(e) => setSelected(e.target.value)}
          >
            {!data?.amounts.length && <option value="">尚無幣別</option>}
            {data?.amounts.map((a) => (
              <option key={a.currency} value={a.currency}>
                {a.currency}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!data ? (
        <output className="text-sm text-slate-500">讀取部位總覽中…</output>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {periods.map(([key, label]) => {
            const metric = amount?.metrics[key];
            const start = data.period_starts[key];
            return (
              <article
                key={key}
                aria-label={`${label} 部位損益`}
                className="min-w-0 rounded-xl border bg-white p-3"
              >
                <h5 className="text-xs text-slate-500">
                  {label} 損益{amount ? `（${amount.currency}）` : ''}
                </h5>
                <p
                  className={`mt-2 text-2xl font-semibold tabular-nums ${metric?.value == null ? 'text-slate-400' : metric.value > 0 ? 'text-emerald-700' : metric.value < 0 ? 'text-red-700' : 'text-slate-900'}`}
                >
                  {metric?.value == null
                    ? '待取得損益'
                    : pnlMoney(metric.value)}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {key === 'day' ? asOf : `${start} ～ ${asOf}`}
                </p>
                {key === 'day' &&
                  metric?.value == null &&
                  amount?.latest_daily &&
                  amount.latest_daily.date < asOf && (
                    <p className="mt-1 text-xs text-slate-500">
                      最近有效日 {amount.latest_daily.date}：
                      {pnlMoney(amount.latest_daily.daily_pnl)}
                    </p>
                  )}
                <p className="mt-1 text-xs text-slate-500">
                  {metric?.available ?? 0}/{metric?.total ?? 0} 筆可計算
                  {metric &&
                  metric.available > 0 &&
                  metric.available < metric.total
                    ? ' · 部分小計'
                    : ''}
                </p>
              </article>
            );
          })}
        </div>
      )}
      {data && (
        <PositionPerformance
          amount={amount}
          period={period}
          onPeriod={setPeriod}
          explanationContext={api ? { api, asOf, source } : undefined}
        />
      )}
      <p className="text-xs text-slate-500">
        幣別分開合計；缺報價或紀錄不補零。BBG
        為行情變動估算，未含票息、應計與融資。
      </p>
    </section>
  );
}
