import { ChevronRight } from 'lucide-react';
import type { CrawlerResult } from '../../shared/api-client';
import { crawlerMessage } from '../../shared/dashboard-helpers';

const names: Record<string, string> = {
  barclays: 'Barclays',
  jpm: 'JPM',
  ms: 'Morgan Stanley',
  nomura: 'Nomura',
  anz: 'ANZ',
  hsbc: 'HSBC',
  bofa: 'BofA',
  citi: 'Citi',
  bnp: 'BNP Paribas',
  sc: '渣打',
  all: '全部券商',
};
const stages: Record<string, string> = {
  edge_session: '自動同步 Edge 登入',
  edge_sso: '恢復 Edge 的 BofA SSO',
  browser: '啟動瀏覽器',
  login: '登入',
  listing: '讀取研究列表',
  pagination: '翻頁與涵蓋檢查',
  download: '下載',
  validation: '原文驗證',
  worker: '執行任務',
};

export function CrawlerResults({
  result,
  busy = false,
  onAction,
}: {
  result: CrawlerResult | null;
  busy?: boolean;
  onAction: (broker: string, mode: 'live' | 'login') => void;
}) {
  if (!result) return null;
  const rows = result.results?.length
    ? [...result.results]
    : result.broker_id && result.broker_id !== 'all'
      ? [result]
      : [];
  if (!rows.length && result.issues?.length) rows.push(result);
  if (
    result.state === 'running' &&
    result.active_broker &&
    !rows.some((r) => r.broker_id === result.active_broker)
  ) {
    rows.push({
      ...result,
      results: undefined,
      broker_id: result.active_broker,
    });
  }
  const completed = result.state !== 'running';
  const healthy = ['success', 'no_results'].includes(result.status);
  return (
    <section
      aria-label="券商更新結果"
      aria-live="polite"
      className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 text-sm"
    >
      <p className={healthy ? 'text-emerald-800' : 'text-amber-900'}>
        {crawlerMessage(result)}
      </p>
      {rows.map((row, index) => {
        const name = names[row.broker_id || ''] || row.broker_name || '券商';
        const key = `${row.broker_id}-${index}`;
        const collapsed =
          completed &&
          row.status !== 'running' &&
          !(row.mode === 'login' && row.status === 'success') &&
          !row.coverage_complete;
        const body = (
          <RowBody
            row={row}
            busy={busy}
            completed={completed}
            nestedIssues={!collapsed}
            onAction={onAction}
          />
        );
        if (collapsed)
          return (
            <details
              key={key}
              className="group rounded-lg border border-slate-200 px-3 py-2"
            >
              <summary className="flex cursor-pointer items-center gap-2">
                <ChevronRight
                  className="size-4 shrink-0 text-slate-500 transition-transform group-open:rotate-90"
                  aria-hidden="true"
                />
                <strong className="shrink-0">{name}</strong>
                <span className="shrink-0 text-xs text-amber-900">
                  涵蓋尚未完整
                </span>
                <span className="min-w-0 flex-1 truncate text-slate-700 group-open:whitespace-normal">
                  {row.message}
                </span>
                {row.counts && (
                  <span className="shrink-0 text-xs text-slate-600">
                    新增 {row.added || 0} · 失敗 {row.counts.failed || 0}
                  </span>
                )}
              </summary>
              <div className="mt-2 space-y-2">{body}</div>
            </details>
          );
        return (
          <article
            key={key}
            className="rounded-lg border border-slate-200 p-3 space-y-2"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong>{name}</strong>
              <span>
                {row.mode === 'login' && row.status === 'success'
                  ? '登入完成，尚未重新檢查報告'
                  : row.status === 'running'
                    ? stages[row.stage || ''] || '執行中'
                    : row.coverage_complete
                      ? '涵蓋檢查完成'
                      : '涵蓋尚未完整'}
              </span>
            </div>
            <p>{row.message}</p>
            {row.status === 'running' && row.current_report?.title && (
              <p className="text-xs text-slate-600">
                正在處理：{row.current_report.title}
              </p>
            )}
            {body}
          </article>
        );
      })}
    </section>
  );
}

function RowBody({
  row,
  busy,
  completed,
  nestedIssues,
  onAction,
}: {
  row: CrawlerResult;
  busy: boolean;
  completed: boolean;
  nestedIssues: boolean;
  onAction: (broker: string, mode: 'live' | 'login') => void;
}) {
  const issues = !!row.issues?.length && (
    <ul className="mt-2 space-y-3">
      {row.issues.map((problem, i) => (
        <li
          key={i}
          className={problem.skipped ? 'text-slate-600' : 'text-rose-800'}
        >
          <p>
            {problem.skipped
              ? '已略過'
              : stages[problem.stage] || problem.stage}
            ：{problem.message}
            {problem.http_status ? `（HTTP ${problem.http_status}）` : ''}
          </p>
          {problem.title && <p>{problem.title}</p>}
          {problem.detail && <p className="text-xs">{problem.detail}</p>}
          {problem.action && <p className="text-xs">{problem.action}</p>}
          {problem.url && (
            <a
              href={problem.url}
              target="_blank"
              rel="noreferrer"
              className="underline"
            >
              查看來源
            </a>
          )}
          <span className="ml-2 text-xs text-slate-500">{problem.code}</span>
        </li>
      ))}
    </ul>
  );
  return (
    <>
      {row.window?.start && (
        <p className="text-xs text-slate-600">
          本次回查：{row.window.start_date || row.window.start.slice(0, 10)} ～{' '}
          {row.window.end_date || row.window.end?.slice(0, 10)}
          {row.window.date_basis === 'publication'
            ? '（以出版日期查找，延遲上架資料可能未揭露）'
            : ''}
        </p>
      )}
      {row.window?.continuation && (
        <p className="text-xs text-slate-600">
          接續前次未完成的回查；完成後再次更新，會補查之後上架的資料。
        </p>
      )}
      {row.counts && (
        <p className="text-xs">
          發現 {row.counts.discovered || 0} · 新增 {row.added || 0} · 重複{' '}
          {row.counts.duplicates || 0} · 略過 {row.counts.skipped || 0} · 失敗{' '}
          {row.counts.failed || 0}
        </p>
      )}
      {issues &&
        (nestedIssues ? (
          <details>
            <summary className="cursor-pointer text-blue-700">
              查看明細（{row.issues!.length}）
            </summary>
            {issues}
          </details>
        ) : (
          issues
        ))}
      {completed && row.broker_id && row.broker_id !== 'all' && (
        <div className="flex gap-3">
          <button
            type="button"
            disabled={busy}
            className="text-blue-700 underline disabled:opacity-50"
            onClick={() => onAction(row.broker_id!, 'login')}
          >
            登入券商
          </button>
          <button
            type="button"
            disabled={busy}
            className="text-blue-700 underline disabled:opacity-50"
            onClick={() => onAction(row.broker_id!, 'live')}
          >
            重試更新
          </button>
        </div>
      )}
    </>
  );
}
