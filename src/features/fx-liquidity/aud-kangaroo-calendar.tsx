// AUD/USD 1W vs 1M calendar spread backtest that replicates FX Swap_AUD
// strategy 1 (backend/market/aud_kangaroo_calendar.py), with an optional
// Kangaroo deal filter. The rule is the desk's own, not the research report.
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '@/shared/api-client';
import { button, input, Panel } from '@/shared/workspace-helpers';

type Metrics = {
  trades: number;
  long: number;
  short: number;
  win_rate: number | null;
  total_pnl: number;
  max_drawdown: number;
  profit_factor: number | null;
  avg_hold: number | null;
  sharpe: number | null;
  ann_return_on_margin_pct: number | null;
  reasons: Record<string, number>;
};
type Trade = {
  entry_date: string;
  exit_date: string;
  direction: 'LONG' | 'SHORT';
  entry_z: number;
  exit_z: number | null;
  entry_spread: number;
  exit_spread: number;
  hold_days: number;
  net_bps: number;
  pnl_aud: number;
  exit_reason: string;
};
type Result = {
  rows: number;
  first: string | null;
  last: string | null;
  latest_spread: number | null;
  latest_z: number | null;
  qualifying_deals: number;
  window_days: number | null;
  metrics: Metrics;
  trades: Trade[];
};
export type CalendarSnapshot = {
  params: Record<string, number | string>;
  result: Result;
  kangaroo: Result;
  deals: {
    total: number;
    qualifying: number;
    first: string | null;
    last: string | null;
    largest: { pricing_date: string; issuer: string; amount_aud_mn: number }[];
    from_bloomberg: number;
    from_csv: number;
    by_year: Record<string, { deals: number; qualifying: number }>;
    capture: {
      running?: boolean;
      finished_at?: string;
      error?: string;
    };
  };
};

const FIELDS = [
  ['start', '起日'],
  ['end', '迄日（空白＝最新）'],
  ['z_window', 'Z 視窗（列）'],
  ['z_entry', '進場 |Z|'],
  ['z_exit', '回歸平倉 Z'],
  ['z_stop', '停損 |Z|'],
  ['max_hold', '最長持有（列）'],
  ['cost_bp', '每筆成本（bp）'],
  ['notional_aud_mn', '名目本金（A$ mn）'],
  ['min_size_bn', 'Kangaroo 最低規模（A$ bn）'],
  ['default_settle_bd', '缺交割日時 T+（營業日）'],
] as const;
type FieldKey = (typeof FIELDS)[number][0] | 'sides' | 'deal_source';
const DEFAULT_FORM: Record<FieldKey, string> = {
  start: '2024-01-01',
  end: '',
  z_window: '20',
  z_entry: '1.5',
  z_exit: '0.2',
  z_stop: '3',
  max_hold: '6',
  cost_bp: '0.8',
  notional_aud_mn: '20',
  min_size_bn: '1.5',
  default_settle_bd: '3',
  sides: 'both',
  deal_source: 'all',
};

const fmt = (value: number | null | undefined, digits = 2) =>
  value == null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
const aud = (value: number) =>
  `${value < 0 ? '−' : '+'}A$${Math.abs(Math.round(value)).toLocaleString('en-US')}`;

export function reasonSummary(reasons: Record<string, number>) {
  const entries = Object.entries(reasons);
  return entries.length
    ? entries.map(([reason, count]) => `${reason} ${count}`).join('、')
    : '—';
}

