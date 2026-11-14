import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  ExplanationContent,
  explanationPath,
  type PositionExplanationData,
} from '../../../src/features/trading/position-explanation.tsx';
import { PositionPerformance } from '../../../src/features/trading/position-performance.tsx';

const data: PositionExplanationData = {
  ticker: 'Test10',
  currency: 'GBP',
  direction: -1,
  start: '2026-11-09',
  as_of: '2026-11-14',
  pnl: 5000,
  message: '固定規模',
  model: 'yield_dv01',
  dv01: 1000,
  components: { price_pnl: 5000 },
  observation_count: 1,
  observations: [
    {
      pnl_date: '2026-11-13',
      price_pnl: 5000,
      value: 4.05,
      baseline: 4.0,
      delta_bp: 5.0,
    },
  ],
  source_dates: ['2026-11-13'],
  leads: [],
  search_terms: 'UK 10Y rates',
  coverage: ['Commentary', 'BBG News', 'Research Daily'].map((label) => ({
    kind: label,
    label,
    dated_reports: 0,
    matched_reports: 0,
  })),
};
test('explanation request preserves exact date, period, source, currency and position ID', () => {
  const path = explanationPath(
    'a/b?c',
    { api: '', asOf: '2026-11-14', source: 'manual' },
    'month',
    'GBP',
  );
  assert.ok(path.startsWith('/positions/a%2Fb%3Fc/explanation?'));
  const params = new URLSearchParams(path.split('?')[1]);
  assert.deepEqual(Object.fromEntries(params), {
    as_of: '2026-11-14',
    period: 'month',
    source: 'manual',
    currency: 'GBP',
  });
});
test('explains observed bp and Pay direction while missing news never becomes a market cause', () => {
  const html = renderToStaticMarkup(
    createElement(ExplanationContent, { data, api: '/api' }),
  );
  for (const text of [
    '2026-11-13',
    '+5,000.00',
    '4.000000%',
    '+5.0000 bp',
    '空／Pay：利率上升獲利',
    '尚無當日來源支持',
    'Research Daily',
    '不代表已查遍 Terminal 新聞',
  ])
    assert.ok(html.includes(text), text);
});
test('saved source is escaped, labeled as retrospective unverified lead and links to original', () => {
  const html = renderToStaticMarkup(
    createElement(ExplanationContent, {
      data: {
        ...data,
        leads: [
          {
            report_id: 'one',
            title: '<script>bad</script>',
            published_date: '2026-11-13',
            published_at: '2026-11-13T09:15:00+00:00',
            source_name: 'Research',
            source_url: 'https://example.com/original',
            has_pdf: true,
            excerpt: 'UK inflation lifted rates.',
            factors: ['通膨'],
            scope: 'market',
            retrospective: true,
          },
        ],
      },
      api: '/api',
    }),
  );
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(!html.includes('<script>'));
  for (const text of [
    '已找到相關原文線索',
    '發布：2026-11-13T09:15:00+00:00',
    '僅市場背景',
    '事後新增或更新',
    '交易方向與因果仍待核對',
    '/api/reports/one/pdf',
  ])
    assert.ok(html.includes(text), text);
});
test('only estimated nonzero contributors get reason buttons and missing remains distinct', () => {
  const html = renderToStaticMarkup(
    createElement(PositionPerformance, {
      amount: {
        currency: 'GBP',
        contributors: [20, -10, 0, null].map((v, i) => ({
          position_id: String(i),
          ticker: `Test${i}`,
          book: 'Test',
          external_position_id: String(i),
          direction: 1,
          status: 'active',
          group_name: null,
          values: { day: v, week: v, month: v, year: v },
        })),
      },
      period: 'week',
      onPeriod: () => {},
      explanationContext: {
        api: '/api',
        asOf: '2026-11-14',
        source: 'bloomberg',
      },
    }),
  );
  assert.ok(html.includes('Test0 獲利原因'));
  assert.ok(html.includes('Test1 損益原因'));
  assert.ok(!html.includes('Test2 獲利原因'));
  assert.ok(!html.includes('Test3 獲利原因'));
});
