import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FundingDashboardView } from '../../../src/features/funding/funding-page.tsx';
import {
  filterFunding,
  fundingChange,
  fundingNumber,
  fundingSummary,
  type FundingRow,
} from '../../../src/features/funding/funding-data.ts';

const row = (signal: FundingRow['signal_type']): FundingRow => ({
  category: 'Funding rates',
  indicator: 'SOFR / IORB (bps)',
  source: 'BBG: SOFRRATE Index',
  decimals: 1,
  last_date: '2026-12-08',
  today: 0,
  m1: -2,
  m3: null,
  y1: 1,
  pct_rank: 0,
  emp_pct: 40,
  direction: 'high_tight',
  signal_type: signal,
  signal_text: '',
});

test('funding summary counts assessed signals and preserves unavailable currencies', () => {
  assert.deepEqual(fundingSummary([]), {
    tight: 0,
    loose: 0,
    assessed: 0,
    state: 'unavailable',
  });
  assert.equal(fundingSummary([row('unavailable')]).state, 'unavailable');
  assert.equal(fundingSummary([row('neutral')]).state, 'neutral');
  assert.deepEqual(
    fundingSummary([
      row('tight'),
      row('loose'),
      row('neutral'),
      row('unavailable'),
    ]),
    { tight: 1, loose: 1, assessed: 3, state: 'neutral' },
  );
  assert.equal(
    fundingSummary([row('tight'), row('tight'), row('loose')]).state,
    'tight',
  );
  assert.equal(fundingSummary([row('loose'), row('neutral')]).state, 'loose');
});

test('funding values distinguish missing inputs, true zero and signed changes', () => {
  assert.equal(fundingNumber(null, 1), '—');
  assert.equal(fundingNumber(0, 1), '0.0');
  assert.equal(fundingNumber(1234.56, 1), '1,234.6');
  assert.equal(fundingNumber(fundingChange(0, -2), 1, true), '+2.0');
  assert.equal(fundingNumber(fundingChange(0, 1), 1, true), '-1.0');
  assert.equal(fundingChange(null, 1), null);
  assert.equal(fundingChange(1, null), null);
});

test('funding search matches indicator, ticker and category together with currency filtering', () => {
  const rows = [
    row('tight'),
    {
      ...row('loose'),
      indicator: 'STR',
      source: 'BBG: STRBTAA Index',
      category: 'Liquidity measures',
    },
  ];
  assert.equal(filterFunding(rows, '  sofr  ').length, 1);
  assert.equal(filterFunding(rows, 'strbtaa')[0].indicator, 'STR');
  assert.equal(filterFunding(rows, 'liquidity').length, 1);
  assert.equal(filterFunding(rows, '').length, 2);
  assert.equal(filterFunding(rows, 'missing').length, 0);
});

test('funding starts with its own loading state and identifies snapshot provenance', () => {
  const html = renderToStaticMarkup(createElement(FundingDashboardView));
  assert.match(html, /來源快照/);
  assert.match(html, /尚未由本工作台獨立核實/);
  assert.match(html, /正在載入 Funding Dashboard/);
  assert.doesNotMatch(html, /資金指標明細/);
});