export function AudKangarooCalendar({ api }: { api: string }) {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [query, setQuery] = useState(DEFAULT_FORM);
  const [data, setData] = useState<CalendarSnapshot | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [replace, setReplace] = useState(false);
  const [view, setView] = useState<'result' | 'kangaroo'>('result');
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
  const running = Boolean(data?.deals.capture?.running);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(timer);
  }, [running, load]);
  const capture = () =>
    apiRequest(api, '/fx-liquidity/aud-kangaroo-calendar/refresh-deals', {
      confirm: true,
    })
      .then(() => load())
      .catch((reason: Error) => setError(reason.message));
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
        ['result', '原版規則（FX Swap_AUD 策略一）', data.result],
        ['kangaroo', '加 Kangaroo 定價窗條件', data.kangaroo],
      ] as const)
    : [];
  const selected = data?.[view];

  return (
    <div className="space-y-5">
      <Panel title="1W／1M 日曆價差均值回歸 · 複製 FX Swap_AUD 策略一">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>
            價差 ＝ 1W 隱含利率 − 1M 隱含利率（bp）。隱含利率沿用 FX Swap_AUD
            的公式：((F/S) × (1 + SOFR 隔夜 × d/360) − 1) × 365/d，F ＝ S ＋
            遠期點/10000，1W 與 1M 都用 SOFR 隔夜，d ＝ 7 與 30。
          </li>
          <li>
            Z ＝ 最近 20
            列（含當日）的價差標準分數，樣本標準差；每個平日一列，假日沿用前值。
          </li>
          <li>
            收盤 Z ≤ −1.5 做 LONG、Z ≥ +1.5 做 SHORT，一次一組；之後依序檢查：Z
            越過 ∓3 停損（STOP），回到
            −0.2（LONG）／+0.2（SHORT）以內平倉（REVERT），持有滿 6
            列平倉（TIME），資料最後一天強制平倉。
          </li>
          <li>
            淨 bp ＝ 方向 × 價差變動 − 0.8 bp；損益 A$ ＝ 淨 bp × 0.0001 ×
            名目本金（A$20M）× 7/365。Sharpe ＝ 每筆損益平均 ÷ 母體標準差 ×
            √(252 ÷ 平均持有列數)；保證金報酬以本金 10% 計。
          </li>
          <li>
            「加 Kangaroo 定價窗條件」只在 A$1.5B 以上 Kangaroo
            的定價日到交割日之間允許進場，對應 FX Swap_AUD 執行手冊的 NIM
            監控訊號；原版回測本身不含此條件。
          </li>
        </ul>
        <p className="mt-2 text-xs text-slate-500">
          在原資料夾的 aud_historical_data.csv 上執行，55
          筆交易的日期、方向、出場原因與損益與 trades_strategy1.csv
          完全相同（./run.sh data:kangaroo-cal compare &quot;FX SWAP/FX
          Swap_AUD&quot;）。注意：AUD/USD 以 AUD 為基準貨幣，真正的 AUD
          隱含利率應使用 S/F；此公式的價差方向與實際 AUD 資金價差相反，因此 LONG
          實際上是在 AUD 1W 資金相對 1M 變貴時進場、賭它回落，與標籤「Buy/Sell
          1W vs. Sell/Buy 1M」的方向相反。雙向策略的總損益不受影響。
        </p>
        <p className="mt-1 text-xs text-slate-400">
          此為交易台自訂策略規則，不是研究報告原文。
        </p>
      </Panel>

      <Panel title="回測參數">
        <form
          className="grid grid-cols-2 gap-3 sm:grid-cols-4"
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
                value={form[key]}
                onChange={(event) =>
                  setForm({ ...form, [key]: event.target.value })
                }
              />
            </label>
          ))}
          <label className="text-xs text-slate-500">
            方向
            <select
              className={`${input} mt-1`}
              value={form.sides}
              onChange={(event) =>
                setForm({ ...form, sides: event.target.value })
              }
            >
              <option value="both">雙向（原版）</option>
              <option value="long">只做 LONG</option>
              <option value="short">只做 SHORT</option>
            </select>
          </label>
          <label className="text-xs text-slate-500">
            Kangaroo 交易來源
            <select
              className={`${input} mt-1`}
              value={form.deal_source}
              onChange={(event) =>
                setForm({ ...form, deal_source: event.target.value })
              }
            >
              <option value="all">全部</option>
              <option value="bloomberg">Bloomberg（IS_KANGAROO）</option>
              <option value="csv">CSV 匯入</option>
            </select>
          </label>
          <div className="flex items-end gap-2">
            <button type="submit" className={button}>
              重新回測
            </button>
            <button
              type="button"
              className={button}
              onClick={() => {
                setForm(DEFAULT_FORM);
                setQuery(DEFAULT_FORM);
              }}
            >
              還原原版參數
            </button>
          </div>
        </form>
        {error && <p className="mt-2 text-xs text-amber-700">{error}</p>}
        {data && (
          <p className="mt-2 text-xs text-slate-500">
            行情 {data.result.first}～{data.result.last}（{data.result.rows}{' '}
            列）；最新價差 {fmt(data.result.latest_spread)} bp，Z{' '}
            {fmt(data.result.latest_z)}。
          </p>
        )}
      </Panel>

      {data && (
        <Panel title="回測結果">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">組別</th>
                  <th className="font-medium">交易（L／S）</th>
                  <th className="font-medium">勝率</th>
                  <th className="font-medium">累積損益</th>
                  <th className="font-medium">最大回撤</th>
                  <th className="font-medium">獲利因子</th>
                  <th className="font-medium">平均持有</th>
                  <th className="font-medium">Sharpe</th>
                  <th className="font-medium">保證金年化</th>
                  <th className="text-left font-medium">出場原因</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([key, label, result]) => (
                  <tr
                    key={key}
                    className={`cursor-pointer border-t ${view === key ? 'bg-slate-50' : ''}`}
                    onClick={() => setView(key)}
                  >
                    <td className="py-1.5 text-left">{label}</td>
                    <td>
                      {result.metrics.trades}（{result.metrics.long}／
                      {result.metrics.short}）
                    </td>
                    <td>{fmt(result.metrics.win_rate, 1)}%</td>
                    <td>{aud(result.metrics.total_pnl)}</td>
                    <td>
                      A$
                      {Math.round(result.metrics.max_drawdown).toLocaleString()}
                    </td>
                    <td>{fmt(result.metrics.profit_factor)}</td>
                    <td>{fmt(result.metrics.avg_hold, 1)} 列</td>
                    <td>{fmt(result.metrics.sharpe)}</td>
                    <td>{fmt(result.metrics.ann_return_on_margin_pct)}%</td>
                    <td className="text-left">
                      {reasonSummary(result.metrics.reasons)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Kangaroo 條件：符合規模 {data.kangaroo.qualifying_deals}{' '}
            筆交易，可進場日 {data.kangaroo.window_days ?? 0}{' '}
            列。點選列切換下方交易明細。
          </p>
        </Panel>
      )}

      {selected && selected.trades.length > 0 && (
        <Panel
          title={`交易明細：${view === 'result' ? '原版規則' : '加 Kangaroo 條件'}`}
        >
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">進場</th>
                  <th className="text-left font-medium">出場</th>
                  <th className="font-medium">方向</th>
                  <th className="font-medium">進場 Z</th>
                  <th className="font-medium">出場 Z</th>
                  <th className="font-medium">價差 bp</th>
                  <th className="font-medium">持有</th>
                  <th className="font-medium">淨 bp</th>
                  <th className="font-medium">損益</th>
                  <th className="font-medium">原因</th>
                </tr>
              </thead>
              <tbody>
                {selected.trades.map((trade) => (
                  <tr key={trade.entry_date} className="border-t">
                    <td className="py-1.5 text-left">{trade.entry_date}</td>
                    <td className="text-left">{trade.exit_date}</td>
                    <td>{trade.direction}</td>
                    <td>{fmt(trade.entry_z)}</td>
                    <td>{fmt(trade.exit_z)}</td>
                    <td>
                      {fmt(trade.entry_spread, 1)} → {fmt(trade.exit_spread, 1)}
                    </td>
                    <td>{trade.hold_days} 列</td>
                    <td>{fmt(trade.net_bps)}</td>
                    <td>{aud(trade.pnl_aud)}</td>
                    <td>{trade.exit_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      <Panel title="Kangaroo 交易資料">
        <p className="text-sm text-slate-700">
          {data
            ? data.deals.total
              ? `共 ${data.deals.total} 筆（${data.deals.first}～${data.deals.last}），符合規模門檻 ${data.deals.qualifying} 筆。`
              : '尚無 Kangaroo 交易，Kangaroo 條件組不會有交易。'
            : '讀取中…'}
        </p>
        {data && (
          <p className="mt-1 text-xs text-slate-500">
            來源：Bloomberg {data.deals.from_bloomberg} 筆、CSV 匯入{' '}
            {data.deals.from_csv} 筆
            {data.deals.capture?.finished_at
              ? `；上次擷取 ${data.deals.capture.finished_at}`
              : ''}
            {data.deals.capture?.error
              ? `；擷取失敗：${data.deals.capture.error}`
              : ''}
          </p>
        )}
        <p className="mt-2 text-xs text-slate-500">
          NIM &lt;GO&gt; 畫面沒有 Bloomberg API 可直接查詢，因此改用相同的
          Kangaroo 分類欄位：取 Bloomberg AusBond Composite（固定利率）與 Credit
          FRN 指數成分債，篩選 IS_KANGAROO = Y 且以 AUD 計價者，以 ANNOUNCE_DT
          為定價日、FIRST_SETTLE_DT 為交割日、AMT_ISSUED
          為規模。限制：只涵蓋目前仍在指數內的債券（已到期的較早交易會缺漏），且
          AMT_ISSUED 含之後的增發（tap），增發日期無法取得。
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <button
            type="button"
            className={button}
            disabled={running}
            onClick={() => void capture()}
          >
            {running ? '擷取中…' : '從 Bloomberg 擷取 Kangaroo 交易'}
          </button>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          也可上傳 NIM／BSRCH 匯出另存的
          CSV（需定價日、發行人、金額，建議含交割日、幣別與國家；金額可為
          1.5B、1,500MM 或元）。
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-sm">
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
        {data && Object.keys(data.deals.by_year).length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-right text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">年度</th>
                  {Object.keys(data.deals.by_year).map((year) => (
                    <th key={year} className="font-medium">
                      {year}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr className="border-t">
                  <td className="py-1 text-left">交易數</td>
                  {Object.entries(data.deals.by_year).map(([year, count]) => (
                    <td key={year}>{count.deals}</td>
                  ))}
                </tr>
                <tr className="border-t">
                  <td className="py-1 text-left">達規模門檻</td>
                  {Object.entries(data.deals.by_year).map(([year, count]) => (
                    <td key={year}>{count.qualifying}</td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
