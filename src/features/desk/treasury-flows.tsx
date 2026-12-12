import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export type Flow = {
  holding?: number | null;
  net: number | null;
  status?: string;
  valuation?: number | null;
};
type Market = { code: string; name: string; history: (Flow | null)[] };
export type TreasuryFlowsData = {
  asOf: string;
  months: string[];
  residents: Market[];
};

export const amount = (v: number | null | undefined, signed = true) =>
  v == null
    ? '—'
    : (v / 1000).toLocaleString('en-US', {
        minimumFractionDigits: 3,
        maximumFractionDigits: 3,
        signDisplay: signed ? 'exceptZero' : 'auto',
      });
export const ink = (v: number | null | undefined) =>
  !v ? 'text-slate-700' : v > 0 ? 'text-teal-700' : 'text-rose-700';

export function cumulativeFlow(
  months: string[],
  market: Pick<Market, 'history'>,
  n: number,
) {
  if (months.length < n || market.history.length !== months.length) return null;
  let sum = 0;
  let next: number | undefined;
  for (let i = months.length - 1; i >= months.length - n; i--) {
    const net = market.history[i]?.net;
    const [year, month] = months[i].split('-').map(Number);
    const period = year * 12 + month;
    if (
      net == null ||
      !Number.isFinite(net) ||
      (next != null && period !== next - 1)
    )
      return null;
    sum += net;
    next = period;
  }
  return sum;
}

export function NetFlowChart({
  months,
  history,
  unit,
}: {
  months: string[];
  history: Market['history'];
  unit: string;
}) {
  const [length, setLength] = useState(12);
  const series = months
    .map((month, i) => {
      const value = history[i]?.net;
      return {
        month,
        inflow: value != null && value >= 0 ? value / 1000 : null,
        outflow: value != null && value < 0 ? value / 1000 : null,
      };
    })
    .slice(-length);
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold">每月淨買賣 · {unit}</h4>
        <div className="flex gap-1">
          {[12, 24, 36].map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={n === length}
              className={n === length ? 'desk-primary' : 'desk-button'}
              onClick={() => setLength(n)}
            >
              {n}M
            </button>
          ))}
        </div>
      </div>
      <div className="h-60 min-w-0 text-xs">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={{ width: 320, height: 240 }}
        >
          <BarChart
            data={series}
            margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
          >
            <CartesianGrid
              vertical={false}
              stroke="#e2e8f0"
              strokeDasharray="3 3"
            />
            <ReferenceLine y={0} stroke="#64748b" />
            <XAxis
              dataKey="month"
              minTickGap={14}
              tickFormatter={(m: string) => m.slice(2).replace('-', '/')}
            />
            <YAxis width={55} />
            <Tooltip
              formatter={(v) =>
                typeof v === 'number' ? v.toFixed(3) + ' ' + unit : '—'
              }
              cursor={{ fill: '#f1f5f9' }}
            />
            <Bar
              dataKey="inflow"
              name="淨買入"
              fill="#0f766e"
              stackId="net"
              maxBarSize={44}
              isAnimationActive={false}
            />
            <Bar
              dataKey="outflow"
              name="淨賣出"
              fill="#be3956"
              stackId="net"
              maxBarSize={44}
              isAnimationActive={false}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {series.some((p) => p.inflow == null && p.outflow == null) && (
        <p className="text-xs text-amber-800">
          部分月份未提供淨買賣，圖中留空。
        </p>
      )}
    </>
  );
}

export function TreasuryFlowsView({ data }: { data: TreasuryFlowsData }) {
  const [code, select] = useState('99996');
  const { months, residents } = data;
  const selected = residents.find((m) => m.code === code) ?? residents[0];
  const last = selected.history.at(-1);
  const cells = [
    { title: '當月淨買入', value: last?.net },
    { title: '近 3 個月淨買入', value: cumulativeFlow(months, selected, 3) },
    { title: '當月估值變動', value: last?.valuation },
    { title: '月底持有額', value: last?.holding, stock: true },
  ];
  return (
    <>
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold text-slate-900">
              {selected.name} · 美國中長期公債
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              {months.at(-1)} · 十億美元 · 正值為淨買入，負值為淨賣出
            </p>
          </div>
          <select
            className="desk-input"
            aria-label="TIC 投資人或市場"
            value={selected.code}
            onChange={(e) => select(e.target.value)}
          >
            {residents.map((m) => (
              <option key={m.code} value={m.code}>
                {m.name}
              </option>
            ))}
          </select>
        </div>
        <dl className="my-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
          {cells.map(({ title, value, stock }) => (
            <div key={title} className="rounded-lg bg-slate-50 px-3 py-3">
              <dt className="text-xs text-slate-600">{title}</dt>
              <dd
                className={
                  'mt-1 text-base font-semibold sm:text-xl ' +
                  (stock ? 'text-slate-900' : ink(value))
                }
              >
                {amount(value, !stock)}
              </dd>
            </div>
          ))}
        </dl>
        <NetFlowChart
          months={months}
          history={selected.history}
          unit="十億美元"
        />
      </section>
      <section className="desk-panel">
        <h3 className="font-semibold">境外投資人與主要市場</h3>
        <p className="mt-1 text-xs leading-5 text-slate-500">
          點選各列可查看月度走勢。前 3
          列為全球總計及其分項，下方列出部分市場，金額均為十億美元。
        </p>
        <div className="mt-3 max-h-[28rem] overflow-auto">
          <table
            className="desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right"
            aria-label="境外投資人資金流"
          >
            <thead className="sticky top-0">
              <tr>
                {[
                  '投資人／市場',
                  '當月淨買入',
                  '3M 淨買入',
                  '12M 淨買入',
                  '估值變動',
                  '月底持有額',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {residents.map((r, i) => {
                const recent = r.history.at(-1);
                return (
                  <tr
                    key={r.code}
                    className={
                      r.code === selected.code
                        ? 'bg-cyan-50'
                        : i < 3
                          ? 'bg-slate-50'
                          : ''
                    }
                  >
                    <td>
                      <button
                        type="button"
                        aria-pressed={r.code === selected.code}
                        className="font-semibold text-cyan-900 underline underline-offset-4"
                        onClick={() => select(r.code)}
                      >
                        {r.name}
                      </button>
                    </td>
                    {[
                      recent?.net,
                      cumulativeFlow(months, r, 3),
                      cumulativeFlow(months, r, 12),
                      recent?.valuation,
                    ].map((v, j) => (
                      <td key={j} className={ink(v)}>
                        {amount(v)}
                      </td>
                    ))}
                    <td>{amount(recent?.holding, false)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs leading-5 text-slate-500">
          資料來源 ·{' '}
          <a
            href="https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table1.txt"
            className="text-cyan-800 underline"
            target="_blank"
            rel="noreferrer"
          >
            美國財政部 TIC · SLT 表 1
          </a>
          。淨買入採美國對境外的淨銷售，排除短期國庫券。月底持有額另受估值及其他調整影響。市場按申報所在地歸類，可能反映保管中心，無法據此識別最終投資人。缺月時不加總。
        </p>
      </section>
    </>
  );
}
