import { useState } from 'react';

type TodayReport = {
  report_id: string;
  title: string;
  source_name: string;
  source_url: string;
  published_date: string;
  published_today: boolean;
  activity_label: string;
  change_type: 'new' | 'changed' | 'record_updated' | 'published_only';
  activity_at: string | null;
  included_in_consensus: boolean;
  used_in_evidence: boolean;
};
export type TodayReports = {
  day: string;
  timezone: string;
  new_count: number;
  changed_count: number;
  record_updated_count: number;
  published_count: number;
  items: TodayReport[];
};

export function TodayResearch({
  data,
  onOpenReport,
}: {
  data: TodayReports;
  onOpenReport: (id: string) => void;
}) {
  const [filter, setFilter] = useState('all');
  const items = data.items.filter(
    (item) =>
      filter === 'all' ||
      (filter === 'published'
        ? item.published_today
        : item.change_type === filter),
  );
  return (
    <section
      data-testid="today-research"
      className="min-w-0 rounded-xl border bg-white p-4 md:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-bold">今日研報 · {data.day}（台北）</h2>
        <label className="text-xs text-slate-600">
          顯示
          <select
            aria-label="今日研報類別"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            className="ml-2 rounded-md border bg-white p-2"
          >
            <option value="all">全部今日紀錄</option>
            <option value="new">今日入庫／新增可用</option>
            <option value="changed">刷新確認內容更新</option>
            <option value="record_updated">紀錄更新待核實</option>
            <option value="published">今日發布</option>
          </select>
        </label>
      </div>
      <p className="mt-3 text-sm text-slate-700">
        今日入庫／新增可用 {data.new_count} 篇 · 刷新確認內容更新{' '}
        {data.changed_count} 篇 · 紀錄更新待核實 {data.record_updated_count} 篇
      </p>
      <p className="mt-1 text-xs leading-relaxed text-slate-500">
        其中今日發布 {data.published_count}{' '}
        篇（可能與入庫／更新重疊）。入庫日、紀錄更新日不等於報告發布日；重複同步不冒充內容更新。本清單涵蓋所有研報，不限本期共識範圍。
      </p>
      {items.length ? (
        <ul className="mt-4 max-h-80 space-y-3 overflow-y-auto pr-1">
          {items.map((item) => (
            <li
              key={item.report_id}
              data-report-id={item.report_id}
              className="min-w-0 rounded-lg border border-slate-100 p-3"
            >
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span
                  className={`rounded-full px-2 py-1 font-medium ${item.change_type === 'record_updated' ? 'bg-amber-50 text-amber-800' : 'bg-cyan-50 text-cyan-800'}`}
                >
                  {item.activity_label}
                </span>
                {item.published_today &&
                  item.change_type !== 'published_only' && (
                    <span className="text-cyan-800">今日發布</span>
                  )}
                <span className="text-slate-500">{item.source_name}</span>
              </div>
              <button
                type="button"
                className="mt-2 block break-words text-left text-sm font-semibold text-cyan-800 underline underline-offset-2"
                onClick={() => onOpenReport(item.report_id)}
              >
                {item.title}
              </button>
              <p className="mt-2 text-xs leading-relaxed text-slate-500">
                發布 {item.published_date || '未標示'}
                {item.activity_at
                  ? ` · ${item.change_type === 'record_updated' ? '紀錄更新' : '入庫／刷新'} ${new Date(item.activity_at).toLocaleTimeString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false, hour: '2-digit', minute: '2-digit' })}（台北）`
                  : ''}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {item.used_in_evidence
                  ? '已作本期風向球原文證據'
                  : item.included_in_consensus
                    ? '已納入本期範圍，未作最新方向證據'
                    : '未納入本期共識範圍（日期／券商／可讀原版 PDF 條件）'}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
          此類別今日沒有研報紀錄。沒有紀錄不代表已完成今日刷新。
        </p>
      )}
    </section>
  );
}
