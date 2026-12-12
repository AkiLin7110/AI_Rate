import { useState } from 'react';
import {
  button,
  countryNames,
  input,
  Panel,
} from '../../shared/workspace-helpers';
import { wageBargainingCheckedAt } from './wage-bargaining-data';
import {
  shiftCalendarMonth,
  calendarMonthLayout,
  wageCalendarEvents,
  type WageCalendarEvent,
} from './wage-calendar-data';

function EventCard({ event }: { event: WageCalendarEvent }) {
  return (
    <article
      className="rounded-lg border bg-white p-3"
      data-calendar-event={event.id}
    >
      <p className="text-xs font-semibold text-cyan-800">
        {countryNames[event.country]} · {event.kind} ·{' '}
        {event.precision === 'month'
          ? `${event.date}（僅月份，未公布日）`
          : event.date}
      </p>
      <h3 className="mt-1 text-sm font-semibold">{event.title}</h3>
      <p className="mt-1 text-xs leading-5 text-slate-600">{event.detail}</p>
      <p className="mt-2 text-xs text-slate-500">
        已公布 · 日期回查 {event.checkedAt}
      </p>
      <a
        className="mt-1 inline-block text-xs text-cyan-800 underline"
        href={event.source.url}
        target="_blank"
        rel="noreferrer"
      >
        {event.source.name} ↗
      </a>
    </article>
  );
}

export function WageCalendarPanel({ country }: { country: string }) {
  const [allMarkets, setAllMarkets] = useState(false);
  const [month, setMonth] = useState(wageBargainingCheckedAt.slice(0, 7));
  const [day, setDay] = useState('');
  const events = wageCalendarEvents().filter(
    (event) => allMarkets || event.country === country,
  );
  const inMonth = events.filter((event) => event.date.startsWith(month));
  const dayEvents = inMonth.filter((event) => event.precision === 'day');
  const monthly = inMonth.filter((event) => event.precision === 'month');
  const { first, length } = calendarMonthLayout(month);
  const chooseMonth = (value: string) => {
    setMonth(value);
    setDay('');
  };
  return (
    <section aria-label="調薪協商 Calendar" className="space-y-4">
      <Panel title="Calendar · 調薪協商與協約到期">
        <p className="text-sm leading-6 text-slate-600">
          僅放入已公布且日期已核實的協商程序與協約到期觀察清單，保留原來源與回查日。僅公布月份的事件列於月清單，不填入任何一天；慣例、推估及日期待核實項目留在
          Macro。
        </p>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <button
            className={button}
            aria-pressed={!allMarkets}
            onClick={() => {
              setAllMarkets(false);
              setDay('');
            }}
          >
            {countryNames[country]}
          </button>
          <button
            className={button}
            aria-pressed={allMarkets}
            onClick={() => {
              setAllMarkets(true);
              setDay('');
            }}
          >
            全部市場
          </button>
          <button
            className={button}
            aria-label="上一個月"
            onClick={() => chooseMonth(shiftCalendarMonth(month, -1))}
          >
            ←
          </button>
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
            aria-label="下一個月"
            onClick={() => chooseMonth(shiftCalendarMonth(month, 1))}
          >
            →
          </button>
          <button
            className={button}
            onClick={() => chooseMonth(wageBargainingCheckedAt.slice(0, 7))}
          >
            回查月份
          </button>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          排程回查 {wageBargainingCheckedAt} ·{' '}
          {allMarkets ? '七市場' : countryNames[country]} · {events.length}{' '}
          筆已核實觀察事件（非所有協約名冊）
        </p>
      </Panel>
      <div className="grid items-start gap-4 xl:grid-cols-[1.2fr_1fr]">
        <Panel title={`${month} · 月曆`}>
          <div
            className="grid grid-cols-7 gap-1 text-center text-xs"
            aria-label="協商日期月曆"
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
              const rows = dayEvents.filter((event) => event.date === date);
              return (
                <button
                  key={date}
                  className={`min-h-16 min-w-0 rounded-lg border p-1 text-left sm:min-h-24 ${day === date ? 'border-cyan-700 bg-cyan-50' : 'bg-white'}`}
                  aria-label={`${date}，${rows.length} 筆已核實事件`}
                  aria-pressed={day === date}
                  onClick={() => setDay(day === date ? '' : date)}
                >
                  <span className="font-semibold">{index + 1}</span>
                  {rows.map((event) => (
                    <span
                      key={event.id}
                      className="mt-1 block break-words text-[10px] leading-3 text-cyan-800"
                    >
                      {countryNames[event.country]} · {event.title}
                    </span>
                  ))}
                </button>
              );
            })}
          </div>
          <p className="mt-3 text-xs leading-5 text-slate-500">
            月曆格只顯示已核實的確切日。沒有事件不表示沒有談判；未核實排程不補填日期。
          </p>
        </Panel>
        <Panel title={day ? `${day} · 已核實事件` : `${month} · 已核實事件`}>
          <div className="space-y-3" aria-label="本月確切日期事件">
            {dayEvents
              .filter((event) => !day || event.date === day)
              .map((event) => (
                <EventCard key={event.id} event={event} />
              ))}
            {!dayEvents.some((event) => !day || event.date === day) && (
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
          依來源日期排列，包含歷史啟動日及未來到期日；點選月份前往查看，日期未核實的項目不列入。
        </p>
        <ul className="space-y-2" aria-label="已核實協商排程索引">
          {events.map((event) => (
            <li
              key={event.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3"
            >
              <div>
                <p className="text-sm font-semibold">
                  {countryNames[event.country]} · {event.title}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {event.date}
                  {event.precision === 'month' ? '（僅月份）' : ''} ·{' '}
                  {event.kind}
                </p>
                <a
                  className="text-xs text-cyan-800 underline"
                  href={event.source.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {event.source.name} ↗
                </a>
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
              此市場尚無已核實日期的協商或到期事件；制度慣例及查詢來源請見 Macro
              的調薪協商頁。
            </li>
          )}
        </ul>
      </Panel>
    </section>
  );
}
