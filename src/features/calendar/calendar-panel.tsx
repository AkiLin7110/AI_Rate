import { useState } from 'react';
import {
  button,
  countryNames,
  input,
  Panel,
} from '../../shared/workspace-helpers';
import {
  calendarMonthLayout,
  shiftCalendarMonth,
} from '../macro/wage-calendar-data';
import { calendarCheckedAt, calendarSchedule } from './calendar-schedule';
import {
  calendarEventDate,
  calendarEventInMonth,
  calendarEventOnDay,
  filterCalendarEvents,
  unifiedCalendarEvents,
} from './calendar-data';
import {
  calendarCountries,
  calendarTypes,
  type CalendarEvent,
  type CalendarType,
} from './calendar-types';

const typeColors: Record<CalendarType, string> = {
  economic: 'border-sky-200 bg-sky-50 text-sky-900',
  'central-bank': 'border-violet-200 bg-violet-50 text-violet-900',
  fiscal: 'border-amber-200 bg-amber-50 text-amber-900',
  auction: 'border-teal-200 bg-teal-50 text-teal-900',
  election: 'border-rose-200 bg-rose-50 text-rose-900',
  wages: 'border-indigo-200 bg-indigo-50 text-indigo-900',
};
const allEvents = unifiedCalendarEvents();

function EventCard({ event }: { event: CalendarEvent }) {
  return (
    <article
      className="min-w-0 rounded-lg border bg-white p-3"
      data-calendar-event={event.id}
    >
      <p className="text-xs font-semibold text-slate-600">
        {countryNames[event.country]} · {calendarEventDate(event)}
      </p>
      <span
        className={`mt-2 inline-block rounded border px-2 py-0.5 text-xs ${typeColors[event.type]}`}
      >
        {calendarTypes[event.type]}
      </span>
      <h3 className="mt-2 text-sm font-semibold">{event.title}</h3>
      <p className="mt-1 text-xs leading-5 text-slate-600">{event.detail}</p>
      {!!event.appliesTo?.length && (
        <p className="mt-1 text-xs text-violet-800">
          共通事件 · 亦適用{' '}
          {event.appliesTo.map((code) => countryNames[code]).join('、')}
        </p>
      )}
      <p className="mt-2 text-xs text-slate-500">
        已公布 · 日期核對 {event.checkedAt}
      </p>
      <div className="mt-1 flex flex-wrap gap-2">
        {event.sources.map((source) => (
          <a
            key={source.url}
            className="break-words text-xs text-cyan-800 underline"
            href={source.url}
            target="_blank"
            rel="noreferrer"
          >
            {source.name} ↗
          </a>
        ))}
      </div>
    </article>
  );
}

