import type { ReactNode } from 'react';
import { pnlMoney, type PnlPeriod } from './position-pnl-types';

export const pnlPeriods = [
  ['day', 'Daily'],
  ['week', 'Weekly'],
  ['month', 'Monthly'],
  ['year', 'Yearly'],
] as const;

export const pnlTone = (value: number | null | undefined) =>
  value == null
    ? 'text-slate-500'
    : value > 0
      ? 'text-emerald-700'
      : value < 0
        ? 'text-red-700'
        : 'text-slate-800';

type PeriodCard = {
  ariaLabel: string;
  value: number | null | undefined;
  date: string;
  detail?: ReactNode;
};

export function PnlPeriodCards({
  currency,
  missingLabel,
  getCard,
}: {
  currency?: string;
  missingLabel: string;
  getCard: (key: PnlPeriod, label: string) => PeriodCard;
}) {
  return (
    <div className="@container">
      <div className="grid gap-2 @min-[26rem]:grid-cols-2 @min-[26rem]:gap-3 @min-[52rem]:grid-cols-4">
        {pnlPeriods.map(([key, label]) => {
          const { ariaLabel, value, date, detail } = getCard(key, label);
          return (
            <article
              key={key}
              aria-label={ariaLabel}
              className="flex min-w-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 rounded-xl border border-slate-200 bg-white px-3 py-2.5 tabular-nums shadow-xs @min-[26rem]:block @min-[26rem]:p-3.5"
            >
              <h5 className="flex items-center justify-between gap-1 text-xs font-semibold text-slate-700 @min-[18rem]:text-sm">
                {label} 損益
                {currency && (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium tracking-wide text-slate-600 @max-[18rem]:sr-only">
                    {currency}
                  </span>
                )}
              </h5>
              <p
                className={`flex items-center font-semibold tracking-tight wrap-anywhere @min-[26rem]:my-2 @min-[26rem]:min-h-8 ${pnlTone(value)} ${value == null ? 'text-base' : '@min-[18rem]:text-[clamp(1.125rem,2.2cqi,1.625rem)]'}`}
              >
                {value == null ? missingLabel : pnlMoney(value)}
              </p>
              <div className="flex w-full flex-wrap justify-between gap-x-2 gap-y-1 text-xs text-slate-500 @min-[26rem]:block @min-[26rem]:space-y-1">
                <p>{date}</p>
                {detail}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
