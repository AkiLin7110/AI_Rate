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

test('recent verified CPI replaces stale PCE while preserving its own history and source', () => {
  const data = base();
  data[0].period = '2026-07';
  const cpi = row('CPI_US_CORE', 'inflation', [2.4, 2.3, 2.2], {
    sourceUrl: 'https://example.com/cpi',
  });
  data.push(cpi);
  const result = classify(data);
  assert.equal(result.evidence[0].indicator, 'CPI_US_CORE');
  assert.equal(result.evidence[0].sourceUrl, cpi.sourceUrl);
  assert.match(result.evidence[0].reading, /-0.2pp/);
  assert.equal(policyOutlook(result), 'easing');
  assert.equal(
    classify([...data].reverse()).evidence[0].indicator,
    'CPI_US_CORE',
  );
});

test('selection prefers current usable trends and newer observations within an anchor family', () => {
  for (const options of [
    { period: '2025-11' },
    { period: '2027-01' },
    { period: 'invalid' },
    { period: '2026 YTD' },
    { status: 'unverified' },
    { status: undefined },
    { value: null },
    { history: [] },
  ]) {
    const data = base();
    data[0] = { ...data[0], ...options };
    data.push(row('CPI_US_CORE', 'inflation', [2.4, 2.3, 2.2]));
    assert.equal(
      classify(data).evidence[0].indicator,
      'CPI_US_CORE',
      JSON.stringify(options),
    );
  }
  const data = base();
  data[0] = row('PCE_US_CORE', 'inflation', [3, 3.1, 3.2], {
    period: '2026-10',
    history: [{ period: '2026-09', value: 3.1, status: 'verified' }],
  });
  data.push(row('CPI_US_CORE', 'inflation', [2.4, 2.3, 2.2]));
  assert.equal(classify(data).evidence[0].indicator, 'CPI_US_CORE');
});

test('current headline replaces unusable core without substituting PPI or another country', () => {
  const data = base();
  data[0].period = '2025-11';
  data.push(row('CPI_US_ALL', 'inflation', [2.4, 2.3, 2.2]));
  data.push(row('PPI_US_FINAL', 'inflation', [99, 99, 99]));
  data.push(row('CPI_US_CORE', 'inflation', [99, 99, 99], { country: 'UK' }));
  assert.equal(classify(data).evidence[0].indicator, 'CPI_US_ALL');
  assert.equal(policyOutlook(classify(data)), 'easing');
});

test('GDP and wages also fall back to current verified alternatives', () => {
  const data = base();
  data[1].period = '2025-Q3';
  data.push(
    row('US_GDP_MONTHLY', 'growth', [0.1, 0.2, 0.3], { unit: '% m/m, real' }),
  );
  data.push(row('ECI_US', 'wages', [3.5], { period: '2025-Q3' }));
  const result = classify(data);
  assert.equal(result.evidence[1].indicator, 'US_GDP_MONTHLY');
  assert.equal(result.evidence[1].policySignal, 'tightening');
  assert.equal(result.evidence[3].indicator, 'US_AHE');
});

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

const renderHeatmap = (data, snapshot = asOf, countries = ['US']) =>
  renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      defaultView: 'latest',
      countries,
      series: data,
      asOf: snapshot,
      categories: {
        inflation: '通膨',
        growth: '成長',
        employment: '就業',
        wages: '薪資',
        surveys: '調查',
      },
      onOpenCategory: () => {},
    }),
  );

test('official estimates and provisional observations stay explicitly labelled', () => {
  const data = base();
  data[0].sourceFlags = 'e';
  data[3].sourceFlags = 'p';
  const result = classify(data);
  assert.equal(result.evidence[0].statusNote, '官方估計值');
  assert.equal(result.evidence[3].statusNote, '官方初值，可能修訂');
  assert.match(renderHeatmap(data), /官方估計值/);
  assert.match(renderHeatmap(data), /官方初值，可能修訂/);
});

test('official ESI uses its own history rather than PMI 50 or long-run index 100', () => {
  for (const [values, expected] of [
    [[106, 105, 104], 'easing'],
    [[92, 94, 96], 'balanced'],
  ]) {
    const data = [
      row('FR_ECONOMIC_SENTIMENT', 'surveys', values, {
        country: 'FR',
        unit: 'index, SA',
      }),
    ];
    const result = classifyCurrentRegime('FR', data, asOf);
    assert.equal(result.evidence[4].policySignal, expected);
    assert.match(result.evidence[4].period, /2026-11/);
  }
  const data = [
    row('FR_ECONOMIC_SENTIMENT', 'surveys', [96], {
      country: 'FR',
      unit: 'index, SA',
    }),
  ];
  const result = classifyCurrentRegime('FR', data, asOf);
  assert.equal(result.evidence[4].policySignal, 'unavailable');
  assert.match(result.evidence[4].unavailableReason, /短期歷史不足/);
});

