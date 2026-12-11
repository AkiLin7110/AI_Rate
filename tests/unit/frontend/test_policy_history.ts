import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  buildPolicyHistory,
  policyHistoryDate,
  policyHistoryInput,
  policyHistoryMonths,
} from '../../../src/features/macro/policy-history.ts';
import {
  classifyCurrentRegime,
  seriesTrend,
  taipeiSnapshotDate,
} from '../../../src/features/macro/regime-classifier.ts';
import { MacroPolicyHeatmap } from '../../../src/features/macro/policy-heatmap.tsx';

const asOf = '2026-12-11T07:00:00Z';
const point = (period, value, options = {}) => ({
  period,
  value,
  status: 'verified',
  unit: '% y/y',
  source_url: 'https://example.com/history',
  release_vintage: '2026-12-01',
  ...options,
});
const series = (history, options = {}) => ({
  country: 'US',
  category: 'inflation',
  seriesId: 'CPI_US_CORE',
  label: 'Core CPI',
  value: 99,
  period: '2026-12',
  unit: 'current unit',
  status: 'verified',
  sourceUrl: 'https://example.com/current',
  sourceFlags: 'e',
  releaseVintage: '2026-12-11',
  cutoffPeriod: '2026-12',
  history,
  ...options,
});

test('twelve months follow the Taipei snapshot, including year boundaries and current partial month', () => {
  const months = policyHistoryMonths('2026-01-31T18:00:00Z');
  assert.equal(months.length, 12);
  assert.equal(months[0], '2025-03');
  assert.equal(months.at(-1), '2026-02');
  assert.deepEqual(policyHistoryMonths('bad'), []);
  assert.equal(policyHistoryDate('2026-12', asOf), asOf);
  assert.equal(policyHistoryDate('', asOf), '');
  assert.equal(policyHistoryDate('2026-Q1', asOf), '');
  assert.equal(
    taipeiSnapshotDate(policyHistoryDate('2026-02', asOf)),
    '2026-02-28',
  );
  assert.equal(
    taipeiSnapshotDate(policyHistoryDate('2025-12', asOf)),
    '2025-12-31',
  );
});

test('older cells use point-level values, units, sources, flags and versions without today metadata', () => {
  const data = [
    series([
      point('2026-08', 2.8),
      point('2026-09', 2.7, { source_flags: 'p' }),
      point('2026-10', 2.6),
      point('2027-01', 999),
    ]),
  ];
  const original = JSON.stringify(data);
  const selected = policyHistoryInput(data, '2026-09')[0];
  assert.equal(selected.value, 2.7);
  assert.equal(selected.period, '2026-09');
  assert.equal(selected.unit, '% y/y');
  assert.equal(selected.sourceUrl, 'https://example.com/history');
  assert.equal(selected.sourceFlags, 'p');
  assert.equal(selected.releaseVintage, '2026-12-01');
  assert.equal(selected.cutoffPeriod, undefined);
  assert.equal(selected.history.length, 2);
  assert.equal(JSON.stringify(data), original);
  assert.equal(policyHistoryInput(data, '2026-08')[0].sourceFlags, undefined);
});

test('a current-edition retrospective retains later release vintages rather than claiming real-time availability', () => {
  const selected = policyHistoryInput(
    [series([point('2026-01', 3)])],
    '2026-01',
  )[0];
  assert.equal(selected.value, 3);
  assert.equal(selected.releaseVintage, '2026-12-01');
});

test('series with no observations by the target month cannot borrow a future current value', () => {
  assert.deepEqual(
    policyHistoryInput([series([point('2026-10', 3)])], '2026-09'),
    [],
  );
  assert.deepEqual(policyHistoryInput([series([])], '2026-09'), []);
  assert.deepEqual(policyHistoryInput([series([])], 'bad'), []);
  assert.equal(policyHistoryInput([series([])], '2026-12')[0].value, 99);
});

test('official missing latest points remain missing instead of filling from an older numeric value', () => {
  const selected = policyHistoryInput(
    [
      series([
        point('2026-08', 3),
        point('2026-09', null, { status: 'official_missing' }),
      ]),
    ],
    '2026-09',
  );
  assert.equal(selected[0].value, null);
  assert.equal(selected[0].status, 'official_missing');
  assert.equal(classifyCurrentRegime('US', selected, '2026-09-30'), null);
});

