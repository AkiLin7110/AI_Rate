import { useCallback, useEffect, useMemo, useState } from 'react';
import { ChartNoAxesCombined, RefreshCw } from 'lucide-react';
import { apiRequest, createMutationClient } from '@/shared/api-client';
import { button, input } from '@/shared/workspace-helpers';
import type { RecordData } from '../workspace/workspace-types';
import { PositionBbgRefresh } from './bloomberg-position-pnl';
import { pnlPeriods, pnlTone } from './pnl-period-cards';
import { FolderPnlPanel } from './folder-pnl-panel';
import {
  PositionOverview,
  type PositionOverviewData,
} from './position-overview';
import { pnlMoney, taipeiDate } from './position-pnl-types';

type Execution = {
  id: string;
  executed_at: string;
  action: string;
  rate: number;
  dv01: number;
  fees: number;
  voided_at: string | null;
  execution_ref: string;
};
type Leg = RecordData & {
  executions: Execution[];
  execution_state: {
    remaining_dv01: number;
    weighted_entry: number | null;
    entry_basis: number | null;
    exit_rate: number | null;
    realized_pnl: number;
    fees: number;
  } | null;
  pnl_by_currency: Record<string, Record<string, number | null>>;
  pnl: Record<string, number | null>;
  pnl_message: string;
};
export type CurveGroup = {
  id: string;
  group_code: string;
  name: string;
  status: string;
  legs: Leg[];
  amounts: {
    currency: string;
    metrics: Record<
      string,
      { value: number | null; available: number; total: number }
    >;
  }[];
};
const periods = [...pnlPeriods, ['lifetime', '開倉至今']] as const;
const actions: Record<string, string> = {
  open: '開倉',
  add: '加碼',
  reduce: '減碼',
  close: '平倉',
};

