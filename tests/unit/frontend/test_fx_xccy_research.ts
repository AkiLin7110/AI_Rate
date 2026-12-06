import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  PairResearchUpdate,
  XccyFramework,
  XccySeasonality,
} from '../../../src/features/fx-liquidity/fx-xccy-panels.tsx';
import {
  pairResearchUpdates,
  seasonalViewFor,
  seasonalViews,
} from '../../../src/features/fx-liquidity/fx-xccy-research.ts';

const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));

test('seasonal coverage is exactly six currencies and twelve months, with PDF page references', () => {
  assert.deepEqual(
    seasonalViews.map((view) => view.currency),
    ['EUR', 'JPY', 'GBP', 'CAD', 'CHF', 'AUD'],
  );
  for (const [index, view] of seasonalViews.entries()) {
    assert.equal(view.page, 2 + index * 2);
    assert.equal(view.figure, index + 1);
    assert.deepEqual(
      view.months.map(([month]) => month),
      Array.from({ length: 12 }, (_, month) => month + 1),
    );
    assert.ok(
      view.months.every(([, ...values]) =>
        values.slice(0, 3).every((value) => ['up', 'down'].includes(value)),
      ),
    );
  }
  assert.equal(seasonalViewFor('NZD'), undefined);
  assert.equal(seasonalViewFor('SGD'), undefined);
});

test('selected Our call arrows match PDF tables rather than adjacent historical averages', () => {
  // Independently checked against rendered Figures 1–6, including rows whose
  // forecast arrows oppose the signs in the historical-average columns.
  const cases = [
    ['EUR', 2, ['up', 'up', 'down']],
    ['EUR', 6, ['up', 'down', 'down']],
    ['JPY', 7, ['down', 'up', 'up']],
    ['JPY', 12, ['up', 'down', 'down']],
    ['GBP', 1, ['down', 'down', 'down']],
    ['GBP', 3, ['up', 'up', 'up']],
    ['CAD', 6, ['down', 'up', 'up']],
    ['CAD', 10, ['down', 'down', 'up']],
    ['CHF', 2, ['down', 'down', 'up']],
    ['CHF', 12, ['down', 'down', 'up']],
    ['AUD', 1, ['down', 'down', 'up']],
    ['AUD', 11, ['up', 'up', 'up']],
  ];
  for (const [currency, month, expected] of cases) {
    const row = seasonalViewFor(currency).months.find(
      ([number]) => number === month,
    );
    assert.deepEqual(row.slice(1, 4), expected, `${currency} ${month}`);
  }
});

test('seasonality renders forecast convention, publication date and source, without fabricated NZD or SGD rows', () => {
  const covered = render(XccySeasonality, { initialCurrency: 'AUD' });
  assert.equal((covered.match(/scope="row"/g) ?? []).length, 12);
  assert.match(covered, /2026-11-23/);
  assert.match(covered, /Our call/);
  assert.match(covered, /不是即期匯率或短端 FX Swap points/);
  assert.match(covered, /Seasonality p\.12–13／Figure 6/);
  assert.match(covered, /XCCY_ 2027 Seasonality View.pdf/);
  for (const currency of ['NZD', 'SGD']) {
    const missing = render(XccySeasonality, { initialCurrency: currency });
    assert.match(missing, /原報告未提供 2027 逐月方向/);
    assert.doesNotMatch(missing, /<table/);
  }
});

test('framework separates funding avenues, tenors and basis conventions', () => {
  const html = render(XccyFramework);
  for (const expected of [
    'USD Demand',
    'Non-USD Term Demand',
    'USD Avenue',
    'Treasury 調度',
    'Dealer hedge',
    '集中展期',
    'O/N–1W',
    'Local Funding Basis',
    'ACT/365F',
    'BoB',
    'Prime MMF',
  ])
    assert.ok(html.includes(expected), expected);
  assert.match(html, /2027 報告預測，非即時訊號/);
});

test('all five existing pairs have scoped updates and central bank data caveats', () => {
  for (const pair of ['EUR/USD', 'GBP/USD', 'AUD/USD', 'NZD/USD', 'USD/SGD']) {
    assert.ok(pairResearchUpdates[pair].source);
    assert.ok(render(PairResearchUpdate, { pair }).includes(pair));
  }
  assert.match(
    render(PairResearchUpdate, { pair: 'NZD/USD' }),
    /D12 不能直接當日頻淨注入/,
  );
  assert.match(render(PairResearchUpdate, { pair: 'USD/SGD' }), /沖銷效果/);
  assert.match(
    render(PairResearchUpdate, { pair: 'AUD/USD' }),
    /不等於自訂 Local Funding Basis/,
  );
  assert.equal(render(PairResearchUpdate, { pair: 'USD/JPY' }), '');
});
