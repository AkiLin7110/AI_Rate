import { useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { API } from '@/shared/api-client';
import { useMonitorData } from '../fx-liquidity/monitor-data';
import type { Workspace } from '../workspace/workspace-types';
import { useDeskRecords } from './desk-records';
import { pricingHistory, pricingSources } from './pricing-history';
import {
  banks,
  historicalLevel,
  policyForecast,
  pricingCurve,
  shortEndEstimate,
  type PricingBank,
} from './pricing-model';

const pct = (value: number | null) =>
  value == null ? '—' : value.toFixed(3) + '%';
const change = (value: number | null) =>
  value == null ? '—' : (value > 0 ? '+' : '') + value.toFixed(1);

function PolicyReferences({
  workspace,
  bank,
  asOf,
  week,
}: {
  workspace: Workspace | null;
  bank: PricingBank;
  asOf: string;
  week: string;
}) {
  const { data, error } = useMonitorData(API);
  const { ccy, overnight } = banks[bank];
  const forecast = policyForecast(
    workspace?.central_bank_forecasts,
    bank,
    asOf,
  );
  const decision = workspace?.decisions
    .filter((row) => row.country === bank && row.date <= asOf)
    .sort((a, b) => b.date.localeCompare(a.date))[0];
  const keys = [
    [bank === 'US' ? 'usd.sofr' : ccy + '.overnight', overnight],
    ...['1W', '1M', '3M'].map((tenor) => [
      ccy + '.ois_' + tenor,
      'OIS ' + tenor,
    ]),
  ];
  const marks = keys.map(([key, label]) => ({
    key,
    label,
    mark: historicalLevel(data?.metrics[key]?.history, asOf),
  }));
  const estimate = shortEndEstimate(bank, marks[1].mark, marks[2].mark);
  return (
    <section className="desk-panel grid gap-4 lg:grid-cols-2">
      <div>
        <h3 className="text-sm font-semibold">
          隔夜與短天期利率 · {overnight}
        </h3>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {marks.map(({ key, label, mark }) => {
            const stale = mark && mark[0] < week;
            return (
              <div key={key} className="rounded-lg bg-slate-50 px-2 py-2">
                <div className="text-xs text-slate-600">{label}</div>
                <div className="my-1 text-base font-semibold tabular-nums">
                  {pct(mark?.[1] ?? null)}
                </div>
                <div
                  className={
                    stale ? 'text-xs text-amber-800' : 'text-xs text-slate-500'
                  }
                >
                  {mark ? mark[0] : !data && !error ? '讀取中' : '無觀察值'}
                  {stale && <span className="block">逾一週</span>}
                </div>
              </div>
            );
          })}
        </div>
        <p className="mt-2 text-xs leading-5 text-slate-600">
          取 FX 資金監控截至報價日的可用觀察值。一般 OIS
          涵蓋整段期間，不能直接當作單場決議定價。
        </p>
        {data && (
          <details className="mt-2 rounded-lg bg-slate-50 p-2 text-xs leading-5 text-slate-600">
            <summary className="cursor-pointer">
              <b>短端試算</b> ·{' '}
              {estimate.move == null ? (
                estimate.reason
              ) : (
                <>
                  {estimate.date < week || estimate.meeting <= asOf
                    ? '歷史試算 '
                    : ''}
                  {estimate.date} → {estimate.meeting}
                  {estimate.event.tentative && '（暫定）'}
                  <strong className="ml-1 text-slate-900">
                    約 {change(estimate.move)} bp
                  </strong>
                </>
              )}
            </summary>
            <p className="mt-2">
              假設即日起息、1W／1M 各計 7／30 日，前 7 日完全在會前。30
              日內限一場決議，次日起算至少 5
              日。基差固定，忽略假日、複利與期限溢酬。
            </p>
            <p>
              估計變動 ＝（1M − 1W）× 100 × 30 ÷ 會後日數。試算不寫入逐場報價。
            </p>
            {estimate.event && (
              <a
                className="text-cyan-800 underline"
                href={estimate.event.url}
                target="_blank"
                rel="noreferrer"
              >
                決議日來源 ↗ · 會後 {estimate.after} 日
              </a>
            )}
          </details>
        )}
        {error && (
          <p className="text-xs text-amber-800">短端資料讀取失敗 · {error}</p>
        )}
      </div>
      <div className="text-xs leading-5 text-slate-600">
        <h3 className="text-sm font-semibold text-slate-900">
          工作台收錄的央行資料
        </h3>
        {forecast ? (
          <>
            <a
              className="mt-2 inline-block text-cyan-800 underline"
              href={forecast.release.source_url}
              target="_blank"
              rel="noreferrer"
            >
              {forecast.release.forecast_date} · {forecast.release.name} ↗
            </a>
            {forecast.path ? (
              <>
                <p>
                  {forecast.path.label} · {forecast.path.definition}
                </p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {forecast.path.points.map((p) => (
                    <span
                      key={p.horizon}
                      className="rounded bg-cyan-50 px-2 py-1 tabular-nums text-cyan-900"
                    >
                      {p.horizon} <b>{p.value.toFixed(1)}%</b>
                    </span>
                  ))}
                </div>
              </>
            ) : (
              <p>此版本未提供可用的基準情境利率路徑。</p>
            )}
            <p className="mt-2">
              官方資料期間或利率口徑與逐場決議不同，分開列示。
            </p>
          </>
        ) : (
          <p className="mt-2">報價日以前尚無可用的官方預測版本。</p>
        )}
        {decision && (
          <a
            className="mt-1 block text-cyan-800 underline"
            href={decision.source_url}
            target="_blank"
            rel="noreferrer"
          >
            已收錄決議 · {decision.date} · {decision.title} ↗
          </a>
        )}
      </div>
    </section>
  );
}

export function PricingView({ workspace }: { workspace: Workspace | null }) {
  const [bank, setBank] = useState<PricingBank>('US');
  const { rows, editor, edit, ready, historical } = useDeskRecords(
    'pricing',
    { bank },
    { rows: pricingHistory, sources: pricingSources },
  );
  const [selected, setSelected] = useState('');
  const today = new Date().toLocaleDateString('sv-SE', {
    timeZone: 'Asia/Taipei',
  });
  const dates = [
    ...new Set(rows.filter((r) => r.bank === bank).map((r) => r.asOf)),
  ]
    .sort()
    .reverse();
  const asOf =
    selected === today || dates.includes(selected)
      ? selected
      : (dates[0] ?? today);
  const { points, quotes, base, conflict, day, week } = pricingCurve(
    rows,
    bank,
    asOf,
  );
  const { name, policy } = banks[bank];
  function meetingAction(p: (typeof points)[number]) {
    const action = p.record ? (historical ? '複製' : '編輯') : '輸入';
    return (
      <>
        <button
          type="button"
          disabled={!ready}
          className="mr-2 font-medium text-cyan-800 underline disabled:text-slate-500"
          aria-label={action + name + ' ' + p.meeting + ' 會議定價'}
          onClick={() =>
            edit(p.record ?? { bank, asOf, meeting: p.meeting, base })
          }
        >
          {p.meeting} {action}
        </button>
        {p.event ? (
          <a
            href={p.event.url}
            target="_blank"
            rel="noreferrer"
            className={
              p.event.tentative
                ? 'text-xs text-amber-800'
                : 'text-xs text-slate-600'
            }
          >
            {p.event.tentative ? '暫定' : '公告'} ↗
          </a>
        ) : (
          <span className="text-xs text-amber-800">日期待核</span>
        )}
      </>
    );
  }
  return (
    <div className="desk-view" aria-label="Central Bank Pricing">
      <section className="desk-panel">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">
              Central Bank Pricing · 央行會議定價
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              逐場比較市場隱含的政策利率、交易台與券商預測。
            </p>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <fieldset aria-label="選擇央行" className="flex gap-1">
              {(Object.keys(banks) as PricingBank[]).map((code) => (
                <button
                  type="button"
                  key={code}
                  aria-pressed={bank === code}
                  className={bank === code ? 'desk-primary' : 'desk-button'}
                  onClick={() => {
                    setBank(code);
                    setSelected('');
                  }}
                >
                  {banks[code].name}
                </button>
              ))}
            </fieldset>
            <label className="desk-label">
              報價日
              <select
                className="desk-input"
                value={asOf}
                onChange={(event) => setSelected(event.target.value)}
              >
                {[...new Set([today, ...dates])].map((date) => (
                  <option key={date} value={date}>
                    {date}
                    {date === today ? ' · 今日' : ''}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
      </section>
      {editor}
      <PolicyReferences
        workspace={workspace}
        bank={bank}
        asOf={asOf}
        week={week}
      />
      <section className="desk-panel space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold">
            {name} · {policy}
          </h3>
          <div className="text-sm text-slate-700">
            當日基準 <b>{pct(base)}</b> · {asOf} 已報 {quotes}／{points.length}{' '}
            場
          </div>
        </div>
        {conflict && (
          <p role="alert" className="text-sm text-amber-800">
            同一報價日的政策基準不一致。請更正後查看首場與累計變動。
          </p>
        )}
        {quotes > 0 ? (
          <>
            {asOf !== today && (
              <p className="text-xs text-amber-800">
                正在檢視歷史報價，所有比較均以 {asOf} 為準。
              </p>
            )}
            {base == null && !conflict && (
              <p className="text-xs text-amber-800">
                當日未填政策基準，首場與累計變動暫缺。
              </p>
            )}
            <figure
              className="h-56 min-w-0"
              aria-label="逐場會後利率曲線，詳細數值見下表"
            >
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={points.slice(
                    0,
                    points.findLastIndex((p) => p.rate != null) + 1,
                  )}
                  margin={{ top: 8, right: 34, bottom: 0, left: 0 }}
                >
                  <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="meeting"
                    tick={{ fontSize: 11 }}
                    minTickGap={16}
                  />
                  <YAxis
                    domain={['auto', 'auto']}
                    width={70}
                    unit="%"
                    tick={{ fontSize: 11 }}
                  />
                  <Tooltip
                    formatter={(v) => pct(typeof v === 'number' ? v : null)}
                  />
                  <Legend />
                  <Line
                    name="市場隱含"
                    dataKey="rate"
                    stroke="#0e7490"
                    strokeWidth={2.5}
                    connectNulls={false}
                  />
                  {points.some((p) => p.desk != null) && (
                    <Line
                      name="交易台"
                      dataKey="desk"
                      stroke="#0f766e"
                      strokeDasharray="6 3"
                      connectNulls={false}
                    />
                  )}
                  {points.some((p) => p.broker != null) && (
                    <Line
                      name="券商"
                      dataKey="broker"
                      stroke="#64748b"
                      strokeDasharray="3 3"
                      connectNulls={false}
                    />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </figure>
          </>
        ) : ready ? (
          <p className="rounded-lg bg-cyan-50 p-3 text-sm text-cyan-900">
            尚無當日逐場報價。選擇決議日輸入已換算的會後{policy}，或匯入
            CSV。請先將期貨與 OIS 報價換算為相同政策利率口徑。
          </p>
        ) : null}
        {!points.length ? (
          <p className="text-sm text-slate-600">
            尚無後續決議日，可從上方自行新增報價。
          </p>
        ) : !quotes ? (
          <ul className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {points.map((p) => (
              <li
                key={p.meeting}
                className="rounded-lg border border-slate-200 px-3 py-2 first:border-cyan-300 first:bg-cyan-50"
              >
                <p className="mb-1 text-xs text-slate-600">
                  當地
                  {new Date(p.meeting).toLocaleDateString('zh-TW', {
                    weekday: 'short',
                    timeZone: 'UTC',
                  })}
                  {' · '}距報價日{' '}
                  {(Date.parse(p.meeting) - Date.parse(asOf)) / 86400000} 個曆日
                </p>
                {meetingAction(p)}
              </li>
            ))}
          </ul>
        ) : (
          <div className="overflow-x-auto">
            <table className="desk-table" aria-label={name + ' 逐場定價'}>
              <thead>
                <tr>
                  <th>決議日（當地）</th>
                  <th>會後隱含</th>
                  <th>當次 bp</th>
                  <th>累計 bp</th>
                  <th>1D bp</th>
                  <th>1W bp</th>
                  <th>交易台／差 bp</th>
                  <th>券商／差 bp</th>
                  <th>報價來源</th>
                </tr>
              </thead>
              <tbody>
                {points.map((p) => (
                  <tr key={p.meeting}>
                    <td>{meetingAction(p)}</td>
                    <td className="font-semibold">{pct(p.rate)}</td>
                    <td>{change(p.step)}</td>
                    <td>{change(p.cumulative)}</td>
                    <td>{change(p.dayChange)}</td>
                    <td>{change(p.weekChange)}</td>
                    <td>
                      {p.desk == null
                        ? '—'
                        : pct(p.desk) + ' / ' + change(p.deskGap)}
                    </td>
                    <td>
                      {p.broker == null
                        ? '—'
                        : pct(p.broker) + ' / ' + change(p.brokerGap)}
                    </td>
                    <td>
                      <div className="max-w-56 whitespace-normal break-words">
                        {p.record?.source ?? '—'}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="space-y-1 text-xs leading-5 text-slate-600">
          <p>
            當次為本場減前一場，首場與累計均以同日政策基準為起點。相鄰缺報、日期待核或早於排程涵蓋期時，相關當次變動留白。交易台與券商差額為預測減市場。
          </p>
          <p>
            1D 比較前一平日 {day}，1W 比較 {week}{' '}
            同場隱含利率。缺報不遞補。決議當日限使用公布前報價。
          </p>
          {bank === 'US' && (
            <p>
              標為暫定的日期採 Fed 修訂日程，2027 年 10
              月僅討論策略，不列為決議。
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
