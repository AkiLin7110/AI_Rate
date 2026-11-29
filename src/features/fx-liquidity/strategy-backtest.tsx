import { useEffect, useId, useMemo, useState, type ReactNode } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import { apiRequest, errorMessage } from '@/shared/api-client';
import { button, input, Missing, Panel } from '@/shared/workspace-helpers';
import {
  CumulativeProfitChart,
  ProfitBarChart,
} from './strategy-backtest-charts';
import {
  DEFAULT_SELECTION,
  downloadCsv,
  money,
  percent,
  pnlTone,
  selectionKey,
  tradeStatus,
  type ReadyStrategySnapshot,
  type StrategyDay,
  type StrategyDescriptor,
  type StrategySelection,
  type StrategySnapshot,
} from './strategy-backtest-data';

function Metric({
  label,
  value,
  note,
  tone = '',
}: {
  label: string;
  value: string;
  note: string;
  tone?: string;
}) {
  return (
    <article aria-label={label} className="fx-backtest-metric">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p
        className={`mt-2 font-mono text-xl font-semibold tracking-tight tabular-nums ${tone}`}
      >
        {value}
      </p>
      <p className="mt-2 text-xs leading-5 text-muted-foreground">{note}</p>
    </article>
  );
}

function RangeLabel({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-xs text-muted-foreground">
      {label}
      {children}
    </label>
  );
}

function SelectedLogic({
  data,
  strategy,
}: {
  data: ReadyStrategySnapshot;
  strategy: StrategyDescriptor;
}) {
  const { assumptions: a, period: p, selection: s } = data;
  return (
    <div className="grid min-w-0 gap-4 xl:grid-cols-2">
      <Panel title="進出場訊號及邏輯">
        <p className="text-sm leading-6">
          <strong>進場：</strong>1W合約Near／Far首次進入「{strategy.event_label}
          」的共同銀行營業日收盤。日曆先決定訊號，再按共同報價快照假設成交。
        </p>
        <div className="fx-backtest-flow mt-3 space-y-2 rounded-lg border p-3">
          {strategy.legs.map((leg) => (
            <div key={leg.pair} className="text-sm leading-6">
              <strong className="mr-2">{leg.pair}</strong>
              {leg.direction == null ? (
                '訓練方向尚未建立'
              ) : (
                <>
                  <span>
                    近端收{leg.near_receive}、付{leg.near_pay}
                  </span>
                  <span className="mx-2 text-muted-foreground">→</span>
                  <span>
                    遠端收{leg.far_receive}、付{leg.far_pay}
                  </span>
                </>
              )}
            </div>
          ))}
        </div>
        <p className="mt-3 text-sm leading-6">
          <strong>出場：</strong>進場後第{s.horizon}
          個共同銀行營業日。若原Far早於預定退出日，先用新1W的Near接上舊Far；不將到期合約繼續當未到期部位。
        </p>
        <p className="mt-2 text-xs leading-6 text-muted-foreground">
          {strategy.role === 'post_selection_exploratory_RV'
            ? '方向依2020–2023係數符號固定；等美元名目額配對，並非DV01中性。候選本身曾使用後段資料挑選，仍屬事後選樣探索。'
            : '固定買本幣近端／賣本幣遠端，作為單幣參考規則，沒有因本次損益再調整方向。'}{' '}
          目前未加入z-score門檻、停損停利或動態避險。
        </p>
      </Panel>
      <Panel title="損益計算與回測期間">
        <ol className="space-y-2 text-sm leading-6">
          <li>
            ① Near後建立兩幣融資／投資現金帳，按實際日曆天數以OIS代理計息。
          </li>
          <li>
            ②
            每日重估原合約剩餘Near／Far現金流；遠匯依目標日期插值，USD/SGD反向換算後統一USD。
          </li>
          <li>
            ③
            按bid／ask作假設清算。入場、續作及退出的points價差只計一次；累計損益包含期末未平倉MTM。
          </li>
        </ol>
        <p className="fx-backtest-formula my-3 rounded-lg border p-3 font-mono text-xs leading-6">
          每日損益＝當日NAV−上一日NAV
          <br />
          月損益＝月底NAV−上月底NAV
          <br />
          累計損益＝NAV−初始研究資本
        </p>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-xs leading-5">
          <dt className="text-muted-foreground">方向訓練</dt>
          <dd>
            {p.training_start} 至 {p.training_end}
          </dd>
          <dt className="text-muted-foreground">模擬設定</dt>
          <dd>
            {p.requested_start} 至 {p.requested_end}
          </dd>
          <dt className="text-muted-foreground">實際估值日</dt>
          <dd>
            {p.first ?? '—'} 至 {p.last ?? '—'}
          </dd>
          <dt className="text-muted-foreground">本金／資本</dt>
          <dd>
            每腿USD {money(a.notional_usd_per_leg, 0)}；每情境研究資本USD{' '}
            {money(a.initial_research_capital_usd, 0)}
          </dd>
        </dl>
        <details className="mt-3 text-xs leading-6 text-muted-foreground">
          <summary aria-label="模型假設與研究限制" className="cursor-pointer">
            模型與費用口徑
          </summary>
          <p>
            ON／TN缺口採OIS/CIP短端模型。短OIS為零息／融資代理，同日缺1W時用1M／3M，SGD使用SORA
            1M。只估swap
            points價差，spot額外價差、其他費用與內部資本計價排除。融資與roll現金流已進入毛損益；VM利息及同基準融資假設抵銷，未另建IM容量帳。實際CSA與成交、因果及乾淨樣本外績效尚未核實。
          </p>
        </details>
      </Panel>
    </div>
  );
}

