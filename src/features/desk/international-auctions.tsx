import { useState } from 'react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

type Sale = {
  auction: string;
  instrument: string;
  security?: string;
  isin: string | null;
  maturity: string | null;
  tenor: string;
  offer?: number | null;
  awarded: number | null;
  bids: number | null;
  cover: number | null;
  rate: number | null;
  url: string;
  result: boolean;
};
export type InternationalAuctionData = {
  asOf: string;
  source: string;
  url: string;
  note: string;
  rows: Sale[];
};

const label = (row: Sale) =>
  [row.instrument, row.tenor].filter(Boolean).join(' · ');
const numeric = (v: number | null | undefined, digits = 3) =>
  v == null
    ? '—'
    : v.toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
const linkStyle = 'text-cyan-800 underline underline-offset-2';
const tableStyle =
  'desk-table [&_td:nth-child(n+4)]:text-right [&_th:nth-child(n+4)]:text-right';

export function auctionHistory(data: InternationalAuctionData, filter: string) {
  const results = data.rows
    .filter((r) => r.result)
    .sort((a, b) => b.auction.localeCompare(a.auction));
  const upcoming = data.rows
    .filter((r) => !r.result)
    .sort((a, b) => a.auction.localeCompare(b.auction));
  const choices = Array.from(new Set(results.map(label))).sort((a, b) =>
    a.localeCompare(b, 'en', { numeric: true }),
  );
  const selected = choices.includes(filter) ? filter : '';
  const rows = selected
    ? results.filter((r) => label(r) === selected)
    : results;
  const recent = rows.filter((r) => {
    const age = (Date.parse(data.asOf) - Date.parse(r.auction)) / 86400000;
    return age >= 0 && age < 30;
  });
  const awarded =
    recent.length && recent.every((r) => r.awarded != null)
      ? recent.reduce((sum, r) => sum + (r.awarded ?? 0), 0)
      : null;
  return { rows, choices, selected, upcoming, recent, awarded };
}

