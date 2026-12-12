import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  apiRequest,
  createMutationClient,
  errorMessage,
} from '@/shared/api-client';
import { button, input } from '@/shared/workspace-helpers';
import type { RecordData } from '../workspace/workspace-types';
import { PositionPnlPanel } from './position-pnl-panel';
import { taipeiDate } from './position-pnl-types';

type Job = { id: string; status: string; message: string; progress: number };
const running = (job: Job | null) =>
  !!job && ['queued', 'running'].includes(job.status);

export function PositionPnlWorkspace(props: {
  api: string;
  positions: RecordData[];
  sourceId?: string;
}) {
  const [manual, setManual] = useState(false);
  return (
    <details
      className="mb-5 rounded-xl border p-3"
      onToggle={(event) => setManual(event.currentTarget.open)}
    >
      <summary className="cursor-pointer text-sm font-medium">
        人工損益登錄／匯入（選用，與 BBG 估算分開）
      </summary>
      {manual && <PositionPnlPanel {...props} />}
    </details>
  );
}

export function PositionBbgRefresh({
  api,
  asOf,
  sourceId,
  onUpdated,
}: {
  api: string;
  asOf: string;
  sourceId?: string;
  onUpdated: () => void;
}) {
  const [error, setError] = useState('');
  const [pollError, setPollError] = useState('');
  const [revision, setRevision] = useState(0);
  const [starting, setStarting] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const mutate = useMemo(() => createMutationClient(api), [api]);
  const generation = useRef(0);
  const load = useCallback(
    async (signal: AbortSignal) => {
      const id = ++generation.current;
      const query = new URLSearchParams({ as_of: asOf });
      if (sourceId) query.set('trade_sheet_id', sourceId);
      try {
        const next = await apiRequest<{ last_job?: Job | null }>(
          api,
          `/positions/pnl/bloomberg?${query}`,
          undefined,
          'GET',
          { signal },
        );
        if (id === generation.current && !signal.aborted) {
          setError('');
          setJob(next.last_job ?? null);
        }
      } catch (e) {
        if (id === generation.current && !signal.aborted)
          setError(errorMessage(e));
      }
    },
    [api, asOf, sourceId],
  );
  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => void load(controller.signal));
    return () => controller.abort();
  }, [load, revision]);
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
          onUpdated();
          return;
        }
      } catch (e) {
        if (controller.signal.aborted) return;
        if (++failures >= 3)
          setPollError(
            `BBG 進度暫時無法讀取，正在自動重試：${errorMessage(e)}`,
          );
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
  }, [api, jobId, jobRunning, revision, onUpdated]);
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
  return (
    <div
      aria-label="BBG 行情更新"
      className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5"
    >
      <button
        type="button"
        className={`${button} min-h-8! py-1! text-xs`}
        disabled={starting || jobRunning}
        onClick={() => void refresh()}
      >
        更新 BBG 行情
      </button>
      {job && (
        <output className="min-w-48 flex-1 text-xs leading-relaxed text-slate-600">
          {job.message}
          {jobRunning
            ? job.progress > 0
              ? ` · ${Math.round(job.progress * 100)}%`
              : ' · 等待連線確認'
            : ''}
        </output>
      )}
      {(error || pollError) && (
        <p role="alert" className="min-w-48 flex-1 text-xs text-red-700">
          {error || pollError}
          <button
            type="button"
            className={`${button} ml-2`}
            onClick={() => setRevision((v) => v + 1)}
          >
            重新取得 BBG 進度
          </button>
        </p>
      )}
    </div>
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
