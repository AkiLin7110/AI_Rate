import { apiRequest } from '@/shared/api-client';
import { useCallback, useEffect, useState, useRef } from 'react';
import { Panel, button } from '../../shared/workspace-helpers';
import type { Overview } from '../../shared/types/dashboard-types';
import type { RecordData } from '../workspace/workspace-types';

export function WorkspaceDataStatus({
  api,
  connection,
  onConnectionChange,
}: {
  api: string;
  connection?: Overview['connection'] | null;
  onConnectionChange?: (connection: Overview['connection']) => void;
}) {
  const controller = useRef<AbortController | null>(null);
  const [loading, setLoading] = useState(false);
  const [health, setHealth] = useState<{
    status: string;
    connection?: Overview['connection'];
  } | null>(null);
  const [jobs, setJobs] = useState<RecordData[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const load = useCallback(async () => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    setLoading(true);
    const r = await Promise.allSettled([
      apiRequest<{
        status: string;
        connection?: Overview['connection'];
      }>(api, '/health', undefined, 'GET', { signal: abort.signal }),
      apiRequest<{ items: RecordData[] }>(
        api,
        '/refresh-jobs',
        undefined,
        'GET',
        { signal: abort.signal },
      ),
    ]);
    if (abort.signal.aborted) return;
    setLoading(false);
    setHealth(r[0].status === 'fulfilled' ? r[0].value : null);
    if (r[0].status === 'fulfilled' && r[0].value.connection)
      onConnectionChange?.(r[0].value.connection);
    setJobs(r[1].status === 'fulfilled' ? r[1].value.items : []);
    setErrors(
      r.flatMap((x, i) =>
        x.status === 'rejected'
          ? [`${i === 0 ? '來源連線' : '更新工作'}：${x.reason}`]
          : [],
      ),
    );
  }, [api, onConnectionChange]);
  useEffect(() => {
    queueMicrotask(() => {
      void load();
    });
    return () => controller.current?.abort();
  }, [load]);
  const currentConnection = connection ?? health?.connection;
  return (
    <Panel title="來源連線與更新工作">
      <button disabled={loading} className={button} onClick={() => void load()}>
        重載服務與工作狀態
      </button>
      {errors.map((e) => (
        <p key={e} role="alert" className="mt-2 text-sm text-red-700">
          {e}
        </p>
      ))}
      {(health || connection) && (
        <p className="my-3 text-sm">
          本機 API：{health?.status ?? '狀態載入中'} · 行情連線：
          {currentConnection?.connected
            ? '已連線（仍須逐筆核實）'
            : currentConnection?.checking
              ? '檢查中'
              : '未連線'}{' '}
          · {currentConnection?.message}
        </p>
      )}
      <div className="mt-3 max-h-80 overflow-y-auto">
        {jobs.map((j) => (
          <article key={j.id} className="mb-2 rounded border p-3 text-sm">
            <strong>
              {j.status} · {j.id}
            </strong>
            <p>{j.message}</p>
            <p className="text-xs text-slate-500">
              {j.created_at} · 最後更新 {j.updated_at}
            </p>
          </article>
        ))}
        {!jobs.length && <p className="text-sm">尚無可讀取的更新工作。</p>}
      </div>
    </Panel>
  );
}
