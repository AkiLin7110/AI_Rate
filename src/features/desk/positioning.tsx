import { useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  investors,
  investorLabels,
  summarizePosition,
  type Investor,
  type PositioningData,
  type PositionSummary,
  type WindowSize,
} from './positioning-model';

export type { PositioningData } from './positioning-model';

const count = (value: number | null, signed = false) =>
  value == null
    ? '—'
    : value.toLocaleString('en-US', {
        signDisplay: signed ? 'exceptZero' : 'auto',
      });
const percent = (value: number | null) =>
  value == null ? '—' : value.toFixed(1) + '%';
const ink = (value: number | null) =>
  !value ? 'text-slate-600' : value > 0 ? 'text-teal-700' : 'text-rose-700';
const rowLink = 'font-semibold text-cyan-900 underline underline-offset-4';
const numeric =
  'desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right';

function Rank({ summary }: { summary: PositionSummary }) {
  const { rank, signal } = summary;
  const accent =
    signal === '多方擁擠'
      ? 'bg-teal-50 text-teal-800'
      : signal === '空方擁擠'
        ? 'bg-rose-50 text-rose-800'
        : 'bg-slate-100 text-slate-600';
  return (
    <div className="flex items-center justify-end gap-2">
      {rank != null && (
        <>
          <div
            aria-hidden="true"
            className="relative flex h-2 w-28 rounded-full bg-slate-200"
          >
            <span className="w-[10%] rounded-l-full bg-rose-200" />
            <span className="ml-auto w-[10%] rounded-r-full bg-teal-200" />
            <span
              className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-cyan-900 shadow-sm"
              style={{ left: rank + '%' }}
            />
          </div>
          <span className="w-14">P{rank.toFixed(1)}</span>
        </>
      )}
      <span
        className={
          'w-[4.5rem] rounded-md py-1 text-center text-xs font-medium ' + accent
        }
      >
        {signal}
      </span>
    </div>
  );
}

