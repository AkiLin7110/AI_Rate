import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  AnomalyDetail,
  DailyAnomalyView,
  anomalyKey,
} from '../../../src/features/market/daily-anomaly-view.tsx';

const row = {
  instrument: {
    name: 'UK 10Y',
    ticker: 'TEST',
    country: 'UK',
    series_id: 'test',
    unit: 'pct',
    kind: 'yield',
  },
  status: 'ok',
  is_anomaly: true,
  as_of: '2026-09-30',
  previous_date: '2026-09-29',
  previous_value: 4,
  current_value: 4.05,
  unit: 'market_bp',
  move_bp: 5,
  mean_abs_bp: 1,
  mean_bp: 0,
  std_bp: 1,
  ratio: 5,
  threshold_bp: 2,
  sample_count: 20,
  required_count: 20,
  history: [
    { date: '2026-09-29', move_bp: 1 },
    { date: '2026-09-30', move_bp: 5 },
  ],
  contributions: [],
  explanation: { status: 'no_match', limited: false, coverage: [], leads: [] },
};
const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));

test('daily scan explains independent absolute-move criteria and market versus return units', () => {
  const html = render(DailyAnomalyView);
  for (const text of [
    '每日跳動範圍異常掃描',
    '基準日變動筆數',
    '平均日跳動倍數',
    '最低變動（bp）',
    '不含掃描日',
    '22 筆收盤報價',
    '報酬 bp',
  ])
    assert.ok(html.includes(text), text);
  assert.match(html, /aria-label="平均日跳動倍數"[^>]*value="2"/);
});
test('detail separates factual fivefold move from unsupported market causes', () => {
  const html = render(AnomalyDetail, { row });
  for (const text of [
    '+5.00 bp',
    '1.00 bp',
    '5.00 倍',
    '本次未找到當日相關內文',
    '市場背景、方向與因果仍待核對',
    '每日變動',
  ])
    assert.ok(html.includes(text), text);
  assert.notEqual(
    anomalyKey(row),
    anomalyKey({ ...row, instrument: { ...row.instrument, country: 'US' } }),
  );
  assert.ok(html.includes('<title>2026-09-30：+5.00 bp</title>'));
});
test('saved source excerpt is escaped and retains raw publication time and retrospective label', () => {
  const html = render(AnomalyDetail, {
    row: {
      ...row,
      explanation: {
        ...row.explanation,
        status: 'leads',
        leads: [
          {
            report_id: 'x',
            title: '<script>unsafe</script>',
            source_name: 'BBG News',
            source_url: 'https://example.com/news',
            published_at: '2026-09-30T15:30:00',
            excerpt: '<img src=x onerror=alert(1)>',
            factors: ['通膨'],
            retrospective: true,
          },
        ],
      },
    },
  });
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(!html.includes('<script>'));
  for (const text of [
    '2026-09-30T15:30:00',
    '供回顧核對',
    'https://example.com/news',
  ])
    assert.ok(html.includes(text), text);
});
test('zero normal movement is not displayed as an infinite multiple', () => {
  const html = render(AnomalyDetail, {
    row: { ...row, mean_abs_bp: 0, ratio: null },
  });
  assert.ok(html.includes('基準為零／不足'));
  assert.ok(!html.includes('Infinity'));
});