export function CalendarPanel({
  country,
  initialType = 'all',
}: {
  country: string;
  initialType?: string;
}) {
  const [market, setMarket] = useState(country);
  const [type, setType] = useState(initialType);
  const [month, setMonth] = useState(calendarCheckedAt.slice(0, 7));
  const [day, setDay] = useState('');
  const events = filterCalendarEvents(allEvents, market, type);
  const inMonth = events.filter((event) => calendarEventInMonth(event, month));
  const dayEvents = inMonth.filter((event) => event.precision === 'day');
  const monthly = inMonth.filter((event) => event.precision === 'month');
  const excluded = filterCalendarEvents(
    calendarSchedule.filter(
      (event) =>
        event.status !== 'published' || event.dateVerification !== 'verified',
    ),
    market,
    type,
  );
  const { first, length } = calendarMonthLayout(month);
  const chooseType = (value: string) => {
    setType(value);
    setDay('');
  };
  const chooseMonth = (value: string) => {
    setMonth(value);
    setDay('');
  };
  return (
    <section aria-label="統一事件 Calendar" className="min-w-0 space-y-4">
      <Panel title="Calendar · 各國事件日曆">
        <p className="text-sm leading-6 text-slate-600">
          經濟數據發布、央行會議、財政、標售、選舉及調薪協商統一查閱，每筆保留來源與核對日。僅月份排程另列；未核實、官方暫定、取消及推估日期不填入日曆。日期依來源所在地，不推定發布時刻。
        </p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600">
            國家／地區
            <select
              aria-label="Calendar 國家"
              className={`${input} mt-1`}
              value={market}
              onChange={(event) => {
                setMarket(event.target.value);
                setDay('');
              }}
            >
              <option value="all">全部市場</option>
              {calendarCountries.map((code) => (
                <option key={code} value={code}>
                  {countryNames[code]} {code}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs text-slate-600">
            事件類型
            <select
              aria-label="Calendar 事件類型"
              className={`${input} mt-1`}
              value={type}
              onChange={(event) => chooseType(event.target.value)}
            >
              <option value="all">全部類型</option>
              {Object.entries(calendarTypes).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs text-slate-600">
            月份
            <input
              aria-label="Calendar 月份"
              type="month"
              className={`${input} mt-1`}
              value={month}
              onChange={(event) => {
                if (/^\d{4}-(0[1-9]|1[0-2])$/.test(event.target.value))
                  chooseMonth(event.target.value);
              }}
            />
          </label>
          <button
            className={button}
            aria-label="上一個月"
            onClick={() => chooseMonth(shiftCalendarMonth(month, -1))}
          >
            ←
          </button>
          <button
            className={button}
            aria-label="下一個月"
            onClick={() => chooseMonth(shiftCalendarMonth(month, 1))}
          >
            →
          </button>
          <button
            className={button}
            onClick={() => chooseMonth(calendarCheckedAt.slice(0, 7))}
          >
            回查月份
          </button>
          <button
            className={button}
            onClick={() => {
              setMarket('all');
              chooseType('all');
            }}
          >
            清除篩選
          </button>
        </div>
        <p
          className="mt-3 text-xs text-slate-500"
          aria-live="polite"
          data-testid="calendar-count"
        >
          排程核對 {calendarCheckedAt} ·{' '}
          {market === 'all' ? '七市場' : countryNames[market]} · 本月{' '}
          {inMonth.length} 筆／已收錄 {events.length} 筆（跨日會議算一筆）。ECB
          共通政策在適用國可見，全部市場只列一次。
        </p>
        <div
          role="group"
          className="mt-3 flex flex-wrap gap-2"
          aria-label="事件類型快速篩選"
        >
          {Object.entries(calendarTypes).map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={type === key}
              onClick={() => chooseType(type === key ? 'all' : key)}
              className={`rounded border px-3 py-1.5 text-sm transition hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 ${typeColors[key as CalendarType]} ${type === key ? 'font-semibold ring-2 ring-current' : ''}`}
            >
              {label}
            </button>
          ))}
        </div>
      </Panel>
      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[1.2fr_1fr]">
        <Panel title={`${month} · 月曆`}>
          <div
            className="grid grid-cols-7 gap-1 text-center text-xs"
            aria-label="事件日期月曆"
          >
            {['一', '二', '三', '四', '五', '六', '日'].map((label) => (
              <div key={label} className="p-2 font-semibold text-slate-500">
                {label}
              </div>
            ))}
            {Array.from({ length: first }, (_, index) => (
              <div key={`blank-${index}`} />
            ))}
            {Array.from({ length }, (_, index) => {
              const date = `${month}-${String(index + 1).padStart(2, '0')}`;
              const rows = dayEvents.filter((event) =>
                calendarEventOnDay(event, date),
              );
              return (
                <button
                  key={date}
                  className={`min-h-20 min-w-0 overflow-hidden rounded-lg border p-1 text-left sm:min-h-28 ${day === date ? 'border-cyan-700 bg-cyan-50' : 'bg-white'}`}
                  aria-label={`${date}，${rows.length} 筆已核實事件`}
                  aria-pressed={day === date}
                  onClick={() => setDay(day === date ? '' : date)}
                >
                  <span className="font-semibold">{index + 1}</span>
                  {rows.slice(0, 2).map((event) => (
                    <span
                      key={event.id}
                      className={`mt-1 line-clamp-2 break-words rounded border p-0.5 text-[10px] leading-3 ${typeColors[event.type]}`}
                      title={`${countryNames[event.country]} · ${event.title}`}
                    >
                      {countryNames[event.country]} · {event.title}
                    </span>
                  ))}
                  {rows.length > 2 && (
                    <span className="mt-1 block text-[10px] text-slate-600">
                      另 {rows.length - 2} 筆
                    </span>
                  )}
                </button>
              );
            })}
          </div>
          <p className="mt-3 text-xs leading-5 text-slate-500">
            點日期查看當天全部事件；跨日會議涵蓋已公布的起訖日。沒有事件表示本版未收錄核實日期，並非當天沒有事件。
          </p>
          {day && (
            <button className={`${button} mt-2`} onClick={() => setDay('')}>
              顯示本月全部事件
            </button>
          )}
        </Panel>
        <Panel title={day ? `${day} · 已核實事件` : `${month} · 已核實事件`}>
          <div
            className="max-h-[36rem] space-y-3 overflow-y-auto"
            aria-label="本月確切日期事件"
          >
            {dayEvents
              .filter((event) => !day || calendarEventOnDay(event, day))
              .map((event) => (
                <EventCard key={event.id} event={event} />
              ))}
            {!dayEvents.some(
              (event) => !day || calendarEventOnDay(event, day),
            ) && (
              <p className="text-sm text-slate-500">
                此範圍沒有已核實確切日的事件。
              </p>
            )}
          </div>
          <section className="mt-4 border-t pt-3" aria-label="僅月份排程">
            <h3 className="mb-2 text-sm font-semibold">
              本月排程 · 未公布確切日
            </h3>
            <div className="space-y-3">
              {monthly.map((event) => (
                <EventCard key={event.id} event={event} />
              ))}
              {!monthly.length && (
                <p className="text-xs text-slate-500">
                  本月沒有已核實的月份排程。
                </p>
              )}
            </div>
          </section>
        </Panel>
      </div>
      <Panel title="已收錄排程索引">
        <p className="mb-3 text-xs text-slate-500">
          依目前國家與類型篩選，涵蓋本版已核實的歷史與未來排程；點選月份跳轉。此為來源回查快照，非即時更新或完整事件名冊。
        </p>
        <ul
          className="max-h-[32rem] space-y-2 overflow-y-auto"
          aria-label="已核實事件排程索引"
        >
          {events.map((event) => (
            <li
              key={event.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3"
            >
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">
                  {countryNames[event.country]} · {event.title}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {calendarEventDate(event)} · {calendarTypes[event.type]}
                </p>
                <div className="flex flex-wrap gap-2">
                  {event.sources.map((source) => (
                    <a
                      key={source.url}
                      className="text-xs text-cyan-800 underline"
                      href={source.url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {source.name} ↗
                    </a>
                  ))}
                </div>
              </div>
              <button
                className={button}
                onClick={() => chooseMonth(event.date.slice(0, 7))}
                aria-label={`查看 ${event.title} 的月份`}
              >
                查看月份
              </button>
            </li>
          ))}
          {!events.length && (
            <li className="text-sm text-slate-500">
              此篩選尚無已收錄的核實日期；未公布的日期不自動推算。
            </li>
          )}
        </ul>
      </Panel>
      <details className="rounded-xl border bg-white p-4 text-sm">
        <summary className="cursor-pointer font-semibold">
          未入曆與取消項目 · {excluded.length} 筆
        </summary>
        <p className="mt-2 text-xs leading-5 text-slate-500">
          僅列明原因與來源。原財政頁的季節窗口、TBC、年度慣例及未核實發布日不轉成日曆事件。
        </p>
        <ul className="mt-3 space-y-3" aria-label="未入曆項目">
          {excluded.map((event) => (
            <li key={event.id} className="rounded border p-3">
              <p className="font-semibold">
                {countryNames[event.country]} · {event.title}
              </p>
              <p className="mt-1 text-xs leading-5 text-slate-600">
                {event.detail}
              </p>
              {event.sources.map((source) => (
                <a
                  key={source.url}
                  className="mt-1 mr-3 inline-block text-xs text-cyan-800 underline"
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {source.name} ↗
                </a>
              ))}
            </li>
          ))}
          {!excluded.length && (
            <li className="text-xs text-slate-500">
              本版未另列此篩選的排除項目；不代表所有事件均已核實。
            </li>
          )}
        </ul>
      </details>
    </section>
  );
}
