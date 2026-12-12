import {
  wageCalendarEvents,
  validCalendarDay,
} from '../macro/wage-calendar-data';
import { calendarSchedule, calendarCheckedAt } from './calendar-schedule';
import {
  calendarCountries,
  calendarTypes,
  type CalendarCandidate,
  type CalendarCountry,
  type CalendarEvent,
  type CalendarType,
} from './calendar-types';

function safeSource(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password;
  } catch {
    return false;
  }
}

function validCandidate(
  row: CalendarCandidate,
  asOf: string,
): row is CalendarEvent {
  return (
    !!row.id.trim() &&
    !!row.title.trim() &&
    calendarCountries.includes(row.country) &&
    (!row.appliesTo ||
      row.appliesTo.every((code) => calendarCountries.includes(code))) &&
    Object.hasOwn(calendarTypes, row.type) &&
    row.status === 'published' &&
    row.dateVerification === 'verified' &&
    validCalendarDay(row.checkedAt) &&
    row.checkedAt <= asOf &&
    !!row.date &&
    (row.precision === 'day'
      ? validCalendarDay(row.date)
      : row.precision === 'month' &&
        /^\d{4}-(0[1-9]|1[0-2])$/.test(row.date)) &&
    (!row.endDate ||
      (row.precision === 'day' &&
        validCalendarDay(row.endDate) &&
        row.endDate >= row.date)) &&
    !!row.dateEvidence.trim() &&
    row.sources.length > 0 &&
    row.sources.every(
      (source) => !!source.name.trim() && safeSource(source.url),
    )
  );
}

/** No prose parsing or recurring-date extrapolation. Conflicting revisions fail closed. */
export function resolveCalendarEvents(
  candidates: CalendarCandidate[],
  asOf = calendarCheckedAt,
): CalendarEvent[] {
  if (!validCalendarDay(asOf)) return [];
  const byId = new Map<string, CalendarCandidate[]>();
  for (const row of candidates)
    byId.set(row.id, [...(byId.get(row.id) ?? []), row]);
  return [...byId.values()]
    .flatMap((rows) => {
      const row = rows[0];
      if (!rows.every((candidate) => validCandidate(candidate, asOf)))
        return [];
      // A duplicate must describe exactly the same event, never silently pick one revision.
      if (
        rows.some(
          (candidate) => JSON.stringify(candidate) !== JSON.stringify(row),
        )
      )
        return [];
      return [row as CalendarEvent];
    })
    .sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id));
}

export function unifiedCalendarEvents(): CalendarEvent[] {
  const wages: CalendarCandidate[] = wageCalendarEvents().map((row) => ({
    id: `wages-${row.id}`,
    country: row.country as CalendarCountry,
    type: 'wages',
    title: row.title,
    detail: `${row.kind}：${row.detail}`,
    date: row.date,
    precision: row.precision,
    status: 'published',
    dateVerification: 'verified',
    checkedAt: row.checkedAt,
    sources: [row.source],
    dateEvidence: row.when,
  }));
  return resolveCalendarEvents([...calendarSchedule, ...wages]);
}

export function filterCalendarEvents<T extends CalendarCandidate>(
  events: T[],
  country: string,
  type: string,
): T[] {
  return events.filter(
    (event) =>
      (country === 'all' ||
        event.country === country ||
        event.appliesTo?.includes(country as CalendarCountry)) &&
      (type === 'all' || event.type === (type as CalendarType)),
  );
}

export function calendarEventOnDay(event: CalendarEvent, day: string) {
  return (
    event.precision === 'day' &&
    day >= event.date &&
    day <= (event.endDate ?? event.date)
  );
}

export function calendarEventInMonth(event: CalendarEvent, month: string) {
  return event.precision === 'month'
    ? event.date === month
    : event.date <= `${month}-31` &&
        (event.endDate ?? event.date) >= `${month}-01`;
}

export function calendarEventDate(event: CalendarEvent) {
  return event.precision === 'month'
    ? `${event.date}（僅月份，未公布日）`
    : `${event.date}${event.endDate && event.endDate !== event.date ? ` ～ ${event.endDate}` : ''}`;
}
