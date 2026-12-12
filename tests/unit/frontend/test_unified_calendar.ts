import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  calendarEventInMonth,
  calendarEventOnDay,
  filterCalendarEvents,
  resolveCalendarEvents,
  unifiedCalendarEvents,
} from '../../../src/features/calendar/calendar-data.ts';
import { calendarSchedule } from '../../../src/features/calendar/calendar-schedule.ts';
import { CalendarPanel } from '../../../src/features/calendar/calendar-panel.tsx';
import {
  calendarCountries,
  calendarTypes,
  type CalendarCandidate,
} from '../../../src/features/calendar/calendar-types.ts';

const confirmed: CalendarCandidate = {
  id: 'confirmed',
  country: 'US',
  type: 'economic',
  title: 'Release',
  detail: 'Reference period is November; release is December.',
  date: '2026-12-15',
  precision: 'day',
  status: 'published',
  dateVerification: 'verified',
  checkedAt: '2026-12-12',
  sources: [
    { name: 'Official announcement', url: 'https://example.gov/release' },
  ],
  dateEvidence: 'Announced date explicitly checked.',
};

test('unified Calendar covers six event types and seven markets with the original 12 wage schedules', () => {
  const events = unifiedCalendarEvents();
  for (const type of Object.keys(calendarTypes))
    assert.ok(
      events.some((event) => event.type === type),
      type,
    );
  for (const country of calendarCountries)
    assert.ok(
      events.some((event) => event.country === country),
      country,
    );
  assert.equal(events.filter((event) => event.type === 'wages').length, 12);
  assert.equal(events.filter((event) => event.precision === 'month').length, 8);
  assert.equal(new Set(events.map((event) => event.id)).size, events.length);
  assert.ok(
    events.every(
      (event) => event.sources.length && event.dateVerification === 'verified',
    ),
  );
});

test('unverified, tentative, cancelled and conflicting revisions fail closed', () => {
  assert.equal(resolveCalendarEvents([confirmed]).length, 1);
  for (const status of [
    'unverified',
    'tentative',
    'cancelled',
    'superseded',
  ] as const) {
    assert.equal(resolveCalendarEvents([{ ...confirmed, status }]).length, 0);
    assert.equal(
      resolveCalendarEvents([confirmed, { ...confirmed, status }]).length,
      0,
    );
  }
  assert.equal(
    resolveCalendarEvents([confirmed, structuredClone(confirmed)]).length,
    1,
  );
  assert.equal(
    resolveCalendarEvents([confirmed, { ...confirmed, date: '2026-12-16' }])
      .length,
    0,
  );
});

test('date precision, evidence, safe sources and as-of date are required without parsing prose', () => {
  for (const update of [
    { date: undefined },
    { date: '2027-02-29' },
    { date: '2026-13-01' },
    { dateVerification: 'pending' as const },
    { dateEvidence: '' },
    { checkedAt: '2026-12-13' },
    { checkedAt: '2026-02-30' },
    { sources: [] },
    { sources: [{ name: 'bad', url: 'javascript:alert(1)' }] },
    {
      sources: [
        { name: 'bad', url: 'https://user:password@example.gov/release' },
      ],
    },
    { endDate: '2026-12-14' },
    { endDate: '2026-12-32' },
    { precision: 'month' as const, date: '2026-12', endDate: '2026-12-20' },
  ])
    assert.equal(
      resolveCalendarEvents([{ ...confirmed, ...update }]).length,
      0,
      JSON.stringify(update),
    );
  assert.equal(resolveCalendarEvents([confirmed], 'invalid').length, 0);
  const monthly = resolveCalendarEvents([
    { ...confirmed, precision: 'month', date: '2026-12' },
  ])[0];
  assert.ok(monthly);
  assert.ok(calendarEventInMonth(monthly, '2026-12'));
  assert.equal(calendarEventOnDay(monthly, '2026-12-01'), false);
});

test('country and type filters intersect and common ECB meetings appear once in all markets', () => {
  const events = unifiedCalendarEvents();
  const ecb = events.find((event) => event.id === 'ecb-mp-2026-12-16')!;
  assert.ok(ecb);
  for (const country of ['EA', 'DE', 'FR', 'IT', 'ES']) {
    const rows = filterCalendarEvents(events, country, 'central-bank');
    assert.ok(rows.some((event) => event.id === ecb.id));
    assert.ok(rows.every((event) => event.country === 'EA'));
  }
  assert.equal(
    filterCalendarEvents(events, 'US', 'central-bank').some(
      (event) => event.id === ecb.id,
    ),
    false,
  );
  assert.equal(
    filterCalendarEvents(events, 'all', 'central-bank').filter(
      (event) => event.id === ecb.id,
    ).length,
    1,
  );
  assert.ok(
    filterCalendarEvents(events, 'ES', 'economic').every(
      (event) => event.country === 'ES' && event.type === 'economic',
    ),
  );
  assert.equal(filterCalendarEvents(events, 'FR', 'wages').length, 0);
});

test('multi-day meetings retain start/end dates and work across calendar months', () => {
  const event = resolveCalendarEvents([
    { ...confirmed, date: '2026-12-31', endDate: '2027-01-02' },
  ])[0];
  for (const date of ['2026-12-31', '2027-01-01', '2027-01-02'])
    assert.ok(calendarEventOnDay(event, date));
  assert.equal(calendarEventOnDay(event, '2027-01-03'), false);
  assert.ok(calendarEventInMonth(event, '2026-12'));
  assert.ok(calendarEventInMonth(event, '2027-01'));
  assert.equal(calendarEventInMonth(event, '2027-02'), false);
});

test('reviewed schedule preserves actual auction dates and excludes cancelled/optional windows', () => {
  const events = unifiedCalendarEvents();
  assert.equal(
    events.find((event) => event.id === 'us-auction-912797UD7-2026-12-14')
      ?.date,
    '2026-12-14',
  );
  assert.ok(
    !events.some(
      (event) =>
        event.country === 'ES' &&
        event.type === 'auction' &&
        event.date === '2026-12-17',
    ),
  );
  assert.ok(
    !events.some(
      (event) =>
        event.country === 'US' &&
        event.type === 'central-bank' &&
        event.date.startsWith('2027'),
    ),
  );
  assert.ok(
    calendarSchedule.some(
      (event) => event.status === 'cancelled' && event.sources.length,
    ),
  );
  assert.equal(
    events.find((event) => event.id === 'us-cpi-2026-12')?.date,
    '2027-01-13',
  );
  assert.equal(
    events.find((event) => event.id === 'fr-presidential-1-overseas')?.date,
    '2027-04-17',
  );
  const html = renderToStaticMarkup(
    createElement(CalendarPanel, { country: 'ES', initialType: 'auction' }),
  );
  assert.ok(html.includes('2026-12-17，0 筆已核實事件'));
  assert.ok(html.includes('未入曆與取消項目'));
  assert.ok(
    html.includes('Calendar 國家') && html.includes('Calendar 事件類型'),
  );
});