export function PositionGroups({
  api,
  positions,
  sourceId,
  revision = 0,
  onChanged,
  onGroups,
}: {
  api: string;
  positions: RecordData[];
  sourceId?: string;
  revision?: number;
  onChanged: () => Promise<void>;
  onGroups: (groups: CurveGroup[]) => void;
}) {
  const [groups, setGroups] = useState<CurveGroup[]>([]);
  const [overview, setOverview] = useState<PositionOverviewData | null>(null);
  const [loadedContext, setLoadedContext] = useState('');
  const [asOf, setAsOf] = useState(taipeiDate);
  const [source, setSource] = useState('bloomberg');
  const [version, setVersion] = useState(0);
  const bbgUpdated = useCallback(() => setVersion((v) => v + 1), []);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [page, setPage] = useState(0);
  const mutate = useMemo(() => createMutationClient(api), [api]);
  useEffect(() => {
    if (source === 'folder') return;
    const controller = new AbortController();
    const query = new URLSearchParams({ as_of: asOf, source });
    if (sourceId) query.set('trade_sheet_id', sourceId);
    queueMicrotask(() => {
      setLoading(true);
      setError('');
    });
    void apiRequest<{ items: CurveGroup[]; overview: PositionOverviewData }>(
      api,
      `/position-groups?${query}`,
      undefined,
      'GET',
      { signal: controller.signal },
    )
      .then((data) => {
        if (!controller.signal.aborted) {
          setGroups(data.items);
          setOverview(data.overview);
          setLoadedContext(`${asOf}|${source}|${sourceId ?? ''}`);
          onGroups(data.items);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [api, asOf, source, sourceId, positions, version, revision, onGroups]);
  const visibleGroups =
    !error && loadedContext === `${asOf}|${source}|${sourceId ?? ''}`
      ? groups
      : [];
  const changed = async () => {
    await onChanged();
    setVersion((v) => v + 1);
  };
  const create = async (e: React.SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await mutate('/position-groups', { name, position_ids: selected });
      setName('');
      setSelected([]);
      await changed();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };
  const available = positions.filter(
    (p) => !p.group_id && (!sourceId || p.linked_trade_sheet_id === sourceId),
  );
  const panelClass = 'mb-6 min-w-0 space-y-4 border-y border-slate-200 py-5';
  const header = (
    <div className="@container">
      <div className="grid items-center gap-3 @min-[54rem]:grid-cols-[1fr_auto]">
        <div className="flex items-center gap-3">
          <span className="rounded-xl bg-cyan-50 p-2.5 text-cyan-800">
            <ChartNoAxesCombined size={22} aria-hidden="true" />
          </span>
          <div>
            <h3 className="text-lg font-semibold text-slate-900">績效總覽</h3>
            <p className="text-xs text-slate-500">
              依損益來源查看績效，並核對交易簿、債券組合或部位明細。
            </p>
          </div>
        </div>
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2 text-xs font-medium text-slate-600 @min-[33rem]:grid-cols-[10.5rem_auto_8.5rem_auto] @min-[33rem]:justify-start">
          <label className="min-w-0">
            統計日期
            <input
              aria-label="組合統計日期"
              type="date"
              className={`${input} @max-[18rem]:px-2!`}
              value={asOf}
              max={taipeiDate()}
              onChange={(e) => {
                setAsOf(e.target.value);
                setPage(0);
              }}
            />
          </label>
          <button
            type="button"
            className={button}
            onClick={() => {
              setAsOf(taipeiDate());
              setPage(0);
            }}
          >
            今天
          </button>
          <label className="min-w-0 @min-[33rem]:ml-2">
            損益來源
            <select
              aria-label="組合損益來源"
              className={input}
              value={source}
              onChange={(e) => setSource(e.target.value)}
            >
              <option value="bloomberg">BBG 估算</option>
              <option value="folder">人工帳本</option>
              <option value="manual">手動登錄</option>
            </select>
          </label>
          <button
            type="button"
            className="flex min-h-[42px] cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-slate-800 px-3 text-sm font-semibold text-white hover:bg-cyan-900 disabled:opacity-50"
            onClick={() => setVersion((v) => v + 1)}
            disabled={busy}
          >
            <RefreshCw
              size={15}
              aria-hidden="true"
              className="@max-[18rem]:hidden"
            />
            重新整理總覽
          </button>
        </div>
      </div>
      {source === 'bloomberg' && (
        <PositionBbgRefresh
          api={api}
          asOf={asOf}
          sourceId={sourceId}
          onUpdated={bbgUpdated}
        />
      )}
    </div>
  );
  if (source === 'folder') {
    return (
      <section aria-label="Curve 組合總覽" className={panelClass}>
        {header}
        <FolderPnlPanel
          api={api}
          asOf={asOf}
          revision={version}
          sourceId={sourceId}
        />
      </section>
    );
  }
  return (
    <section aria-label="Curve 組合總覽" className={panelClass}>
      {header}
      <details className="text-xs leading-relaxed text-slate-600">
        <summary className="w-fit cursor-pointer font-medium text-cyan-800">
          估值口徑與資料範圍
        </summary>
        <p className="mt-2">
          BBG 與手動登錄分開顯示。BBG
          開倉至今需完整逐批成交；固定規模回放無此數值。已登錄批次成本納入逐批回放，carry
          需另核對。累積圖為本年可用損益，缺資料不補零。
        </p>
      </details>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          組合資料讀取／保存失敗：{error}
        </p>
      )}
      {!error && (
        <PositionOverview
          api={api}
          data={
            loadedContext === `${asOf}|${source}|${sourceId ?? ''}`
              ? overview
              : null
          }
          asOf={asOf}
          source={source}
        />
      )}
      <h4 className="font-semibold">Curve 組合總覽</h4>
      {loading ? (
        <output className="block text-sm">讀取組合損益中…</output>
      ) : !groups.length && !error ? (
        <p className="text-sm text-slate-500">
          尚無組合。可選既有部位建立，或從多腿交易計畫確認成交時自動建立。
        </p>
      ) : null}
      {visibleGroups
        .slice(
          Math.min(page, Math.max(0, Math.ceil(visibleGroups.length / 8) - 1)) *
            8,
          (Math.min(
            page,
            Math.max(0, Math.ceil(visibleGroups.length / 8) - 1),
          ) +
            1) *
            8,
        )
        .map((group) => (
          <article
            key={group.id}
            aria-label={group.name}
            className="min-w-0 rounded-2xl bg-slate-50 p-3 sm:p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <h4 className="font-semibold">{group.name}</h4>
                <p className="break-all text-xs text-slate-500">
                  {group.group_code}
                </p>
              </div>
              <span className="rounded-md bg-cyan-100/60 px-2 py-1 text-xs font-medium text-cyan-900">
                {group.legs.length} 腿 ·{' '}
                {
                  (
                    {
                      active: '持倉中',
                      partial: '部分平倉',
                      closed: '已平倉',
                      empty: '待加入部位',
                    } as Record<string, string>
                  )[group.status]
                }
              </span>
            </div>
            {group.amounts.map((native) => (
              <div key={native.currency} className="mt-3">
                <p className="text-xs font-semibold">
                  {native.currency} ·{' '}
                  {source === 'manual' ? '手動登錄' : 'BBG 估算'}
                </p>
                <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
                  {periods.map(([key, label]) => {
                    const metric = native.metrics[key];
                    return (
                      <div
                        key={key}
                        className="rounded-lg border border-slate-200 bg-white p-3 tabular-nums"
                      >
                        <p className="text-xs text-slate-500">{label}</p>
                        <p
                          className={`my-1 text-sm font-semibold wrap-anywhere ${pnlTone(metric.value)}`}
                        >
                          {metric.value == null
                            ? '尚無資料'
                            : pnlMoney(metric.value)}
                        </p>
                        <p className="text-xs text-slate-500">
                          {metric.available}/{metric.total} 腿有資料
                          {metric.available < metric.total &&
                          metric.available > 0
                            ? ' · 部分小計'
                            : ''}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            <details className="mt-3">
              <summary className="w-fit cursor-pointer text-sm font-medium text-cyan-800">
                展開各腿與逐批成交
              </summary>
              <div className="mt-2 space-y-2">
                {group.legs.map((leg) => (
                  <details
                    key={leg.id}
                    className="min-w-0 rounded border bg-white p-3"
                  >
                    <summary className="cursor-pointer text-sm font-semibold">
                      {leg.ticker} ·{' '}
                      {Number(leg.direction) === -1
                        ? 'Short／Pay'
                        : 'Long／Receive'}{' '}
                      · {leg.status === 'closed' ? '已平倉' : '持倉中'}
                    </summary>
                    <p className="mt-2 break-all text-xs text-slate-500">
                      部位編號 {leg.external_position_id} · {leg.currency} ·{' '}
                      {leg.execution_state ? '加權成交' : '成交'}{' '}
                      {leg.execution_state?.entry_basis != null
                        ? Number(leg.execution_state.entry_basis.toFixed(6))
                        : leg.entry_price}
                      {leg.bbg_model === 'yield_dv01' ? '%' : ''} · 平倉{' '}
                      {(leg.execution_state
                        ? leg.execution_state.exit_rate
                        : leg.exit_rate) == null
                        ? '—'
                        : `${leg.execution_state ? leg.execution_state.exit_rate : leg.exit_rate}%`}
                    </p>
                    <div className="my-2 grid grid-cols-1 gap-2 text-sm sm:grid-cols-2 lg:grid-cols-5">
                      {periods.map(([key, label]) => (
                        <p key={key}>
                          {label}：
                          {leg.pnl[key] == null
                            ? '尚無資料'
                            : pnlMoney(leg.pnl[key])}
                        </p>
                      ))}
                    </div>
                    {Object.entries(leg.pnl_by_currency)
                      .filter(([currency]) => currency !== leg.currency)
                      .map(([currency, values]) => (
                        <div key={currency} className="my-2 text-xs">
                          <p>歷史帳本幣別 {currency}</p>
                          {periods.map(([key, label]) => (
                            <span key={key} className="mr-3 inline-block">
                              {label}：
                              {values[key] == null
                                ? '尚無資料'
                                : pnlMoney(values[key])}
                            </span>
                          ))}
                        </div>
                      ))}
                    <p className="text-xs text-slate-500">{leg.pnl_message}</p>
                    {leg.execution_state && (
                      <p className="my-2 text-sm">
                        剩餘 DV01{' '}
                        {leg.execution_state.remaining_dv01.toLocaleString()}
                        ／bp · 加權成交利率{' '}
                        {leg.execution_state.weighted_entry == null
                          ? '—'
                          : `${Number(leg.execution_state.weighted_entry.toFixed(6))}%`}{' '}
                        · 累計已平倉價差{' '}
                        {pnlMoney(leg.execution_state.realized_pnl)}{' '}
                        {leg.currency} · 已登錄成本{' '}
                        {pnlMoney(leg.execution_state.fees)}
                      </p>
                    )}
                    <p className="mt-2 text-xs text-slate-500">
                      逐批已平倉價差為線性試算，與上方所選來源分開核對；未自動寫入手動登錄。
                    </p>
                    <ul
                      className="mt-2 space-y-2 text-xs"
                      aria-label={`${leg.ticker} 成交批次`}
                    >
                      {leg.executions.map((fill) => (
                        <li
                          key={fill.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 p-2"
                        >
                          <span>
                            {fill.executed_at.replace('T', ' ')} ·{' '}
                            {actions[fill.action]} · {fill.rate}% · DV01{' '}
                            {fill.dv01.toLocaleString()}／bp · 成本 {fill.fees}
                            {fill.voided_at ? ' · 已作廢' : ''}
                          </span>
                          {!fill.voided_at && (
                            <button
                              className={button}
                              disabled={busy}
                              onClick={async () => {
                                setBusy(true);
                                setError('');
                                try {
                                  await mutate(
                                    `/position-executions/${fill.id}/void`,
                                    {},
                                  );
                                  await changed();
                                } catch (e) {
                                  setError(String(e));
                                } finally {
                                  setBusy(false);
                                }
                              }}
                            >
                              作廢成交
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>
                    {leg.execution_state &&
                    leg.execution_state.remaining_dv01 === 0 ? (
                      <p className="mt-2 text-xs text-slate-500">
                        此腿已全平；新一輪交易請建立新部位與組合。
                      </p>
                    ) : leg.bbg_model === 'yield_dv01' ? (
                      <ExecutionForm
                        key={leg.id}
                        leg={leg}
                        asOf={asOf}
                        api={api}
                        onChanged={changed}
                      />
                    ) : (
                      <p className="mt-2 text-xs text-slate-500">
                        逐批利率成交需先在編輯部位設定利率 DV01 模式。
                      </p>
                    )}
                  </details>
                ))}
              </div>
            </details>
          </article>
        ))}
      {groups.length > 8 && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <button
            className={button}
            disabled={!page}
            onClick={() => setPage((p) => p - 1)}
          >
            上一頁組合
          </button>
          {Math.min(page + 1, Math.ceil(groups.length / 8))}/
          {Math.ceil(groups.length / 8)}
          <button
            className={button}
            disabled={(page + 1) * 8 >= groups.length}
            onClick={() => setPage((p) => p + 1)}
          >
            下一頁組合
          </button>
        </div>
      )}
      <details onToggle={(event) => setCreateOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-medium">
          建立組合／選擇既有部位
        </summary>
        {createOpen && (
          <form
            aria-label="建立 Curve 組合"
            className="mt-3 space-y-3"
            onSubmit={create}
          >
            <label className="block text-sm">
              組合名稱
              <input
                className={input}
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <fieldset className="max-h-48 overflow-y-auto">
              <legend className="text-sm">
                選擇未分組部位（可先建立空組合）
              </legend>
              {available.map((p) => (
                <label
                  key={p.id}
                  className="flex items-center gap-2 py-1 text-sm"
                >
                  <input
                    type="checkbox"
                    aria-label={`加入 ${p.ticker} ${p.external_position_id}`}
                    checked={selected.includes(p.id!)}
                    onChange={(e) =>
                      setSelected((previous) =>
                        e.target.checked
                          ? [...previous, p.id!]
                          : previous.filter((id) => id !== p.id),
                      )
                    }
                  />
                  {p.ticker} · {p.external_position_id} · {p.currency}
                </label>
              ))}
            </fieldset>
            <button className={button} disabled={busy}>
              建立組合
            </button>
          </form>
        )}
      </details>
    </section>
  );
}

function ExecutionForm({
  leg,
  asOf,
  api,
  onChanged,
}: {
  leg: Leg;
  asOf: string;
  api: string;
  onChanged: () => Promise<void>;
}) {
  const [action, setAction] = useState(
    leg.execution_state?.remaining_dv01 ? 'add' : 'open',
  );
  const [stamp, setStamp] = useState(`${asOf}T00:00`);
  const [rate, setRate] = useState('');
  const [size, setSize] = useState('');
  const [fees, setFees] = useState('0');
  const [ref, setRef] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const mutate = useMemo(() => createMutationClient(api), [api]);
  return (
    <details className="mt-3">
      <summary className="cursor-pointer text-sm font-medium">
        新增逐批成交
      </summary>
      <form
        aria-label={`${leg.ticker} 逐批成交`}
        className="mt-2 space-y-2"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError('');
          try {
            await mutate('/position-executions', {
              position_id: leg.id,
              executed_at: stamp,
              action,
              rate,
              dv01: size,
              fees,
              execution_ref: ref,
            });
            setRate('');
            setSize('');
            setRef('');
            await onChanged();
          } catch (e) {
            setError(String(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <p className="text-xs text-slate-500">
          依時間順序從首批開倉登錄；每批填該次增加／減少的
          DV01。此處保存成交，BBG 更新後依實際批次回放。
        </p>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          <label className="text-sm">
            成交時間（台北）
            <input
              className={input}
              type="datetime-local"
              required
              value={stamp}
              onChange={(e) => setStamp(e.target.value)}
            />
          </label>
          <label className="text-sm">
            成交動作
            <select
              className={input}
              aria-label="成交動作"
              value={action}
              onChange={(e) => setAction(e.target.value)}
            >
              {Object.entries(actions).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            本批成交利率（%）
            <input
              className={input}
              type="number"
              step="any"
              required
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
          </label>
          <label className="text-sm">
            本批 DV01（原幣／bp）
            <input
              className={input}
              type="number"
              min="0.00000001"
              step="any"
              required
              value={size}
              onChange={(e) => setSize(e.target.value)}
            />
          </label>
          <label className="text-sm">
            本批成本（原幣）
            <input
              className={input}
              type="number"
              min="0"
              step="any"
              required
              value={fees}
              onChange={(e) => setFees(e.target.value)}
            />
          </label>
          <label className="text-sm">
            成交編號（可留空）
            <input
              className={input}
              maxLength={120}
              value={ref}
              onChange={(e) => setRef(e.target.value)}
            />
          </label>
        </div>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <button className={button} disabled={busy}>
          保存逐批成交
        </button>
      </form>
    </details>
  );
}
