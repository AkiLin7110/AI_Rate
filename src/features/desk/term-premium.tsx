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
  maturities,
  summarizePremium,
  windows,
  type TermPremiumData,
} from './term-premium-model';

export type { TermPremiumData } from './term-premium-model';

const rate = (value: number) => value.toFixed(4) + '%';
const change = (value?: number) =>
  value == null
    ? '—'
    : value.toLocaleString('en-US', {
        maximumFractionDigits: 2,
        minimumFractionDigits: 2,
        signDisplay: 'exceptZero',
      });
const ink = (value?: number) =>
  !value ? 'text-slate-600' : value > 0 ? 'text-teal-700' : 'text-rose-700';
const percentile = (rank: number | null) =>
  rank == null ? '—' : 'P' + rank.toFixed(1);
const numeric =
  'desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right';
type Summary = ReturnType<typeof summarizePremium>;

function PremiumHistory({ points, selected }: Summary) {
  const [showRates, setShowRates] = useState(false);
  return (
    <figure className="desk-panel">
      <figcaption className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">
            {selected.maturity}Y ·{' '}
            {showRates ? '模型殖利率與預期平均短率（%）' : '期限溢酬（bp）'}
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            {points[0].date} 至 {points.at(-1)!.date} ·{' '}
            {points.length.toLocaleString('en-US')} 筆日資料
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {['期限溢酬', '殖利率與短率'].map((label, i) => (
            <button
              key={label}
              type="button"
              aria-pressed={showRates === !!i}
              className={showRates === !!i ? 'desk-primary' : 'desk-button'}
              onClick={() => setShowRates(!!i)}
            >
              {label}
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
            data={points}
            margin={{ top: 8, right: 16, bottom: 0, left: 0 }}
          >
            <CartesianGrid
              strokeDasharray="3 3"
              stroke="#e2e8f0"
              vertical={false}
            />
            <XAxis
              dataKey="date"
              minTickGap={18}
              tick={{ fontSize: 11 }}
              tickFormatter={(v: string) =>
                points.length > 180
                  ? v.slice(2, 7).replace('-', '/')
                  : v.slice(5).replace('-', '/')
              }
            />
            <YAxis
              domain={['auto', 'auto']}
              width={53}
              tick={{ fontSize: 11 }}
              unit={showRates ? '%' : ''}
            />
            <Tooltip
              formatter={(v) =>
                typeof v === 'number'
                  ? showRates
                    ? rate(v)
                    : change(v) + ' bp'
                  : '—'
              }
            />
            {showRates ? (
              <>
                <Legend />
                <Line
                  dataKey="fitted"
                  name="模型殖利率"
                  stroke="#123657"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  dataKey="expected"
                  name="預期平均短率"
                  stroke="#0d9488"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </>
            ) : (
              <>
                <ReferenceLine y={0} stroke="#64748b" strokeDasharray="4 3" />
                <Line
                  dataKey="premium"
                  name="期限溢酬"
                  stroke="#0e7490"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </>
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function Attribution({ selected }: Summary) {
  return (
    <section className="desk-panel">
      <h3 className="font-semibold">
        {selected.maturity}Y · 殖利率變動分解（bp）
      </h3>
      <p className="mt-1 mb-3 text-xs leading-5 text-slate-500">
        模型殖利率變動 ＝ 預期平均短率變動 ＋ 期限溢酬變動
      </p>
      <div className="overflow-x-auto">
        <table className={numeric} aria-label="殖利率變動分解">
          <thead>
            <tr>
              {['期間', '基準日', '模型殖利率', '預期平均短率', '期限溢酬'].map(
                (h) => (
                  <th key={h}>{h}</th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {selected.changes.map(({ label, delta }) => (
              <tr key={label}>
                <td className="font-semibold">{label}</td>
                <td>{delta?.date ?? '—'}</td>
                <td className={ink(delta?.fitted)}>{change(delta?.fitted)}</td>
                <td className={ink(delta?.expected)}>
                  {change(delta?.expected)}
                </td>
                <td className={'font-semibold ' + ink(delta?.premium)}>
                  {change(delta?.premium)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs leading-5 text-slate-500">
        各期採基準日或之前最近的觀測值，回溯超過 7 天留空。YTD
        比較前一年底，數字分別四捨五入。
      </p>
    </section>
  );
}

export function TermPremiumView({ data }: { data: TermPremiumData }) {
  const [tenor, setTenor] = useState(10);
  const [years, setYears] = useState(1);
  if (!data.rows.length)
    return <p className="desk-panel">尚無 ACM 模型日資料。</p>;
  const summary = summarizePremium(data.rows, years, tenor);
  const { curve, selected, points } = summary;
  const week = selected.changes[1].delta;
  return (
    <>
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold">美國公債 · {tenor}Y 殖利率分解</h3>
            <p className="mt-1 text-xs leading-5 text-slate-500">
              紐約聯準銀行 ACM 模型 · 觀測日 {data.asOf} · 日頻估計
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <label className="desk-label">
              天期
              <select
                className="desk-input"
                aria-label="ACM 天期"
                value={tenor}
                onChange={(e) => setTenor(Number(e.target.value))}
              >
                {maturities.map((n) => (
                  <option key={n} value={n}>
                    {n}Y
                  </option>
                ))}
              </select>
            </label>
            <label className="desk-label">
              圖表與分位回看期間
              <select
                className="desk-input"
                aria-label="ACM 回看期間"
                value={years}
                onChange={(e) => setYears(Number(e.target.value))}
              >
                {windows.map(([n, title]) => (
                  <option key={n} value={n}>
                    {title}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
          {[
            ['期限溢酬', change(selected.premium) + ' bp', week?.premium],
            ['歷史分位', percentile(selected.rank), null],
            ['預期平均短率', rate(selected.expected), week?.expected],
            ['模型殖利率', rate(selected.fitted), week?.fitted],
          ].map(([title, value, delta], i) => (
            <div
              key={String(title)}
              className={
                'rounded-lg p-3 ' +
                (i === 0 ? 'bg-cyan-50 text-cyan-950' : 'bg-slate-50')
              }
            >
              <dt className="text-xs text-slate-600">{title}</dt>
              <dd className="my-1 text-lg font-semibold sm:text-xl">{value}</dd>
              <dd className="text-xs text-slate-600">
                {delta === null ? (
                  '前 ' + (points.length - 1).toLocaleString('en-US') + ' 筆'
                ) : (
                  <>
                    週變動{' '}
                    <span className={ink(Number(delta))}>
                      {typeof delta === 'number' ? change(delta) + ' bp' : '—'}
                    </span>
                  </>
                )}
              </dd>
            </div>
          ))}
        </dl>
      </section>
      <div className="grid min-w-0 gap-4 xl:grid-cols-2">
        <PremiumHistory {...summary} />
        <Attribution {...summary} />
      </div>
      <section className="desk-panel">
        <h3 className="font-semibold">各天期期限溢酬</h3>
        <p className="mt-1 mb-3 text-xs leading-5 text-slate-500">
          點選天期切換上方圖表與分解。分位以同天期回看區間內的歷史值比較，排除最新值，同值計半，未滿
          20 筆留空。
        </p>
        <div className="overflow-x-auto">
          <table className={numeric} aria-label="各天期期限溢酬">
            <thead>
              <tr>
                {[
                  '天期',
                  '模型殖利率',
                  '預期平均短率',
                  '期限溢酬（bp）',
                  '1D（bp）',
                  '1W（bp）',
                  '1M（bp）',
                  '歷史分位',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {curve.map(
                ({ maturity, fitted, expected, premium, rank, changes }) => (
                  <tr
                    key={maturity}
                    className={maturity === tenor ? 'bg-cyan-50' : ''}
                  >
                    <td>
                      <button
                        type="button"
                        className="cursor-pointer font-semibold text-cyan-900 underline underline-offset-4"
                        aria-pressed={maturity === tenor}
                        onClick={() => setTenor(maturity)}
                      >
                        {maturity}Y
                      </button>
                    </td>
                    <td>{rate(fitted)}</td>
                    <td>{rate(expected)}</td>
                    <td className={'font-semibold ' + ink(premium)}>
                      {change(premium)}
                    </td>
                    {changes.slice(0, 3).map(({ label, delta }) => (
                      <td key={label} className={ink(delta?.premium)}>
                        {change(delta?.premium)}
                      </td>
                    ))}
                    <td>
                      <div className="flex items-center justify-end gap-2">
                        {rank != null && (
                          <div
                            aria-hidden="true"
                            className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-200"
                          >
                            <div
                              className="h-full bg-cyan-700"
                              style={{ width: rank + '%' }}
                            />
                          </div>
                        )}
                        <span className="w-14">{percentile(rank)}</span>
                      </div>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs leading-5 text-slate-600">
          資料來源 ·{' '}
          <a
            target="_blank"
            rel="noreferrer"
            className="underline"
            href="https://www.newyorkfed.org/research/data_indicators/term-premia-tabs"
          >
            紐約聯準銀行 Treasury Term Premia
          </a>{' '}
          ·{' '}
          <a
            target="_blank"
            rel="noreferrer"
            className="underline"
            href="https://www.newyorkfed.org/medialibrary/media/research/data_indicators/ACMTermPremium.xls"
          >
            ACM Daily 原始檔
          </a>
          。預期平均短率涵蓋該債券存續期間。期限溢酬衡量持有長債承擔利率風險的估計補償，可為負值。各項皆為模型估計，歷史值可能修訂。
        </p>
      </section>
    </>
  );
}
