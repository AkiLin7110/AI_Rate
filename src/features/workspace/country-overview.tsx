import {
  button,
  countryNames,
  Panel,
  Source,
} from '../../shared/workspace-helpers';
import { calendarEventDate } from '../calendar/calendar-data';
import { calendarCheckedAt } from '../calendar/calendar-schedule';
import { calendarTypes } from '../calendar/calendar-types';
import {
  classifyCurrentRegime,
  policyCategoryGapReason,
  taipeiSnapshotDate,
  type MacroGuideSeries,
} from '../macro/regime-classifier';
import { policyOutlook, policySignalStyles } from '../macro/policy-signals';
import { overviewCalendar, overviewDecision } from './country-overview-data';
import type { Workspace } from './workspace-types';

const anchors = [
  ['inflation', '通膨'],
  ['growth', '成長'],
  ['employment', '就業'],
  ['wages', '薪資'],
] as const;

function OverviewUpdate({
  item,
}: {
  item: Workspace['updates']['items'][number];
}) {
  return (
    <li className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
      <p className="font-semibold">{item.label}</p>
      <p className="mt-1 text-xs">
        {item.period} · {item.display}
      </p>
      {item.source_url && (
        <div className="mt-1 text-xs">
          <Source url={item.source_url} />
        </div>
      )}
    </li>
  );
}