function AuctionTable({
  rows,
  pending = false,
}: {
  rows: Sale[];
  pending?: boolean;
}) {
  const showOffer = pending || rows.some((r) => r.offer != null);
  const showMaturity = rows.some((r) => r.maturity);
  return (
    <div className="mt-2 max-h-[25rem] overflow-auto">
      <table
        className={tableStyle}
        aria-label={pending ? '已公告待標' : '標售結果'}
      >
        <thead className="sticky top-0">
          <tr>
            <th>標售日</th>
            <th>券別與天期</th>
            <th>ISIN／來源</th>
            {showMaturity && <th>到期日</th>}
            {showOffer && <th>公告／發行額</th>}
            {!pending && (
              <>
                <th>得標額</th>
                <th>投標額</th>
                <th>投標倍數</th>
                <th>殖利率（%）</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={[r.auction, r.isin, r.instrument, i].join('-')}>
              <td>{r.auction}</td>
              <td>{label(r)}</td>
              <td>
                <a
                  className={linkStyle}
                  href={r.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {r.isin || r.security || '查閱公告'}
                </a>
              </td>
              {showMaturity && <td>{r.maturity ?? '—'}</td>}
              {showOffer && <td>{numeric(r.offer)}</td>}
              {!pending && (
                <>
                  <td>{numeric(r.awarded)}</td>
                  <td>{numeric(r.bids)}</td>
                  <td className="font-semibold">{numeric(r.cover, 2)}</td>
                  <td>{numeric(r.rate)}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function InternationalAuctionsView({
  data,
  country,
}: {
  data: InternationalAuctionData;
  country: string;
}) {
  const [filter, select] = useState('');
  const [limit, setLimit] = useState(12);
  const {
    rows,
    choices,
    selected,
    upcoming: announced,
    recent,
    awarded,
  } = auctionHistory(data, filter);
  const today = new Intl.DateTimeFormat('sv-SE', {
    timeZone: country === 'UK' ? 'Europe/London' : 'Europe/Paris',
  }).format(new Date());
  const upcoming = announced.filter((r) => r.auction >= today);
  const expired = announced.length - upcoming.length;
  const unit = country === 'UK' ? '十億英鎊' : '十億歐元';
  const shown = rows.slice(0, limit);
  const hasBids = shown.some((r) => r.bids != null);
  const chart = shown
    .map(({ auction, instrument, tenor, bids, awarded, cover, isin }) => ({
      auction,
      instrument,
      tenor,
      bids,
      awarded,
      cover,
      isin,
    }))
    .reverse();
  return (
    <>
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold text-slate-900">
            {country === 'EA' ? '歐盟共同發債' : '公債標售'} · {unit}
          </h3>
          <a
            className={'text-sm ' + linkStyle}
            href={data.url}
            target="_blank"
            rel="noreferrer"
          >
            {data.source}
          </a>
        </div>
        <p className="mt-2 text-xs leading-5 text-slate-600">
          {country === 'EA' && '此處為歐盟執委會標售，未合併歐元區各國發債。'}
          {data.note}
        </p>
        {expired > 0 && (
          <p className="mt-2 text-xs text-amber-800">
            {expired} 筆公告已過標售日，尚待核對結果，未列入待標或得標額。
          </p>
        )}
        {upcoming.length > 0 && (
          <>
            <h4 className="mt-4 text-sm font-semibold">
              已公告待標 · {upcoming.length} 筆
            </h4>
            <AuctionTable rows={upcoming} pending />
          </>
        )}
        <div className="my-4 flex flex-wrap items-end justify-between gap-3">
          <label className="desk-label">
            標售券別與天期
            <select
              className="desk-input"
              value={selected}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">全部券別與天期</option>
              {choices.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <div className="flex flex-wrap gap-1">
            {[6, 12, 24].map((n) => (
              <button
                type="button"
                key={n}
                aria-pressed={n === limit}
                className={n === limit ? 'desk-primary' : 'desk-button'}
                onClick={() => setLimit(n)}
              >
                近 {n} 筆
              </button>
            ))}
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          {[
            ['近 30 日得標額', numeric(awarded)],
            ['近 30 日標售筆數', String(recent.length)],
            ['最近一筆得標額', numeric(rows[0]?.awarded)],
            ['最近一筆投標倍數', numeric(rows[0]?.cover, 2)],
          ].map(([title, value]) => (
            <div key={title} className="rounded-lg bg-slate-50 p-3">
              <dt className="text-xs text-slate-600">{title}</dt>
              <dd className="mt-1 text-lg font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="my-2 text-xs leading-5 text-slate-500">
          按所選券別計算，30 日以資料日 {data.asOf} 回推，僅計已收錄的標售結果。
          {rows[0] && (
            <>
              最近一筆為 {rows[0].auction} · {label(rows[0])}。
            </>
          )}
        </p>
        {shown.length > 0 && (
          <figure
            aria-label="逐券得標額與投標倍數"
            className="h-60 min-w-0 text-xs"
          >
            <ResponsiveContainer
              width="100%"
              height="100%"
              initialDimension={{ width: 320, height: 240 }}
            >
              <ComposedChart
                data={chart}
                margin={{ top: 8, right: 0, left: 0, bottom: 0 }}
              >
                <CartesianGrid vertical={false} stroke="#e2e8f0" />
                <XAxis
                  dataKey="auction"
                  minTickGap={18}
                  tickFormatter={(s: string) => s.slice(2).replaceAll('-', '/')}
                />
                <YAxis width={42} />
                <YAxis
                  yAxisId="cover"
                  width={42}
                  orientation="right"
                  unit="×"
                />
                <Tooltip
                  labelFormatter={(date, items) => {
                    const r = items[0]?.payload;
                    return r
                      ? [date, r.instrument, r.tenor, r.isin]
                          .filter(Boolean)
                          .join(' · ')
                      : date;
                  }}
                  formatter={(v, name) =>
                    typeof v === 'number'
                      ? name === '投標倍數'
                        ? numeric(v, 2) + '×'
                        : numeric(v) + ' ' + unit
                      : '—'
                  }
                />
                <Legend />
                {hasBids && (
                  <Bar
                    dataKey="bids"
                    name="投標額"
                    fill="#94cfdc"
                    maxBarSize={36}
                    isAnimationActive={false}
                  />
                )}
                <Bar
                  dataKey="awarded"
                  name="得標額"
                  fill="#0e7490"
                  maxBarSize={36}
                  isAnimationActive={false}
                />
                <Line
                  dataKey="cover"
                  yAxisId="cover"
                  name="投標倍數"
                  stroke="#b45309"
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </figure>
        )}
      </section>
      <section className="desk-panel">
        <h3 className="font-semibold">標售結果 · {unit}</h3>
        <p className="mt-1 text-xs text-slate-500">
          依標售日排序，同日多券分列。未提供的欄位以「—」表示。
        </p>
        <AuctionTable rows={shown} />
      </section>
    </>
  );
}
