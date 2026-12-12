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
import {
  demandHistory,
  seriesName,
  supplyTotals,
  yieldName,
  type Auction,
  type BondSupplyData,
} from './bond-supply-model';

export type { BondSupplyData } from './bond-supply-model';

const note = 'text-xs leading-5 text-slate-500';
const table =
  'desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right';
const number = (value: number | null, decimals: number, sign = false) =>
  value == null
    ? '—'
    : value.toLocaleString('en-US', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
        signDisplay: sign ? 'exceptZero' : 'auto',
      });
const amount = (dollars: number, signed = false) =>
  number(dollars / 1e9, 1, signed);
const change = (value: number | null, digits: number, unit: string) =>
  value == null ? '—' : number(value, digits, true) + unit;
const status = (row: Auction) =>
  row.reopening == null ? '—' : row.reopening ? '增額' : '新發';

function Security({ cusip }: { cusip: string }) {
  return (
    <a
      className="text-cyan-800 underline"
      href={
        'https://www.treasurydirect.gov/auctions/auction-query/?cusip=' +
        encodeURIComponent(cusip)
      }
      target="_blank"
      rel="noreferrer"
    >
      {cusip}
    </a>
  );
}

function DemandChart({ rows }: { rows: Auction[] }) {
  return (
    <figure
      className="min-w-0"
      aria-label="三類競標得標占比與投標倍數，數值見標售結果"
    >
      <figcaption className={note}>
        左軸為競標得標占比，右軸為投標倍數。
      </figcaption>
      <div className="mt-2 h-60 min-w-0 text-xs">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={{ width: 320, height: 240 }}
        >
          <ComposedChart
            data={rows
              .map(({ auction, indirect, direct, dealer, cover }) => ({
                auction,
                indirect,
                direct,
                dealer,
                cover,
              }))
              .reverse()}
            margin={{ top: 6, bottom: 0 }}
          >
            <CartesianGrid vertical={false} stroke="#e2e8f0" />
            <XAxis
              dataKey="auction"
              minTickGap={18}
              tick={{ fontSize: 11 }}
              tickFormatter={(day: string) => day.slice(2).replaceAll('-', '/')}
            />
            <YAxis
              width={46}
              domain={[0, 100]}
              ticks={[0, 25, 50, 75, 100]}
              allowDataOverflow
              unit="%"
              tick={{ fontSize: 11 }}
            />
            <YAxis
              yAxisId="cover"
              width={44}
              orientation="right"
              unit="×"
              domain={['auto', 'auto']}
              tick={{ fontSize: 11 }}
            />
            <Tooltip
              formatter={(value, name) =>
                typeof value === 'number'
                  ? number(value, 2) + (name === '投標倍數' ? '×' : '%')
                  : '—'
              }
            />
            <Legend />
            <Bar
              dataKey="indirect"
              name="間接"
              stackId="share"
              fill="#0e7490"
              maxBarSize={42}
              isAnimationActive={false}
            />
            <Bar
              dataKey="direct"
              name="直接"
              stackId="share"
              fill="#67c5d5"
              maxBarSize={42}
              isAnimationActive={false}
            />
            <Bar
              dataKey="dealer"
              name="主要交易商"
              stackId="share"
              fill="#cbd5e1"
              maxBarSize={42}
              isAnimationActive={false}
            />
            <Line
              dataKey="cover"
              name="投標倍數"
              yAxisId="cover"
              stroke="#b45309"
              strokeWidth={2.5}
              dot={{ r: 3 }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

export function BondSupplyView({ data }: { data: BondSupplyData }) {
  const [selected, setSelected] = useState('10Y');
  const [limit, setLimit] = useState(12);
  const { announced, awaiting, last30, prior30, series } = supplyTotals(data);
  const current = series.includes(selected) ? selected : series[0];
  const trend = demandHistory(data.rows, current);
  const { latest, history } = trend;
  const visible = history.slice(0, limit);
  return (
    <>
      <section className="desk-panel space-y-3" aria-label="美債標售供給">
        <div className="flex flex-wrap items-center justify-between gap-1">
          <h3 className="font-semibold text-slate-900">美債供給 · 全券種</h3>
          <p className={note}>
            截至美東 {data.observedOn} · 公告面額（十億美元）
          </p>
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          {[
            ['已公告待結果 · ' + announced.length + ' 場', amount(awaiting)],
            ['近 30 日已標售', amount(last30)],
            ['較前 30 日增減', amount(last30 - prior30, true)],
          ].map(([title, value]) => (
            <div
              key={title}
              className="rounded-lg bg-slate-50 px-3 py-2 first:bg-cyan-50"
            >
              <p className="text-xs text-slate-600">{title}</p>
              <strong className="text-xl text-slate-900">{value}</strong>
            </div>
          ))}
        </div>
        {announced.length ? (
          <div className="overflow-x-auto">
            <table className={table} aria-label="已公告標售">
              <thead>
                <tr>
                  {[
                    '競標截止（美東）',
                    '券別與天期',
                    '標售額',
                    '發行日',
                    '公告日',
                    '方式',
                    'CUSIP',
                  ].map((field) => (
                    <th key={field}>{field}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {announced.map((row) => (
                  <tr key={row.auction + row.cusip}>
                    <td>
                      {row.auction} {row.close}
                    </td>
                    <td>
                      {series.includes(seriesName(row)) ? (
                        <button
                          type="button"
                          className="font-semibold text-cyan-800 underline"
                          onClick={() => setSelected(seriesName(row))}
                        >
                          {seriesName(row)}
                        </button>
                      ) : (
                        seriesName(row)
                      )}
                    </td>
                    <td>{amount(row.offer)}</td>
                    <td>{row.issue}</td>
                    <td>{row.announcement}</td>
                    <td>{status(row)}</td>
                    <td>
                      <Security cusip={row.cusip} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className={note}>本次資料沒有已公告且尚待結果的標售。</p>
        )}
        <p className={note}>
          近 30
          日按標售日加總公告額，包含短券，未扣除到期還本。點選公告券別可切換下方歷史。
        </p>
      </section>
      <section className="desk-panel space-y-3" aria-label="美債標售需求">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold text-slate-900">標售需求 · {current}</h3>
          <div className="flex flex-wrap gap-2">
            <select
              className="desk-input"
              aria-label="標售券別與天期"
              value={current}
              onChange={(e) => setSelected(e.target.value)}
            >
              {series.map((key) => (
                <option key={key} value={key}>
                  {key}
                </option>
              ))}
            </select>
            <select
              className="desk-input"
              aria-label="標售歷史場次"
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
            >
              {[6, 12, 24].map((n) => (
                <option key={n} value={n}>
                  最近 {n} 場
                </option>
              ))}
            </select>
          </div>
        </div>
        {latest && (
          <>
            <p className="text-sm text-slate-600">
              最新標售 {latest.auction} · {status(latest)} ·{' '}
              {amount(latest.offer)} 十億美元
            </p>
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              {[
                [
                  yieldName(latest.kind) + '（%）',
                  number(latest.rate, 3),
                  '較前次 ' + change(trend.rateBp, 1, ' bp'),
                ],
                [
                  '投標倍數',
                  number(latest.cover, 2),
                  '較前 6 場均值 ' + change(trend.cover, 2, '×'),
                ],
                [
                  '間接得標（%）',
                  number(latest.indirect, 2),
                  '較前 6 場均值 ' + change(trend.indirect, 2, ' 個百分點'),
                ],
                [
                  '主要交易商（%）',
                  number(latest.dealer, 2),
                  '較前 6 場均值 ' + change(trend.dealer, 2, ' 個百分點'),
                ],
              ].map(([label, value, sub]) => (
                <div
                  key={label}
                  className="rounded-lg border border-slate-200 p-3"
                >
                  <p className="text-xs text-slate-600">{label}</p>
                  <strong className="text-xl text-slate-900">{value}</strong>
                  <p className={note}>{sub}</p>
                </div>
              ))}
            </div>
            <DemandChart rows={visible} />
            <div className="max-h-80 overflow-auto">
              <table className={table} aria-label="標售結果">
                <thead className="sticky top-0">
                  <tr>
                    {[
                      '標售日',
                      '方式',
                      '標售額（十億美元）',
                      yieldName(latest.kind) + '（%）',
                      '投標倍數',
                      '間接（%）',
                      '直接（%）',
                      '主要交易商（%）',
                      '發行日',
                      'CUSIP',
                    ].map((field) => (
                      <th key={field}>{field}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visible.map((row) => (
                    <tr key={row.auction + row.cusip}>
                      <td>{row.auction}</td>
                      <td>{status(row)}</td>
                      <td>{amount(row.offer)}</td>
                      <td>{number(row.rate, 3)}</td>
                      <td>{number(row.cover, 2)}</td>
                      <td>{number(row.indirect, 2)}</td>
                      <td>{number(row.direct, 2)}</td>
                      <td>{number(row.dealer, 2)}</td>
                      <td>{row.issue}</td>
                      <td>
                        <Security cusip={row.cusip} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        <div className={note + ' [&_a]:text-cyan-800 [&_a]:underline'}>
          <p>
            資料取自{' '}
            <a
              href="https://www.treasurydirect.gov/auctions/auction-query/"
              target="_blank"
              rel="noreferrer"
            >
              美國財政部 TreasuryDirect
            </a>
            ，涵蓋近 730
            日。按同類券與天期比較，含增額發行。缺值或比較樣本不足顯示「—」。
          </p>
          <p>
            投標倍數採官方值。三類占比分母為競爭性投標得標總額。
            <a
              href="https://www.treasurydirect.gov/help-center/faqs/auction-faqs/"
              target="_blank"
              rel="noreferrer"
            >
              間接投標
            </a>
            代表透過中介遞交競標，涵蓋美國境內及境外投資人。
          </p>
        </div>
      </section>
    </>
  );
}
