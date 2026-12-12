import {
  wageBargainingCheckedAt,
  wageBargainingMarkets,
  type WageBargainingMarket,
  type WageSchedule,
} from './wage-bargaining-data';

export type WageCalendarEvent = WageSchedule & {
  id: string;
  country: string;
  date: string;
  precision: 'day' | 'month';
  checkedAt: string;
};
export function validCalendarDay(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return (
    Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value
  );
}
/** Only explicitly reviewed dates enter Calendar; never parse dates out of prose. */
export function wageCalendarEvents(
  markets: Record<string, WageBargainingMarket> = wageBargainingMarkets,
  asOf = wageBargainingCheckedAt,
): WageCalendarEvent[] {
  return Object.entries(markets)
    .flatMap(([country, market]) =>
      market.schedule.flatMap((row, index) => {
        const date = row.confirmed_date;
        if (
          row.status !== '已公布' ||
          !['協商程序', '協約到期'].includes(row.kind) ||
          !date ||
          !validCalendarDay(date.checked_at) ||
          date.checked_at > asOf ||
          !row.source.url.startsWith('https://')
        )
          return [];
        const valid =
          date.precision === 'day'
            ? validCalendarDay(date.value)
            : date.precision === 'month' &&
              /^\d{4}-(0[1-9]|1[0-2])$/.test(date.value);
        if (!valid) return [];
        return [
          {
            ...row,
            id: `${country}-${index}`,
            country,
            date: date.value,
            precision: date.precision,
            checkedAt: date.checked_at,
          },
        ];
      }),
    )
    .sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id));
}

export function shiftCalendarMonth(month: string, offset: number) {
  const [year, number] = month.split('-').map(Number);
  const date = new Date(Date.UTC(year, number - 1 + offset, 1));
  return date.toISOString().slice(0, 7);
}
export function calendarMonthLayout(month: string) {
  const [year, number] = month.split('-').map(Number);
  return {
    first: (new Date(Date.UTC(year, number - 1, 1)).getUTCDay() + 6) % 7,
    length: new Date(Date.UTC(year, number, 0)).getUTCDate(),
  };
}
