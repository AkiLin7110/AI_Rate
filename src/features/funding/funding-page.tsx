import { useEffect, useState } from 'react';
import { request, errorMessage } from '@/shared/api-client';
import { button, input, Missing, Panel } from '@/shared/workspace-helpers';
import {
  filterFunding,
  fundingChange,
  fundingCurrencies,
  fundingNumber,
  fundingSummary,
  type FundingCurrency,
  type FundingRow,
  type FundingSnapshot,
} from './funding-data';

const states = {
  tight: { label: '偏緊', className: 'bg-rose-50 text-rose-700' },
  loose: { label: '偏鬆', className: 'bg-emerald-50 text-emerald-700' },
  neutral: { label: '中性', className: 'bg-slate-100 text-slate-600' },
  unavailable: { label: '未評估', className: 'bg-slate-100 text-slate-500' },
};
const categories: Record<string, string> = {
  'Liquidity measures': '流動性指標',
  'Dealer positioning': '交易商部位',
  'Funding rates': '資金利率',
  'Market indicators': '市場指標',
};

function Signal({ state }: { state: keyof typeof states }) {
  return (
    <span
      className={`inline-block whitespace-nowrap rounded-full px-2 py-1 text-xs font-medium ${states[state].className}`}
    >
      {states[state].label}
    </span>
  );
}

function Change({
  value,
  decimals,
}: {
  value: number | null;
  decimals: number;
}) {
  return (
    <td
      className={`whitespace-nowrap p-2 text-right tabular-nums ${value === null || value === 0 ? 'text-slate-500' : value > 0 ? 'text-rose-700' : 'text-blue-700'}`}
    >
      {fundingNumber(value, decimals, true)}
    </td>
  );
}

