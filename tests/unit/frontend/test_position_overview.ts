import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  PositionOverview,
  type PositionOverviewData,
} from '../../../src/features/trading/position-overview.tsx';

const overview: PositionOverviewData = {
  position_count: 5,
  active_count: 3,
  closed_count: 2,
  period_starts: {
    day: '2026-11-06',
    week: '2026-11-02',
    month: '2026-11-01',
    year: '2026-01-01',
  },
  amounts: [
    {
      currency: 'GBP',
      metrics: {
        day: { value: 0, available: 2, total: 2 },
        week: { value: -100, available: 1, total: 2 },
        month: { value: 12000, available: 2, total: 2 },
        year: { value: null, available: 0, total: 2 },
      },
    },
    {
      currency: 'USD',
      metrics: Object.fromEntries(
        ['day', 'week', 'month', 'year'].map((k) => [
          k,
          { value: 99999999, available: 3, total: 3 },
        ]),
      ) as PositionOverviewData['amounts'][number]['metrics'],
    },
  ],
};
test('position overview separates currencies, missing and zero with per-period coverage and dates', () => {
  const html = renderToStaticMarkup(
    createElement(PositionOverview, {
      data: overview,
      asOf: '2026-11-06',
      source: 'bloomberg',
    }),
  );
  for (const label of ['Daily', 'Weekly', 'Monthly', 'Yearly'])
    assert.match(html, new RegExp(`${label} 部位損益`));
  assert.match(html, /0\.00/);
  assert.match(html, /-100\.00/);
  assert.match(html, /\+12,000\.00/);
  assert.match(html, /待取得損益/);
  assert.match(html, /部分小計/);
  assert.match(html, /2026-11-02 ～ 2026-11-06/);
  assert.match(html, /2026-01-01 ～ 2026-11-06/);
  assert.match(html, /GBP/);
  assert.match(html, /USD/);
  assert.doesNotMatch(html, /99,999,999/);
});
test('loading overview never shows totals from the previous filter', () => {
  const html = renderToStaticMarkup(
    createElement(PositionOverview, {
      data: null,
      asOf: '2026-11-05',
      source: 'manual',
    }),
  );
  assert.match(html, /讀取部位總覽中/);
  assert.doesNotMatch(html, /12,000/);
});
