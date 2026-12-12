import { useState } from 'react';
import { input } from '@/shared/workspace-helpers';
import { PnlPeriodCards } from './pnl-period-cards';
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
      className="min-w-0 space-y-4 rounded-2xl bg-slate-50 p-3 sm:p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-1 text-xs text-slate-600">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-base font-semibold text-slate-900">
              全體部位損益
            </h4>
            <span className="rounded-md bg-cyan-100/60 px-2 py-1 font-medium text-cyan-900">
              {source === 'manual' ? '手動登錄' : 'BBG 估算'}
            </span>
          </div>
          <p>
            {asOf === taipeiDate() ? '今天' : '統計日'} {asOf}
            {amount?.latest_data_date &&
              ` · 最近資料日 ${amount.latest_data_date}`}
          </p>
          {data && (
            <p>
              共 {data.position_count} 筆 · 持倉 {data.active_count} 筆 · 已關閉{' '}
              {data.closed_count} 筆 · 含未分組部位
            </p>
          )}
        </div>
        <label className="flex items-center gap-2 whitespace-nowrap text-xs font-medium text-slate-600">
          幣別
          <select
            aria-label="部位總覽幣別"
            className={`${input} mt-0! w-auto! bg-white!`}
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
        <PnlPeriodCards
          currency={amount?.currency}
          missingLabel="待取得損益"
          getCard={(key, label) => {
            const metric = amount?.metrics[key];
            const latest = amount?.latest_daily;
            return {
              ariaLabel: `${label} 部位損益`,
              value: metric?.value,
              date:
                key === 'day' ? asOf : `${data.period_starts[key]} ～ ${asOf}`,
              detail: (
                <>
                  <p>
                    {metric?.available ?? 0}/{metric?.total ?? 0} 筆可計算
                    {metric &&
                      metric.available > 0 &&
                      metric.available < metric.total && (
                        <span className="text-amber-800"> · 部分小計</span>
                      )}
                  </p>
                  {key === 'day' &&
                    metric?.value == null &&
                    latest &&
                    latest.date < asOf && (
                      <p>
                        最近有效日 {latest.date}：{pnlMoney(latest.daily_pnl)}
                      </p>
                    )}
                </>
              ),
            };
          }}
        />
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
