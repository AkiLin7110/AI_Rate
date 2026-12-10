import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { classifyCurrentRegime } from '../../../src/features/macro/regime-classifier.ts';
import {
  MacroPolicyHeatmap,
  policyOutlook,
} from '../../../src/features/macro/policy-heatmap.tsx';

const asOf = '2026-12-10T02:00:00Z';
const row = (id, category, values, options = {}) => ({
  country: 'US',
  seriesId: id,
  label: id,
  category,
  period: '2026-11',
  value: values.at(-1),
  unit: '% y/y',
  status: 'verified',
  sourceUrl: 'https://example.com/official',
  history: values.map((value, i) => ({
    period: `2026-${String(9 + i).padStart(2, '0')}`,
    value,
    status: 'verified',
  })),
  ...options,
});
const base = (prices = [3, 3.3, 3.6], growth = 0.6) => [
  row('PCE_US_CORE', 'inflation', prices),
  row('US_GDP', 'growth', [growth], { period: '2026-Q3', unit: '% q/q, real' }),
  row('US_UNEMPLOYMENT', 'employment', [4.1, 4.3, 4.5]),
  row('US_AHE', 'wages', [4.2, 4, 3.8]),
  row('ISM_SERVICES', 'surveys', [53, 53, 53], { unit: 'index' }),
];
const classify = (data, snapshot = asOf) =>
  classifyCurrentRegime('US', data, snapshot);

test('policy outlook distinguishes tightening, easing and stagflation conflict without averaging colors', () => {
  assert.equal(policyOutlook(classify(base())), 'tightening');
  const falling = classify(base([3.6, 3.3, 3]));
  assert.equal(falling.evidence[0].policySignal, 'mixed');
  assert.equal(falling.evidence[1].policySignal, 'tightening');
  assert.equal(policyOutlook(falling), 'easing');
  assert.equal(policyOutlook(classify(base([2.4, 2.3, 2.2], -0.1))), 'easing');
  assert.equal(policyOutlook(classify(base([3, 3.3, 3.6], -0.1))), 'mixed');
});

test('labor and wage signals use the economically opposite directions', () => {
  const result = classify(base());
  assert.equal(result.evidence[2].policySignal, 'easing');
  assert.equal(result.evidence[3].policySignal, 'easing');
  const data = base();
  data[2] = row('US_UNEMPLOYMENT', 'employment', [4.5, 4.3, 4.1]);
  data[3] = row('US_AHE', 'wages', [3.8, 4, 4.2]);
  assert.equal(classify(data).evidence[2].policySignal, 'tightening');
  assert.equal(classify(data).evidence[3].policySignal, 'tightening');
});

test('annual, old, future, invalid and unverified principal observations cannot imply a current stance', () => {
  for (const options of [
    { period: '2026 YTD', cutoffPeriod: '2026-11' },
    { period: '2025-11' },
    { period: '2027-01' },
    { period: 'invalid' },
    { status: 'unverified' },
    { value: NaN },
  ]) {
    const data = base();
    data[0] = { ...data[0], ...options };
    assert.equal(
      policyOutlook(classify(data)),
      'unavailable',
      JSON.stringify(options),
    );
  }
  const data = base();
  data[1] = row('MACRO_US_GROWTH_HEADLINE', 'growth', [2], {
    period: '2026 YTD',
    cutoffPeriod: '2026-11',
  });
  assert.equal(policyOutlook(classify(data)), 'unavailable');
  assert.equal(policyOutlook(classify(base(), 'bad')), 'unavailable');
  assert.equal(policyOutlook(classify([])), 'unavailable');
});

test('incomplete trends and old or future peripheral data stay grey', () => {
  const data = base();
  data[0].history[1].value = null;
  assert.equal(policyOutlook(classify(data)), 'unavailable');
  for (const period of ['2025-11', '2027-01', 'bad']) {
    const peripheral = base();
    for (const i of [2, 3, 4]) peripheral[i].period = period;
    assert.deepEqual(
      classify(peripheral)
        .evidence.slice(2)
        .map((e) => e.policySignal),
      ['unavailable', 'unavailable', 'unavailable'],
    );
  }
});

test('SAAR GDP conversion and quarterly freshness apply before policy coloring', () => {
  const data = base();
  data[1] = { ...data[1], value: 1, unit: '% q/q, SAAR, real' };
  assert.equal(classify(data).evidence[1].policySignal, 'balanced');
  data[1].value = 3;
  assert.equal(classify(data).evidence[1].policySignal, 'tightening');
  data[1].period = '2026-Q1';
  assert.equal(policyOutlook(classify(data)), 'unavailable');
});

test('surveys distinguish weak demand from rising inflation expectations', () => {
  const data = base();
  data[4] = row('ISM_SERVICES', 'surveys', [48, 48, 48], { unit: 'index' });
  assert.equal(classify(data).evidence[4].policySignal, 'easing');
  data.push(row('UMICH_1Y_INFL', 'surveys', [3, 3.3, 3.6]));
  assert.equal(classify(data).evidence[4].policySignal, 'mixed');
  data[4].value = 53;
  assert.equal(classify(data).evidence[4].policySignal, 'tightening');
  const ifo = base().filter((s) => s.category !== 'surveys');
  ifo.push(row('IFO_GERMANY_BUSINESS', 'surveys', [90], { unit: 'index' }));
  assert.equal(classify(ifo).evidence[4].policySignal, 'unavailable');
});

test('heatmap renders all categories, explicit labels, provenance and ECB scope', () => {
  const data = base();
  const html = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      countries: ['US'],
      series: data,
      asOf,
      categories: {
        inflation: '通膨',
        growth: '成長',
        employment: '就業',
        wages: '薪資',
        surveys: '調查',
        other: '其他已核實數據',
      },
      onOpenCategory: () => {},
    }),
  );
  for (const text of [
    '政策環境 Heatmap',
    '偏緊縮',
    '偏寬鬆',
    '訊號分歧',
    '資料不足',
    '背景參考',
    '2026-11',
    'https://example.com/official',
    '查看美國通膨資料',
  ])
    assert.ok(html.includes(text), text);
  const empty = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      countries: ['DE'],
      series: data,
      asOf,
      categories: { inflation: '通膨' },
      onOpenCategory: () => {},
    }),
  );
  assert.match(empty, /政策由 ECB 決定/);
  assert.match(empty, /尚無可用的近期證據/);
  assert.doesNotMatch(empty, /NaN|undefined/);
});