test('keep all warmup points and do not invent trends across skipped or unverified periods', () => {
  const data = series([
    point('2025-11', 3.6),
    point('2025-12', 3.3),
    point('2026-01', 3),
  ]);
  const selected = policyHistoryInput([data], '2026-01')[0];
  assert.equal(selected.history.length, 3);
  assert.equal(seriesTrend(selected).direction, 'down');
  const gapped = policyHistoryInput(
    [series([point('2025-11', 3.6), point('2026-01', 3)])],
    '2026-01',
  )[0];
  assert.equal(seriesTrend(gapped).direction, 'unknown');
  data.history[1].status = 'unverified';
  assert.equal(
    seriesTrend(policyHistoryInput([data], '2026-01')[0]).direction,
    'unknown',
  );
});

test('quarterly data retains its original quarter and does not appear before the quarter end', () => {
  const gdp = series(
    [
      point('2025-Q4', 0.4, { unit: '% q/q, real' }),
      point('2026-Q1', 0.1, { unit: '% q/q, real' }),
    ],
    { category: 'growth', seriesId: 'US_GDP' },
  );
  assert.equal(policyHistoryInput([gdp], '2026-02')[0].period, '2025-Q4');
  assert.equal(policyHistoryInput([gdp], '2026-03')[0].period, '2026-Q1');
  assert.equal(policyHistoryInput([gdp], '2026-04')[0].period, '2026-Q1');
  const annual = series([point('2026 YTD', 2)], {
    period: '2026 YTD',
    seriesId: 'MACRO_US_GROWTH_HEADLINE',
  });
  assert.deepEqual(policyHistoryInput([annual], '2026-12'), []);
});

test('equivalent rolling-period endpoints use the latest verified edition independent of input order', () => {
  const points = [
    point('2026-05/07', 4.9, { release_vintage: '2026-09-15' }),
    point('2026-07', 4.8, { release_vintage: '2026-11-17' }),
  ];
  for (const history of [points, [...points].reverse()]) {
    const result = policyHistoryInput([series(history)], '2026-07')[0];
    assert.equal(result.value, 4.8);
    assert.equal(result.history.length, 1);
    assert.equal(result.releaseVintage, '2026-11-17');
  }
});

test('annual classification isolates countries and preserves honest early gaps', () => {
  const data = [
    series([point('2026-10', 3.2), point('2026-11', 3.4)]),
    series([point('2026-Q3', 0.6, { unit: '% q/q, real' })], {
      category: 'growth',
      seriesId: 'US_GDP',
    }),
  ];
  const result = buildPolicyHistory(['US', 'UK'], data, asOf);
  assert.equal(result.months.length, 12);
  assert.equal(result.rows[0].cells.length, 12);
  assert.equal(result.rows[0].cells[0].regime, null);
  assert.equal(result.rows[0].cells[10].regime.evidence[0].value, '3.4%');
  assert.equal(
    result.rows[0].cells[10].regime.evidence[1].period,
    '2026-Q3 · % q/q, real',
  );
  assert.ok(result.rows[1].cells.every((cell) => cell.regime === null));
});

test('default annual matrix exposes twelve months, indicator controls and retrospective provenance', () => {
  const html = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      countries: ['US', 'UK'],
      series: [],
      categories: { inflation: '通膨' },
      asOf,
      onOpenCategory: () => {},
    }),
  );
  assert.equal((html.match(/data-policy-history-cell=/g) ?? []).length, 24);
  assert.match(html, /過去12個月綜合判讀矩陣/);
  assert.match(html, /年度 Heatmap 指標/);
  assert.match(html, /最新總覽/);
  assert.match(html, /依目前核實版本按統計期間回看/);
  assert.match(html, /不代表當時已公布或可取得/);
  assert.doesNotMatch(html, /data-policy-cell=|NaN|undefined/);
  const empty = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      countries: [],
      series: [],
      categories: {},
      asOf: 'bad',
      onOpenCategory: () => {},
    }),
  );
  assert.match(empty, /無法建立12個月矩陣/);
  const missingGrowth = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      countries: ['US'],
      series: [series([point('2026-11', 3)])],
      categories: { inflation: '通膨', growth: '成長' },
      asOf,
      onOpenCategory: () => {},
    }),
  );
  assert.match(missingGrowth, /方向尚無法判定/);
  assert.doesNotMatch(missingGrowth, /溫和擴張/);
});