function History({ summary }: { summary: PositionSummary }) {
  const [gross, setGross] = useState(false);
  return (
    <figure className="desk-panel min-w-0">
      <figcaption className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">
            {summary.contract.name} · {investorLabels[summary.investor]}
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            {summary.weeks[0].date} 至 {summary.date} ·{' '}
            {gross ? '多方與空方部位（萬口）' : '淨部位占未平倉量（%）'}
          </p>
        </div>
        <div className="flex gap-1">
          {['淨額 / OI', '多空口數'].map((title, i) => (
            <button
              type="button"
              key={title}
              aria-pressed={gross === !!i}
              className={gross === !!i ? 'desk-primary' : 'desk-button'}
              onClick={() => setGross(!!i)}
            >
              {title}
            </button>
          ))}
        </div>
      </figcaption>
      <div className="h-64 min-w-0 text-xs">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={{ width: 540, height: 256 }}
        >
          <LineChart
            data={summary.weeks}
            margin={{ top: 8, right: 14, bottom: 0, left: 0 }}
          >
            <CartesianGrid
              strokeDasharray="3 3"
              stroke="#e2e8f0"
              vertical={false}
            />
            <XAxis
              dataKey="date"
              minTickGap={12}
              tickFormatter={(day: string) => day.slice(2, 7).replace('-', '/')}
              tick={{ fontSize: 11 }}
            />
            <YAxis
              domain={['auto', 'auto']}
              tickFormatter={(n: number) =>
                gross ? String(Number((n / 10000).toFixed(2))) : percent(n)
              }
              width={58}
              tick={{ fontSize: 11 }}
            />
            <Tooltip
              formatter={(v) =>
                typeof v === 'number'
                  ? gross
                    ? count(v) + ' 口'
                    : percent(v)
                  : '—'
              }
            />
            {gross ? (
              <>
                <Legend />
                <Line
                  dataKey="long"
                  name="多方"
                  stroke="#0f766e"
                  isAnimationActive={false}
                  dot={false}
                  strokeWidth={2}
                />
                <Line
                  dataKey="short"
                  name="空方"
                  stroke="#be123c"
                  isAnimationActive={false}
                  dot={false}
                  strokeWidth={2}
                />
              </>
            ) : (
              <>
                <ReferenceLine y={0} stroke="#94a3b8" />
                <Line
                  dataKey="share"
                  name="淨額 / OI"
                  stroke="#0e7490"
                  isAnimationActive={false}
                  dot={false}
                  strokeWidth={2.2}
                />
              </>
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

export function PositioningView({ data }: { data: PositioningData }) {
  const [investor, setInvestor] = useState<Investor>('funds');
  const [size, setSize] = useState<WindowSize>(156);
  const [contractCode, setContractCode] = useState('043602');
  const summaries = data.contracts.map((item) =>
    summarizePosition(item, investor, size),
  );
  const selected =
    summaries.find((r) => r.contract.code === contractCode) ?? summaries[0];
  if (!selected)
    return <p className="desk-panel text-sm">目前沒有美債期貨週報。</p>;
  const { contract, current } = selected;
  const longs = summaries.filter((r) => r.signal === '多方擁擠');
  const shorts = summaries.filter((r) => r.signal === '空方擁擠');
  const extremes = (list: PositionSummary[]) =>
    list.map((r) => r.contract.name).join('、') || '無';
  return (
    <>
      <section className="desk-panel space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold">美債期貨 · 跨期限比較</h3>
            <p className="mt-1 text-xs leading-5 text-slate-600">
              CFTC TFF · 僅期貨 · 部位日 {data.asOf} · 單位為口
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <label className="desk-label">
              投資人類別
              <select
                className="desk-input"
                aria-label="投資人類別"
                value={investor}
                onChange={(e) => setInvestor(e.target.value as Investor)}
              >
                {investors.map((key) => (
                  <option key={key} value={key}>
                    {investorLabels[key]}
                  </option>
                ))}
              </select>
            </label>
            <label className="desk-label">
              分位比較期
              <select
                className="desk-input"
                aria-label="分位比較期"
                value={size}
                onChange={(e) => setSize(Number(e.target.value) as WindowSize)}
              >
                <option value="52">前 52 期</option>
                <option value="156">前 156 期</option>
              </select>
            </label>
          </div>
        </div>
        <div
          className="flex flex-wrap items-baseline gap-x-6 gap-y-1 rounded-lg bg-slate-50 px-3 py-2 text-sm"
          aria-live="polite"
        >
          <span className="font-semibold">
            {investorLabels[investor]} · 前 {size} 期
          </span>
          <span>
            多方擁擠 <b className="text-teal-700">{extremes(longs)}</b>
          </span>
          <span>
            空方擁擠 <b className="text-rose-700">{extremes(shorts)}</b>
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className={numeric} aria-label="美債期貨部位">
            <thead>
              <tr>
                {[
                  '期貨合約',
                  '淨部位',
                  '週變動',
                  '淨額 / OI',
                  '歷史分位與擁擠度',
                  '多方',
                  '空方',
                  '未平倉量 OI',
                ].map((heading) => (
                  <th key={heading}>{heading}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {summaries.map((r) => (
                <tr
                  key={r.contract.code}
                  className={selected === r ? 'bg-cyan-50' : ''}
                >
                  <td>
                    <button
                      type="button"
                      className={rowLink}
                      aria-pressed={selected === r}
                      onClick={() => setContractCode(r.contract.code)}
                    >
                      {r.contract.name}
                    </button>
                  </td>
                  <td className={'font-semibold ' + ink(r.net)}>
                    {count(r.net, true)}
                  </td>
                  <td className={ink(r.change)}>{count(r.change, true)}</td>
                  <td>{percent(r.share)}</td>
                  <td>
                    <Rank summary={r} />
                  </td>
                  <td>{count(r.long)}</td>
                  <td>{count(r.short)}</td>
                  <td>{count(r.current.oi)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs leading-5 text-slate-600">
          點選合約查看走勢與各類投資人。淨多且淨額占 OI 達第 90
          分位以上標為多方擁擠，淨空且落在第 10
          分位以下標為空方擁擠。分位以相同合約與投資人類別比較。
        </p>
      </section>
      <div className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-2">
        <History summary={selected} />
        <section className="desk-panel space-y-3">
          <h3 className="font-semibold">{contract.name} · 各類投資人淨部位</h3>
          <div className="overflow-x-auto">
            <table aria-label="各類投資人淨部位" className={numeric}>
              <thead>
                <tr>
                  <th>投資人</th>
                  <th>淨額（口）</th>
                  <th>週變動</th>
                  <th>淨額 / OI</th>
                  <th>分位</th>
                </tr>
              </thead>
              <tbody>
                {investors.map((key) => {
                  const r = summarizePosition(contract, key, size);
                  return (
                    <tr
                      key={key}
                      className={key === investor ? 'bg-cyan-50' : ''}
                    >
                      <td>
                        <button
                          className={rowLink}
                          type="button"
                          aria-pressed={key === investor}
                          onClick={() => setInvestor(key)}
                        >
                          {investorLabels[key]}
                        </button>
                      </td>
                      <td className={ink(r.net)}>{count(r.net, true)}</td>
                      <td className={ink(r.change)}>{count(r.change, true)}</td>
                      <td>{percent(r.share)}</td>
                      <td>{r.rank == null ? '—' : 'P' + r.rank.toFixed(1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            全市場前四大交易人占 OI
            <span>
              總多方 <b>{percent(current.long4)}</b>
            </span>
            <span>
              總空方 <b>{percent(current.short4)}</b>
            </span>
          </p>
        </section>
      </div>
      <details className="desk-panel space-y-2 text-sm leading-6 text-slate-600">
        <summary className="cursor-pointer font-semibold text-slate-800">
          CFTC 資料來源與分位算法
        </summary>
        <p>
          來源為{' '}
          <a
            className={rowLink}
            href="https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if"
            target="_blank"
            rel="noreferrer"
          >
            CFTC TFF Futures Only
          </a>
          ，目前合約代碼 {contract.code}
          。通常統計週二部位並於週五發布。各合約面額與利率敏感度不同，請分開解讀口數。
        </p>
        <p>
          淨部位為多方減空方，週變動為本期減上週淨部位。歷史分位採當期淨部位占
          OI，計算前 {size}{' '}
          期低於當期的比例，同值按半數計。分位高但仍未淨多時標示相對高位，反之為相對低位。
        </p>
        <p>
          <a
            className={rowLink}
            href="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm"
            target="_blank"
            rel="noreferrer"
          >
            集中度
          </a>
          分別按總多方、總空方取前四大交易人，兩側可能重疊。週報未涵蓋現貨與選擇權，期貨部位也可用於避險，擁擠度不能單獨判斷交易方向。
        </p>
      </details>
    </>
  );
}
