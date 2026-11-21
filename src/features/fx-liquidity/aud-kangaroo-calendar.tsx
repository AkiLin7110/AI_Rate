// Kangaroo-event AUD/USD 1W vs 1M calendar spread backtest
// (backend/market/aud_kangaroo_calendar.py). The rule is the desk's own
// strategy specification, not a sentence from the research report.
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '@/shared/api-client';
import { button, input, Panel } from '@/shared/workspace-helpers';

type Metrics = {
  trades: number;
  hit_rate: number | null;
  total_pips: number;
  total_gross_pips: number;
  avg_pips: number | null;
  t_stat: number | null;
  max_drawdown_pips: number;
  total_usd: number;
  avg_hold_bd: number | null;
  reasons: Record<string, number>;
};
type Skipped = { no_data: number; no_trigger: number; in_position: number };
type Trade = {
  pricing_date: string;
  issuer: string;
  amount_aud_mn: number | null;
  entry_date: string;
  entry_z: number;
  entry_implied_pct: number;
  exit_date: string;
  exit_z: number | null;
  held_bd: number;
  reason: string;
  gross_pips: number;
  pnl_pips: number;
  pnl_usd: number;
};
export type CalendarSnapshot = {
  params: Record<string, number | string>;
  z_modes: Record<string, string>;
  deals: {
    total: number;
    qualifying: number;
    first: string | null;
    last: string | null;
    largest: { pricing_date: string; issuer: string; amount_aud_mn: number }[];
  };
  series: {
    first: string | null;
    last: string | null;
    latest_z: number | null;
    latest_implied_pct: number | null;
  };
  strategy: {
    metrics: Metrics;
    trades: Trade[];
    skipped: Skipped;
    events: number;
  };
  control: { metrics: Metrics; skipped: Skipped; events: number };
};

const FIELDS = [
  ['min_size_bn', 'Kangaroo 最低規模（A$ bn）'],
  ['z_entry', '進場 Z（≤）'],
  ['z_exit', '平倉 |Z|（≤）'],
  ['z_window', 'Z 視窗（營業日）'],
  ['hold_after_settle_bd', '交割後最多持有（營業日）'],
  ['default_settle_bd', '缺交割日時 T+（營業日）'],
  ['cost_pips', '每筆來回成本（pips）'],
  ['notional_aud_mn', '名目本金（A$ mn）'],
] as const;
type FieldKey = (typeof FIELDS)[number][0] | 'z_mode';

const fmt = (value: number | null | undefined, digits = 2) =>
  value == null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
const pct = (value: number | null | undefined) =>
  value == null ? '—' : `${Math.round(value * 100)}%`;
const usd = (value: number) =>
  `${value < 0 ? '−' : ''}US$${Math.abs(Math.round(value)).toLocaleString('en-US')}`;

export function reasonSummary(reasons: Record<string, number>) {
  const entries = Object.entries(reasons);
  return entries.length
    ? entries.map(([reason, count]) => `${reason} ${count}`).join('、')
    : '—';
}

