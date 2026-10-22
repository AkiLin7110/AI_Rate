import { Panel, Source } from '../../shared/workspace-helpers';
import { refreshStateLabels } from '../macro/observation-card';
import type { Workspace } from './workspace-types';

export function Today({
  data,
  api,
  liveRefreshMessage = '',
}: {
  data: Workspace;
  api: string;
  liveRefreshMessage?: string;
}) {
  const lastRun = data.updates.last_run;
  const isRefreshing =
    Boolean(liveRefreshMessage) || lastRun?.state === 'running';
  const refreshMessage =
    liveRefreshMessage || lastRun?.message || '正在建立刷新工作';
  return (
    <Panel title={`本日刷新內容 · ${data.updates.day}`}>
      <p className="mb-3 text-xs text-slate-500">
        今天按刷新後實際新增或變更的合格內容；統計期間可能早於今天。
      </p>
      {data.updates.items.length ? (
        <div className="grid gap-3 md:grid-cols-2">
          {data.updates.items.map((r) => (
            <article
              key={r.country + r.entity_key}
              className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm"
            >
              <strong>
                {r.country} · {r.label} ·{' '}
                {r.change_type === 'new' ? '新增' : '更新'}
              </strong>
              <p>
                {r.period} · {r.display}
              </p>
              <p className="text-xs">刷新時間 {r.refreshed_at}</p>
              <Source url={r.source_url} />
              {r.kind === 'report' && (
                <div>
                  <Source
                    url={`${api}/reports/${encodeURIComponent(r.entity_key.slice(7))}/pdf`}
                    label="原版 PDF"
                  />
                </div>
              )}
            </article>
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-500">
          {isRefreshing
            ? '刷新尚未完成；新增或變更項目將在核對後顯示。'
            : '今天尚無通過核對的新內容或變更。'}
        </p>
      )}
      {(lastRun || liveRefreshMessage) && (
        <p
          role={isRefreshing ? 'status' : undefined}
          aria-live={isRefreshing ? 'polite' : undefined}
          className={`mt-3 rounded-lg border px-3 py-2 text-xs ${isRefreshing ? 'border-cyan-200 bg-cyan-50 font-medium text-cyan-900' : 'border-slate-200 bg-slate-50 text-slate-600'}`}
        >
          {isRefreshing
            ? '正在刷新'
            : (refreshStateLabels[lastRun?.state ?? ''] ?? '最近刷新')}
          ：{refreshMessage}
        </p>
      )}
    </Panel>
  );
}
