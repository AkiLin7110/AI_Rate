import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { CarryView } from '../../../src/features/desk/carry.tsx';
import {
  alignCurves,
  editCurve,
  estimate,
  horizons,
  importLeg,
  type CurveRow,
  type Leg,
} from '../../../src/features/desk/carry-model.ts';

const leg: Leg = {
  country: 'US',
  years: 10,
  direction: 1,
  notional: '1000000',
  dv01: '800',
  coupon: '4',
  price: '102',
  funding: '3',
  cost: '0.5',
  rate: '',
  shortRate: '',
  fixedBasis: 365,
  fundingBasis: 360,
};
const quote = { rate: 4.3, shortRate: 4 };

test('manual curve legs share the same node after editing either side', () => {
  const initial = [
    { ...leg, years: 5, rate: '3.9' },
    { ...leg, shortRate: '4.1' },
  ];
  const adjacent = editCurve(initial, 0, { years: 7 });
  assert.equal(adjacent[0].rate, '4.1');
  const changed = editCurve(adjacent, 0, { rate: '4.25' });
  assert.equal(changed[1].shortRate, '4.25');
  assert.equal(editCurve(changed, 1, { shortRate: '' })[0].rate, '');
  assert.equal(initial[1].shortRate, '4.1');
});
const close = (a: number, b: number) =>
  assert.ok(Math.abs(a - b) < 1e-8, a + ' ≠ ' + b);

test('curve endpoints align both markets, exclude future dates and preserve zero', () => {
  const today = '2026-04-19';
  const old = '2026-04-10';
  const legs = [leg, { ...leg, country: 'UK' }];
  const data: CurveRow[] = legs.flatMap(({ country }) =>
    ['10Y', '7Y'].map((tenor) => ({
      country,
      tenor,
      asset_class: 'cash',
      ticker: country + tenor,
      series_id: country + tenor,
      history: [
        { date: old, value: tenor === '7Y' ? -0.15 : 0 },
        { date: today, value: 2 },
        { date: '2026-04-20', value: 3 },
      ],
    })),
  );
  assert.equal(alignCurves(data, 'cash', legs, today)?.date, today);
  data[3].history.splice(1, 1);
  const common = alignCurves(data, 'cash', legs, today);
  assert.equal(common?.date, old);
  assert.equal(common?.stale, true);
  assert.deepEqual(common?.quotes[1], { rate: 0, shortRate: -0.15 });
  assert.equal(alignCurves(data.slice(0, 3), 'cash', legs, today), null);
  assert.equal(alignCurves(data, 'irs', legs, today), null);
  assert.equal(alignCurves(data, 'cash', [{ ...leg, years: 1 }], today), null);
});

test('bond accrual, dirty-price repo, curve roll and roundtrip cost use distinct units', () => {
  const estimateSide = (direction: 1 | -1) =>
    estimate('cash', [{ ...leg, direction }], [quote], '2024-01-31', '1M', 1)!;
  const long = estimateSide(1);
  const short = estimateSide(-1);
  assert.equal(long.days, 29);
  close(long.carry, (40000 * 29) / 365 - (30600 * 29) / 360);
  close(long.roll, ((10 * 29) / 365) * 800);
  assert.equal(long.cost, 400);
  close(long.net, long.carry + long.roll - 400);
  close(short.net, -long.carry - long.roll - 400);
  close(long.net + long.parallel * long.breakeven!, 0);
  close(short.net + short.parallel * short.breakeven!, 0);
});

test('swap fixed rate defaults to par, floating estimate and day count determine carry', () => {
  const swap: Leg = {
    ...leg,
    coupon: '',
    price: '',
    funding: '-0.5',
    fixedBasis: 360,
  };
  const curve = [{ rate: 0, shortRate: 0 }];
  const receive = estimate('irs', [swap], curve, '2026-01-31', '1W', 1)!;
  close(receive.carry, (5000 * 7) / 360);
  assert.equal(receive.roll, 0);
  const pay = estimate(
    'irs',
    [{ ...swap, coupon: '0.5', direction: -1 }],
    curve,
    '2026-01-31',
    '1W',
    1,
  )!;
  close(pay.carry, (-10000 * 7) / 360);
  assert.deepEqual(
    horizons.map(
      (h) => estimate('irs', [swap], curve, '2026-01-31', h, 1)?.days,
    ),
    [7, 28, 89, 181],
  );
});