type DetailKind = 'daily' | 'monthly' | 'trades';
function DetailTable({
  data,
  daily,
  range,
}: {
  data: ReadyStrategySnapshot;
  daily: StrategyDay[];
  range: string;
}) {
  const [kind, setKind] = useState<DetailKind>('daily');
  const detailId = useId();
  const [pagination, setPagination] = useState({ key: '', index: 0 });
  const key = `${kind}:${range}`;
  const count =
    kind === 'daily'
      ? daily.length
      : kind === 'monthly'
        ? data.detail.monthly.length
        : data.detail.trades.length;
  const pages = Math.max(1, Math.ceil(count / 15));
  const page =
    pagination.key === key ? Math.min(pagination.index, pages - 1) : 0;
  const start = page * 15;
  const title =
    kind === 'daily'
      ? '每日損益'
      : kind === 'monthly'
        ? '每月損益'
        : '逐筆交易';
  const exportData = () => {
    let headers: string[], rows: unknown[][];
    if (kind === 'daily') {
      headers = [
        'day',
        'daily_pnl_usd',
        'cumulative_net_pnl_usd',
        'net_nav_usd',
        'drawdown_pct',
        'active_trades',
      ];
      rows = daily.map((r) => [
        r.day,
        r.daily_pnl_usd,
        r.cumulative_net_pnl_usd,
        r.net_nav_usd,
        r.drawdown_pct,
        r.active_trades,
      ]);
    } else if (kind === 'monthly') {
      headers = [
        'month',
        'net_pnl_usd',
        'gross_pnl_usd',
        'ending_net_nav_usd',
        'entries',
        'closed',
        'complete',
      ];
      rows = data.detail.monthly.map((r) => [
        r.month,
        r.net_pnl_usd,
        r.gross_pnl_usd,
        r.ending_net_nav_usd,
        r.entries,
        r.closed,
        r.complete,
      ]);
    } else {
      headers = [
        'trade_id',
        'entry',
        'planned_exit',
        'realized_exit',
        'status',
        'gross_pnl_usd',
        'net_pnl_usd',
        'last_mark_usd',
        'spread_drag_usd',
        'rolls',
      ];
      rows = data.detail.trades.map((r) => [
        r.trade_id,
        r.entry,
        r.planned_exit,
        r.realized_exit,
        r.status,
        r.gross_pnl_usd,
        r.net_pnl_usd,
        r.last_mark_usd,
        r.spread_drag_usd,
        r.rolls,
      ]);
    }
    downloadCsv(
      `${data.selection.strategy}-h${data.selection.horizon}-${kind}.csv`,
      headers,
      rows,
    );
  };
  const tradeRows = [...data.detail.trades].reverse().slice(start, start + 15);
  return (
    <Panel title="損益與交易明細">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="回測明細類型"
          className="flex flex-wrap gap-1"
        >
          {(
            [
              ['daily', '每日損益'],
              ['monthly', '每月損益'],
              ['trades', '逐筆交易'],
            ] as const
          ).map(([id, name]) => (
            <button
              className={`${button} ${kind === id ? 'fx-backtest-selected' : ''}`}
              type="button"
              role="tab"
              aria-selected={kind === id}
              aria-controls={`${detailId}-panel`}
              id={`${detailId}-${id}`}
              tabIndex={kind === id ? 0 : -1}
              key={id}
              onClick={() => setKind(id)}
              onKeyDown={(event) => {
                const kinds: DetailKind[] = ['daily', 'monthly', 'trades'];
                const index = kinds.indexOf(id);
                const next =
                  event.key === 'ArrowRight'
                    ? (index + 1) % 3
                    : event.key === 'ArrowLeft'
                      ? (index + 2) % 3
                      : event.key === 'Home'
                        ? 0
                        : event.key === 'End'
                          ? 2
                          : null;
                if (next == null) return;
                event.preventDefault();
                setKind(kinds[next]);
                const tabs =
                  event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>(
                    '[role="tab"]',
                  );
                tabs?.[next]?.focus();
              }}
            >
              {name}
            </button>
          ))}
        </div>
        <button
          type="button"
          className={`${button} inline-flex items-center gap-2`}
          onClick={exportData}
          aria-label={`下載${title} CSV`}
        >
          <Download size={14} />
          下載CSV
        </button>
      </div>
      <p className="mb-3 text-xs text-muted-foreground">
        由近到遠。每日範圍篩選只影響每日圖表及明細；上方績效、每月圖與交易次數仍為全期。
      </p>
      <div
        className="fx-backtest-table-wrap"
        role="tabpanel"
        id={`${detailId}-panel`}
        aria-labelledby={`${detailId}-${kind}`}
        tabIndex={0}
      >
        <table className="fx-backtest-table">
          <thead>
            <tr>
              {(kind === 'daily'
                ? [
                    '日期',
                    '每日淨損益 USD',
                    '累計淨損益 USD',
                    'NAV USD',
                    '未退出策略筆數',
                  ]
                : kind === 'monthly'
                  ? [
                      '月份',
                      '月淨損益 USD',
                      '月毛損益 USD',
                      '月底NAV USD',
                      '進場／已平倉',
                      '估值狀態',
                    ]
                  : [
                      '進場',
                      '退出／預定退出',
                      '狀態',
                      '毛損益 USD',
                      '淨損益／期末MTM USD',
                      '價差影響 USD',
                      '續作合約數',
                      '合約日期及現金流',
                    ]
              ).map((name) => (
                <th key={name}>{name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {kind === 'daily' &&
              [...daily]
                .reverse()
                .slice(start, start + 15)
                .map((r) => (
                  <tr key={r.day}>
                    <td>{r.day}</td>
                    <td className={pnlTone(r.daily_pnl_usd)}>
                      {money(r.daily_pnl_usd)}
                    </td>
                    <td>{money(r.cumulative_net_pnl_usd)}</td>
                    <td>{money(r.net_nav_usd)}</td>
                    <td>{r.active_trades}</td>
                  </tr>
                ))}
            {kind === 'monthly' &&
              [...data.detail.monthly]
                .reverse()
                .slice(start, start + 15)
                .map((r) => (
                  <tr key={r.month}>
                    <td>{r.month}</td>
                    <td className={pnlTone(r.net_pnl_usd)}>
                      {money(r.net_pnl_usd)}
                    </td>
                    <td>{money(r.gross_pnl_usd)}</td>
                    <td>{money(r.ending_net_nav_usd)}</td>
                    <td>
                      {r.entries}／{r.closed}
                    </td>
                    <td>{r.complete ? '完整' : '缺估值'}</td>
                  </tr>
                ))}
            {kind === 'trades' &&
              tradeRows.map((r) => (
                <tr key={r.trade_id}>
                  <td>{r.entry}</td>
                  <td>{r.realized_exit || r.planned_exit}</td>
                  <td>{tradeStatus(r.status)}</td>
                  <td>{money(r.gross_pnl_usd)}</td>
                  <td className={pnlTone(r.net_pnl_usd ?? r.last_mark_usd)}>
                    {money(r.net_pnl_usd ?? r.last_mark_usd)}
                  </td>
                  <td>{money(r.spread_drag_usd)}</td>
                  <td>{r.rolls}</td>
                  <td>
                    <details>
                      <summary
                        aria-label={`查看 ${r.trade_id} 合約`}
                        className="cursor-pointer"
                      >
                        查看{r.contracts.length}份合約
                      </summary>
                      <div className="mt-2 min-w-64 space-y-3 text-xs leading-5">
                        {r.contracts.map((c, i) => (
                          <div key={`${c.pair}:${c.day}:${i}`}>
                            <strong>
                              {c.pair} · {c.is_roll ? '續作' : '原合約'}
                            </strong>
                            <p>
                              訂約{c.day}；Near {c.near} → Far {c.far}
                            </p>
                            <p>
                              Near：{money(c.near_base)} {c.pair.split('/')[0]}{' '}
                              ／ {money(c.near_quote)} {c.pair.split('/')[1]}
                            </p>
                            <p>
                              Far：{money(c.far_base)} {c.pair.split('/')[0]} ／{' '}
                              {money(c.far_quote)} {c.pair.split('/')[1]}
                            </p>
                          </div>
                        ))}
                      </div>
                    </details>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
        {count === 0 && (
          <p className="p-4 text-sm text-muted-foreground">
            此範圍沒有明細，未填入假設收益。
          </p>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          共{count}列 · 第{page + 1}／{pages}頁
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            className={button}
            disabled={page === 0}
            onClick={() => setPagination({ key, index: page - 1 })}
          >
            上一頁
          </button>
          <button
            type="button"
            className={button}
            disabled={page + 1 >= pages}
            onClick={() => setPagination({ key, index: page + 1 })}
          >
            下一頁
          </button>
        </div>
      </div>
    </Panel>
  );
}

export function StrategyResults({
  data,
  onStrategy,
}: {
  data: ReadyStrategySnapshot;
  onStrategy: (id: string) => void;
}) {
  const [range, setRange] = useState('last90');
  const strategy = data.strategies.find(
    (r) => r.id === data.selection.strategy,
  )!;
  const summary = data.detail.summary;
  const lastDay = data.detail.daily.at(-1);
  const lastMonth = data.detail.monthly.at(-1);
  const daily = useMemo(
    () =>
      range === 'last90'
        ? data.detail.daily.slice(-90)
        : range === 'all'
          ? data.detail.daily
          : data.detail.daily.filter((r) => r.day.startsWith(range)),
    [data, range],
  );
  const catalog = Object.fromEntries(data.strategies.map((r) => [r.id, r]));
  const comparison = [...data.comparison].sort(
    (a, b) =>
      data.strategies.findIndex((s) => s.id === a.strategy) -
      data.strategies.findIndex((s) => s.id === b.strategy),
  );
  return (
    <div className="space-y-4">
      <div className="fx-backtest-period-strip grid gap-2 rounded-xl border p-3 text-xs leading-5 sm:grid-cols-2">
        <p>
          <span className="text-muted-foreground">方向訓練</span>{' '}
          {data.period.training_start} → {data.period.training_end}
          <br />
          <span className="text-muted-foreground">模擬期間</span>{' '}
          {data.period.requested_start} → {data.period.requested_end}
        </p>
        <p>
          <span className="text-muted-foreground">實際估值</span>{' '}
          {data.period.first ?? '—'} → {data.period.last ?? '—'} ·{' '}
          {data.detail.daily.length}個共同銀行營業日
          <br />
          <span className="text-muted-foreground">本金</span> 每腿USD{' '}
          {money(data.assumptions.notional_usd_per_leg, 0)}
          ；每情境獨立研究資本USD{' '}
          {money(data.assumptions.initial_research_capital_usd, 0)}
        </p>
      </div>
      {!summary.complete_nav && (
        <Missing reason="此情境有未完整估值日，缺值保持空白；Sharpe與完整回撤不以補值推算。" />
      )}
      <section
        aria-label="策略績效指標"
        className="grid min-w-0 grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6"
      >
        <Metric
          label="累計淨損益 USD"
          value={money(summary.total_net_pnl_usd)}
          note="含期末未平倉清算MTM"
          tone={pnlTone(summary.total_net_pnl_usd)}
        />
        <Metric
          label="最新日損益 USD"
          value={money(lastDay?.daily_pnl_usd)}
          note={lastDay?.day ?? '無可用估值日'}
          tone={pnlTone(lastDay?.daily_pnl_usd)}
        />
        <Metric
          label="最新月損益 USD"
          value={money(lastMonth?.net_pnl_usd)}
          note={
            lastMonth
              ? `${lastMonth.month}，截至${lastMonth.last}`
              : '無可用月份'
          }
          tone={pnlTone(lastMonth?.net_pnl_usd)}
        />
        <Metric
          label="MDD 最大回撤"
          value={percent(summary.max_drawdown_pct)}
          note={`高點差USD ${money(data.detail.max_drawdown_usd)}；以研究資本計NAV`}
        />
        <Metric
          label="交易次數"
          value={String(summary.signals - summary.rejected_entries)}
          note={`已平${summary.closed_trades}／未平${summary.open_trades}；拒絕${summary.rejected_entries}／缺口${summary.blocked_after_entry}`}
        />
        <Metric
          label="Sharpe Ratio"
          value={money(summary.daily_nav_sharpe_252, 3)}
          note="每日NAV報酬；252年化、零基準"
        />
      </section>
      <Panel title="累計損益 · USD">
        <p className="mb-2 text-xs text-muted-foreground">
          淨損益包含入場／退出及續作價差；毛損益包含兩幣融資代理計息。未平倉部位持續計入MTM。
        </p>
        <CumulativeProfitChart rows={data.detail.daily} />
      </Panel>
      <div className="grid min-w-0 gap-4 xl:grid-cols-2">
        <Panel title="Daily 每日淨損益 · USD">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">
              當日NAV減上一日NAV；包含空倉日。
            </p>
            <label className="text-xs text-muted-foreground">
              每日顯示範圍
              <select
                aria-label="每日顯示範圍"
                className={`${input} mt-1`}
                value={range}
                onChange={(e) => setRange(e.target.value)}
              >
                <option value="last90">最近90個估值日</option>
                <option value="all">全期</option>
                {[...data.detail.monthly].reverse().map((m) => (
                  <option key={m.month} value={m.month}>
                    {m.month}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <ProfitBarChart
            rows={daily.map((r) => ({ label: r.day, value: r.daily_pnl_usd }))}
            label="每日損益圖，美元"
          />
        </Panel>
        <Panel title="Monthly 每月淨損益 · USD">
          <p className="mb-2 text-xs leading-6 text-muted-foreground">
            月底NAV減上月底NAV，跨年連續；包含未平倉估值，並非按平倉月份加總。正值為綠、負值為橘。
          </p>
          <ProfitBarChart
            rows={data.detail.monthly.map((r) => ({
              label: r.month,
              value: r.net_pnl_usd,
            }))}
            label="每月損益圖，美元"
          />
        </Panel>
      </div>
      <SelectedLogic data={data} strategy={strategy} />
      <Panel title="各策略比較 · 相同持有期與成本情境">
        <p className="mb-3 text-xs leading-6 text-muted-foreground">
          各策略獨立使用相同研究資本，銀行日曆可能不同。相對價值每次含兩腿，單幣參考含一腿；不把不同策略NAV加總為投資組合。
        </p>
        <div className="fx-backtest-table-wrap">
          <table className="fx-backtest-table" aria-label="各策略績效比較">
            <thead>
              <tr>
                {[
                  '策略',
                  '累計淨損益 USD',
                  'MDD',
                  '交易次數',
                  '已平／未平',
                  'Sharpe',
                  '每次參考本金 USD',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {comparison.map((r) => (
                <tr
                  key={r.strategy}
                  aria-selected={r.strategy === data.selection.strategy}
                >
                  <th scope="row">
                    <button
                      type="button"
                      className="text-left font-medium underline decoration-dotted underline-offset-4"
                      onClick={() => {
                        onStrategy(r.strategy);
                        document
                          .getElementById('fx-strategy-top')
                          ?.scrollIntoView({
                            behavior: 'smooth',
                            block: 'start',
                          });
                      }}
                      aria-label={`查看${catalog[r.strategy]?.label ?? r.strategy}`}
                    >
                      {catalog[r.strategy]?.label ?? r.strategy}
                    </button>
                  </th>
                  <td className={pnlTone(r.total_net_pnl_usd)}>
                    {money(r.total_net_pnl_usd)}
                  </td>
                  <td>{percent(r.max_drawdown_pct)}</td>
                  <td>{r.signals - r.rejected_entries}</td>
                  <td>
                    {r.closed_trades}／{r.open_trades}
                  </td>
                  <td>{money(r.daily_nav_sharpe_252, 3)}</td>
                  <td>
                    {money(
                      data.assumptions.notional_usd_per_leg *
                        (catalog[r.strategy]?.legs.length ?? 0),
                      0,
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <DetailTable data={data} daily={daily} range={range} />
      <div
        className="rounded-lg border px-4 py-3 text-xs leading-6 text-muted-foreground"
        aria-label="損益對帳與計算口徑"
      >
        <p>
          每日合計USD {money(data.detail.reconciliation.sum_daily_pnl_usd)} ·
          每月合計USD {money(data.detail.reconciliation.sum_monthly_pnl_usd)} ·
          累計USD {money(data.detail.reconciliation.total_net_pnl_usd)}。
        </p>
        <p>
          交易次數按策略進場計，配對兩腿算一筆，續作不另算新策略交易。MDD以研究資本NAV計；Sharpe未扣無風險利率、空置研究資本不計息。期末未平倉保留估值，不使用截止日後價格強行平倉。
        </p>
      </div>
    </div>
  );
}

export function StrategyBacktestDashboard({
  api,
  initialData = null,
}: {
  api: string;
  initialData?: StrategySnapshot | null;
}) {
  const [selection, setSelection] = useState(
    initialData?.selection ?? DEFAULT_SELECTION,
  );
  const [catalog, setCatalog] = useState(initialData?.strategies ?? []);
  const [revision, setRevision] = useState(0);
  const requestKey = `${api}:${selectionKey(selection)}:${revision}`;
  const [response, setResponse] = useState<{
    key: string;
    data: StrategySnapshot | null;
    error: string;
  }>({ key: initialData ? requestKey : '', data: initialData, error: '' });
  const loading = response.key !== requestKey;
  const data = loading ? null : response.data;
  const error = loading ? '' : response.error;
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const query = new URLSearchParams(
      Object.entries(selection).map(([key, value]) => [key, String(value)]),
    );
    void apiRequest<StrategySnapshot>(
      api,
      `/fx-liquidity/strategy-backtests?${query}`,
      undefined,
      'GET',
      { signal: controller.signal, cache: 'no-store' },
    )
      .then((next) => {
        if (active) {
          setResponse({ key: requestKey, data: next, error: '' });
          if (next.strategies.length) setCatalog(next.strategies);
        }
      })
      .catch((reason: unknown) => {
        if (active && !controller.signal.aborted)
          setResponse({
            key: requestKey,
            data: null,
            error: errorMessage(reason),
          });
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [api, selection, requestKey]);
  const ready =
    data?.status === 'ready' &&
    selectionKey(data.selection) === selectionKey(selection)
      ? data
      : null;
  const change = (patch: Partial<StrategySelection>) =>
    setSelection((s) => ({ ...s, ...patch }));
  return (
    <div
      className="fx-monetary-backtest min-w-0 space-y-4"
      id="fx-strategy-top"
    >
      <Panel title="FX Swap 策略回測 Dashboard">
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="fx-backtest-badge">探索性模型</span>
          <span className="text-muted-foreground">
            五幣別參考＋三組相對價值候選 · USD計價
          </span>
          {ready && (
            <span className="text-muted-foreground">
              版本{ready.version} ·{' '}
              {new Intl.DateTimeFormat('zh-TW', {
                timeZone: 'Asia/Taipei',
                dateStyle: 'medium',
                timeStyle: 'short',
              }).format(new Date(ready.created_at_taipei))}{' '}
              台北
            </span>
          )}
        </div>
        <p className="mb-4 text-sm leading-6 text-muted-foreground">
          選擇一套策略，檢視進出場規則、兩幣現金帳及扣價差後的損益。資料為已保存回測，非即時交易訊號。
        </p>
        <div className="grid min-w-0 items-end gap-3 sm:grid-cols-2 xl:grid-cols-[2fr_1fr_1fr_1.25fr_auto]">
          <RangeLabel label="策略">
            <select
              aria-label="回測策略"
              className={input}
              value={selection.strategy}
              onChange={(e) => change({ strategy: e.target.value })}
            >
              {catalog.length ? (
                catalog.map((s) => (
                  <option value={s.id} key={s.id}>
                    {s.label}
                  </option>
                ))
              ) : (
                <option value={selection.strategy}>
                  EUR／AUD · 月底相對價值
                </option>
              )}
            </select>
          </RangeLabel>
          <RangeLabel label="持有期">
            <select
              aria-label="回測持有期"
              className={input}
              value={selection.horizon}
              onChange={(e) => change({ horizon: Number(e.target.value) })}
            >
              {[1, 3, 5, 10].map((n) => (
                <option key={n} value={n}>
                  {n}個共同銀行日
                </option>
              ))}
            </select>
          </RangeLabel>
          <RangeLabel label="買賣價差">
            <select
              aria-label="回測價差倍數"
              className={input}
              value={selection.spread_multiplier}
              onChange={(e) =>
                change({ spread_multiplier: Number(e.target.value) })
              }
            >
              {[1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n}倍價差
                </option>
              ))}
            </select>
          </RangeLabel>
          <RangeLabel label="短端模型敏感度">
            <select
              aria-label="回測短端位移"
              className={input}
              value={selection.stub_shift_bp}
              onChange={(e) =>
                change({ stub_shift_bp: Number(e.target.value) })
              }
            >
              <option value={0}>0 bp · 基準</option>
              <option value={-25}>−25 bp</option>
              <option value={25}>+25 bp</option>
            </select>
          </RangeLabel>
          <button
            type="button"
            className={`${button} inline-flex items-center justify-center gap-2`}
            disabled={loading}
            onClick={() => setRevision((n) => n + 1)}
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            重新讀取結果
          </button>
        </div>
      </Panel>
      {error && (
        <div role="alert">
          <Missing reason={`回測結果讀取失敗：${error}`} />
        </div>
      )}
      {data?.status === 'unavailable' && (
        <output className="block">
          <Missing reason={data.reason} />
        </output>
      )}
      {(loading || (!error && !data)) && (
        <output
          aria-live="polite"
          className="fx-backtest-loading block rounded-xl border p-8 text-center text-sm text-muted-foreground"
        >
          正在讀取此策略的已保存回測…
        </output>
      )}
      {ready && (
        <StrategyResults
          key={selectionKey(selection)}
          data={ready}
          onStrategy={(strategy) => change({ strategy })}
        />
      )}
    </div>
  );
}
