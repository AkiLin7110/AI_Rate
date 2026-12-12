import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { PricingRecord } from '../../../src/features/desk/desk-types.ts';
import {
  historicalLevel,
  policyForecast,
  pricingCurve,
  shortEndEstimate,
} from '../../../src/features/desk/pricing-model.ts';

const quote: PricingRecord = {
  bank: 'UK',
  asOf: '2026-12-14',
  meeting: '2026-12-17',
  rate: 3.85,
  base: 4,
  desk: 3.75,
  broker: 4,
  source: 'unit test',
};

test('pricing calendar uses decision days and keeps provisional FOMC dates separate', () => {
  const fed = pricingCurve([], 'US', quote.asOf);
  assert.equal(fed.points[0].meeting, '2027-01-27');
  assert.ok(
    fed.points.every(
      (p) => p.event?.tentative && p.rate == null && p.step == null,
    ),
  );
  assert.ok(
    !fed.points.some((p) => ['2027-10-27', '2027-12-08'].includes(p.meeting)),
  );
  assert.equal(
    pricingCurve([], 'EA', '2026-12-16').points[0].meeting,
    '2026-12-17',
  );
  assert.equal(
    pricingCurve([], 'UK', '2026-12-17').points[0].meeting,
    '2026-12-17',
  );
  assert.equal(
    pricingCurve([], 'UK', '2026-12-18').points[0].meeting,
    '2027-02-04',
  );
});

test('pricing isolates banks, orders meetings, and keeps signed expectations in basis points', () => {
  const { points, base, quotes } = pricingCurve(
    [
      { ...quote, meeting: '2027-02-04', rate: 4.05, base: null },
      quote,
      { ...quote, bank: 'EA', rate: 2, base: 2 },
    ],
    'UK',
    quote.asOf,
  );
  assert.equal(base, 4);
  assert.equal(quotes, 2);
  assert.deepEqual(
    points.slice(0, 2).map((p) => [p.step, p.cumulative]),
    [
      [-15, -15],
      [20, 5],
    ],
  );
  assert.equal(points[0].deskGap, -10);
  assert.equal(points[0].brokerGap, 15);
});

test('pricing changes use the same decision on exact prior weekday and week, without backfill', () => {
  const { points, day, week } = pricingCurve(
    [
      quote,
      { ...quote, asOf: '2026-12-11', rate: 3.8 },
      { ...quote, asOf: '2026-12-07', rate: 4 },
      { ...quote, asOf: '2026-12-15', rate: 3 },
      { ...quote, asOf: '2026-12-10', meeting: '2027-02-04', rate: 3 },
      { ...quote, meeting: '2027-02-04', rate: 3.6 },
      { ...quote, asOf: '2026-12-07', meeting: '2027-03-18', rate: 3.6 },
    ],
    'UK',
    quote.asOf,
  );
  assert.equal(day, '2026-12-11');
  assert.equal(week, '2026-12-07');
  assert.equal(points[0].dayChange, 5);
  assert.equal(points[0].weekChange, -15);
  assert.equal(points[1].dayChange, null);
  assert.equal(points[1].weekChange, null);
  assert.equal(points[2].rate, null);
});

test('missing and unverified dates block single-meeting attribution', () => {
  const march = { ...quote, meeting: '2027-03-18', rate: 3.5 };
  const gap = pricingCurve([quote, march], 'UK', quote.asOf);
  assert.equal(gap.points[2].step, null);
  assert.equal(gap.points[2].cumulative, -50);
  const custom = pricingCurve(
    [
      quote,
      { ...quote, meeting: '2027-02-04' },
      { ...quote, meeting: '2027-02-15' },
      march,
    ],
    'UK',
    quote.asOf,
  );
  assert.equal(custom.points[2].event, undefined);
  assert.equal(custom.points[2].step, null);
  assert.equal(custom.points[3].step, null);
});

test('conflicting same-day bases hide affected numbers without dropping valid adjacent steps', () => {
  const { points, conflict } = pricingCurve(
    [quote, { ...quote, base: 3.75, meeting: '2027-02-04', rate: 3.75 }],
    'UK',
    quote.asOf,
  );
  assert.equal(conflict, true);
  assert.equal(points[0].step, null);
  assert.equal(points[1].step, -10);
  assert.equal(points[1].cumulative, null);
});

test('zero and negative policy levels remain valid', () => {
  const { points } = pricingCurve(
    [{ ...quote, bank: 'EA', rate: -0.1, desk: 0, base: 0, broker: null }],
    'EA',
    quote.asOf,
  );
  assert.equal(points[0].deskGap, 10);
  assert.equal(points[0].brokerGap, null);
  assert.equal(points[0].step, -10);
});

test('short-end estimate requires aligned marks, full pre-meeting week and enough post-meeting days', () => {
  const est = shortEndEstimate('US', ['2026-11-20', 4], ['2026-11-20', 4.1]);
  assert.equal(est.meeting, '2026-12-09');
  assert.equal(est.after, 10);
  assert.equal(est.move?.toFixed(1), '30.0');
  assert.equal(
    shortEndEstimate('US', ['2026-11-19', 4], ['2026-11-20', 4.1]).move,
    undefined,
  );
  for (const date of ['2026-11-01', '2026-11-20', '2026-12-10', '2026-12-18'])
    assert.equal(
      shortEndEstimate('UK', [date, 4], [date, 4.1]).move,
      undefined,
    );
});

test('historical references do not include later OIS marks or releases', () => {
  const history: [string, number][] = [
    ['2026-12-01', 2],
    ['2026-12-15', 3],
  ];
  assert.deepEqual(historicalLevel(history, quote.asOf), history[0]);
  assert.equal(historicalLevel(history, '2026-11-30'), undefined);
  assert.equal(policyForecast(undefined, 'UK', quote.asOf), null);
  const archived = {
    forecast_date: '2026-09-17',
    name: 'Report',
    bank: 'BOE',
    country: 'UK',
    publisher: 'BoE',
    source_url: '',
    verified_at: '',
    cutoff_date: '',
    previous_date: null,
    rate_assumption: '',
    scenarios: [],
  };
  const bank = {
    bank: 'BOE',
    scope_country: 'UK',
    releases: [{ ...archived, forecast_date: '2026-12-15' }, archived],
  };
  const data = {
    as_of: quote.asOf,
    coverage_note: '',
    countries: { UK: 'UK' },
    banks: { UK: bank },
    excluded_releases: [],
  };
  assert.equal(policyForecast(data, 'UK', quote.asOf)?.release, archived);
  assert.equal(policyForecast(data, 'UK', '2026-09-16'), null);
});

test('public estimates preserve observation dates, rate convention and missing FOMC leg', async () => {
  const { pricingHistory } =
    await import('../../../src/features/desk/pricing-history.tsx');
  const fed = pricingCurve(pricingHistory, 'US', '2026-12-11');
  const prior = pricingCurve(pricingHistory, 'US', '2026-12-04');
  assert.equal(fed.points[0].rate, 4.335);
  assert.equal(fed.points[0].weekChange, 4);
  assert.equal(fed.points[0].step, 21);
  assert.equal(fed.points[1].step, 16);
  assert.equal(prior.points[1].step, null);
  assert.equal(fed.points[0].dayChange, null);
  assert.equal(
    pricingCurve(pricingHistory, 'EA', '2026-12-11').points[0].step,
    25,
  );
  assert.equal(pricingCurve(pricingHistory, 'UK', '2026-12-11').quotes, 0);
});