export function CountryOverview({
  country,
  data,
  series,
  onOpenMacro,
  onOpenTab,
}: {
  country: string;
  data: Pick<Workspace, 'generated_at' | 'decisions' | 'updates'>;
  series: MacroGuideSeries[];
  onOpenMacro: (category: string) => void;
  onOpenTab: (tab: 'central-bank' | 'calendar') => void;
}) {
  const date = taipeiSnapshotDate(data.generated_at);
  const current = series.filter((row) => row.country === country);
  const regime = classifyCurrentRegime(country, current, data.generated_at);
  const outlook = policySignalStyles[policyOutlook(regime)];
  const decision = overviewDecision(country, data.decisions, date);
  const calendar = overviewCalendar(country, date);
  const updates = data.updates.items.filter((item) => item.country === country);
  return (
    <section aria-label="本國重點摘要" className="min-w-0 space-y-4">
      <Panel title={`${countryNames[country]} · 本國重點摘要`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-3xl">
            <p className="text-xs text-slate-500">
              經濟快照 {date ?? '日期待確認'} · 交易台判讀
            </p>
            <p className="mt-2 text-lg font-semibold text-slate-900">
              {regime?.name ?? '近期資料不足，等待確認'}
            </p>
            <p className="mt-1 text-sm leading-6 text-slate-600">
              {regime?.summary ?? '可進入 Macro 查閱已核實資料與缺口。'}
            </p>
          </div>
          <span
            className={`rounded-lg border px-3 py-2 text-xs font-semibold ${outlook.tone}`}
          >
            {outlook.label}
          </span>
        </div>
        <p className="mt-3 text-xs leading-5 text-slate-500">
          由通膨與實質成長組合觀察政策壓力，就業與薪資另列確認；屬條件式分析，央行實際決議見下方。完整走勢、分項與定義可由各卡進入
          Macro。
        </p>
      </Panel>
      <div
        className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
        aria-label="四項經濟重點"
      >
        {anchors.map(([category, label], index) => {
          const evidence = regime?.evidence[index];
          const available = evidence && evidence.policySignal !== 'unavailable';
          const tone =
            policySignalStyles[evidence?.policySignal ?? 'unavailable'];
          return (
            <article
              key={category}
              className={`min-w-0 rounded-xl border p-4 ${tone.tone}`}
              data-overview-category={category}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">{label}</h3>
                <span className="text-xs">{tone.label}</span>
              </div>
              <p className="mt-3 font-mono text-2xl font-bold">
                {evidence?.valueAvailable ? evidence.value : '—'}
              </p>
              <p className="mt-2 text-xs font-semibold">
                {evidence?.indicator ?? '尚無可用主序列'}
              </p>
              <p className="mt-1 text-xs leading-5">
                {evidence?.period ?? '期間待確認'}
              </p>
              <p className="mt-2 text-xs leading-5">
                {available
                  ? evidence.reading
                  : (evidence?.unavailableReason ??
                    policyCategoryGapReason(
                      category,
                      current,
                      data.generated_at,
                    ))}
              </p>
              {evidence?.statusNote && (
                <p className="mt-1 text-xs">{evidence.statusNote}</p>
              )}
              {evidence?.sourceUrl && (
                <div className="mt-2 text-xs">
                  <Source url={evidence.sourceUrl} />
                </div>
              )}
              <button
                className={`${button} mt-3 bg-white`}
                onClick={() => onOpenMacro(category)}
              >
                查看{label}完整資料
              </button>
            </article>
          );
        })}
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <Panel title="已收錄的央行決議">
          <p className="mb-3 text-xs text-slate-500">
            依資料庫最近已核對的版本顯示，決議日期與來源如下。
          </p>
          {decision ? (
            <article
              className="space-y-2 text-sm"
              data-overview-decision={decision.country}
            >
              <p className="font-semibold">
                {decision.bank} · {decision.date}
              </p>
              {['DE', 'FR', 'IT', 'ES'].includes(country) && (
                <p className="text-xs text-cyan-800">ECB 歐元區共通政策</p>
              )}
              <p className="line-clamp-4 leading-6 text-slate-700">
                {decision.summary}
              </p>
              <p className="text-xs text-slate-500">
                核對 {decision.verified_at}
              </p>
              <Source url={decision.source_url} />
            </article>
          ) : (
            <p className="text-sm text-slate-500">
              此快照尚無可用的已核對決議。
            </p>
          )}
          <button
            className={`${button} mt-3`}
            onClick={() => onOpenTab('central-bank')}
          >
            查看央行決議與分析
          </button>
        </Panel>
        <Panel title="本國最近刷新變更">
          <p className="mb-3 text-xs text-slate-500">
            刷新紀錄 {data.updates.day || '日期未提供'} · {updates.length}{' '}
            筆實際變更
          </p>
          <ul className="space-y-2" aria-label="本國刷新變更摘要">
            {updates.slice(0, 5).map((item) => (
              <OverviewUpdate key={item.entity_key} item={item} />
            ))}
            {!updates.length && (
              <li className="text-sm text-slate-500">
                本次刷新沒有本國新增或變更資料。
              </li>
            )}
          </ul>
          {updates.length > 5 && (
            <details className="mt-3 rounded-lg border p-3 text-sm">
              <summary className="cursor-pointer font-semibold">
                查看其餘 {updates.length - 5} 筆刷新變更
              </summary>
              <ul className="mt-3 space-y-2" aria-label="其餘本國刷新變更">
                {updates.slice(5).map((item) => (
                  <OverviewUpdate key={item.entity_key} item={item} />
                ))}
              </ul>
            </details>
          )}
        </Panel>
      </div>
      <Panel title="近期已核實事件">
        <p className="mb-3 text-xs text-slate-500">
          從經濟快照日期起，列接下來4筆已收錄事件。排程來源核對{' '}
          {calendarCheckedAt}；完整國家與類型篩選見 Calendar。
        </p>
        <ul className="grid gap-3 md:grid-cols-2" aria-label="近期事件摘要">
          {calendar.days.map((event) => (
            <li
              key={event.id}
              className="min-w-0 rounded-lg border p-3 text-sm"
            >
              <p className="text-xs text-cyan-800">
                {calendarEventDate(event)} · {calendarTypes[event.type]}
              </p>
              <p className="mt-1 font-semibold">{event.title}</p>
              {event.country !== country && (
                <p className="mt-1 text-xs text-slate-500">
                  {countryNames[event.country]} 共通事件
                </p>
              )}
              <div className="mt-2 flex flex-wrap gap-2">
                {event.sources.map((source) => (
                  <span key={source.url} className="text-xs">
                    <Source url={source.url} label={source.name} />
                  </span>
                ))}
              </div>
            </li>
          ))}
          {!calendar.days.length && (
            <li className="text-sm text-slate-500">
              此快照之後尚無已收錄的核實確切日期；不推定沒有事件。
            </li>
          )}
        </ul>
        {!!calendar.monthly.length && (
          <div
            className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
            aria-label="本月僅月份摘要"
          >
            <p className="font-semibold">本月僅月份排程 · 未公布確切日</p>
            {calendar.monthly.map((event) => (
              <p key={event.id} className="mt-2">
                {event.date} · {event.title}
              </p>
            ))}
            <p className="mt-2 text-slate-500">
              來源與完整月份清單見 Calendar；不放入上方確切日期排序。
            </p>
          </div>
        )}
        <button
          className={`${button} mt-3`}
          onClick={() => onOpenTab('calendar')}
        >
          開啟完整 Calendar
        </button>
      </Panel>
    </section>
  );
}