function FundingTable({
  currency,
  rows,
}: {
  currency: FundingCurrency;
  rows: FundingRow[];
}) {
  const groups = [...new Set(rows.map((row) => row.category))];
  return (
    <Panel title={`${currency} Funding Dashboard`}>
      <p className="mb-3 text-xs text-slate-500">
        {rows.length} 項指標 · 水準與變動沿用各列原始單位
      </p>
      <section
        className="max-w-full overflow-x-auto"
        aria-label={`${currency} 資金指標`}
      >
        <table className="w-full text-sm">
          <thead className="bg-slate-100 text-xs text-slate-600">
            <tr>
              {[
                '指標／單位',
                '來源／Ticker',
                '觀測日期',
                '最新水準',
                '1M 前',
                '3M 前',
                '1Y 前',
                '1M 變動',
                '1Y 變動',
                '1Y 百分位',
                '資金狀態',
              ].map((label, index) => (
                <th
                  key={label}
                  scope="col"
                  className={`whitespace-nowrap p-2 ${index < 3 ? 'text-left' : 'text-right'}`}
                >
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          {groups.map((category) => (
            <tbody key={category}>
              <tr className="border-y bg-slate-50">
                <th
                  colSpan={11}
                  scope="colgroup"
                  className="p-2 text-left text-xs font-semibold text-slate-600"
                >
                  {categories[category] ?? category}
                </th>
              </tr>
              {rows
                .filter((row) => row.category === category)
                .map((row, index) => (
                  <tr
                    key={`${row.indicator}-${index}`}
                    className="border-b border-slate-100 hover:bg-slate-50"
                  >
                    <th
                      scope="row"
                      className="min-w-60 p-2 text-left font-medium"
                    >
                      {row.indicator}
                    </th>
                    <td className="min-w-48 p-2 font-mono text-xs text-slate-500">
                      {row.source}
                    </td>
                    <td className="whitespace-nowrap p-2 text-xs text-slate-500">
                      {row.last_date ?? '—'}
                    </td>
                    <td
                      className="whitespace-nowrap p-2 text-right font-semibold tabular-nums"
                      title="色階為來源資料期間的最低／最高區間位置，不代表鬆緊"
                      style={{
                        backgroundColor:
                          row.today === null || row.pct_rank === null
                            ? undefined
                            : row.pct_rank < 0.5
                              ? `rgba(59,130,246,${0.06 + (0.5 - row.pct_rank) * 0.3})`
                              : `rgba(244,63,94,${0.06 + (row.pct_rank - 0.5) * 0.3})`,
                      }}
                    >
                      {fundingNumber(row.today, row.decimals)}
                    </td>
                    {[row.m1, row.m3, row.y1].map((value, i) => (
                      <td
                        key={i}
                        className="whitespace-nowrap p-2 text-right tabular-nums"
                      >
                        {fundingNumber(value, row.decimals)}
                      </td>
                    ))}
                    <Change
                      value={fundingChange(row.today, row.m1)}
                      decimals={row.decimals}
                    />
                    <Change
                      value={fundingChange(row.today, row.y1)}
                      decimals={row.decimals}
                    />
                    <td className="p-2 text-right tabular-nums">
                      {row.today === null || row.emp_pct === null
                        ? '—'
                        : `${fundingNumber(row.emp_pct, 0)}%`}
                    </td>
                    <td
                      className="p-2 text-right"
                      title={
                        row.direction === 'high_tight'
                          ? '來源設定：指標越高越緊'
                          : row.direction === 'high_loose'
                            ? '來源設定：指標越高越鬆'
                            : '來源未設定可評估的資金方向'
                      }
                    >
                      <Signal state={row.signal_type} />
                    </td>
                  </tr>
                ))}
            </tbody>
          ))}
        </table>
      </section>
    </Panel>
  );
}

export function FundingDashboardView() {
  const [data, setData] = useState<FundingSnapshot | null>(null);
  const [currency, setCurrency] = useState<FundingCurrency | 'ALL'>('ALL');
  const [query, setQuery] = useState('');
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void request<FundingSnapshot>('/funding-dashboard', {
      signal: controller.signal,
    })
      .then((result) => {
        if (!controller.signal.aborted) setData(result);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [revision]);
  const reload = () => {
    setData(null);
    setError(null);
    setLoading(true);
    setRevision((value) => value + 1);
  };
  const visible = fundingCurrencies
    .filter((ccy) => currency === 'ALL' || currency === ccy)
    .map((ccy) => ({
      currency: ccy,
      rows: filterFunding(data?.currencies[ccy] ?? [], query),
    }))
    .filter(({ rows }) => rows.length);
  return (
    <div className="space-y-5" aria-label="Funding Dashboard 工作區">
      <Panel title="XCCY Global Funding Dashboard">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1 text-sm text-slate-600">
            <p>USD / EUR / JPY / CAD / GBP / CHF · 全球資金與流動性監控</p>
            <p className="text-xs">
              來源快照 · 非即時行情 · 來源內容尚未由本工作台獨立核實
            </p>
            <p className="text-xs">
              來源更新時間：{data?.updated_at ?? '—'}
              （沿用來源時間，未標示時區）
            </p>
            {data?.source_file && (
              <p className="break-all text-xs">來源檔案：{data.source_file}</p>
            )}
          </div>
          <button
            type="button"
            className={button}
            disabled={loading}
            onClick={reload}
          >
            {loading ? '正在讀取…' : '重新讀取 Funding 資料'}
          </button>
        </div>
      </Panel>
      {loading && (
        <output className="block rounded-xl border bg-white p-4 text-sm">
          正在載入 Funding Dashboard…
        </output>
      )}
      {error && (
        <div role="alert">
          <Missing reason={`Funding 資料讀取失敗：${error}`} />
        </div>
      )}
      {data?.status === 'unavailable' && (
        <Missing reason={data.reason ?? 'Funding 資料尚未提供。'} />
      )}
      {data?.status === 'ready' && (
        <>
          <div
            className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6"
            aria-label="六幣別資金摘要"
          >
            {fundingCurrencies.map((ccy) => {
              const rows = data.currencies[ccy] ?? [];
              const summary = fundingSummary(rows);
              return (
                <button
                  key={ccy}
                  type="button"
                  aria-pressed={currency === ccy}
                  onClick={() => setCurrency(ccy)}
                  className={`rounded-xl border bg-white p-4 text-left shadow-sm transition hover:border-cyan-400 ${currency === ccy ? 'border-cyan-600 ring-1 ring-cyan-600' : 'border-slate-200'}`}
                >
                  <span className="mb-2 block font-semibold">{ccy}</span>
                  <Signal state={summary.state} />
                  <span className="mt-2 block text-xs text-slate-500">
                    偏緊 {summary.tight} / 偏鬆 {summary.loose}
                  </span>
                  <span className="mt-1 block text-xs text-slate-500">
                    {summary.assessed} 項評估 · {rows.length} 項指標
                  </span>
                </button>
              );
            })}
          </div>
          <Panel title="資金指標明細">
            <div className="grid gap-3 sm:grid-cols-[10rem_minmax(0,1fr)_auto] sm:items-end">
              <label className="text-xs text-slate-500">
                幣別
                <select
                  aria-label="Funding 幣別"
                  className={input}
                  value={currency}
                  onChange={(event) =>
                    setCurrency(event.target.value as FundingCurrency | 'ALL')
                  }
                >
                  <option value="ALL">全部幣別</option>
                  {fundingCurrencies.map((ccy) => (
                    <option key={ccy}>{ccy}</option>
                  ))}
                </select>
              </label>
              <label className="min-w-0 flex-1 text-xs text-slate-500">
                搜尋指標或 Ticker
                <input
                  type="search"
                  className={input}
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="例如 SOFR、reserves、STRBTAA"
                />
              </label>
              <button
                type="button"
                className={button}
                onClick={() => {
                  setCurrency('ALL');
                  setQuery('');
                }}
              >
                清除篩選
              </button>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-slate-500">
              歷史水準、變動與百分位均沿用來源快照；請以各列觀測日期判斷時效。色階表示低至高的區間位置，1Y
              百分位使用來源的歷史排名，兩者不同。鬆緊訊號沿用來源判讀；摘要以偏緊／偏鬆指標數比較，未評估項目不參與。重新讀取只載入已更新的來源檔案。
            </p>
          </Panel>
          {!visible.length && (
            <Missing reason="目前篩選沒有符合的指標。可切換幣別或清除篩選。" />
          )}
          {visible.map(({ currency: ccy, rows }) => (
            <FundingTable key={ccy} currency={ccy} rows={rows} />
          ))}
        </>
      )}
    </div>
  );
}
