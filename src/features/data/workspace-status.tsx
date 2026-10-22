import { apiRequest } from '@/shared/api-client';
import { useCallback, useEffect, useState } from 'react';
import { Panel, button } from '../../shared/workspace-helpers';
import type { RecordData } from '../workspace/workspace-types';

export function WorkspaceDataStatus({ api }: { api: string }) {
  const [health, setHealth] = useState<{
    status: string;
    connection?: { connected: boolean; message: string };
  } | null>(null);
  const [jobs, setJobs] = useState<RecordData[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const load = useCallback(async () => {
    const r = await Promise.allSettled([
      apiRequest<{
        status: string;
        connection?: { connected: boolean; message: string };
      }>(api, '/health'),
      apiRequest<{ items: RecordData[] }>(api, '/refresh-jobs'),
    ]);
    setHealth(r[0].status === 'fulfilled' ? r[0].value : null);
    setJobs(r[1].status === 'fulfilled' ? r[1].value.items : []);
    setErrors(
      r.flatMap((x, i) =>
        x.status === 'rejected'
          ? [`${i === 0 ? '來源連線' : '更新工作'}：${x.reason}`]
          : [],
      ),
    );
  }, [api]);
  useEffect(() => {
    queueMicrotask(() => {
      void load();
    });
  }, [load]);
  return (
    <Panel title="來源連線與更新工作">
      <button className={button} onClick={() => void load()}>
        重載服務與工作狀態
      </button>
      {errors.map((e) => (
        <p key={e} role="alert" className="mt-2 text-sm text-red-700">
          {e}
        </p>
      ))}
      {health && (
        <p className="my-3 text-sm">
          本機 API：{health.status} · 行情連線：
          {health.connection?.connected
            ? '已連線（仍須逐筆核實）'
            : '未連線'} ·{' '}
          {health.connection?.message}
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
