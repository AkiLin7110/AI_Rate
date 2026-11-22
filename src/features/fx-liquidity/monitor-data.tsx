// Bloomberg + official data behind「每日監控 · 情境診斷」
// (backend/market/fx_liquidity_monitor.py). Scenario rows link to the
// indicators their「如何驗證」column names; nothing here is report text.
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '@/shared/api-client';
import { button, Panel } from '@/shared/workspace-helpers';

export type MonitorUnit = 'pct' | 'bp' | 'pips' | 'rate' | 'usd_bn' | 'eur_bn';
export type MonitorMetric = {
  label: string;
  group: string;
  unit: MonitorUnit;
  source: 'bloomberg' | 'official' | 'mixed';
  note: string;
  date: string;
  latest: number;
  prev_date: string | null;
  change_1: number | null;
  change_5: number | null;
  change_20: number | null;
  z_1y: number | null;
  observations: number;
  history: [string, number][];
};
export type MonitorOperation = {
  op_id: string;
  kind: string;
  op_date: string;
  settle_date: string | null;
  label: string;
  direction: string | null;
  amount: number | null;
  accepted: number | null;
  detail: Record<string, string | number | boolean | null>;
};
export type MonitorSnapshot = {
  metrics: Record<string, MonitorMetric>;
  operations: {
    fed_treasury: MonitorOperation[];
    ust_auction: MonitorOperation[];
    ust_upcoming: MonitorOperation[];
  };
  sources: {
    bloomberg: { ticker: string; label: string; group: string }[];
    official: { series: string; label: string; frequency: string }[];
    unavailable: {
      source: string;
      items: string;
      url: string;
      reason: string;
      substitute: string;
    }[];
  };
  captures: {
    captured_at: string;
    source: string;
    series: string;
    rows: number;
    status: string;
    detail: string;
  }[];
  capture: { running?: boolean; finished_at?: string; errors?: number };
};

export const pairKey = (pair: string) =>
  (pair === 'USD/SGD' ? 'SGD' : pair.slice(0, 3)).toLowerCase();

const finite = (value: number | null | undefined): value is number =>
  value != null && Number.isFinite(value);

/** Billions: keep three decimals below 1bn so small RRP/SRF take-up is visible. */
const amountDigits = (value: number) =>
  Math.abs(value) < 1 ? 3 : Math.abs(value) < 10 ? 2 : 0;

export function formatLevel(
  value: number | null | undefined,
  unit: MonitorUnit,
) {
  if (!finite(value)) return '—';
  switch (unit) {
    case 'pct':
      return `${value.toFixed(3)}%`;
    case 'bp':
      return `${value > 0 ? '+' : ''}${value.toFixed(1)} bp`;
    case 'pips':
      return value.toFixed(2);
    case 'rate':
      return value.toFixed(4);
    case 'usd_bn':
      return `$${value.toLocaleString('en-US', { maximumFractionDigits: amountDigits(value) })} bn`;
    case 'eur_bn':
      return `€${value.toLocaleString('en-US', { maximumFractionDigits: amountDigits(value) })} bn`;
  }
}

/** Changes of percent levels are shown in bp; other units keep their own. */
export function formatChange(
  value: number | null | undefined,
  unit: MonitorUnit,
) {
  if (!finite(value)) return '—';
  const scaled = unit === 'pct' ? value * 100 : value;
  const sign = scaled > 0 ? '+' : '';
  if (unit === 'pct' || unit === 'bp') return `${sign}${scaled.toFixed(1)}bp`;
  if (unit === 'rate') return `${sign}${scaled.toFixed(4)}`;
  if (unit === 'pips') return `${sign}${scaled.toFixed(2)}`;
  return `${sign}${scaled.toLocaleString('en-US', { maximumFractionDigits: amountDigits(scaled) })}`;
}

const changeTone = (value: number | null | undefined) =>
  !finite(value) || value === 0
    ? 'text-slate-500'
    : value > 0
      ? 'text-rose-700'
      : 'text-emerald-700';

const SOURCE_BADGE: Record<MonitorMetric['source'], [string, string]> = {
  bloomberg: ['BBG', 'bg-slate-100 text-slate-700'],
  official: ['官方', 'bg-cyan-100 text-cyan-800'],
  mixed: ['BBG＋官方', 'bg-violet-100 text-violet-800'],
};

type ScenarioLink = {
  /** Indicators named by the scenario's「如何驗證」column, per applicable pair. */
  keys: (pairs: string[]) => string[];
  /** Verification items with no automated source. */
  gaps?: string;
  tab?: string;
};
const perPair = (pairs: string[], suffixes: string[]) =>
  pairs.flatMap((pair) => suffixes.map((s) => `${pairKey(pair)}.${s}`));