test('unavailable cells explain stale, annual, future, invalid, missing and unverified observations', () => {
  for (const [options, reason] of [
    [{ period: '2026-07' }, /資料期間過舊.*2026-07.*5 個月.*最多 4 個月/],
    [{ period: '2026 YTD' }, /僅有年度／YTD資料/],
    [{ period: '2027-01' }, /2027-01 晚於資料快照/],
    [{ period: 'invalid' }, /統計期間無效/],
    [{ value: null }, /最新觀測缺值/],
    [{ value: NaN }, /最新觀測缺值或數值無效/],
    [{ status: 'unverified' }, /資料尚未核實/],
    [{ status: undefined }, /資料尚未核實/],
    [{ history: [] }, /短期歷史不足或不連續.*至少 2 期/],
    [
      { history: [{ period: '2026-09', value: 3, status: 'verified' }] },
      /短期歷史不足或不連續/,
    ],
    [
      { history: [{ period: '2026-10', value: 3, status: 'unverified' }] },
      /短期歷史不足或不連續/,
    ],
  ]) {
    const data = base();
    data[0] = { ...data[0], ...options };
    const evidence = classify(data).evidence[0];
    assert.equal(evidence.policySignal, 'unavailable');
    assert.match(evidence.unavailableReason, reason);
    const html = renderHeatmap(data);
    assert.match(html, reason);
    assert.ok(html.includes(`通膨：${evidence.unavailableReason}`));
    assert.doesNotMatch(html, /NaN|undefined/);
  }
});

test('aggregate reasons include only unavailable principal signals', () => {
  const data = base();
  data[1].period = '2026-Q1';
  data[3].period = '2026 YTD';
  const result = classify(data);
  assert.match(result.evidence[1].unavailableReason, /最多 6 個月/);
  assert.match(result.evidence[3].unavailableReason, /年度／YTD/);
  const html = renderHeatmap(data);
  const aggregate = html.match(
    /aria-label="美國綜合判讀：資料不足"[\s\S]*?<\/td>/,
  )[0];
  assert.ok(
    aggregate.includes(`成長：${result.evidence[1].unavailableReason}`),
  );
  assert.doesNotMatch(aggregate, /薪資：|通膨：/);
});

test('empty and wholly unverified regimes show category-specific reasons without leaking countries', () => {
  assert.match(renderHeatmap([]), /通膨：尚無通膨資料/);
  assert.match(renderHeatmap([]), /成長：尚無成長資料/);
  const html = renderHeatmap(
    base().map((s) => ({ ...s, status: 'unverified' })),
  );
  assert.match(html, /通膨：資料尚未核實/);
  assert.match(html, /成長：資料尚未核實/);
  assert.match(renderHeatmap(base(), asOf, ['DE']), /尚無通膨資料/);
  assert.match(renderHeatmap(base(), 'bad'), /缺少有效資料快照日期/);
});

test('missing and unusable surveys explain why no survey direction is shown', () => {
  for (const [options, reason] of [
    [{ period: '2025-11' }, /資料期間過舊/],
    [{ period: '2027-01' }, /晚於資料快照/],
    [{ status: 'unverified' }, /資料尚未核實/],
    [{ period: 'bad' }, /統計期間無效/],
    [{ seriesId: 'IFO_GERMANY_BUSINESS', history: [] }, /短期歷史不足或不連續/],
  ]) {
    const data = base();
    data[4] = { ...data[4], ...options };
    const evidence = classify(data).evidence[4];
    assert.equal(evidence.policySignal, 'unavailable');
    assert.match(evidence.unavailableReason, reason);
    assert.match(renderHeatmap(data), reason);
  }
  assert.match(
    renderHeatmap(base().filter((s) => s.category !== 'surveys')),
    /尚無調查資料/,
  );
});

test('heatmap renders all categories, explicit labels, provenance and ECB scope', () => {
  const data = base();
  const html = renderToStaticMarkup(
    createElement(MacroPolicyHeatmap, {
      defaultView: 'latest',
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
      defaultView: 'latest',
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