test('cross-market spread shock converts each leg before adding and supports zero sensitivity', () => {
  const b: Leg = { ...leg, country: 'UK', direction: -1, dv01: '640' };
  const pair = estimate(
    'cash',
    [leg, b],
    [quote, quote],
    '2026-05-31',
    '3M',
    1.25,
  )!;
  assert.equal(pair.parallel, 0);
  close(pair.cost, 800);
  close(pair.net, pair.a.net + pair.b!.net);
  close(pair.breakeven!, -pair.net / 800);
  const sameSide = estimate(
    'cash',
    [leg, leg],
    [quote, quote],
    '2026-05-31',
    '3M',
    1,
  )!;
  assert.equal(sameSide.breakeven, null);
  assert.equal(
    estimate('cash', [leg, b], [quote, quote], '2026-05-31', '3M', NaN),
    null,
  );
});

test('empty and invalid assumptions cannot become a valid zero or a partial sum', () => {
  for (const invalid of [
    { notional: '' },
    { cost: '-0.1' },
    { price: '0' },
    { dv01: '0' },
    { coupon: ' ' },
    { funding: '' },
    { rate: '4', notional: '1e400' },
  ]) {
    assert.equal(
      estimate(
        'cash',
        [leg, { ...leg, ...invalid }],
        [quote, quote],
        '2026-07-31',
        '6M',
        1,
      ),
      null,
    );
  }
  assert.equal(
    estimate(
      'cash',
      [leg],
      [{ rate: NaN, shortRate: 4 }],
      '2026-07-31',
      '6M',
      1,
    ),
    null,
  );
});

test('import respects verified DV01, batch sizes, currency, and security type', () => {
  const raw = {
    country: 'DE',
    currency: 'EUR',
    asset_class: 'irs',
    tenor_bucket: '5Y',
    entry_price: 0,
    direction: -1,
    notional: 100000,
    bbg_model: 'yield_dv01',
    bbg_dv01: 45,
  };
  const imported = importLeg(raw)!.leg;
  assert.equal(imported.country, 'EA');
  assert.equal(imported.coupon, '0');
  assert.equal(imported.dv01, '45');
  assert.equal(imported.direction, -1);
  const batch = importLeg({ ...raw, has_executions: true })!.leg;
  assert.equal(batch.dv01, '');
  assert.equal(batch.notional, '');
  assert.equal(importLeg({ ...raw, currency: 'USD' }), null);
  assert.equal(importLeg({ ...raw, asset_class: 'fx_swap' }), null);
  assert.equal(importLeg({ ...raw, asset_class: 'bond' })!.leg.coupon, '');
  assert.equal(importLeg({ ...raw, tenor_bucket: '4Y' }), null);
});

test('imported futures use the national bond curve without treating contract points as cash inputs', () => {
  const raw = {
    country: 'DE',
    currency: 'EUR',
    asset_class: 'future',
    tenor_bucket: '10Y',
    bbg_model: 'future_points',
    bbg_multiplier: 1000,
    entry_price: 115,
    direction: -1,
    quantity: 4,
  };
  const item = importLeg(raw)!;
  assert.deepEqual(importLeg({ ...raw, asset_class: ' Futures ' }), item);
  assert.equal(item.asset, 'cash');
  assert.equal(item.isFuture, true);
  assert.equal(item.leg.country, 'DE');
  assert.equal(item.leg.direction, -1);
  assert.equal(item.leg.years, 10);
  assert.equal(item.leg.notional, '');
  assert.equal(item.leg.price, '');
  assert.equal(item.leg.coupon, '');
  assert.equal(item.leg.dv01, '');
  assert.equal(importLeg({ ...raw, currency: 'USD' }), null);
  assert.equal(importLeg({ ...raw, country: 'EA' }), null);
  assert.equal(importLeg({ ...raw, tenor_bucket: '2s10s' }), null);
});

test('carry page separates saved curves and manual assumptions before data is loaded', () => {
  const html = renderToStaticMarkup(createElement(CarryView));
  for (const text of [
    '公債',
    'IRS／OIS',
    'Curve 曲線',
    'Cross-market 跨市場',
    'Bloomberg 已存日線',
    '手填曲線',
    '範例假設',
    '來回成本',
    '損平利率變動',
    '整腿 DV01',
    '帶入既有交易',
    ...horizons,
  ])
    assert.ok(html.includes(text), text);
  assert.ok(html.includes('讀取曲線中'));
});