export const scenarioLinks: Record<string, ScenarioLink> = {
  '四組 Local/USD points ↑，basis 不變': {
    keys: (pairs) => [
      'usd.ois_1M',
      'usd.ois_3M',
      ...perPair(pairs, ['ois_spread_1M', 'points_1M', 'basis_1M']),
    ],
  },
  '四組 Local/USD points ↑，Local basis ↓': {
    keys: (pairs) => [
      'usd.sofr_iorb',
      'usd.tgcr_iorb',
      'usd.srf',
      'usd.rrp',
      'usd.reserves',
      'usd.tga',
      ...perPair(pairs, ['basis_1M', 'basis_3M']),
    ],
    gaps: 'Dealer funding 需交易台紀錄',
  },
  'USD/SGD points ↓': {
    keys: () => [
      'usd.sofr',
      'sgd.overnight',
      'sgd.overnight_sofr',
      'sgd.points_1M',
      'sgd.basis_1M',
      'sgd.basis_3M',
    ],
  },
  'GBP GC−SONIA ↑、FX basis 穩定': {
    keys: () => [
      'gbp.overnight',
      'gbp.overnight_policy',
      'gbp.basis_1M',
      'gbp.basis_3M',
    ],
    gaps: 'GBP GC Repo 與 BoE STR／ILTR 操作無自動來源',
  },
  'AUD basis ↑、USD Repo 正常': {
    keys: () => [
      'aud.basis_1M',
      'aud.basis_3M',
      'aud.term_spread',
      'aud.overnight_policy',
      'usd.tgcr_iorb',
      'usd.sofr_iorb',
    ],
    gaps: 'Offshore／Kangaroo 發行見「AUD 發債 Flow 回測」與「Kangaroo 事件 Calendar」分頁',
  },
  'NZD implied cash ↑、settlement cash ↓': {
    keys: () => [
      'nzd.basis_1M',
      'nzd.basis_3M',
      'nzd.term_spread',
      'nzd.overnight_policy',
      'nzd.points_ON',
      'nzd.points_TN',
    ],
    gaps: 'RBNZ D12 settlement cash 與 RBNZ swaps：官網拒絕自動擷取',
  },
  'SGD SORA 波動、MAS 操作放大': {
    keys: () => [
      'sgd.overnight',
      'sgd.overnight_sofr',
      'sgd.ois_1M',
      'sgd.points_ON',
      'sgd.points_TN',
    ],
    gaps: 'MAS money-market operations、SGS 與 SGD repo：MAS API 維護中',
  },
  'Basis 異動但 Bid/Ask 正常': {
    keys: (pairs) => perPair(pairs, ['basis_1M', 'basis_3M']),
    gaps: 'Client flows、size 需逐筆 RFQ 紀錄',
  },
  'Basis 異動且 Bid/Ask 惡化': {
    keys: (pairs) => ['usd.srf', ...perPair(pairs, ['basis_1M', 'basis_3M'])],
    gaps: 'RFQ size、hit rate、credit limits 需逐筆 RFQ 紀錄',
  },
  '只有特殊日期 broken swap 異常': {
    keys: (pairs) => perPair(pairs, ['points_ON', 'points_TN']),
    gaps: '逐日 implied premium 見「Turn Premium」分頁',
  },
};

/** Daily-checklist status built from the latest capture (falls back to text). */
export function checklistStatus(
  source: string,
  snapshot: MonitorSnapshot | null,
  fallback: string,
) {
  const metrics = snapshot?.metrics ?? {};
  const latest = (keys: string[]) =>
    keys
      .map((key) => metrics[key]?.date)
      .filter(Boolean)
      .sort()
      .at(-1);
  const pairs = ['eur', 'gbp', 'aud', 'nzd', 'sgd'];
  if (source === 'points') {
    const keys = pairs.flatMap((p) =>
      ['ON', 'TN', '1M', '3M'].map((t) => `${p}.points_${t}`),
    );
    const have = keys.filter((key) => metrics[key]).length;
    return have
      ? `Bloomberg O/N、T/N、1M、3M：${have}／${keys.length}（${latest(keys)}）`
      : fallback;
  }
  if (source === 'ois') {
    const keys = pairs.flatMap((p) =>
      ['1W', '1M', '3M'].map((t) => `${p}.ois_spread_${t}`),
    );
    const have = keys.filter((key) => metrics[key]).length;
    return have
      ? `Bloomberg OIS 利差：${have}／${keys.length}（${latest(keys)}）`
      : fallback;
  }
  if (source === 'basis') {
    const keys = pairs.flatMap((p) => [`${p}.basis_1M`, `${p}.basis_3M`]);
    const have = keys.filter((key) => metrics[key]).length;
    return have
      ? `1M／3M 已計算：${have}／${keys.length}（${latest(keys)}）`
      : fallback;
  }
  if (source === 'usdrepo') {
    const metric = metrics['usd.sofr_iorb'];
    return metric
      ? `SOFR−IORB ${formatLevel(metric.latest, 'bp')}、TGCR ${formatLevel(metrics['usd.tgcr']?.latest, 'pct')}（${metric.date}）`
      : fallback;
  }
  if (source === 'localrepo') {
    const keys = pairs.flatMap((p) => [
      `${p}.overnight_policy`,
      `${p}.term_spread`,
    ]);
    const have = keys.filter((key) => metrics[key]).length;
    return have
      ? `本幣隔夜−政策、期限利差：${have} 項（${latest(keys)}）；Local repo 無來源`
      : fallback;
  }
  return fallback;
}

