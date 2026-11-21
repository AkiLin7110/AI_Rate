// AUD/USD factor 4.2: offshore bank issuance vs Kangaroo flow, with the
// backend's BIS + Bloomberg backtest (backend/market/aud_issuance_flow.py).
import { useCallback, useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '@/shared/api-client';
import { button, input, Panel } from '@/shared/workspace-helpers';
import { audIssuanceFlow } from './fx-liquidity-research';

export type FlowMetrics = {
  trades: number;
  wins: number;
  hit_rate: number | null;
  total_bp: number;
  avg_bp: number | null;
  t_stat: number | null;
  max_drawdown_bp: number;
};
export type FlowTrade = {
  quarter: string;
  z: number;
  direction: string;
  entry_date: string;
  entry_bp: number;
  exit_date: string;
  exit_bp: number;
  change_bp: number;
  pnl_bp: number;
};
export type FlowResult = {
  metrics: FlowMetrics;
  trades: FlowTrade[];
  predictive_ic: number | null;
  predictive_n: number;
  same_quarter_corr: number | null;
  same_quarter_n: number;
  first: string | null;
  last: string | null;
  latest_bp: number | null;
};
export type FlowFactor = {
  quarter: string;
  available_from: string;
  bank_offshore_gross: number;
  kangaroo_gross: number;
  net_flow: number;
  kangaroo_ratio: number | null;
  z: number | null;
  basis: Record<string, number | null | undefined>;
};
export type FlowSnapshot = {
  params: {
    threshold: number;
    cost_bp: number;
    window: number;
    lag_days: number;
  };
  sources: {
    bis: { series: string; key: string; label: string; url: string }[];
    bloomberg: { ticker: string; label: string }[];
  };
  factors: FlowFactor[];
  results: Record<string, FlowResult>;
  captures: {
    captured_at: string;
    source: string;
    series: string;
    rows: number;
    status: string;
    detail: string;
  }[];
  capture: { running?: boolean; finished_at?: string };
};

const TENOR_NOTE: Record<string, string> = {
  'SOFR CCS 10Y': 'CCS 10Y（SOFR，2021-10 起）',
  'SOFR CCS 5Y': 'CCS 5Y（SOFR，2021-10 起）',
  'SOFR CCS 1Y': 'CCS 1Y（SOFR，2021-10 起）',
  'CCS 5Y': 'CCS 5Y（LIBOR，至 2022-07）',
  'CCS 1Y': 'CCS 1Y（LIBOR，至 2022-07）',
  '1Y': 'FX-implied 1Y',
  '6M': 'FX-implied 6M',
  '3M': 'FX-implied 3M',
  '1M': 'FX-implied 1M',
};
// Long end first: the report says issuance flow is closest to long-tenor CCS basis.
const TENORS = [
  'SOFR CCS 10Y',
  'SOFR CCS 5Y',
  'SOFR CCS 1Y',
  'CCS 5Y',
  'CCS 1Y',
  '1Y',
  '6M',
  '3M',
  '1M',
];
// Validated categorical slots 1–4 (blue, orange, aqua, yellow).
const SERIES = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100'];

const fmt = (value: number | null | undefined, digits = 1) =>
  value == null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
const pct = (value: number | null | undefined) =>
  value == null ? '—' : `${Math.round(value * 100)}%`;
const bn = (value: number) => (value / 1000).toFixed(1);

export function signalLabel(z: number | null, threshold: number) {
  if (z == null) return '樣本不足';
  if (z >= threshold) return '做多 basis';
  if (z <= -threshold) return '做空 basis';
  return '不進場';
}

export function AudIssuanceFlow({ api }: { api: string }) {
  const [form, setForm] = useState({
    threshold: '1',
    cost_bp: '0.5',
    window: '8',
    lag_days: '120',
  });
  const [query, setQuery] = useState(form);
  const [data, setData] = useState<FlowSnapshot | null>(null);
  const [error, setError] = useState('');
  const [tenor, setTenor] = useState('1Y');
  const load = useCallback(
    () =>
      apiRequest<FlowSnapshot>(
        api,
        `/fx-liquidity/aud-issuance-flow?${new URLSearchParams(query)}`,
      )
        .then((snapshot) => {
          setData(snapshot);
          setError('');
          return snapshot;
        })
        .catch((reason: Error) => {
          setError(reason.message);
          return null;
        }),
    [api, query],
  );
  useEffect(() => {
    void load();
  }, [load]);
  const running = Boolean(data?.capture?.running);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(timer);
  }, [running, load]);
  const refresh = () =>
    apiRequest(api, '/fx-liquidity/aud-issuance-flow/refresh', {
      confirm: true,
    })
      .then(() => load())
      .catch((reason: Error) => setError(reason.message));

  const results = data?.results ?? {};
  const tenors = TENORS.filter((key) => results[key]);
  const factors = data?.factors ?? [];
  const threshold = data?.params.threshold ?? Number(query.threshold);
  const flowChart = factors.map((row) => ({
    quarter: row.quarter,
    bank: Number(bn(row.bank_offshore_gross)),
    kangaroo: Number(bn(row.kangaroo_gross)),
  }));
  const basisChart = factors
    .filter((row) => row.basis['1Y'] != null || row.basis['3M'] != null)
    .map((row) => ({
      quarter: row.quarter,
      b1y: row.basis['1Y'] ?? null,
      b3m: row.basis['3M'] ?? null,
      ccs5y: row.basis['CCS 5Y'] ?? null,
      sofr5y: row.basis['SOFR CCS 5Y'] ?? null,
    }));
  const selected = results[tenor];
  const latestBis = factors.at(-1);

  return (
    <div className="space-y-5">
      <Panel title={`AUD/USD ${audIssuanceFlow.heading}`}>
        {audIssuanceFlow.paragraphs.map((text) => (
          <p key={text} className="text-sm leading-6 text-slate-700">
            {text}
            <span className="ml-1 text-xs text-slate-400">
              ［{audIssuanceFlow.page}］
            </span>
          </p>
        ))}
        <table className="mt-2 w-full text-left text-xs">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-3 font-medium">因素</th>
              <th className="py-1 pr-3 font-medium">傳導機制</th>
              <th className="py-1 font-medium">指標</th>
            </tr>
          </thead>
          <tbody>
            {audIssuanceFlow.factors.map(([factor, mechanism, indicator]) => (
              <tr key={factor} className="border-t">
                <td className="py-1 pr-3 font-medium">{factor}</td>
                <td className="py-1 pr-3">{mechanism}</td>
                <td className="py-1">{indicator}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-slate-400">
          {audIssuanceFlow.refs.join('；')}
        </p>
      </Panel>

      <Panel title="因子定義 · 資料來源">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>
            Net flow ＝ 澳洲民營銀行國際市場外幣總發行 − 非澳洲居民國際市場 AUD
            總發行（Kangaroo 代理），BIS 季資料，USD bn。
          </li>
          <li>
            z ＝ 本季 Net flow 相對前 {data?.params.window ?? query.window}{' '}
            季的標準分數，只用當時已有資料；季末後{' '}
            {data?.params.lag_days ?? query.lag_days} 天才視為已公布並進場。
          </li>
          <li>
            Basis ＝ FX-implied AUD funding − AONIA OIS（Bloomberg 遠期點、SOFR
            OIS、AONIA OIS；USD ACT/360、AUD ACT/365F），另附 CCS basis：SOFR
            時期 ADBSQQ1／5／10（2021-10 起）與 LIBOR 時期 ADBS1／ADBS5（至
            2022-07），兩者水準約差 20bp，分開回測不接續。數值越高代表 AUD
            資金越貴。
          </li>
          <li>
            規則：z ≥ 門檻做多 basis、z ≤
            −門檻做空，持有到下一季資料公布；損益為 basis 變動 bp 減成本，未計
            carry 與 roll-down，用於檢驗因子方向。
          </li>
        </ul>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span>
            BIS 最新季：{latestBis?.quarter ?? '—'}；Bloomberg 最新日：
            {results['3M']?.last ?? '—'}
          </span>
          <button
            type="button"
            className={button}
            disabled={running}
            onClick={() => void refresh()}
          >
            {running ? '擷取中…' : '更新 BIS 與 Bloomberg 資料'}
          </button>
        </div>
        {error && <p className="mt-2 text-xs text-amber-700">{error}</p>}
        {data && data.captures.some((row) => row.status !== 'ok') && (
          <p className="mt-2 text-xs text-amber-700">
            未取得：
            {data.captures
              .filter((row) => row.status !== 'ok')
              .map((row) => row.series)
              .join('、')}
          </p>
        )}
      </Panel>

      <Panel title="回測參數">
        <form
          className="grid grid-cols-2 gap-3 sm:grid-cols-5"
          onSubmit={(event) => {
            event.preventDefault();
            setQuery(form);
          }}
        >
          {(
            [
              ['threshold', 'z 門檻'],
              ['cost_bp', '每筆成本 (bp)'],
              ['window', 'z 視窗（季）'],
              ['lag_days', '公布延遲（天）'],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="text-xs text-slate-500">
              {label}
              <input
                className={`${input} mt-1`}
                inputMode="decimal"
                value={form[key]}
                onChange={(event) =>
                  setForm({ ...form, [key]: event.target.value })
                }
              />
            </label>
          ))}
          <button type="submit" className={`${button} self-end`}>
            重新回測
          </button>
        </form>
      </Panel>

      <Panel title="回測結果（長天期在前）">
        {tenors.length === 0 ? (
          <p className="text-sm text-slate-500">
            尚無資料；請按「更新 BIS 與 Bloomberg 資料」。
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">天期</th>
                  <th className="font-medium">期間</th>
                  <th className="font-medium">交易</th>
                  <th className="font-medium">勝率</th>
                  <th className="font-medium">累計 bp</th>
                  <th className="font-medium">平均 bp</th>
                  <th className="font-medium">t 值</th>
                  <th className="font-medium">最大回撤</th>
                  <th className="font-medium">預測 IC (n)</th>
                  <th className="font-medium">同期相關 (n)</th>
                  <th className="font-medium">最新 bp</th>
                </tr>
              </thead>
              <tbody>
                {tenors.map((key) => {
                  const row = results[key];
                  return (
                    <tr
                      key={key}
                      className={`cursor-pointer border-t ${tenor === key ? 'bg-slate-50' : ''}`}
                      onClick={() => setTenor(key)}
                    >
                      <td className="py-1.5 text-left">{TENOR_NOTE[key]}</td>
                      <td>
                        {row.first?.slice(0, 7)}～{row.last?.slice(0, 7)}
                      </td>
                      <td>{row.metrics.trades}</td>
                      <td>{pct(row.metrics.hit_rate)}</td>
                      <td>{fmt(row.metrics.total_bp)}</td>
                      <td>{fmt(row.metrics.avg_bp)}</td>
                      <td>{fmt(row.metrics.t_stat, 2)}</td>
                      <td>{fmt(row.metrics.max_drawdown_bp)}</td>
                      <td>
                        {fmt(row.predictive_ic, 2)} ({row.predictive_n})
                      </td>
                      <td>
                        {fmt(row.same_quarter_corr, 2)} ({row.same_quarter_n})
                      </td>
                      <td>{fmt(row.latest_bp)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-slate-500">
              預測 IC：已公布 z 與下一持有期 basis 變動的相關；同期相關：當季
              Net flow 與當季 basis
              變動的相關，資料當時尚未公布、不可交易，只用來檢驗 4.2
              的方向。點選列可查看該天期的交易明細。
            </p>
          </div>
        )}
      </Panel>

      {flowChart.length > 0 && (
        <Panel title="季度發行：澳洲銀行離岸外幣 vs Kangaroo（USD bn）">
          <div className="h-56 w-full overflow-hidden">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={flowChart} barGap={2}>
                <CartesianGrid stroke="#f1f5f9" vertical={false} />
                <XAxis
                  dataKey="quarter"
                  tick={{ fontSize: 10 }}
                  minTickGap={16}
                />
                <YAxis tick={{ fontSize: 10 }} width={36} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar
                  dataKey="bank"
                  name="銀行離岸外幣發行"
                  fill={SERIES[0]}
                  radius={[4, 4, 0, 0]}
                />
                <Bar
                  dataKey="kangaroo"
                  name="Kangaroo（非居民 AUD）"
                  fill={SERIES[1]}
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {basisChart.length > 0 && (
        <Panel title="季末 AUD basis（bp）">
          <div className="h-56 w-full overflow-hidden">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={basisChart}>
                <CartesianGrid stroke="#f1f5f9" vertical={false} />
                <XAxis
                  dataKey="quarter"
                  tick={{ fontSize: 10 }}
                  minTickGap={16}
                />
                <YAxis tick={{ fontSize: 10 }} width={36} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line
                  dataKey="ccs5y"
                  name="CCS 5Y（LIBOR）"
                  stroke={SERIES[0]}
                  strokeWidth={2}
                  dot={{ r: 3 }}
                  connectNulls={false}
                />
                <Line
                  dataKey="sofr5y"
                  name="CCS 5Y（SOFR）"
                  stroke={SERIES[3]}
                  strokeWidth={2}
                  dot={{ r: 3 }}
                  connectNulls={false}
                />
                <Line
                  dataKey="b1y"
                  name="FX-implied 1Y"
                  stroke={SERIES[1]}
                  strokeWidth={2}
                  dot={{ r: 3 }}
                />
                <Line
                  dataKey="b3m"
                  name="FX-implied 3M"
                  stroke={SERIES[2]}
                  strokeWidth={2}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {factors.length > 0 && (
        <Panel title="因子明細（近 12 季）">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">季度</th>
                  <th className="font-medium">可用日</th>
                  <th className="font-medium">銀行離岸</th>
                  <th className="font-medium">Kangaroo</th>
                  <th className="font-medium">Net flow</th>
                  <th className="font-medium">Kangaroo／銀行</th>
                  <th className="font-medium">z</th>
                  <th className="font-medium">訊號</th>
                </tr>
              </thead>
              <tbody>
                {factors.slice(-12).map((row) => (
                  <tr key={row.quarter} className="border-t">
                    <td className="py-1.5 text-left">{row.quarter}</td>
                    <td>{row.available_from}</td>
                    <td>{bn(row.bank_offshore_gross)}</td>
                    <td>{bn(row.kangaroo_gross)}</td>
                    <td>{bn(row.net_flow)}</td>
                    <td>{pct(row.kangaroo_ratio)}</td>
                    <td>{fmt(row.z, 2)}</td>
                    <td>{signalLabel(row.z, threshold)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {selected && (
        <Panel title={`交易明細：${TENOR_NOTE[tenor]}`}>
          {selected.trades.length === 0 ? (
            <p className="text-sm text-slate-500">此參數下沒有進場訊號。</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-right text-xs">
                <thead className="text-slate-500">
                  <tr>
                    <th className="py-1 text-left font-medium">訊號季</th>
                    <th className="font-medium">方向</th>
                    <th className="font-medium">z</th>
                    <th className="font-medium">進場</th>
                    <th className="font-medium">出場</th>
                    <th className="font-medium">basis 變動</th>
                    <th className="font-medium">損益 bp</th>
                  </tr>
                </thead>
                <tbody>
                  {selected.trades.map((trade) => (
                    <tr key={trade.quarter} className="border-t">
                      <td className="py-1.5 text-left">{trade.quarter}</td>
                      <td>{trade.direction}</td>
                      <td>{fmt(trade.z, 2)}</td>
                      <td>
                        {trade.entry_date}（{fmt(trade.entry_bp)}）
                      </td>
                      <td>
                        {trade.exit_date}（{fmt(trade.exit_bp)}）
                      </td>
                      <td>{fmt(trade.change_bp)}</td>
                      <td>{fmt(trade.pnl_bp)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}
