import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { wageBargainingMarkets } from '../../../src/features/macro/wage-bargaining-data.ts';
import {
  shiftCalendarMonth,
  validCalendarDay,
  wageCalendarEvents,
} from '../../../src/features/macro/wage-calendar-data.ts';
import { CalendarPanel } from '../../../src/features/calendar/calendar-panel.tsx';

test('Calendar admits only published, explicitly reviewed bargaining and expiry dates', () => {
  const rows = wageCalendarEvents();
  assert.equal(rows.length, 12);
  assert.equal(rows.filter((row) => row.precision === 'day').length, 4);
  assert.equal(rows.filter((row) => row.precision === 'month').length, 8);
  assert.ok(
    rows.every(
      (row) =>
        ['協約到期', '協商程序'].includes(row.kind) &&
        row.source.url.startsWith('https://'),
    ),
  );
  assert.ok(
    rows.some((row) => row.country === 'IT' && row.date === '2028-06-30'),
  );
  assert.ok(
    rows.some((row) => row.country === 'US' && row.date === '2028-04-30'),
  );
  assert.ok(
    !rows.some(
      (row) =>
        row.kind === '統計發布' || ['EA', 'FR', 'ES'].includes(row.country),
    ),
  );
});

test('free-text dates, pending dates, invalid dates and unreviewed future checks stay out', () => {
  const copy = structuredClone(wageBargainingMarkets);
  const row = copy.UK.schedule[0];
  delete row.confirmed_date;
  assert.ok(!wageCalendarEvents(copy).some((event) => event.country === 'UK'));
  row.confirmed_date = {
    value: '2027-02-30',
    precision: 'day',
    checked_at: '2026-12-12',
  };
  assert.ok(!wageCalendarEvents(copy).some((event) => event.country === 'UK'));
  row.confirmed_date = {
    value: '2027-02-01',
    precision: 'day',
    checked_at: '2027-01-01',
  };
  assert.ok(!wageCalendarEvents(copy).some((event) => event.country === 'UK'));
  row.confirmed_date.checked_at = '2026-12-12';
  row.status = '日期待核實';
  assert.ok(!wageCalendarEvents(copy).some((event) => event.country === 'UK'));
  assert.equal(validCalendarDay('2028-02-29'), true);
  assert.equal(validCalendarDay('2027-02-29'), false);
  assert.equal(shiftCalendarMonth('2026-12', 1), '2027-01');
  assert.equal(shiftCalendarMonth('2027-01', -1), '2026-12');
});

test('month-only expiry remains a monthly card and never becomes a day-one event', () => {
  const html = renderToStaticMarkup(
    createElement(CalendarPanel, { country: 'DE', initialType: 'wages' }),
  );
  assert.ok(html.includes('僅月份，未公布日'));
  assert.ok(html.includes('2026-12-01，0 筆已核實事件'));
  assert.ok(html.includes('WSI'));
  assert.ok(!html.includes('ECB wage tracker 更新預告'));
  assert.ok(!html.includes('Istat 契約薪資下次發布'));
});