export function AudKangarooCalendar({ api }: { api: string }) {
  const [form, setForm] = useState<Record<FieldKey, string>>({
    min_size_bn: '1.5',
    z_entry: '-1.5',
    z_exit: '0.2',
    z_window: '60',
    z_mode: 'rate',
    hold_after_settle_bd: '2',
    default_settle_bd: '3',
    cost_pips: '0.2',
    notional_aud_mn: '100',
  });
  const [query, setQuery] = useState(form);
  const [data, setData] = useState<CalendarSnapshot | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [replace, setReplace] = useState(false);
  const load = useCallback(
    () =>
      apiRequest<CalendarSnapshot>(
        api,
        `/fx-liquidity/aud-kangaroo-calendar?${new URLSearchParams(query)}`,
      )
        .then((snapshot) => {
          setData(snapshot);
          setError('');
        })
        .catch((reason: Error) => setError(reason.message)),
    [api, query],
  );
  useEffect(() => {
    void load();
  }, [load]);
  const upload = async (file: File) => {
    try {
      const result = await apiRequest<{
        imported: number;
        skipped: number;
        total: number;
      }>(api, '/fx-liquidity/aud-kangaroo-calendar/deals', {
        csv: await file.text(),
        filename: file.name,
        replace,
      });
      setNotice(
        `已匯入 ${result.imported} 筆（略過非 AUD／澳洲發行人 ${result.skipped} 筆），資料庫共 ${result.total} 筆。`,
      );
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    }
  };
  const rows = data
    ? ([
        ['Kangaroo ＋ Z 訊號', data.strategy],
        ['對照組：僅 Z 訊號', data.control],
      ] as const)
    : [];

  return (
    <div className="space-y-5">
      <Panel title="Kangaroo 事件 · AUD 1W／1M Calendar Spread 回測">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>
            監控訊號：NIM &lt;GO&gt; 出現 A$1.5B 以上 Kangaroo
            定價，且定價日到交割日之間 AUD 1W 隱含利率 Z-Score 跌破 −1.5σ，建立
            Long Calendar Spread（Buy/Sell 1W vs. Sell/Buy 1M）。
          </li>
          <li>
            平倉：Z-Score 收斂到 ±0.2σ 內即平倉；否則最晚持有到交割日後 2
            個營業日，且在 1W 腿到期前（進場後 6
            個日曆日內）平倉。同一時間只持有一組部位。
          </li>
          <li>
            部位等同於從 1W 到 1M 的遠期 AUD 放款：1W 隱含利率相對 1M
            回升時獲利。以平倉日的 1W／1M
            遠期點線性插值剩餘天期重新評價，損益單位為每 1 AUD 的
            pips，另換算名目本金的 USD。
          </li>
          <li>
            1W 隱含利率 ＝ Bloomberg AUD1W 遠期點、AUD spot 與 USD 1W SOFR
            OIS（USOSFR1Z）；Z 以進場日前 N
            個營業日計算，不含當日。對照組套用相同進出場規則但不要求 Kangaroo
            定價，用來檢驗事件條件是否有額外效果。
          </li>
        </ul>
        <p className="mt-2 text-xs text-slate-400">
          此為交易台自訂策略規則，不是研究報告原文。
        </p>
      </Panel>

      <Panel title="Kangaroo 交易資料（NIM 匯出）">
        <p className="text-sm text-slate-700">
          {data
            ? data.deals.total
              ? `共 ${data.deals.total} 筆（${data.deals.first}～${data.deals.last}），符合規模門檻 ${data.deals.qualifying} 筆。`
              : '尚未匯入 Kangaroo 交易，回測只顯示對照組。'
            : '讀取中…'}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Bloomberg API 無法查詢 NIM。請在 NIM &lt;GO&gt;（或 BSRCH）篩選 AUD
          計價、非澳洲發行人 的交易並匯出 Excel，另存為 CSV
          後上傳。需要欄位：定價日（Pricing Date）、發行人（Issuer）、
          金額（Amount／Size），建議包含交割日（Settle
          Date）、幣別與國家。金額可為 1.5B、1,500MM 或元。
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <input
            type="file"
            accept=".csv,text/csv"
            aria-label="上傳 Kangaroo 交易 CSV"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
              event.target.value = '';
            }}
          />
          <label className="flex items-center gap-1 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={replace}
              onChange={(event) => setReplace(event.target.checked)}
            />
            取代既有資料
          </label>
        </div>
        {notice && <p className="mt-2 text-xs text-emerald-700">{notice}</p>}
        {error && <p className="mt-2 text-xs text-amber-700">{error}</p>}
        {data && data.deals.largest.length > 0 && (
          <table className="mt-3 w-full text-left text-xs">
            <thead className="text-slate-500">
              <tr>
                <th className="py-1 font-medium">定價日</th>
                <th className="font-medium">發行人</th>
                <th className="text-right font-medium">A$ mn</th>
              </tr>
            </thead>
            <tbody>
              {data.deals.largest.map((deal) => (
                <tr
                  key={`${deal.pricing_date}${deal.issuer}`}
                  className="border-t"
                >
                  <td className="py-1">{deal.pricing_date}</td>
                  <td>{deal.issuer}</td>
                  <td className="text-right">
                    {deal.amount_aud_mn.toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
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
          {FIELDS.map(([key, label]) => (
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
          <label className="text-xs text-slate-500">
            Z 基準
            <select
              className={`${input} mt-1`}
              value={form.z_mode}
              onChange={(event) =>
                setForm({ ...form, z_mode: event.target.value })
              }
            >
              <option value="rate">1W 隱含利率</option>
              <option value="spread">1W 隱含利率 − AONIA 1W OIS</option>
              <option value="calendar">1W − 1M 隱含利率（部位曲線段）</option>
            </select>
          </label>
          <button type="submit" className={`${button} self-end`}>
            重新回測
          </button>
        </form>
        {data && (
          <p className="mt-2 text-xs text-slate-500">
            行情 {data.series.first}～{data.series.last}；最新 1W 隱含利率{' '}
            {fmt(data.series.latest_implied_pct, 3)}%，Z{' '}
            {fmt(data.series.latest_z)}。
          </p>
        )}
      </Panel>

      {data && (
        <Panel title="回測結果">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">組別</th>
                  <th className="font-medium">交易</th>
                  <th className="font-medium">勝率</th>
                  <th className="font-medium">成本前 pips</th>
                  <th className="font-medium">淨 pips</th>
                  <th className="font-medium">平均</th>
                  <th className="font-medium">t 值</th>
                  <th className="font-medium">最大回撤</th>
                  <th className="font-medium">名目損益</th>
                  <th className="font-medium">平均持有</th>
                  <th className="text-left font-medium">平倉原因</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([label, result]) => (
                  <tr key={label} className="border-t">
                    <td className="py-1.5 text-left">{label}</td>
                    <td>{result.metrics.trades}</td>
                    <td>{pct(result.metrics.hit_rate)}</td>
                    <td>{fmt(result.metrics.total_gross_pips)}</td>
                    <td>{fmt(result.metrics.total_pips)}</td>
                    <td>{fmt(result.metrics.avg_pips, 3)}</td>
                    <td>{fmt(result.metrics.t_stat)}</td>
                    <td>{fmt(result.metrics.max_drawdown_pips)}</td>
                    <td>{usd(result.metrics.total_usd)}</td>
                    <td>{fmt(result.metrics.avg_hold_bd, 1)} 日</td>
                    <td className="text-left">
                      {reasonSummary(result.metrics.reasons)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Kangaroo 事件 {data.strategy.events} 筆：未觸發 Z{' '}
            {data.strategy.skipped.no_trigger}、持倉中略過{' '}
            {data.strategy.skipped.in_position}、無行情{' '}
            {data.strategy.skipped.no_data}
            。損益未含資金成本差與保證金，名目損益以 A$
            {data.params.notional_aud_mn}mn 計。
          </p>
        </Panel>
      )}

      {data && data.strategy.trades.length > 0 && (
        <Panel title="交易明細">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">定價日</th>
                  <th className="text-left font-medium">發行人</th>
                  <th className="font-medium">A$ mn</th>
                  <th className="font-medium">進場（Z）</th>
                  <th className="font-medium">出場（Z）</th>
                  <th className="font-medium">持有</th>
                  <th className="font-medium">原因</th>
                  <th className="font-medium">淨 pips</th>
                  <th className="font-medium">名目損益</th>
                </tr>
              </thead>
              <tbody>
                {data.strategy.trades.map((trade) => (
                  <tr
                    key={`${trade.pricing_date}${trade.issuer}`}
                    className="border-t"
                  >
                    <td className="py-1.5 text-left">{trade.pricing_date}</td>
                    <td className="text-left">{trade.issuer}</td>
                    <td>{trade.amount_aud_mn?.toLocaleString() ?? '—'}</td>
                    <td>
                      {trade.entry_date}（{fmt(trade.entry_z)}）
                    </td>
                    <td>
                      {trade.exit_date}（{fmt(trade.exit_z)}）
                    </td>
                    <td>{trade.held_bd} 日</td>
                    <td>{trade.reason}</td>
                    <td>{fmt(trade.pnl_pips, 3)}</td>
                    <td>{usd(trade.pnl_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