export function MetricRows({
  keys,
  metrics,
}: {
  keys: string[];
  metrics: Record<string, MonitorMetric>;
}) {
  const unique = [...new Set(keys)];
  const rows = unique.filter((key) => metrics[key]);
  const missing = unique.filter((key) => !metrics[key]);
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-xs">
        <thead className="text-slate-500">
          <tr className="border-b">
            <th className="py-1 pr-2 text-left font-medium">指標</th>
            <th className="px-2 text-right font-medium">最新</th>
            <th className="px-2 text-right font-medium">Δ1日</th>
            <th className="px-2 text-right font-medium">Δ5日</th>
            <th className="px-2 text-right font-medium">Δ20日</th>
            <th className="px-2 text-right font-medium">1年 z</th>
            <th className="pl-2 text-right font-medium">日期</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((key) => {
            const metric = metrics[key];
            const [badge, badgeTone] = SOURCE_BADGE[metric.source];
            return (
              <tr
                key={key}
                className="border-b border-slate-100"
                title={metric.note || undefined}
              >
                <th className="py-1 pr-2 text-left font-normal">
                  <span
                    className={`mr-1 rounded px-1 text-[10px] ${badgeTone}`}
                  >
                    {badge}
                  </span>
                  {metric.label}
                </th>
                <td className="px-2 text-right font-mono">
                  {formatLevel(metric.latest, metric.unit)}
                </td>
                {(['change_1', 'change_5', 'change_20'] as const).map(
                  (field) => (
                    <td
                      key={field}
                      className={`px-2 text-right font-mono ${changeTone(metric[field])}`}
                    >
                      {formatChange(metric[field], metric.unit)}
                    </td>
                  ),
                )}
                <td className="px-2 text-right font-mono">
                  {finite(metric.z_1y) ? metric.z_1y.toFixed(1) : '—'}
                </td>
                <td className="pl-2 text-right text-slate-500">
                  {metric.date}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {missing.length > 0 && (
        <p className="mt-1 text-[11px] text-slate-400">
          尚無資料：{missing.join('、')}
        </p>
      )}
    </div>
  );
}

export function useMonitorData(api: string) {
  const [data, setData] = useState<MonitorSnapshot | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(
    () =>
      apiRequest<MonitorSnapshot>(api, '/fx-liquidity/monitor')
        .then((snapshot) => {
          setData(snapshot);
          setError('');
        })
        .catch((reason: Error) => setError(reason.message)),
    [api],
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
  const refresh = (bloomberg: boolean) =>
    apiRequest(api, '/fx-liquidity/monitor/refresh', {
      confirm: true,
      bloomberg,
    })
      .then(() => load())
      .catch((reason: Error) => setError(reason.message));
  return { data, error, running, refresh };
}

export function MonitorDataStatus({
  data,
  error,
  running,
  refresh,
}: ReturnType<typeof useMonitorData>) {
  const failed = (data?.captures ?? []).filter((row) => row.status !== 'ok');
  const latest = (source: string) =>
    (data?.captures ?? [])
      .filter((row) => row.source === source && row.status === 'ok')
      .map((row) => row.captured_at.slice(0, 16).replace('T', ' '))
      .sort()
      .at(-1);
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
      <span>
        Bloomberg 擷取：{latest('bloomberg') ?? '—'}；官方擷取：
        {latest('official') ?? '—'}（UTC）
      </span>
      <button
        type="button"
        className={button}
        disabled={running}
        onClick={() => void refresh(true)}
      >
        {running ? '擷取中…' : '更新 Bloomberg 與官方資料'}
      </button>
      <button
        type="button"
        className={button}
        disabled={running}
        onClick={() => void refresh(false)}
      >
        只更新官方資料
      </button>
      {error && <span className="text-amber-700">{error}</span>}
      {failed.length > 0 && (
        <span className="w-full text-amber-700">
          未取得：
          {failed.map((row) => `${row.series}（${row.detail}）`).join('、')}
        </span>
      )}
    </div>
  );
}

const usd = (value: number | null | undefined) =>
  finite(value) ? `$${(value / 1e9).toFixed(1)} bn` : '—';

function OperationTable({
  caption,
  rows,
  columns,
}: {
  caption: string;
  rows: MonitorOperation[];
  columns: [string, (row: MonitorOperation) => string][];
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-xs">
        <caption className="mb-1 text-left font-medium text-slate-600">
          {caption}
        </caption>
        <thead className="text-slate-500">
          <tr className="border-b">
            {columns.map(([label]) => (
              <th key={label} className="py-1 pr-2 text-left font-medium">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="py-2 text-slate-400">
                尚無資料
              </td>
            </tr>
          ) : (
            rows.map((row) => (
              <tr key={row.op_id} className="border-b border-slate-100">
                {columns.map(([label, cell]) => (
                  <td key={label} className="py-1 pr-2">
                    {cell(row)}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}

export function OfficialOperationsPanel({
  data,
}: {
  data: MonitorSnapshot | null;
}) {
  const metrics = data?.metrics ?? {};
  const ops = data?.operations;
  const auctions = (ops?.ust_auction ?? []).slice(0, 15);
  const upcoming = (ops?.ust_upcoming ?? []).slice(0, 15);
  return (
    <Panel title="政府與央行操作 · 發債 · 購債">
      <p className="-mt-2 mb-3 text-xs text-slate-500">
        官方來源：紐約聯準銀行（SOFR、ON
        RRP、SRF、國債買賣操作、SOMA）、FRED（IORB、H.4.1 準備金與
        TGA）、TreasuryDirect（美國國債標售）、ECB Data
        Portal（€STR、存款機制、MRO／LTRO、APP／PEPP 持有證券）、BoE
        統計資料庫（SONIA、Bank Rate）。
      </p>
      <div className="grid gap-5 xl:grid-cols-2">
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">
            Fed 與美國財政部（USD 資金）
          </h3>
          <MetricRows
            metrics={metrics}
            keys={[
              'usd.sofr_iorb',
              'usd.tgcr_iorb',
              'usd.sofr_volume',
              'usd.rrp',
              'usd.srf',
              'usd.reserves',
              'usd.tga',
              'usd.soma',
              'usd.soma_bills',
            ]}
          />
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">ECB 與 BoE（本幣資金）</h3>
          <MetricRows
            metrics={metrics}
            keys={[
              'eur.overnight_policy',
              'eur.deposit_facility',
              'eur.current_accounts',
              'eur.mro',
              'eur.ltro',
              'eur.mp_securities',
              'gbp.overnight_policy',
            ]}
          />
        </div>
        <OperationTable
          caption="Fed 公開市場國債買賣（購債）"
          rows={(ops?.fed_treasury ?? []).slice(0, 10)}
          columns={[
            ['操作日', (row) => row.op_date],
            ['類型', (row) => `${row.label}（${row.direction ?? ''}）`],
            ['承作面額', (row) => usd(row.accepted)],
            ['投標面額', (row) => usd(row.amount)],
            [
              '到期區間',
              (row) =>
                `${row.detail.maturity_start ?? ''}–${row.detail.maturity_end ?? ''}`,
            ],
          ]}
        />
        <OperationTable
          caption="美國財政部國債標售結果（發債）"
          rows={auctions}
          columns={[
            ['標售日', (row) => row.op_date],
            ['券別', (row) => row.label],
            ['發行額', (row) => usd(row.amount)],
            [
              '投標倍數',
              (row) =>
                typeof row.detail.bid_to_cover === 'number'
                  ? row.detail.bid_to_cover.toFixed(2)
                  : '—',
            ],
            [
              '得標利率',
              (row) => {
                const rate = row.detail.high_yield ?? row.detail.high_rate;
                return typeof rate === 'number' ? `${rate.toFixed(3)}%` : '—';
              },
            ],
            ['交割日', (row) => row.settle_date ?? '—'],
          ]}
        />
        <OperationTable
          caption="即將標售"
          rows={upcoming}
          columns={[
            ['標售日', (row) => row.op_date],
            ['券別', (row) => row.label],
            ['發行額', (row) => usd(row.amount)],
            ['交割日', (row) => row.settle_date ?? '—'],
          ]}
        />
        <div>
          <h3 className="mb-1 text-xs font-medium text-slate-600">
            無法自動擷取的官方來源（以 Bloomberg 替代）
          </h3>
          <ul className="space-y-1 text-xs text-slate-600">
            {(data?.sources.unavailable ?? []).map((item) => (
              <li key={item.source}>
                <a
                  href={item.url}
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium underline"
                >
                  {item.source}
                </a>
                ：{item.items}｜{item.reason}｜替代：{item.substitute}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Panel>
  );
}
