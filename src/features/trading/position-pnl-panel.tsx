import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type SyntheticEvent,
} from 'react';
import {
  apiRequest,
  createMutationClient,
  errorMessage,
  ApiError,
} from '@/shared/api-client';
import { button, input } from '@/shared/workspace-helpers';
import type { RecordData } from '../workspace/workspace-types';
import {
  pnlComponents,
  pnlMoney,
  taipeiDate,
  type PnlComponent,
  type PnlPeriod,
  type PnlView,
  type PnlDimension,
  type PnlImportPreview,
  type PositionPnlData,
  type PnlEntry,
} from './position-pnl-types';

export function PositionPnlPanel({
  api,
  positions,
  sourceId,
}: {
  api: string;
  positions: RecordData[];
  sourceId?: string;
}) {
  const [asOf, setAsOf] = useState(taipeiDate);
  const [currency, setCurrency] = useState('');
  const [data, setData] = useState<PositionPnlData | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  const [view, setView] = useState<PnlView>('daily');
  const [period, setPeriod] = useState<PnlPeriod>('week');
  const [dimension, setDimension] = useState<'components' | PnlDimension>(
    'components',
  );
  const requestId = useRef(0);
  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (signal?.aborted) return;
      const id = ++requestId.current;
      setLoading(true);
      setData((current) =>
        current?.as_of === asOf && (!currency || current.currency === currency)
          ? current
          : null,
      );
      setError('');
      const query = new URLSearchParams({ as_of: asOf });
      if (currency) query.set('currency', currency);
      if (sourceId) query.set('trade_sheet_id', sourceId);
      try {
        const next = await apiRequest<PositionPnlData>(
          api,
          `/positions/pnl?${query}`,
          undefined,
          'GET',
          { signal },
        );
        if (id === requestId.current && !signal?.aborted) setData(next);
      } catch (e) {
        if (id === requestId.current && !signal?.aborted) {
          setData(null);
          if (
            currency &&
            e instanceof ApiError &&
            e.code === 'pnl_currency_unavailable'
          )
            setCurrency('');
          else setError(errorMessage(e));
        }
      } finally {
        if (id === requestId.current && !signal?.aborted) setLoading(false);
      }
    },
    [api, asOf, currency, sourceId],
  );
  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => {
      void load(controller.signal);
    });
    return () => {
      controller.abort();
    };
  }, [load, positions, revision]);
  const scoped = positions.filter(
    (p) => !sourceId || p.linked_trade_sheet_id === sourceId,
  );
  const total = data?.[period];
  const contribution = data
    ? dimension === 'components'
      ? pnlComponents.map(([key, label]) => ({
          label:
            key === 'fees' ? '交易成本（扣除）' : label.replace('本日', ''),
          value: data[period].components[key],
        }))
      : data.composition[period][dimension].map((row) => ({
          label: row.label,
          value: row.net_pnl,
        }))
    : [];
  return (
    <section
      aria-label="部位損益統計"
      className="mb-5 min-w-0 rounded-2xl border border-slate-200 bg-slate-50/60 p-4"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 className="font-semibold text-slate-900">部位損益統計</h3>
          <p className="mt-1 text-xs text-slate-500">
            每日損益紀錄 · 使用者輸入／匯入 ·{' '}
            {sourceId ? '目前來源計畫' : '全部部位'}（含已關閉部位）
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs">
            統計日期
            <input
              aria-label="損益統計日期"
              type="date"
              max={taipeiDate()}
              value={asOf}
              onChange={(e) => {
                setAsOf(e.target.value);
                setCurrency('');
              }}
              className={input}
            />
          </label>
          <label className="text-xs">
            損益幣別
            <select
              aria-label="損益統計幣別"
              value={data?.currency ?? currency}
              disabled={!data?.currencies.length}
              onChange={(e) => setCurrency(e.target.value)}
              className={input}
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
            onClick={() => setRevision((value) => value + 1)}
            disabled={loading}
          >
            更新損益
          </button>
        </div>
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        Daily 為所選日期的損益；Weekly 為當週週一至所選日，Monthly
        為月初至所選日，Yearly 為當年 1 月 1
        日至所選日的已登錄合計。不同幣別分開統計，不套用預設匯率。下方持倉狀態篩選不會排除期間內已平倉損益。
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          損益讀取失敗：{error}
        </p>
      )}
      {loading && (
        <output className="mt-3 block text-sm text-slate-500">
          正在讀取損益紀錄…
        </output>
      )}
      {data && (
        <>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="Daily 損益"
              value={data.day.net_pnl}
              currency={data.currency}
              detail={`${data.as_of} · 已登錄 ${data.day.position_count} 筆部位`}
            />
            <Metric
              label="Weekly 損益"
              value={data.week.net_pnl}
              currency={data.currency}
              detail={`${data.week_start} ～ ${data.as_of} · ${data.week.count} 筆日紀錄`}
            />
            <Metric
              label="Monthly 損益"
              value={data.month.net_pnl}
              currency={data.currency}
              detail={`${data.month_start} ～ ${data.as_of} · ${data.month.count} 筆日紀錄`}
            />
            <Metric
              label="Yearly 損益"
              value={data.year.net_pnl}
              currency={data.currency}
              detail={`${data.year_start} ～ ${data.as_of} · ${data.year.count} 筆日紀錄`}
            />
            <div className="col-span-full rounded-xl border bg-white p-3">
              <p className="text-xs text-slate-500">當日登錄狀態</p>
              <p className="mt-2 text-xl font-semibold">
                {data.missing_active_count
                  ? `${data.missing_active_count} 筆待登錄`
                  : data.day.count
                    ? `${data.day.position_count} 筆已登錄`
                    : '尚無日損益紀錄'}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                缺漏不視為
                0；日／週／月／年金額僅為已登錄小計。待登錄筆數參照目前仍持有部位，歷史日覆蓋無法重建。
              </p>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2" aria-label="損益統計檢視">
            {(
              [
                ['daily', '每日損益'],
                ['weekly', '每週損益'],
                ['monthly', '每月損益'],
                ['yearly', '每年損益'],
                ['composition', '損益組成'],
              ] as const
            ).map(([key, label]) => (
              <button
                type="button"
                key={key}
                aria-pressed={view === key}
                className={`${button} ${view === key ? 'border-cyan-400 bg-cyan-50 text-cyan-900' : ''}`}
                onClick={() => setView(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {view !== 'composition' ? (
            <div className="mt-3 rounded-xl border bg-white p-3">
              <p className="mb-2 text-xs text-slate-500">
                {view === 'daily'
                  ? '近 12 週及本週的已登錄日期；其餘日期不代表零損益。'
                  : view === 'weekly'
                    ? '依週一分週，顯示有紀錄的週與所選週；未齊資料為已登錄小計。'
                    : '顯示所選年度的逐月紀錄／年度累計；切換統計日期可查看其他年份，缺紀錄不補零。'}{' '}
                · {data.currency}
              </p>
              <ContributionBars
                rows={
                  view === 'daily'
                    ? data.daily.map((r) => ({
                        label: `${r.date} · ${r.position_count} 筆部位`,
                        value: r.net_pnl,
                      }))
                    : view === 'weekly'
                      ? data.weekly.map((r) => ({
                          label: `${r.start_date} ～ ${r.end_date} · ${r.recorded_days} 個登錄日`,
                          value: r.net_pnl,
                        }))
                      : data[view].map((r) => ({
                          label:
                            view === 'monthly'
                              ? r.date.slice(0, 7)
                              : `${r.date.slice(0, 4)} 年至 ${data.as_of}`,
                          value: r.net_pnl,
                        }))
                }
              />
            </div>
          ) : (
            <div className="mt-3 rounded-xl border bg-white p-3">
              <div className="mb-3 flex flex-wrap items-end gap-3">
                <label className="text-xs">
                  組成期間
                  <select
                    aria-label="損益組成期間"
                    className={input}
                    value={period}
                    onChange={(e) => setPeriod(e.target.value as PnlPeriod)}
                  >
                    <option value="day">所選日</option>
                    <option value="week">所選週至當日</option>
                    <option value="month">所選月至當日</option>
                    <option value="year">所選年至當日</option>
                  </select>
                </label>
                <label className="text-xs">
                  分解方式
                  <select
                    aria-label="損益分解方式"
                    className={input}
                    value={dimension}
                    onChange={(e) =>
                      setDimension(e.target.value as typeof dimension)
                    }
                  >
                    <option value="components">已實現／評價／收入／成本</option>
                    <option value="ticker">商品</option>
                    <option value="country">國家</option>
                    <option value="asset_class">商品類別</option>
                    <option value="book">交易簿</option>
                  </select>
                </label>
                <p className="text-sm font-semibold">
                  合計 {pnlMoney(total?.net_pnl)} {data.currency}
                </p>
              </div>
              <ContributionBars rows={contribution} />
              <p className="mt-2 text-xs text-slate-500">
                按損益金額顯示正負貢獻；商品、國家與交易簿沿用目前部位分類。
              </p>
            </div>
          )}
          <details className="mt-4 rounded-xl border bg-white p-3">
            <summary className="cursor-pointer text-sm font-medium">
              登錄／更正每日損益
            </summary>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">
              金額均為本日變動，請勿填累計未實現餘額。價差與評價變動不含另列的
              Carry／成本，避免重複計算。相同部位、相同日期再次保存會更正原紀錄。
            </p>
            <PnlEntryEditor
              key={`${data.as_of}:${data.currency}`}
              api={api}
              data={data}
              positions={scoped.filter(
                (p) => p.currency?.trim().toUpperCase() === data.currency,
              )}
              onSaved={() => setRevision((value) => value + 1)}
            />
          </details>
          <PnlCsvImport
            api={api}
            onSaved={() => setRevision((value) => value + 1)}
          />
        </>
      )}
    </section>
  );
}

function Metric({
  label,
  value,
  currency,
  detail,
}: {
  label: string;
  value: number | null;
  currency: string;
  detail: string;
}) {
  return (
    <div className="rounded-xl border bg-white p-3">
      <p className="text-xs text-slate-500">
        {label} {currency && `（${currency}）`}
      </p>
      <p
        className={`mt-2 text-2xl font-semibold tabular-nums ${value != null && value < 0 ? 'text-rose-700' : 'text-slate-900'}`}
      >
        {pnlMoney(value)}
      </p>
      <p className="mt-1 text-xs text-slate-500">{detail}</p>
    </div>
  );
}

export function ContributionBars({
  rows,
  missingLabel = '尚未登錄',
}: {
  rows: { label: string; value: number | null }[];
  missingLabel?: string;
}) {
  const maximum = Math.max(1, ...rows.map((r) => Math.abs(r.value ?? 0)));
  return (
    <ul className="max-h-64 space-y-2 overflow-auto" aria-label="損益貢獻金額">
      {rows.map((row, index) => (
        <li
          key={`${row.label}:${index}`}
          className="grid gap-1 text-xs sm:grid-cols-[minmax(0,1fr)_minmax(100px,1fr)_140px] sm:items-center"
        >
          <span className="truncate" title={row.label}>
            {row.label}
          </span>
          <span aria-hidden="true" className="relative h-3 rounded bg-slate-50">
            <span className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
            <span
              className={`absolute h-full rounded ${row.value != null && row.value < 0 ? 'bg-rose-400' : 'bg-cyan-500'}`}
              style={{
                width: `${(Math.abs(row.value ?? 0) / maximum) * 50}%`,
                left:
                  row.value != null && row.value < 0
                    ? `${50 - (Math.abs(row.value) / maximum) * 50}%`
                    : '50%',
              }}
            />
          </span>
          <span className="text-right tabular-nums">
            {row.value == null ? missingLabel : pnlMoney(row.value)}
          </span>
        </li>
      ))}
      {!rows.length && (
        <li className="py-2 text-slate-500">此範圍尚無可用損益資料。</li>
      )}
    </ul>
  );
}

function PnlEntryEditor({
  api,
  data,
  positions,
  onSaved,
}: {
  api: string;
  data: PositionPnlData;
  positions: RecordData[];
  onSaved: () => void;
}) {
  const [selectedPositionId, setPositionId] = useState(positions[0]?.id ?? '');
  const positionId = positions.some(
    (position) => position.id === selectedPositionId,
  )
    ? selectedPositionId
    : (positions[0]?.id ?? '');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const mutate = useMemo(() => createMutationClient(api), [api]);
  const existing = data.entries.find((r) => r.position_id === positionId);
  const save = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setNotice('');
    try {
      await mutate('/positions/pnl', {
        position_id: positionId,
        pnl_date: data.as_of,
        currency: data.currency,
        ...Object.fromEntries(
          pnlComponents.map(([key]) => [key, form.get(key)]),
        ),
        notes: form.get('notes'),
      });
      onSaved();
      setNotice('每日損益已保存。');
    } catch (e) {
      setNotice(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  if (!positions.length)
    return (
      <p className="mt-3 text-sm text-slate-500">
        此幣別尚無可登錄部位，請先新增部位或選擇其他幣別。
      </p>
    );
  return (
    <form onSubmit={save} aria-label="每日損益登錄" className="mt-3 space-y-3">
      <label className="block text-xs">
        登錄部位
        <select
          aria-label="損益登錄部位"
          className={input}
          value={positionId}
          onChange={(e) => {
            setPositionId(e.target.value);
            setNotice('');
          }}
        >
          {positions.map((p) => (
            <option key={p.id} value={p.id}>
              {p.ticker} · {p.external_position_id} · {p.currency}
              {p.status === 'closed' ? '（已關閉）' : ''}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-slate-500">
        登錄日期 {data.as_of} · 幣別 {existing?.currency ?? data.currency} ·{' '}
        {existing ? '更正此日已有紀錄' : '新增日紀錄'}
      </p>
      <EntryFields
        key={`${positionId}:${JSON.stringify(existing ?? {})}`}
        entry={existing}
      />
      <button className={button} disabled={busy || !positionId} type="submit">
        保存每日損益
      </button>
      {notice && <output className="block text-sm">{notice}</output>}
    </form>
  );
}

function EntryFields({ entry }: { entry?: PnlEntry }) {
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {pnlComponents.map(([key, label]) => (
          <label key={key} className="text-xs">
            {label}
            <input
              className={input}
              name={key}
              type="number"
              step="any"
              min={key === 'fees' ? 0 : undefined}
              required
              defaultValue={entry?.[key as PnlComponent] ?? 0}
            />
          </label>
        ))}
      </div>
      <label className="block text-xs">
        損益備註
        <textarea
          name="notes"
          className={input}
          maxLength={2000}
          defaultValue={entry?.notes ?? ''}
        />
      </label>
    </>
  );
}

function PnlCsvImport({ api, onSaved }: { api: string; onSaved: () => void }) {
  const [csv, setCsv] = useState('');
  const [preview, setPreview] = useState<PnlImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const mutate = useMemo(() => createMutationClient(api), [api]);
  const run = async (commit: boolean) => {
    setBusy(true);
    setError('');
    try {
      const next = await mutate<PnlImportPreview>('/positions/pnl/import', {
        csv_text: csv,
        commit,
        ...(commit ? { preview_token: preview?.preview_token } : {}),
      });
      setPreview(next);
      if (next.committed) onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="mt-3 rounded-xl border bg-white p-3">
      <summary className="cursor-pointer text-sm font-medium">
        匯入每日損益 CSV
      </summary>
      <p className="mt-2 break-words text-xs text-slate-500">
        必填 external_position_id,pnl_date,realized,unrealized_change；可填
        carry,fees,other,notes，未填選填金額為 0。幣別沿用部位，成本填正數。最多
        1000 列；相同部位與日期會更正，不重複累加。
      </p>
      <label className="mt-3 block text-xs">
        每日損益 CSV
        <textarea
          aria-label="每日損益 CSV 內容"
          disabled={busy}
          className={`${input} min-h-24`}
          value={csv}
          onChange={(e) => {
            setCsv(e.target.value);
            setPreview(null);
            setError('');
          }}
        />
      </label>
      <div className="mt-2 flex flex-wrap gap-2">
        <button
          type="button"
          className={button}
          disabled={busy || !csv.trim()}
          onClick={() => void run(false)}
        >
          預覽每日損益匯入
        </button>
        <button
          type="button"
          className={button}
          disabled={
            busy ||
            !preview ||
            preview.errors.length > 0 ||
            !preview.valid_count ||
            preview.committed
          }
          onClick={() => void run(true)}
        >
          確認匯入每日損益
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
      {preview && (
        <output className="mt-2 block text-xs">
          {preview.committed ? '已匯入' : '預覽'} {preview.valid_count} 筆損益
          {preview.errors.length ? `；${preview.errors.join('；')}` : ''}
          {!preview.committed && !!preview.items.length && (
            <ul className="mt-2 max-h-40 overflow-auto">
              {preview.items.map((r) => (
                <li key={`${r.position_id}:${r.pnl_date}`}>
                  {r.pnl_date} · {r.external_position_id ?? r.position_id} ·{' '}
                  {r.currency} · 淨損益 {pnlMoney(r.net_pnl)}
                </li>
              ))}
            </ul>
          )}
        </output>
      )}
    </details>
  );
}
