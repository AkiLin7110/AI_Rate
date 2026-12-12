import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { unifiedCalendarEvents } from '../../../src/features/calendar/calendar-data.ts';
import type { SurpriseRecord } from '../../../src/features/desk/desk-types.ts';
import { SurpriseView } from '../../../src/features/desk/surprise.tsx';
import type { Workspace } from '../../../src/features/workspace/workspace-types.ts';
import {
  calendarSeed,
  marketIndex,
  similarReleases,
  surpriseResults,
  taipeiMinute,
} from '../../../src/features/desk/surprise-data.ts';

const now = Date.parse('2026-12-13T18:00+08:00');

test('empty workspace still exposes calendar and verified reference data without manufacturing a surprise', () => {
  const workspace = {
    series: ['verified', 'official_missing'].map((status) => ({
      country: 'US',
      series_id: status,
      label: 'Indicator-' + status,
      latest: { status, value: 0, unit: '%', period: '2026-11', id: status },
    })),
  } as Workspace;
  const markup = renderToStaticMarkup(
    createElement(SurpriseView, { workspace }),
  );
  assert.match(markup, /經濟發布排程/);
  assert.match(markup, /Indicator-verified/);
  assert.doesNotMatch(markup, /Indicator-official_missing/);
  assert.doesNotMatch(markup, /<table[^>]+aria-label="公布與預期差"/);
});
function release(
  day: number,
  changes: Partial<SurpriseRecord> = {},
): SurpriseRecord {
  const date = '2026-12-' + String(day).padStart(2, '0');
  return {
    market: 'US',
    indicator: 'Test',
    period: date,
    unit: '%',
    source: 'test',
    releaseAt: date + 'T12:00',
    consensusAt: date + 'T11:15',
    direction: 1,
    previous: 0.2,
    revised: 0.1,
    consensus: 0,
    actual: 0.2,
    low: -0.1,
    high: 0.1,
    sd: 0.1,
    policyLabel: 'next',
    two5: 2,
    two30: 4,
    two120: null,
    twoClose: 5,
    ten5: 1.2,
    ten30: null,
    ten120: 4,
    tenClose: 2,
    policy5: 0,
    policy30: 1,
    policy120: 2,
    policyClose: null,
    ...changes,
  };
}

test('surprise, revisions and event changes preserve zeros and missing legs', () => {
  const [row] = surpriseResults([release(12)], now);
  assert.equal(row.error, 0.2);
  assert.equal(row.revision, -0.1);
  assert.equal(row.range, '高於上緣');
  assert.equal(row.surveyZ, 2);
  assert.equal(row.historyZ, null);
  assert.deepEqual(
    row.moves.map((m) => m.slope),
    [-0.8, null, null, -3],
  );
  assert.deepEqual(
    row.moves.map((m) => m.policy),
    [0, 1, 2, null],
  );
  const [zero] = surpriseResults(
    [release(12, { actual: 0, sd: 0, previous: null })],
    now,
  );
  assert.equal(zero.error, 0);
  assert.equal(zero.surveyZ, null);
  assert.equal(zero.revision, null);
  assert.equal(zero.range, '區間內');
});

test('no backfilled consensus or moves from future release windows', () => {
  for (const changes of [
    { consensusAt: null },
    { consensusAt: '2026-12-12T12:00' },
    { consensusAt: '2026-12-12T12:01' },
    { low: 0.01 },
    { consensus: null },
  ]) {
    const [row] = surpriseResults([release(12, changes)], now);
    assert.equal(row.error, null);
    assert.equal(row.surveyZ, null);
  }
  const [pending] = surpriseResults([release(14)], now);
  assert.equal(pending.actual, null);
  assert.equal(pending.revision, null);
  assert.ok(
    pending.moves.every(
      (m) => m.two == null && m.ten == null && m.policy == null,
    ),
  );
  const [live] = surpriseResults(
    [release(13, { twoClose: null, tenClose: null })],
    Date.parse('2026-12-13T04:05Z'),
  );
  assert.equal(live.moves[0].two, 2);
  assert.equal(live.moves[1].two, null);
  assert.equal(live.moves[2].ten, null);
});

test('historical Z and similar releases exclude concurrent events, other units, markets, series and later data', () => {
  const current = release(10, { actual: 3 });
  const rows = surpriseResults(
    [
      current,
      release(11, { actual: 3 }),
      release(10, { period: 'other', actual: 20 }),
      release(1, { market: 'UK' }),
      release(1, { unit: 'k' }),
      release(2, { indicator: 'Other' }),
      ...[-2, -1, 0, 1, 2].map((actual, i) => release(i + 3, { actual })),
    ],
    now,
  );
  const row = rows.find((item) => item.record === current)!;
  assert.equal(row.sample, 5);
  assert.equal(row.historyZ, 3 / Math.sqrt(2.5));
  assert.deepEqual(
    similarReleases(rows, row).map((item) => item.error),
    [2, 1],
  );
  const [constant] = surpriseResults(
    Array.from({ length: 6 }, (_, i) => release(i + 1)),
    now,
  );
  assert.equal(constant.historyZ, null);
});

test('ninety day market index uses explicit direction and one scale only', () => {
  const rows = surpriseResults(
    [
      release(13),
      release(12, { direction: -1 }),
      release(10, { sd: null }),
      release(9, { market: 'EA' }),
      release(8, {
        releaseAt: '2026-09-14T18:00',
        consensusAt: '2026-09-14T12:00',
      }),
    ],
    now,
  );
  assert.deepEqual(marketIndex(rows, 'US', 'surveyZ', now), {
    value: 0,
    count: 2,
  });
  assert.deepEqual(marketIndex(rows, 'EA', 'surveyZ', now), {
    value: 2,
    count: 1,
  });
  assert.deepEqual(marketIndex(rows, 'US', 'historyZ', now), {
    value: null,
    count: 0,
  });
});

test('calendar uses documented US and UK clocks, handles DST and leaves unknown times blank', () => {
  const calendar = unifiedCalendarEvents();
  const seed = (id: string) => calendarSeed(calendar.find((e) => e.id === id)!);
  assert.equal(seed('us-cpi-2026-11').releaseAt, '2026-12-10T21:30');
  assert.equal(seed('us-cpi-2027-06').releaseAt, '2027-07-14T20:30');
  assert.equal(seed('uk-ons-labour-2026-12-15').releaseAt, '2026-12-15T15:00');
  assert.equal(seed('uk-ons-labour-2026-12-15').period, '');
  assert.equal(seed('de-wholesale-2026-12-15').releaseAt, undefined);
  assert.equal(
    taipeiMinute(Date.parse('2026-12-12T16:00Z')),
    '2026-12-13T00:00',
  );
});

test('public releases keep the reported consensus, revision and missing intraday observations separate', async () => {
  const { surpriseHistory } =
    await import('../../../src/features/desk/surprise-history.tsx');
  const results = surpriseResults(surpriseHistory, now);
  const payroll = results.find((r) => r.record.unit === '千人')!;
  assert.equal(payroll.revision, -21);
  assert.equal(payroll.error, -96);
  assert.equal(payroll.range, '低於下緣');
  assert.equal(payroll.surveyZ, null);
  assert.ok(payroll.moves.every((r) => r.two == null && r.ten == null));
});
