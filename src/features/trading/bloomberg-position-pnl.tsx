import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ApiError,
  apiRequest,
  createMutationClient,
  errorMessage,
} from '@/shared/api-client';
import { button, input } from '@/shared/workspace-helpers';
import type { RecordData } from '../workspace/workspace-types';
import { PositionPnlPanel, ContributionBars } from './position-pnl-panel';
import {
  pnlMoney,
  taipeiDate,
  type PnlTotals,
  type PnlPeriod,
  type PnlView,
  type PnlDimension,
  type PnlGroup,
} from './position-pnl-types';

type BbgTotals = Omit<PnlTotals, 'components'>;
type Job = { id: string; status: string; message: string; progress: number };
type BbgData = {
  as_of: string;
  week_start: string;
  month_start: string;
  year_start: string;
  currency: string;
  currencies: string[];
  day: BbgTotals;
  week: BbgTotals;
  month: BbgTotals;
  year: BbgTotals;
  missing_count: number;
  daily: (BbgTotals & { date: string })[];
  weekly: (BbgTotals & { date: string })[];
  monthly: (BbgTotals & { date: string })[];
  yearly: (BbgTotals & { date: string })[];
  composition: Record<
    PnlPeriod,
    Record<PnlDimension, Omit<PnlGroup, 'components'>[]>
  >;
  last_job?: Job | null;
  positions: {
    position_id: string;
    ticker: string;
    bbg_ticker?: string;
    model?: string;
    daily: number | null;
    weekly: number | null;
    monthly: number | null;
    yearly: number | null;
    last_date: string | null;
    source_time: string | null;
    message: string;
  }[];
};
const running = (job: Job | null) =>
  !!job && ['queued', 'running'].includes(job.status);

export function PositionPnlWorkspace(props: {
  onUpdated?: () => void;
  api: string;
  positions: RecordData[];
  sourceId?: string;
  onEdit: (position: RecordData) => void;
}) {
  const [manual, setManual] = useState(false);
  return (
    <>
      <BloombergPositionPnl {...props} />
      <details
        className="mb-5 rounded-xl border p-3"
        onToggle={(event) => setManual(event.currentTarget.open)}
      >
        <summary className="cursor-pointer text-sm font-medium">
          人工損益登錄／匯入（選用，與 BBG 估算分開）
        </summary>
        {manual && (
          <PositionPnlPanel
            api={props.api}
            positions={props.positions}
            sourceId={props.sourceId}
          />
        )}
      </details>
    </>
  );
}

