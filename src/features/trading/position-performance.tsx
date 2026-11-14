import { useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { input } from '@/shared/workspace-helpers';
import { pnlMoney, type PnlPeriod } from './position-pnl-types';
import {
  PositionExplanation,
  type ExplanationContext,
} from './position-explanation';

export type CumulativePoint = {
  date: string;
  value: number | null;
  daily_pnl: number | null;
  observed: number;
  available: number;
  total: number;
};
export type PositionContributor = {
  position_id: string;
  ticker: string;
  asset_class?: string;
  book: string;
  external_position_id: string;
  direction: number;
  status: string;
  group_name: string | null;
  values: Record<PnlPeriod, number | null>;
};
export type PerformanceAmount = {
  currency: string;
  cumulative?: CumulativePoint[];
  latest_data_date?: string | null;
  latest_daily?: CumulativePoint | null;
  contributors?: PositionContributor[];
};
export const rankPositions = (
  rows: PositionContributor[],
  period: PnlPeriod,
  losersFirst = false,
) =>
  [...rows].sort((a, b) => {
    const x = a.values[period],
      y = b.values[period];
    if (x == null)
      return y == null ? a.position_id.localeCompare(b.position_id) : 1;
    if (y == null) return -1;
    return (
      (losersFirst ? x - y : y - x) ||
      a.position_id.localeCompare(b.position_id)
    );
  });
const labels: Record<PnlPeriod, string> = {
  day: 'Daily',
  week: 'Weekly',
  month: 'Monthly',
  year: 'Yearly',
};
const compact = (value: number) =>
  new Intl.NumberFormat('zh-TW', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);

export function PositionPerformance({
  amount,
  period,
  onPeriod,
  explanationContext,
}: {
  amount: PerformanceAmount | undefined;
  period: PnlPeriod;
  onPeriod: (period: PnlPeriod) => void;
  explanationContext?: ExplanationContext;
}) {
  const [explanation, setExplanation] = useState<PositionContributor | null>(
    null,
  );
  const [losersFirst, setLosersFirst] = useState(false);
  const [page, setPage] = useState(0);
  const rows = rankPositions(amount?.contributors ?? [], period, losersFirst);
  const context = `${amount?.currency}|${period}|${losersFirst}`;
  const [pageContext, setPageContext] = useState(context);
  const activePage =
    context === pageContext
      ? Math.min(page, Math.max(0, Math.ceil(rows.length / 6) - 1))
      : 0;
  const movePage = (next: number) => {
    setPageContext(context);
    setPage(next);
  };
  const values = rows.map((r) => r.values[period]);
  const winners = values.filter((v) => v != null && v > 0).length;
  const losers = values.filter((v) => v != null && v < 0).length;
  const missing = values.filter((v) => v == null).length;
  const curve = amount?.cumulative ?? [];
  const usable = curve.filter((p) => p.value != null);
  const latest = usable.at(-1);
  return (
    <div className="grid min-w-0 gap-3 lg:grid-cols-2">
      <section
        aria-label="累積損益圖"
        className="min-w-0 rounded-xl border bg-white p-3"
      >
        <div className="flex flex-wrap justify-between gap-2">
          <div>
            <h5 className="font-semibold">本年累積損益</h5>
            <p className="text-xs text-slate-500">
              {amount?.currency ?? '—'} · 依可用估值日累計
            </p>
          </div>
          <div className="text-right">
            <p className="font-semibold tabular-nums">
              {latest ? pnlMoney(latest.value) : '尚無累積資料'}
            </p>
            <p className="text-xs text-slate-500">
              {latest ? `截至 ${latest.date}` : '尚無可繪製資料'}
            </p>
          </div>
        </div>
        {usable.length ? (
          <div className="mt-2 h-52 min-w-0">
            <ResponsiveContainer
              width="100%"
              height="100%"
              minWidth={0}
              initialDimension={{ width: 480, height: 208 }}
            >
              <LineChart
                data={curve}
                margin={{ top: 12, right: 16, bottom: 0, left: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="date"
                  tickFormatter={(d) => String(d).slice(5)}
                  minTickGap={32}
                  tick={{ fontSize: 10 }}
                />
                <YAxis
                  width={55}
                  tickFormatter={compact}
                  tick={{ fontSize: 10 }}
                />
                <ReferenceLine y={0} stroke="#94a3b8" />
                <Tooltip
                  content={({ active, payload }) => {
                    const point = payload?.[0]?.payload as
                      | CumulativePoint
                      | undefined;
                    if (!active || !point) return null;
                    return (
                      <div className="rounded-lg border bg-white p-2 text-xs shadow">
                        <p>{point.date}</p>
                        <p>
                          累積 {pnlMoney(point.value)} {amount?.currency}
                        </p>
                        <p>
                          {point.available}/{point.total} 筆可計算
                        </p>
                        <p>
                          當日{' '}
                          {point.daily_pnl == null
                            ? '無新估值'
                            : pnlMoney(point.daily_pnl)}
                        </p>
                      </div>
                    );
                  }}
                />
                <Line
                  type="linear"
                  dataKey="value"
                  stroke="#0891b2"
                  strokeWidth={2}
                  dot={usable.length < 3 ? { r: 4 } : false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="flex h-52 items-center justify-center text-sm text-slate-500">
            尚無可用損益，請更新行情或登錄損益。
          </p>
        )}
        <p className="mt-1 text-xs text-slate-500">
          {usable.length === 1
            ? '目前僅一個有效資料日，尚無完整趨勢。'
            : '缺值不補零；資料未齊時為可計算部位的小計。'}
        </p>
      </section>
      <section
        aria-label="部位損益排行"
        className="min-w-0 rounded-xl border bg-white p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h5 className="font-semibold">哪些部位在賺錢</h5>
          <div className="flex gap-1">
            <select
              aria-label="部位排行期間"
              className={`${input} !w-auto !py-1 text-xs`}
              value={period}
              onChange={(e) => onPeriod(e.target.value as PnlPeriod)}
            >
              {Object.entries(labels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="部位排行順序"
              className={`${input} !w-auto !py-1 text-xs`}
              value={losersFirst ? 'loss' : 'gain'}
              onChange={(e) => setLosersFirst(e.target.value === 'loss')}
            >
              <option value="gain">獲利優先</option>
              <option value="loss">虧損優先</option>
            </select>
          </div>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          {amount?.currency ?? '—'} · 獲利 {winners} 筆 · 虧損 {losers} 筆 ·
          未估值 {missing} 筆
        </p>
        <ul className="mt-2 space-y-1" aria-label="部位損益貢獻">
          {rows.slice(activePage * 6, (activePage + 1) * 6).map((row) => {
            const value = row.values[period];
            return (
              <li
                key={row.position_id}
                className="flex min-w-0 items-center justify-between gap-2 border-b border-slate-100 py-2 text-xs"
              >
                <div className="min-w-0">
                  <p className="truncate font-medium" title={row.ticker}>
                    {row.ticker}
                  </p>
                  <p className="truncate text-slate-500">
                    {row.asset_class === 'irs'
                      ? row.direction === 1
                        ? '多／Receive'
                        : '空／Pay'
                      : row.direction === 1
                        ? '做多'
                        : '做空'}{' '}
                    · {row.group_name ?? '未分組'} ·{' '}
                    {row.status === 'closed' ? '已關閉' : '持倉中'}
                  </p>
                  <p className="truncate text-[10px] text-slate-400">
                    {row.book} · {row.external_position_id}
                  </p>
                </div>
                <span
                  className={`shrink-0 font-semibold tabular-nums ${value == null ? 'text-slate-400' : value > 0 ? 'text-emerald-700' : value < 0 ? 'text-red-700' : 'text-slate-600'}`}
                >
                  {value == null
                    ? '未估值'
                    : `${value > 0 ? '▲ ' : value < 0 ? '▼ ' : ''}${pnlMoney(value)}`}
                </span>
                {explanationContext && value != null && value !== 0 && (
                  <button
                    type="button"
                    className="shrink-0 text-xs text-cyan-800 underline"
                    onClick={() => setExplanation(row)}
                    aria-label={`${row.ticker} ${value > 0 ? '獲利原因' : '損益原因'}`}
                  >
                    {value > 0 ? '獲利原因' : '損益原因'}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
        {!rows.length && (
          <p className="py-8 text-center text-sm text-slate-500">
            此範圍尚無部位。
          </p>
        )}
        {rows.length > 6 && (
          <div className="mt-2 flex items-center justify-end gap-2 text-xs">
            <button
              type="button"
              disabled={!activePage}
              onClick={() => movePage(activePage - 1)}
            >
              上一頁
            </button>
            <span>
              {activePage + 1}/{Math.ceil(rows.length / 6)}
            </span>
            <button
              type="button"
              disabled={(activePage + 1) * 6 >= rows.length}
              onClick={() => movePage(activePage + 1)}
            >
              下一頁
            </button>
          </div>
        )}
      </section>
      {explanation && explanationContext && amount && (
        <PositionExplanation
          key={`${explanation.position_id}|${explanationContext.asOf}|${explanationContext.source}|${amount.currency}|${period}`}
          id={explanation.position_id}
          ticker={explanation.ticker}
          currency={amount.currency}
          context={explanationContext}
          period={period}
          onClose={() => setExplanation(null)}
        />
      )}
    </div>
  );
}
