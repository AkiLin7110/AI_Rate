import { useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { FxRateFrame } from '../products/product-types';
import { tenorDays } from './fx-liquidity-math';
import { researchPairFor } from './fx-liquidity-research';
import { formatLevel } from './monitor-data';

const tenors = Object.keys(tenorDays);
const series = [
  { key: 'implied', label: 'Implied', color: 'var(--fx-implied)' },
  { key: 'ois', label: 'OIS', color: 'var(--fx-ois)' },
] as const;

function difference(a: number | null, b: number | null) {
  if (a == null || b == null) return '—';
  const bp = Number(((a - b) * 100).toFixed(1));
  const tone =
    bp > 0
      ? 'text-rose-700 dark:text-rose-400'
      : bp < 0
        ? 'text-emerald-700 dark:text-emerald-400'
        : '';
  return (
    <span className={tone}>
      {bp > 0 ? '+' : ''}
      {bp.toFixed(1)}
    </span>
  );
}

function CurrencyCurve({
  pair,
  frames,
  usd = false,
  selector,
}: {
  pair: string;
  frames: FxRateFrame[];
  usd?: boolean;
  selector?: React.ReactNode;
}) {
  const local = researchPairFor(pair);
  const currency = usd ? 'USD' : local?.local;
  const benchmark = usd ? 'SOFR' : local?.overnight;
  const rates = (frame: FxRateFrame | undefined, tenor: string) => {
    const node = frame?.pairs[pair]?.[tenor];
    return {
      implied: (usd ? node?.usd_implied : node?.implied) ?? null,
      ois: (usd ? node?.usd_ois : node?.ois) ?? null,
    };
  };
  const rows = tenors.map((tenor) => ({
    tenor,
    ...rates(frames[0], tenor),
    previous: rates(frames[1], tenor),
  }));
  const hasRates = rows.some((row) => row.implied != null || row.ois != null);
  return (
    <figure
      aria-label={`${currency} 利率曲線`}
      className="min-w-0 rounded-xl border bg-card p-3 text-card-foreground"
    >
      <figcaption className="mb-2 flex min-h-7 flex-wrap items-center justify-between gap-1">
        <span className="flex items-baseline gap-2">
          <b>{currency}</b>
          <span className="text-xs text-muted-foreground">{benchmark}</span>
        </span>
        {selector ?? (
          <span className="text-xs text-muted-foreground">{pair}</span>
        )}
      </figcaption>
      {hasRates ? (
        <>
          <ResponsiveContainer width="100%" height={146} minWidth={0}>
            <LineChart
              data={rows}
              margin={{ left: 0, right: 0, top: 10, bottom: 10 }}
            >
              <CartesianGrid
                stroke="var(--border)"
                vertical={false}
                strokeDasharray="3 3"
              />
              <XAxis dataKey="tenor" scale="band" hide />
              <YAxis
                width={60}
                domain={['auto', 'auto']}
                tickCount={4}
                axisLine={false}
                tickLine={false}
                tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }}
                tickFormatter={(value: number) => `${value.toFixed(2)}%`}
              />
              <Tooltip
                formatter={(value) => formatLevel(Number(value), 'pct')}
                contentStyle={{
                  background: 'var(--popover)',
                  color: 'var(--popover-foreground)',
                  border: '1px solid var(--border)',
                  borderRadius: 8,
                  fontSize: 12,
                }}
              />
              {series.map(({ key, label, color }) => (
                <Line
                  key={key}
                  dataKey={key}
                  name={label}
                  type="linear"
                  stroke={color}
                  strokeWidth={2}
                  strokeDasharray={key === 'ois' ? '5 3' : undefined}
                  dot={{
                    r: 3,
                    fill: key === 'ois' ? 'var(--card)' : color,
                    strokeDasharray: 'none',
                  }}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
          <table
            aria-label={`${currency} 利率與日變動`}
            className="w-full table-fixed text-center text-xs tabular-nums"
          >
            <thead className="bg-muted/50 text-muted-foreground">
              <tr>
                <th className="w-[60px] py-1 text-left font-medium">年率 %</th>
                {tenors.map((tenor) => (
                  <th key={tenor}>{tenor}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {series.map(({ key, label, color }) => (
                <tr key={key} className="border-b">
                  <th scope="row" className="text-left" style={{ color }}>
                    {label}
                  </th>
                  {rows.map((row) => (
                    <td key={row.tenor} className="py-1.5">
                      {row[key]?.toFixed(3) ?? '—'}
                      {frames[1] && (
                        <span className="block text-[11px] text-muted-foreground">
                          {difference(row[key], row.previous[key])}
                        </span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
              <tr>
                <th scope="row" className="pt-1.5 text-left font-medium">
                  差額 bp
                </th>
                {rows.map((row) => (
                  <td key={row.tenor} className="pt-1.5">
                    {difference(row.implied, row.ois)}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </>
      ) : (
        <p className="py-6 text-center text-sm text-muted-foreground">
          當日無利率資料
        </p>
      )}
    </figure>
  );
}

function curveNotice(
  current: FxRateFrame | undefined,
  pairs: string[],
  newerForwards: boolean,
) {
  if (!current) return '尚無曲線資料。';
  if (newerForwards) return '曲線日期早於部分遠期點。';
  for (const pair of pairs) {
    for (const tenor of tenors) {
      const node = current.pairs[pair]?.[tenor];
      const hasOisQuote = pair !== 'USD/SGD' || tenor !== '1W';
      if (node?.implied == null || (hasOisQuote && node.ois == null)) {
        return '部分天期缺少同日報價，以「—」標示。';
      }
    }
  }
  return '';
}

export function FxRateCurves({
  pairs,
  frames,
  newerForwards,
}: {
  pairs: string[];
  frames: FxRateFrame[];
  newerForwards: boolean;
}) {
  const [source, setSource] = useState(pairs[0]);
  const usdPair = pairs.includes(source) ? source : pairs[0];
  const [current, previous] = frames;
  const notice = curveNotice(current, pairs, newerForwards);
  return (
    <section
      aria-label="各幣別利率曲線"
      className="@container mt-5 [--fx-implied:#0674a9] [--fx-ois:#b15e09] dark:rounded-xl dark:bg-background dark:px-2 dark:py-3 dark:text-foreground dark:[--fx-implied:#58c4ef] dark:[--fx-ois:#f5ac56]"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <h3 className="text-sm font-semibold @max-[360px]:w-full">
          各幣別利率曲線
        </h3>
        {series.map(({ key, color }) => (
          <span key={key} className="flex items-center gap-1.5 text-xs">
            <span
              className={`w-6 border-t-2 ${key === 'ois' ? 'border-dashed' : ''}`}
              style={{ borderColor: color }}
            />
            {key === 'ois' ? 'OIS Rate' : 'FX Implied Rate'}
          </span>
        ))}
      </div>
      {notice && (
        <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
          {notice}
          請至「商品反應」的「全部商品」更新 Bloomberg 行情。
        </p>
      )}
      {current && (
        <>
          <p className="my-2 text-xs text-muted-foreground">
            {current.date} 年率（%）
            {previous && `／下排為較 ${previous.date} 變動（bp）`}
            。差額為 Implied − OIS（bp）。
          </p>
          <div
            className={`grid gap-3 @min-[740px]:grid-cols-2 ${pairs.length > 1 ? '@min-[1140px]:grid-cols-3' : ''}`}
          >
            {pairs.map((pair) => (
              <CurrencyCurve key={pair} pair={pair} frames={frames} />
            ))}
            <CurrencyCurve
              pair={usdPair}
              frames={frames}
              usd
              selector={
                pairs.length > 1 ? (
                  <select
                    aria-label="USD 隱含利率來源幣對"
                    className="rounded-md border bg-card px-2 py-1 text-xs"
                    value={usdPair}
                    onChange={(event) => setSource(event.target.value)}
                  >
                    {pairs.map((pair) => (
                      <option key={pair}>{pair}</option>
                    ))}
                  </select>
                ) : undefined
              }
            />
          </div>
          <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
            隱含利率以同日即期、遠期點與另一幣別的同天期 OIS 按單利估算，天數取
            7、30、90、180、365 天。USD 依所選幣對反推。
            {pairs.includes('USD/SGD') &&
              'SGD 1W 缺直接 OIS 報價，該期無法由 SGD 反推 USD。'}
          </p>
        </>
      )}
    </section>
  );
}