function BloombergPositionPnl({
  onUpdated,
  api,
  positions,
  sourceId,
  onEdit,
}: {
  onUpdated?: () => void;
  api: string;
  positions: RecordData[];
  sourceId?: string;
  onEdit: (position: RecordData) => void;
}) {
  const [asOf, setAsOf] = useState(taipeiDate);
  const [currency, setCurrency] = useState('');
  const [data, setData] = useState<BbgData | null>(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [pollRevision, setPollRevision] = useState(0);
  const [pollError, setPollError] = useState('');
  const [starting, setStarting] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [view, setView] = useState<PnlView>('daily');
  const [dimension, setDimension] = useState<PnlDimension>('ticker');
  const [period, setPeriod] = useState<PnlPeriod>('week');
  const mutate = useMemo(() => createMutationClient(api), [api]);
  const generation = useRef(0);
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (signal.aborted) return;
      const id = ++generation.current;
      setData(null);
      setError('');
      const query = new URLSearchParams({ as_of: asOf });
      if (currency) query.set('currency', currency);
      if (sourceId) query.set('trade_sheet_id', sourceId);
      try {
        const next = await apiRequest<BbgData>(
          api,
          `/positions/pnl/bloomberg?${query}`,
          undefined,
          'GET',
          { signal },
        );
        if (id !== generation.current || signal.aborted) return;
        setData(next);
        onUpdated?.();
        if (next.last_job) setJob(next.last_job);
      } catch (e) {
        if (!signal.aborted && id === generation.current) {
          if (
            currency &&
            e instanceof ApiError &&
            e.code === 'pnl_currency_unavailable'
          )
            setCurrency('');
          else setError(errorMessage(e));
        }
      }
    },
    [api, asOf, currency, sourceId, onUpdated],
  );
  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => void load(controller.signal));
    return () => controller.abort();
  }, [load, positions, revision]);
  const jobId = job?.id;
  const jobRunning = running(job);
  useEffect(() => {
    if (!jobId || !jobRunning) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    const poll = async () => {
      try {
        const next = await apiRequest<Job>(
          api,
          `/refresh/${encodeURIComponent(jobId)}`,
          undefined,
          'GET',
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setJob(next);
        setPollError('');
        failures = 0;
        if (!running(next)) {
          setRevision((value) => value + 1);
          return;
        }
      } catch (e) {
        if (controller.signal.aborted) return;
        if (++failures >= 3) {
          setPollError(
            `BBG 進度暫時無法讀取，正在自動重試：${errorMessage(e)}`,
          );
        }
      }
      timer = setTimeout(
        () => void poll(),
        Math.min(10000, 1200 * Math.max(1, failures)),
      );
    };
    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, jobId, jobRunning, pollRevision]);
  const refresh = async () => {
    ++generation.current;
    setStarting(true);
    setError('');
    try {
      const result = await mutate<{ job_id: string }>(
        '/positions/pnl/bloomberg/refresh',
        { as_of: asOf, ...(sourceId ? { trade_sheet_id: sourceId } : {}) },
      );
      ++generation.current;
      setJob({
        id: result.job_id,
        status: 'queued',
        progress: 0,
        message: '正在連接 Bloomberg',
      });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setStarting(false);
    }
  };
  const contribution = data?.composition[period][dimension] ?? [];
  return (
    <section
      aria-label="Bloomberg 部位損益"
      className="mb-5 min-w-0 rounded-2xl border border-cyan-200 bg-cyan-50/30 p-4"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 className="font-semibold">部位損益統計 · Bloomberg</h3>
          <p className="mt-1 text-xs text-slate-500">
            BBG 真實日行情 × 目前部位固定規模 · 行情變動損益估算
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs">
            統計日期
            <input
              type="date"
              max={taipeiDate()}
              aria-label="BBG 損益統計日期"
              className={input}
              value={asOf}
              onChange={(e) => {
                setAsOf(e.target.value);
                setCurrency('');
              }}
            />
          </label>
          <label className="text-xs">
            幣別
            <select
              aria-label="BBG 損益幣別"
              className={input}
              value={data?.currency ?? currency}
              disabled={!data?.currencies.length}
              onChange={(e) => setCurrency(e.target.value)}
            >
              {data?.currencies.length ? (
                data.currencies.map((c) => <option key={c}>{c}</option>)
              ) : (
                <option value="">尚無幣別</option>
              )}
            </select>
          </label>
          <button
            type="button"
            className={button}
            disabled={starting || jobRunning}
            onClick={() => void refresh()}
          >
            連線並更新 BBG 損益
          </button>
        </div>
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        Daily 為所選日行情變動；Weekly 為週一至所選日，Monthly
        為月初至所選日，Yearly 為當年 1 月 1
        日至所選日的可用估算合計；資料未齊時為部分小計，請更新 BBG
        行情。未登錄逐批成交時，依目前固定規模回放；完整逐批利率成交則按當時
        DV01
        計算，包含已平倉價差與已登錄成本。均未含票息、應計與融資。幣別分開計算，報價與敏感度幣別須與部位一致。當日報價可能尚未收盤。
      </p>
      {job && (
        <output className="mt-3 block rounded-lg border bg-white p-2 text-xs">
          BBG 更新：{job.message}
          {jobRunning
            ? job.progress > 0
              ? ` · ${Math.round(job.progress * 100)}%`
              : ' · 等待連線確認，尚未開始擷取行情'
            : ''}
        </output>
      )}
      {(error || pollError) && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error || pollError}
          <button
            type="button"
            className={`${button} ml-2`}
            onClick={() => {
              setRevision((n) => n + 1);
              setPollRevision((n) => n + 1);
            }}
          >
            重新取得 BBG 進度
          </button>
        </p>
      )}
      {data && (
        <>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {(
              [
                ['Daily 損益估算', data.day, data.as_of],
                [
                  'Weekly 損益估算',
                  data.week,
                  `${data.week_start} ～ ${data.as_of}`,
                ],
                [
                  'Monthly 損益估算',
                  data.month,
                  `${data.month_start} ～ ${data.as_of}`,
                ],
                [
                  'Yearly 損益估算',
                  data.year,
                  `${data.year_start} ～ ${data.as_of}`,
                ],
              ] as const
            ).map(([label, total, range]) => (
              <div key={label} className="rounded-xl border bg-white p-3">
                <p className="text-xs text-slate-500">
                  {label}（{data.currency || '原幣'}）
                </p>
                <p className="mt-2 text-2xl font-semibold tabular-nums">
                  {total.net_pnl == null
                    ? '待取得估值'
                    : pnlMoney(total.net_pnl)}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {range} · 可計算 {total.position_count} 筆部位
                </p>
              </div>
            ))}
            <div className="col-span-full rounded-xl border bg-white p-3">
              <p className="text-xs text-slate-500">資料覆蓋</p>
              <p className="mt-2 text-xl font-semibold">
                {data.missing_count} 筆待補資料
              </p>
              <p className="mt-1 text-xs text-slate-500">
                缺報價、合約規格或成交規模時不補零；估算合計只涵蓋可計算的部位。
              </p>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {(
              [
                ['daily', '每日 BBG 損益'],
                ['weekly', '每週 BBG 損益'],
                ['monthly', '每月 BBG 損益'],
                ['yearly', '每年 BBG 損益'],
                ['composition', 'BBG 損益組成'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={button}
                aria-pressed={view === key}
                onClick={() => setView(key)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="mt-3 rounded-xl border bg-white p-3">
            {view === 'composition' ? (
              <>
                <div className="mb-3 flex flex-wrap gap-2">
                  <label className="text-xs">
                    組成期間
                    <select
                      aria-label="BBG 組成期間"
                      className={input}
                      value={period}
                      onChange={(e) =>
                        setPeriod(e.target.value as typeof period)
                      }
                    >
                      <option value="day">所選日</option>
                      <option value="week">本週至當日</option>
                      <option value="month">本月至當日</option>
                      <option value="year">本年至當日</option>
                    </select>
                  </label>
                  <label className="text-xs">
                    分解方式
                    <select
                      aria-label="BBG 損益分解"
                      className={input}
                      value={dimension}
                      onChange={(e) =>
                        setDimension(e.target.value as PnlDimension)
                      }
                    >
                      <option value="ticker">商品</option>
                      <option value="country">國家</option>
                      <option value="asset_class">商品類別</option>
                      <option value="book">交易簿</option>
                    </select>
                  </label>
                </div>
                <ContributionBars
                  missingLabel="待取得估值"
                  rows={contribution.map((row) => ({
                    label: row.label,
                    value: row.net_pnl,
                  }))}
                />
                <p className="mt-2 text-xs text-slate-500">
                  價格／利率變動貢獻；逐批利率回放已含其已平倉價差與登錄成本。其他模式未含成本與平倉損益，Carry
                  均需另核對。
                </p>
              </>
            ) : (
              <div>
                {(view === 'monthly' || view === 'yearly') && (
                  <p className="mb-2 text-xs text-slate-500">
                    所選年度的逐月估算／年度累計；切換統計日期可查看其他年份，缺報價不補零。
                  </p>
                )}
                <ContributionBars
                  missingLabel="待取得估值"
                  rows={data[view].map((row) => ({
                    label:
                      view === 'monthly'
                        ? row.date.slice(0, 7)
                        : view === 'yearly'
                          ? `${row.date.slice(0, 4)} 年至 ${data.as_of}`
                          : row.date,
                    value: row.net_pnl,
                  }))}
                />
              </div>
            )}
          </div>
          <details
            className="mt-3 rounded-xl border bg-white p-3"
            open={data.missing_count > 0}
          >
            <summary className="cursor-pointer text-sm font-medium">
              逐筆估算與待補資料
            </summary>
            <ul className="mt-2 max-h-72 space-y-2 overflow-auto">
              {data.positions.map((row) => (
                <li
                  key={row.position_id}
                  className="rounded-lg border p-2 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong>{row.ticker}</strong>
                    <span className="flex flex-wrap gap-x-2">
                      {(
                        [
                          ['Daily', row.daily],
                          ['Weekly', row.weekly],
                          ['Monthly', row.monthly],
                          ['Yearly', row.yearly],
                        ] as const
                      ).map(([label, value]) => (
                        <span key={label}>
                          {label} {value == null ? '—' : pnlMoney(value)}
                        </span>
                      ))}
                    </span>
                    <button
                      type="button"
                      className={button}
                      disabled={
                        !positions.some((p) => p.id === row.position_id)
                      }
                      onClick={() => {
                        const position = positions.find(
                          (p) => p.id === row.position_id,
                        );
                        if (position) onEdit(position);
                      }}
                    >
                      補齊估值設定
                    </button>
                  </div>
                  <p className="mt-1 text-slate-500">
                    {row.bbg_ticker ?? '未設定 BBG 代碼'} ·{' '}
                    {row.model === 'yield_dv01'
                      ? 'DV01 線性估算'
                      : row.model === 'price_per_100'
                        ? '每百元債券價格變動'
                        : row.model === 'future_points'
                          ? '期貨報價變動'
                          : '待設定'}{' '}
                    · 報價日 {row.last_date ?? '—'}
                  </p>
                  <p className="mt-1">
                    {row.message}
                    {row.source_time
                      ? ` · 擷取時間 ${row.source_time}（UTC）`
                      : ''}
                  </p>
                </li>
              ))}
            </ul>
            {!data.positions.length && (
              <p className="mt-2 text-xs text-slate-500">
                此範圍尚無部位，請先新增實際持倉。
              </p>
            )}
          </details>
        </>
      )}
    </section>
  );
}

export function BbgValuationFields({
  form,
  onChange,
}: {
  form: RecordData;
  onChange: (next: RecordData) => void;
}) {
  const model = String(form.bbg_model ?? '');
  return (
    <fieldset className="rounded-xl border border-cyan-200 p-3">
      <legend className="px-2 text-sm font-semibold">
        Bloomberg 損益估值設定
      </legend>
      <p className="mb-3 text-xs text-slate-500">
        填實際券號／合約與目前成交規模。此起日按目前規模計算行情變動；不是完整現金流估值，請確認報價、DV01／合約乘數與部位幣別一致。
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          BBG 估值方式
          <select
            aria-label="BBG 估值方式"
            className={input}
            value={model}
            onChange={(e) =>
              onChange({
                ...form,
                bbg_model: e.target.value,
                bbg_field:
                  e.target.value === 'yield_dv01'
                    ? (form.bbg_field ?? 'PX_LAST')
                    : 'PX_LAST',
                bbg_effective_from: form.bbg_effective_from ?? taipeiDate(),
              })
            }
          >
            <option value="">尚未設定</option>
            <option value="price_per_100">債券價格（每 100 本金）</option>
            <option value="yield_dv01">利率 × 部位 DV01（線性估算）</option>
            <option value="future_points">期貨價格 × 口數 × 合約乘數</option>
          </select>
        </label>
        {model && (
          <>
            <label className="text-sm">
              BBG 實際商品代碼
              <input
                className={input}
                required
                value={String(form.bbg_ticker ?? '')}
                onChange={(e) =>
                  onChange({ ...form, bbg_ticker: e.target.value })
                }
                placeholder={
                  model === 'future_points'
                    ? 'TYZ6 Comdty'
                    : '實際券號 Govt／Corp 或利率代碼'
                }
              />
            </label>
            <label className="text-sm">
              BBG 行情欄位
              <select
                aria-label="BBG 行情欄位"
                className={input}
                value={String(form.bbg_field ?? 'PX_LAST')}
                onChange={(e) =>
                  onChange({ ...form, bbg_field: e.target.value })
                }
              >
                <option value="PX_LAST">PX_LAST</option>
                {model === 'yield_dv01' && (
                  <option value="YLD_YTM_MID">YLD_YTM_MID（%）</option>
                )}
              </select>
            </label>
            <label className="text-sm">
              目前規模適用起日
              <input
                className={input}
                required
                type="date"
                max={taipeiDate()}
                value={String(form.bbg_effective_from ?? '')}
                onChange={(e) =>
                  onChange({ ...form, bbg_effective_from: e.target.value })
                }
              />
            </label>
            {model === 'yield_dv01' && (
              <label className="text-sm">
                整筆部位每 bp 的 DV01
                <input
                  className={input}
                  required
                  type="number"
                  min="0.00000001"
                  step="any"
                  value={String(form.bbg_dv01 ?? '')}
                  onChange={(e) =>
                    onChange({ ...form, bbg_dv01: e.target.value })
                  }
                />
              </label>
            )}
            {model === 'future_points' && (
              <label className="text-sm">
                每口每報價點損益乘數
                <input
                  className={input}
                  required
                  type="number"
                  min="0.00000001"
                  step="any"
                  value={String(form.bbg_multiplier ?? '')}
                  onChange={(e) =>
                    onChange({ ...form, bbg_multiplier: e.target.value })
                  }
                />
              </label>
            )}
          </>
        )}
      </div>
    </fieldset>
  );
}
