import type { OfficialSource } from '../features/workspace/workspace-types';

export const countryNames: Record<string, string> = {
  US: '美國',
  UK: '英國',
  EA: '歐元區',
  DE: '德國',
  FR: '法國',
  IT: '義大利',
  ES: '西班牙',
};

export const scopes: Record<string, string> = {
  displayed_excerpt_only: '原文節錄已核對',
  official_page_description_only: '官方頁面介紹已核對',
  identity_and_cover_excerpt_only: '文件身分／封面已核對',
  reviewed_decision_facts: '決議事實已核對',
  explicit_meeting_vote_only: '指定會議投票已核對',
  reviewed_profile_summary_only: '官員摘要已核對',
  reviewed_summary_or_decision: '官方摘要／決議已核對',
};

export const button =
  'desk-button rounded-lg border px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-50';

export const input =
  'desk-input w-full min-w-0 rounded-lg border bg-white p-2 text-sm';

export function Panel({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className="desk-panel rounded-xl border bg-white p-4 shadow-sm md:p-5">
      <h2 className="desk-panel-title mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export function Missing({ reason }: { reason: string }) {
  return (
    <p className="desk-empty rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm leading-relaxed">
      {reason}
    </p>
  );
}

export function SourceLinks({ sources }: { sources: OfficialSource[] }) {
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {sources.map((source) => (
        <a
          key={source.url}
          href={source.url}
          target="_blank"
          rel="noreferrer"
          className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs text-blue-700 hover:bg-blue-50"
        >
          {source.name} ↗
        </a>
      ))}
    </div>
  );
}

export function Source({
  url,
  label = '原始來源',
}: {
  url: string;
  label?: string;
}) {
  return url ? (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="break-all text-cyan-700 underline"
    >
      {label} ↗
    </a>
  ) : null;
}
