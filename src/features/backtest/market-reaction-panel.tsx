import { signed } from '@/shared/dashboard-helpers';
import { ProductTrend } from '../products/product-reactions';
import { productPeriods } from '../products/product-types';
import type { BacktestResult } from './backtest-types';

export function MarketReactionPanel({ result }: { result: BacktestResult }) {
  const market = result.market_reaction;
  if (!market) return null;
  return (
    <section className="space-y-3 rounded-xl border p-4">
      <h3 className="font-semibold">商品反應 · Daily／Weekly／Monthly／3M</h3>
      <p className="text-xs text-muted-foreground">
        使用與商品反應相同的每日行情與期間基準，以本次結束日前最後觀察計算；歷史回測不引用未來行情。基準超過七天缺口時不補值。
      </p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {productPeriods.map(([key, label]) => {
          const change = market.changes[key];
          return (
            <div className="rounded-lg bg-slate-50 p-3" key={key}>
              <p className="text-xs">{label}</p>
              <p className="mt-1 font-semibold">
                {change.value === null
                  ? '—'
                  : `${signed(change.value, 2)} ${change.unit}`}
              </p>
              <p className="text-xs text-muted-foreground">
                {change.baseline_date
                  ? `基準 ${change.baseline_date} → ${market.latest?.date}`
                  : '比較資料不足'}
              </p>
              <ProductTrend
                points={market.trends[key]}
                label={`${result.instrument.name} ${label}`}
              />
            </div>
          );
        })}
      </div>
    </section>
  );
}
