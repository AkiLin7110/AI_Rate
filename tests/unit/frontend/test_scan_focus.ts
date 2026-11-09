import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  attentionLabel,
  attentionRank,
  matchesFocus,
  scanFlags,
} from '../../../src/features/backtest/scan-focus.ts';
import { sortResults } from '../../../src/features/backtest/result-order.ts';
import { ResultsWorkbench } from '../../../src/features/backtest/results-workbench.tsx';

const result = (id, z = 0, leads = false, age = 0) => ({
  instrument: { country: 'US', name: id, series_id: id, ticker: id },
  normal: {
    status: 'ok',
    age_days: age,
    z_score: z,
    current_value: 4,
    mean: 4,
    contributions: [],
  },
  status: 'ok',
  signal: null,
  net_bp: 1,
  max_drawdown_bp: 1,
  closed_count: 2,
  open_count: 0,
  win_rate: null,
  story: {
    status: leads ? 'leads' : 'no_match',
    as_of: '2026-01-31',
    leads: leads
      ? [
          {
            report_id: id,
            report_title: 'Inflation and rates',
            source_name: 'Broker',
            source_url: 'https://example.org/report',
            published_date: '2026-01-30',
            factors: ['通膨／薪資'],
          },
        ]
      : [],
  },
});

test('attention prioritizes research plus fresh abnormalities across asset units without inferring cause', () => {
  const both = result('both', -2, true);
  const research = result('research', 1, true);
  const abnormal = result('abnormal', 9);
  const price = {
    ...result('price', 2.5, true),
    instrument: { ...result('price').instrument, unit: 'index' },
  };
  assert.deepEqual(
    sortResults([research, abnormal, both, price], {
      key: 'attention',
      direction: 'desc',
    }).map((r) => r.instrument.series_id),
    ['price', 'both', 'research', 'abnormal'],
  );
  assert.equal(attentionRank(both), 4);
  assert.equal(attentionLabel(abnormal), '異常行情 · 原因待查');
  assert.equal(matchesFocus(both, 'combined'), true);
  assert.equal(matchesFocus(abnormal, 'research'), false);
});

test('stale quotes, missing samples and unavailable research do not masquerade as current stories', () => {
  const stale = result('stale', 8, true, 8);
  assert.equal(scanFlags(stale).combined, false);
  assert.equal(matchesFocus(stale, 'missing'), true);
  assert.equal(attentionRank(stale), 0);
  assert.equal(attentionLabel(stale), '研究線索 · 行情待補');
  assert.equal(
    scanFlags({ ...result('missing', 9), normal: undefined }).abnormal,
    false,
  );
  assert.equal(
    scanFlags({ ...result('unavailable', 2), story: undefined }).research,
    false,
  );
  assert.equal(
    scanFlags({
      ...result('insufficient', 2),
      normal: { status: 'insufficient_data', z_score: 2, age_days: 0 },
    }).abnormal,
    false,
  );
});

test('hundreds of products render only ten rows with source dates and a collapsed full detail', () => {
  const html = renderToStaticMarkup(
    createElement(ResultsWorkbench, {
      data: {
        parameters: { strategy: 'momentum', end_date: '2026-01-31' },
        results: Array.from({ length: 364 }, (_, i) =>
          result(`Product ${i}`, 2, true),
        ),
      },
      renderDetail: (r) =>
        createElement('div', null, `Detail ${r.instrument.name}`),
    }),
  );
  assert.equal((html.match(/<tr aria-selected=/g) ?? []).length, 10);
  assert.match(html, /1–10/);
  assert.match(html, /364 個商品/);
  assert.match(html, /下一頁/);
  assert.match(html, /原文待核對/);
  assert.match(html, /2026-01-30/);
  assert.match(html, /href="https:\/\/example.org\/report"/);
  assert.match(html, /<details[^>]*><summary[^>]*>展開完整回測/);
  assert.doesNotMatch(html, /<details[^>]* open/);
});
