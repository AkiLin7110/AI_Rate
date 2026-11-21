import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  forwardOutright,
  localFundingBasis,
  swapPoints,
  turnPremiumPips,
} from '../../../src/features/fx-liquidity/fx-liquidity-math.ts';
import {
  morningBrief,
  researchPairFor,
  researchPairs,
  scenarios,
} from '../../../src/features/fx-liquidity/fx-liquidity-research.ts';
import {
  FxLiquidityView,
  quotedPips,
} from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';
import { FxDeskNote } from '../../../src/features/fx-liquidity/fx-desk-note.tsx';
import { FxSwapMarkets } from '../../../src/features/products/product-reactions.tsx';

const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));

test('CIP points reproduce the report 90D teaching table for all five pairs', () => {
  for (const pair of researchPairs) {
    const { spot, usd, local, points } = pair.example;
    const computed = [
      swapPoints(pair, spot, usd, local, 90),
      swapPoints(pair, spot, usd + 0.2, local, 90),
      swapPoints(pair, spot, usd, local + 0.2, 90),
    ];
    computed.forEach((value, index) =>
      assert.ok(
        Math.abs(value - points[index]) < 0.006,
        `${pair.pair} ${index}: ${value} vs ${points[index]}`,
      ),
    );
  }
});

test('USD funding premium moves USD/SGD points opposite to local-front pairs', () => {
  const eur = researchPairFor('EUR/USD');
  const sgd = researchPairFor('USD/SGD');
  const up = (p) =>
    swapPoints(p, p.example.spot, p.example.usd + 0.2, p.example.local, 90) -
    swapPoints(p, p.example.spot, p.example.usd, p.example.local, 90);
  assert.ok(up(eur) > 0);
  assert.ok(up(sgd) < 0);
  // F = S × SGD factor / USD factor for the local-back pair (p.2).
  assert.equal(forwardOutright(sgd, 1.3, 4, 2, 90).toFixed(6), '1.293476');
  assert.equal(forwardOutright(eur, 1.1, 4, 2, 90).toFixed(6), '1.105473');
});

test('Local Funding Basis is zero at OIS-implied points and signed by direction', () => {
  for (const pair of researchPairs) {
    const { spot, usd, local } = pair.example;
    const fair = swapPoints(pair, spot, usd, local, 90);
    const at = localFundingBasis(pair, spot, fair, usd, local, 90);
    assert.ok(Math.abs(at.basisBp) < 1e-6, pair.pair);
    assert.ok(Math.abs(at.impliedPct - local) < 1e-9, pair.pair);
    // Lower points make local funding dearer for EUR/GBP/AUD/NZD; USD/SGD is reversed.
    const lower = localFundingBasis(pair, spot, fair - 5, usd, local, 90);
    assert.equal(lower.basisBp > 0, pair.localFront, pair.pair);
  }
});

test('turn premium converts annualised bp into short-period pips', () => {
  const eur = researchPairFor('EUR/USD');
  const sgd = researchPairFor('USD/SGD');
  assert.equal(turnPremiumPips(eur, 1.1, 150, 4).toFixed(4), '1.8333');
  assert.equal(turnPremiumPips(sgd, 1.3, 150, 4).toFixed(4), '-2.1667');
});

test('forward points honour Bloomberg FWD_SCALE when converted to pips', () => {
  const row = { latest: { value: 54.73 }, forward_scale: 4 };
  assert.equal(quotedPips(row).toFixed(2), '54.73');
  assert.equal(
    quotedPips({ latest: { value: 44.77 }, forward_scale: 4 }),
    44.77,
  );
  assert.equal(quotedPips({ latest: null }), null);
  assert.equal(
    quotedPips({ latest: { value: -0.5 }, forward_scale: 2 }).toFixed(2),
    '-50.00',
  );
});

test('research tables cover all five pairs and USD/SGD reverse reading', () => {
  assert.deepEqual(
    researchPairs.map((item) => item.pair),
    ['EUR/USD', 'GBP/USD', 'AUD/USD', 'NZD/USD', 'USD/SGD'],
  );
  assert.equal(researchPairFor('USD/SGD').localFront, false);
  assert.equal(researchPairFor('USD/JPY'), undefined);
  for (const pair of researchPairs) assert.ok(morningBrief[pair.pair]);
  assert.ok(
    scenarios.some(([seen, , , pairs]) =>
      seen.startsWith('USD/SGD') ? pairs.join() === 'USD/SGD' : false,
    ),
  );
});

test('liquidity page renders the overview tab with report citations', () => {
  const html = render(FxLiquidityView, { api: '/api', initialPair: 'NZD/USD' });
  assert.match(html, /FX Swap 流動性 · 五幣對研究工作台/);
  assert.match(html, /CIP 定價試算/);
  assert.match(html, /Local Funding Basis/);
  assert.match(html, /交易判斷原則/);
  assert.match(html, /NZD Desk 快速判讀/);
  assert.match(html, /［p\.1］/);
});

test('desk note quotes research and offers the liquidity page link', () => {
  const html = render(FxDeskNote, {
    pair: 'USD/SGD',
    available: ['EUR/USD', 'USD/SGD'],
    onSelectPair: () => {},
    onOpenLiquidity: () => {},
  });
  assert.match(html, /本幣在後 · 反向解讀 points/);
  assert.match(html, /把 USD\/SGD 當 SGD\/USD 讀 points/);
  assert.match(html, /開啟 FX Swap 流動性/);
  assert.equal(
    render(FxDeskNote, {
      pair: 'USD/JPY',
      available: ['USD/JPY'],
      onSelectPair: () => {},
    }),
    '',
  );
});

test('FX Swap market table shows research note and SGD warning beside rows', () => {
  const row = (pair, tenor) => ({
    series_id: `PRODUCT_FXSWAP_${pair.replace('/', '')}_${tenor}`,
    country: 'US',
    markets: ['US'],
    asset_class: 'fx_swap',
    fx_pair: pair,
    forward_scale: 4,
    name: `${pair} FX Swap ${tenor}`,
    ticker: 'X Curncy',
    field: 'PX_LAST',
    tenor,
    unit: 'points',
    latest: null,
    status: 'missing',
    age_days: null,
    changes: Object.fromEntries(
      ['daily', 'weekly', 'monthly', '3m'].map((key) => [
        key,
        {
          value: null,
          baseline_date: null,
          target_date: null,
          unit: 'points',
        },
      ]),
    ),
    trends: { daily: [], weekly: [], monthly: [], '3m': [] },
  });
  const html = render(FxSwapMarkets, {
    items: [row('USD/JPY', '1M'), row('AUD/USD', '1M'), row('USD/SGD', '1M')],
  });
  assert.match(html, /研究重點 · Desk 判讀/);
  assert.match(html, /AUD Desk 快速判讀/);
  assert.match(html, /USD\/SGD 的本幣位於報價後端/);
  const jpyOnly = render(FxSwapMarkets, { items: [row('USD/JPY', '1M')] });
  assert.doesNotMatch(jpyOnly, /研究重點/);
});
