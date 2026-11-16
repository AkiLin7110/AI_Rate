import { useId, useRef, useState, type ReactNode } from 'react';
import { ArrowDownWideNarrow, ArrowUpWideNarrow, Search } from 'lucide-react';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import { signed } from '@/shared/dashboard-helpers';
import type { BacktestResponse, BacktestResult } from './backtest-types';
import {
  deviationDriver,
  directionLabel,
  kindLabel,
  levelLabel,
  basisLabel,
  isPoints,
  pnlLabel,
} from './normal-level-panel';
import {
  resultId,
  resultSortOptions,
  sortResults,
  type ResultOrder,
  type ResultSortKey,
} from './result-order';
import {
  attentionLabel,
  focusOptions,
  matchesFocus,
  scanFlags,
  type ScanFocus,
} from './scan-focus';

type View = 'scan' | 'opportunities' | 'performance';
const cell = 'px-3 py-2 text-left whitespace-nowrap tabular-nums';
const PAGE_SIZE = 10;
const titles = {
  scan: '各商品 Normal Level 與偏離掃描',
  opportunities: '機會觀察清單',
  performance: '商品績效排行',
};

export function ResultsWorkbench({
  data,
  renderDetail,
}: {
  data: BacktestResponse;
  renderDetail: (r: BacktestResult) => ReactNode;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<View>('scan');
  const [query, setQuery] = useState('');
  const [focus, setFocus] = useState<ScanFocus>('all');
  const [page, setPage] = useState(0);
  const [orders, setOrders] = useState<Record<View, ResultOrder>>({
    scan: { key: 'attention', direction: 'desc' },
    opportunities: { key: 'attention', direction: 'desc' },
    performance: { key: 'net_bp', direction: 'desc' },
  });
  const id = useId();
  const detail = useRef<HTMLDetailsElement>(null);
  const results = data.results;
  const candidates = results.filter((r) => r.status === 'ok' && r.signal);
  const base = view === 'opportunities' ? candidates : results;
  const visible = sortResults(
    base.filter(
      (r) =>
        matchesFocus(r, focus) &&
        [
          r.instrument.name,
          r.instrument.country,
          r.instrument.ticker,
          kindLabel(r.instrument),
          ...(r.story?.leads.flatMap((l) => [
            l.report_title,
            l.source_name,
            ...l.factors,
          ]) ?? []),
        ]
          .join(' ')
          .toLocaleLowerCase()
          .includes(query.trim().toLocaleLowerCase()),
    ),
    orders[view],
  );
  const pages = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1);
  const shown = visible.slice(
    currentPage * PAGE_SIZE,
    (currentPage + 1) * PAGE_SIZE,
  );
  // Keep the inspector in the filtered universe; never display a hidden prior selection.
  const active = visible.find((r) => resultId(r) === selected) ?? shown[0];
  const tabs = [
    { id: 'scan' as const, label: '偏離掃描', count: results.length },
    {
      id: 'opportunities' as const,
      label: '機會觀察',
      count: candidates.length,
    },
    { id: 'performance' as const, label: '績效排行', count: results.length },
  ];
  const switchView = (next: View) => {
    setView(next);
    setPage(0);
    setSelected(null);
  };
  const order = orders[view];
  const valid = results.filter((r) => r.status === 'ok').length;
  const missingNormalCount = results.filter((r) => !r.normal).length;
  const openDetail = () => {
    if (detail.current) {
      detail.current.open = true;
      detail.current.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
  };
  return (
    <div className="space-y-4">
      <div className="rounded-2xl border bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold">
            本次結果 ·{' '}
            {data.parameters.strategy === 'momentum'
              ? data.results.length > 0 &&
                data.results.every((r) => isPoints(r.instrument))
                ? '遠期點動能'
                : '利率動能'
              : data.results.length > 0 &&
                  data.results.every((r) => isPoints(r.instrument))
                ? '遠期點均值回歸'
                : '利率均值回歸'}
          </p>
          <p className="text-xs text-muted-foreground">
            {data.parameters.start_date} 至 {data.parameters.end_date}
          </p>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          {valid} 個商品可回測 · {candidates.length} 個最近行情觸發訊號 ·{' '}
          {results.length - valid} 個資料不足
        </p>
        <div
          className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-4"
          aria-label="市場重點摘要"
        >
          {(
            [
              ['combined', '研究 × 異常行情'],
              ['research', '有研究線索'],
              ['abnormal', '偏離 ≥ 2σ'],
              ['missing', '行情／樣本待補'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={focus === key}
              onClick={() => {
                setView('scan');
                setFocus(focus === key ? 'all' : key);
                setPage(0);
                setSelected(null);
              }}
              className={`rounded-xl border p-3 text-left text-xs ${focus === key ? 'border-cyan-400 bg-cyan-50' : 'border-slate-100 bg-slate-50'}`}
            >
              <span className="mr-2 text-xl font-semibold tabular-nums">
                {results.filter((r) => scanFlags(r)[key]).length}
              </span>
              {label}
            </button>
          ))}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-muted-foreground">
          研究／事件線索與行情一起看：優先顯示「研究 ×
          異常」，再看研究、異常與近期訊號。異常採最新行情偏離 ≥ 2σ，超過 7
          天不列為目前異常。研究為截至 {data.parameters.end_date} 的近 30 天最新
          500 筆主題，依市場／類別配對，原文待核對；未命中不代表沒有 story。
        </p>
        <details className="mt-2 text-xs text-muted-foreground">
          <summary className="cursor-pointer">本次回測條件</summary>
          <p className="mt-2">
            回看 {data.parameters.lookback} 筆 · 持有{' '}
            {data.parameters.holding_period} 筆 · Normal Level{' '}
            {data.parameters.normal_lookback ?? 60} 筆 · 門檻{' '}
            {data.parameters.threshold_bp} bp · 來回成本{' '}
            {data.parameters.cost_bp} bp · 股匯／總報酬門檻{' '}
            {data.parameters.threshold_pct ?? 1}% · 來回成本{' '}
            {data.parameters.return_cost_bp ?? 5} 報酬 bp
          </p>
        </details>
      </div>
      <div className="min-w-0 overflow-hidden rounded-2xl border bg-white">
        <div className="border-b p-3 sm:p-4">
          <div
            role="tablist"
            aria-label="回測結果檢視"
            className="flex gap-1 rounded-xl bg-slate-100 p-1"
          >
            {tabs.map((tab, index) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                id={`${id}-${tab.id}-tab`}
                aria-controls={`${id}-${tab.id}`}
                aria-selected={view === tab.id}
                tabIndex={view === tab.id ? 0 : -1}
                onClick={() => switchView(tab.id)}
                onKeyDown={(event) => {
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
                  switchView(tabs[next].id);
                  document
                    .getElementById(`${id}-${tabs[next].id}-tab`)
                    ?.focus();
                }}
                className={`flex min-w-0 flex-1 flex-wrap items-center justify-center gap-2 rounded-lg px-2 py-2 text-sm font-medium ${view === tab.id ? 'bg-white text-cyan-900 shadow-sm' : 'text-slate-500'}`}
              >
                {tab.label}
                <span className="rounded-md bg-slate-100 px-1.5 text-xs">
                  {tab.count}
                </span>
              </button>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-2" aria-label="關注條件">
            {focusOptions.map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={focus === key}
                onClick={() => {
                  setFocus(key);
                  setPage(0);
                  setSelected(null);
                }}
                className={`rounded-full border px-3 py-1 text-xs ${focus === key ? 'border-cyan-600 bg-cyan-50 text-cyan-900' : 'border-slate-200 text-slate-600'}`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
            <label htmlFor={`${id}-search`} className="relative min-w-0 flex-1">
              <span className="sr-only">搜尋回測結果</span>
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-3 size-4 text-slate-400"
              />
              <Input
                id={`${id}-search`}
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                  setSelected(null);
                }}
                placeholder="商品、國家、研究主題或來源"
                className="h-10 w-full pl-9"
              />
            </label>
            <label className="min-w-0 text-xs text-muted-foreground">
              排序方式
              <select
                aria-label="結果排序方式"
                className="mt-1 block h-9 w-full rounded-lg border border-input bg-white px-2 sm:w-64"
                value={order.key}
                onChange={(e) => {
                  const key = e.target.value as ResultSortKey;
                  setOrders({
                    ...orders,
                    [view]: {
                      key,
                      direction: [
                        'name',
                        'country',
                        'kind',
                        'max_drawdown_bp',
                      ].includes(key)
                        ? 'asc'
                        : 'desc',
                    },
                  });
                  setPage(0);
                  setSelected(null);
                }}
              >
                {resultSortOptions.map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <Button
              type="button"
              variant="outline"
              className="h-9 shrink-0"
              aria-label={
                order.direction === 'desc' ? '改為升冪排序' : '改為降冪排序'
              }
              onClick={() => {
                setOrders({
                  ...orders,
                  [view]: {
                    ...order,
                    direction: order.direction === 'desc' ? 'asc' : 'desc',
                  },
                });
                setPage(0);
                setSelected(null);
              }}
            >
              {order.direction === 'desc' ? (
                <ArrowDownWideNarrow aria-hidden="true" className="size-4" />
              ) : (
                <ArrowUpWideNarrow aria-hidden="true" className="size-4" />
              )}
              {order.direction === 'desc' ? '降冪' : '升冪'}
            </Button>
          </div>
        </div>
        <div className="grid min-w-0 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0 p-3 sm:p-4">
            {tabs.map((tab) => (
              <section
                key={tab.id}
                role="tabpanel"
                id={`${id}-${tab.id}`}
                aria-labelledby={`${id}-${tab.id}-tab`}
                hidden={view !== tab.id}
                tabIndex={0}
                className="min-w-0"
              >
                <h2 className="font-semibold">{titles[tab.id]}</h2>
                {tab.id === 'opportunities' && !candidates.length && (
                  <p className="mt-2 text-xs text-muted-foreground">
                    沒有符合門檻的訊號，或歷史資料不足。
                  </p>
                )}
                {tab.id === 'scan' && missingNormalCount > 0 && (
                  <div
                    role="alert"
                    className="mt-2 rounded-lg bg-amber-50 p-2 text-xs text-amber-900"
                  >
                    <p className="font-semibold">回測服務尚未載入新版</p>
                    <p>
                      未回傳 {missingNormalCount} 個商品的 Normal Level
                      資料。請重新啟動工作台。
                    </p>
                  </div>
                )}
                <p className="mt-1 text-xs text-muted-foreground">
                  {tab.id === 'performance'
                    ? '各商品獨立回測；每單位 DV01 bp 非投資報酬率。股匯為名目本金報酬；FX Swap 為原生點差並按幣對分組；淨損益與回撤依口徑分組，期間不同不宜直接比較。'
                    : tab.id === 'opportunities'
                      ? '最後一筆行情觸發訊號，待下一筆行情才可能進場；歷史訊號不是即時報價。'
                      : '涵蓋未觸發交易訊號的商品；點選一列即更新重點摘要。'}
                </p>
                {view === tab.id && (
                  <>
                    <div className="mt-3 max-h-[480px] overflow-auto">
                      <table
                        className="w-full text-xs"
                        aria-label={titles[tab.id]}
                      >
                        <thead>
                          <tr className="border-b bg-slate-50">
                            {(tab.id === 'performance'
                              ? [
                                  '商品／查看明細',
                                  '資料筆數',
                                  '期間',
                                  '損益口徑',
                                  '淨損益',
                                  '最大回撤',
                                  '已平倉／持倉',
                                  '勝率',
                                  '關注原因',
                                ]
                              : tab.id === 'scan'
                                ? [
                                    '商品／類別',
                                    '關注原因',
                                    '觀察日',
                                    '目前水準',
                                    'Normal Level',
                                    '偏離／單位',
                                    'Z-score',
                                    '主要偏離貢獻',
                                  ]
                                : [
                                    '商品／類別',
                                    '關注原因',
                                    '訊號方向',
                                    '訊號日',
                                    '歷史淨損益',
                                    '勝率',
                                    '持倉',
                                  ]
                            ).map((label) => (
                              <th
                                key={label}
                                className={`${cell} sticky top-0 z-10 bg-slate-50 font-medium text-slate-500`}
                              >
                                {label}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {shown.map((r) => (
                            <tr
                              key={resultId(r)}
                              aria-selected={
                                active && resultId(active) === resultId(r)
                              }
                              className={`border-b border-slate-100 hover:bg-slate-50 ${active && resultId(active) === resultId(r) ? 'bg-cyan-50/60' : ''}`}
                            >
                              <td className={cell}>
                                <button
                                  type="button"
                                  onClick={() => setSelected(resultId(r))}
                                  className="max-w-64 truncate text-left font-medium text-slate-900 hover:text-cyan-800 hover:underline"
                                  title={r.instrument.name}
                                >
                                  {r.instrument.country} · {r.instrument.name}
                                </button>
                                <span className="block text-[10px] text-muted-foreground">
                                  {kindLabel(r.instrument)}
                                </span>
                              </td>
                              {tab.id === 'performance' ? (
                                <>
                                  <td className={cell}>
                                    {r.observation_count}
                                    {r.status !== 'ok' ? ' · 資料不足' : ''}
                                  </td>
                                  <td className={cell}>
                                    {r.first_date
                                      ? `${r.first_date} ～ ${r.last_date}`
                                      : '無行情'}
                                  </td>
                                  <td className={cell}>
                                    {basisLabel(r.instrument)}
                                  </td>
                                  <td className={cell}>
                                    {r.status === 'ok'
                                      ? pnlLabel(r.instrument, r.net_bp)
                                      : '—'}
                                  </td>
                                  <td className={cell}>
                                    {r.status === 'ok'
                                      ? pnlLabel(
                                          r.instrument,
                                          r.max_drawdown_bp,
                                        )
                                      : '—'}
                                  </td>
                                  <td className={cell}>
                                    {r.closed_count}／{r.open_count}
                                  </td>
                                  <td className={cell}>
                                    {r.win_rate == null
                                      ? '—'
                                      : `${(r.win_rate * 100).toFixed(1)}%`}
                                  </td>
                                  <td className={cell}>{attentionLabel(r)}</td>
                                </>
                              ) : (
                                <>
                                  <td className={cell}>
                                    <span
                                      className={
                                        scanFlags(r).combined
                                          ? 'font-medium text-cyan-800'
                                          : 'text-slate-600'
                                      }
                                    >
                                      {attentionLabel(r)}
                                    </span>
                                    {r.story?.leads[0] && (
                                      <span className="mt-0.5 block text-[10px] text-muted-foreground">
                                        {r.story.leads[0].factors.join('、')}
                                      </span>
                                    )}
                                  </td>
                                  {tab.id === 'scan' ? (
                                    <>
                                      <td className={cell}>
                                        {r.normal?.as_of ?? r.last_date ?? '—'}
                                        {(r.normal?.age_days ?? 0) > 7 && (
                                          <span className="block text-amber-700">
                                            行情偏舊
                                          </span>
                                        )}
                                      </td>
                                      <td className={cell}>
                                        {levelLabel(
                                          r.instrument,
                                          r.normal?.current_value ?? null,
                                        )}
                                      </td>
                                      <td className={cell}>
                                        {!r.normal
                                          ? '服務未提供正常水準'
                                          : r.normal.status === 'ok'
                                            ? levelLabel(
                                                r.instrument,
                                                r.normal.mean,
                                              )
                                            : `資料不足（${r.normal.sample_count}/${r.normal.required_count}）`}
                                      </td>
                                      <td className={cell}>
                                        {r.normal?.deviation_bp == null
                                          ? '—'
                                          : pnlLabel(
                                              r.instrument,
                                              r.normal.deviation_bp,
                                            )}
                                      </td>
                                      <td className={cell}>
                                        {r.normal?.z_score == null
                                          ? '—'
                                          : `${signed(r.normal.z_score, 2)}σ`}
                                      </td>
                                      <td className={cell}>
                                        {deviationDriver(r)}
                                      </td>
                                    </>
                                  ) : (
                                    <>
                                      <td className={cell}>
                                        {r.signal &&
                                          directionLabel(
                                            r.signal.direction,
                                            r.instrument,
                                          )}
                                      </td>
                                      <td className={cell}>{r.signal?.date}</td>
                                      <td className={cell}>
                                        {pnlLabel(r.instrument, r.net_bp)}
                                      </td>
                                      <td className={cell}>
                                        {r.win_rate == null
                                          ? '—'
                                          : `${(r.win_rate * 100).toFixed(1)}%`}
                                      </td>
                                      <td className={cell}>
                                        {r.open_count ? '尚有持倉' : '無持倉'}
                                      </td>
                                    </>
                                  )}
                                </>
                              )}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {!shown.length && (
                      <p className="mt-3 rounded-lg bg-slate-50 p-3 text-sm">
                        {!candidates.length && tab.id === 'opportunities'
                          ? '沒有符合門檻的訊號，或歷史資料不足。'
                          : '沒有符合搜尋條件的商品。'}
                        <button
                          type="button"
                          className="ml-2 text-cyan-800 underline"
                          onClick={() => {
                            setQuery('');
                            setFocus('all');
                            setPage(0);
                          }}
                        >
                          清除搜尋
                        </button>
                      </p>
                    )}
                  </>
                )}
              </section>
            ))}
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs">
              <output aria-live="polite">
                顯示 {visible.length ? currentPage * PAGE_SIZE + 1 : 0}–
                {Math.min((currentPage + 1) * PAGE_SIZE, visible.length)} /{' '}
                {visible.length} 個商品 · 每頁 {PAGE_SIZE} 筆
              </output>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  className="h-8 px-2 text-xs"
                  disabled={currentPage === 0}
                  onClick={() => {
                    setPage(currentPage - 1);
                    setSelected(null);
                  }}
                >
                  上一頁
                </Button>
                <span>
                  {currentPage + 1} / {pages}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  className="h-8 px-2 text-xs"
                  disabled={currentPage + 1 >= pages}
                  onClick={() => {
                    setPage(currentPage + 1);
                    setSelected(null);
                  }}
                >
                  下一頁
                </Button>
              </div>
            </div>
          </div>
          <aside
            aria-label="選取商品重點"
            className="max-h-[640px] min-w-0 overflow-auto border-t bg-slate-50/60 p-4 xl:border-l xl:border-t-0"
          >
            {active ? (
              <ProductBrief result={active} openDetail={openDetail} />
            ) : (
              <p className="text-sm text-muted-foreground">
                選擇其他關注條件或清除搜尋，以查看商品重點。
              </p>
            )}
          </aside>
        </div>
      </div>
      {active && (
        <details
          ref={detail}
          className="min-w-0 rounded-2xl border bg-white"
          key={resultId(active)}
        >
          <summary className="cursor-pointer p-4 font-semibold">
            展開完整回測與本金模擬 · {active.instrument.name}
          </summary>
          {renderDetail(active)}
        </details>
      )}
    </div>
  );
}

function ProductBrief({
  result: r,
  openDetail,
}: {
  result: BacktestResult;
  openDetail: () => void;
}) {
  return (
    <div className="space-y-3 text-xs">
      <p className="font-medium text-cyan-800">{attentionLabel(r)}</p>
      <h3 className="text-base font-semibold">
        {r.instrument.country} · {r.instrument.name}
      </h3>
      <p className="text-muted-foreground">
        {kindLabel(r.instrument)} · 行情{' '}
        {r.normal?.as_of ?? r.last_date ?? '尚無資料'}
      </p>
      <div className="grid grid-cols-2 gap-2 rounded-xl border bg-white p-3">
        <p>
          目前水準
          <strong className="mt-1 block">
            {levelLabel(r.instrument, r.normal?.current_value ?? null)}
          </strong>
        </p>
        <p>
          Normal Level
          <strong className="mt-1 block">
            {levelLabel(r.instrument, r.normal?.mean ?? null)}
          </strong>
        </p>
        <p>
          偏離
          <strong className="mt-1 block">
            {r.normal?.deviation_bp == null
              ? '—'
              : pnlLabel(r.instrument, r.normal.deviation_bp)}
          </strong>
        </p>
        <p>
          Z-score
          <strong className="mt-1 block">
            {r.normal?.z_score == null
              ? '—'
              : `${signed(r.normal.z_score, 2)}σ`}
          </strong>
        </p>
      </div>
      <p>{deviationDriver(r)}</p>
      <div className="rounded-xl border bg-white p-3">
        <p className="font-semibold">
          研究／事件線索{' '}
          <span className="font-normal text-amber-700">· 原文待核對</span>
        </p>
        <p className="mt-1 text-[11px] text-muted-foreground">
          市場／類別相關，未核對個別年期與行情因果。研究截至{' '}
          {r.story?.as_of ?? '服務未提供'}。
        </p>
        {r.story?.status === 'leads' ? (
          r.story.leads.map((lead) => (
            <div key={lead.report_id} className="mt-3 border-t pt-2">
              <p className="font-medium">{lead.factors.join('、')}</p>
              <a
                href={lead.source_url}
                target="_blank"
                rel="noreferrer"
                className="mt-1 block leading-relaxed text-cyan-800 underline"
              >
                {lead.report_title}
              </a>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {lead.source_name || '研究來源'} · {lead.published_date}
              </p>
            </div>
          ))
        ) : (
          <p className="mt-2 text-muted-foreground">
            {!r.story
              ? '服務尚未提供研究線索，請重新啟動工作台。'
              : r.story.status === 'unavailable'
                ? '研究資料目前無法讀取。'
                : '本次範圍未找到相關線索，可展開完整回測核對原文與其他事件。'}
          </p>
        )}
      </div>
      <p>
        {r.signal ? (
          <>
            {directionLabel(r.signal.direction, r.instrument)}
            <br />
            訊號 {r.signal.date} · 距結束日 {r.signal.age_days} 天
            {r.signal.age_days > 7 ? ' · 行情偏舊' : ''}
            <br />
            水準 {levelLabel(r.instrument, r.signal.yield_pct)} · 策略偏移{' '}
            {pnlLabel(r.instrument, r.signal.signal_bp)}
          </>
        ) : (
          '未觸發策略訊號；統計偏離仍可觀察。'
        )}
      </p>
      {r.status === 'ok' && (
        <p className="text-muted-foreground">
          歷史淨損益 {pnlLabel(r.instrument, r.net_bp)} · 勝率{' '}
          {r.win_rate == null ? '—' : `${(r.win_rate * 100).toFixed(1)}%`}
          <br />
          {basisLabel(r.instrument)}
        </p>
      )}
      <p className="text-muted-foreground">
        已平倉 {r.closed_count} 筆{r.closed_count < 10 ? ' · 樣本偏少' : ''}
        {r.open_count ? ' · 尚有持倉，先追蹤而不新增進場' : ''}
      </p>
      <Button type="button" className="w-full" onClick={openDetail}>
        查看完整回測與本金模擬
      </Button>
    </div>
  );
}
