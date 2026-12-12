import {
  calendarEventInMonth,
  filterCalendarEvents,
  unifiedCalendarEvents,
} from '../calendar/calendar-data';
import type { CalendarEvent } from '../calendar/calendar-types';
import { validCalendarDay } from '../macro/wage-calendar-data';
import type { Workspace } from './workspace-types';

/** A national central-bank summary must retain the common ECB attribution. */
export function overviewDecision(
  country: string,
  rows: Workspace['decisions'],
  asOf?: string,
) {
  if (!asOf || !validCalendarDay(asOf)) return undefined;
  const bankCountry = ['DE', 'FR', 'IT', 'ES'].includes(country)
    ? 'EA'
    : country;
  return rows
    .filter(
      (row) =>
        row.country === bankCountry &&
        ['reviewed_decision_facts', 'reviewed_summary_or_decision'].includes(
          row.verification_scope,
        ) &&
        validCalendarDay(row.date) &&
        row.date <= asOf &&
        validCalendarDay(row.verified_at.slice(0, 10)) &&
        row.verified_at.slice(0, 10) <= asOf &&
        row.source_url.startsWith('https://'),
    )
    .sort((a, b) => b.date.localeCompare(a.date))[0];
}

/** Month-only schedules are not assigned an upcoming day or mixed into daily ordering. */
export function overviewCalendar(
  country: string,
  asOf?: string,
  input: CalendarEvent[] = unifiedCalendarEvents(),
) {
  if (!asOf || !validCalendarDay(asOf)) return { days: [], monthly: [] };
  const events = filterCalendarEvents(input, country, 'all');
  return {
    days: events
      .filter(
        (event) =>
          event.precision === 'day' &&
          event.checkedAt <= asOf &&
          (event.endDate ?? event.date) >= asOf,
      )
      .sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id))
      .slice(0, 4),
    monthly: events
      .filter(
        (event) =>
          event.precision === 'month' &&
          event.checkedAt <= asOf &&
          calendarEventInMonth(event, asOf.slice(0, 7)),
      )
      .slice(0, 2),
  };
}
