import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  alignCurves,
  calendarDays,
  estimate,
  estimatePortfolio,
  horizons,
  rollDownBp,
  type Asset,
  type CurveRow,
  type Leg,
} from '../../../src/features/desk/carry-model.ts';

const date = '2024-01-31';
const bond: Leg = {
  country: 'US',
  years: 5,
  direction: 1,
  notional: '1000000',
  dv01: '460',
  price: '101',
  coupon: '4',
  funding: '3.25',
  cost: '0.5',
  fixedBasis: 365,
  fundingBasis: 360,
  rate: '',
  shortRate: '',
};
const swap: Leg = {
  ...bond,
  direction: -1,
  price: '',
  coupon: '',
  fixedBasis: 360,
};
const quote = { rate: 4.25, shortRate: 4.0 };
const near = (value: number, expected: number) =>
  assert.ok(Math.abs(value - expected) < 1e-8, value + ' ≠ ' + expected);

test('mixed cash and swap endpoints use the latest shared observation across all legs', () => {
  function node(
    asset: Asset,
    years: number,
    rate: number,
    country = 'US',
  ): CurveRow {
    const ticker = [country, asset, years].join(' ');
    return {
      country,
      asset_class: asset,
      tenor: years + 'Y',
      ticker,
      series_id: ticker,
      history: [
        { date, value: rate + 1 },
        { date: '2024-01-29', value: rate },
        { date: '2024-01-02', value: 99 },
        { date: '2024-02-01', value: 98 },
      ],
    };
  }
  const rows = [
    node('cash', 5, 4),
    node('cash', 3, 3.5),
    node('irs', 5, 4.5),
    node('irs', 3, 4.1),
    node('irs', 5, 0, 'EA'),
    node('irs', 3, -0.25, 'EA'),
  ];
  rows[5].history[0].value = NaN;
  const assets: Asset[] = ['cash', 'irs', 'irs'];
  const legs = [bond, swap, { ...swap, country: 'EA' }];
  const aligned = alignCurves(rows, assets, legs, date)!;
  assert.equal(aligned.date, '2024-01-29');
  assert.deepEqual(aligned.quotes, [
    { rate: 4, shortRate: 3.5 },
    { rate: 4.5, shortRate: 4.1 },
    { rate: 0, shortRate: -0.25 },
  ]);
  assert.equal(alignCurves(rows.slice(0, -1), assets, legs, date), null);
  assert.equal(alignCurves(rows, ['cash'], legs, date), null);
  assert.equal(alignCurves(rows, [], [], date), null);
});

test('roll in bp can be shown before sizing and changes sign with direction', () => {
  const empty = {
    ...bond,
    notional: '',
    dv01: '',
    coupon: '',
    funding: '',
    price: '',
    cost: '',
  };
  const days = calendarDays(date, '1M');
  assert.equal(days, 29);
  const gain = (25 * days) / (365 * 2);
  near(rollDownBp(empty, quote, days)!, gain);
  near(rollDownBp({ ...empty, direction: -1 }, quote, days)!, -gain);
  assert.equal(rollDownBp({ ...empty, direction: 0 }, quote, days), null);
  assert.equal(rollDownBp(empty, { rate: 4, shortRate: NaN }, days), null);
  assert.equal(rollDownBp(empty, quote, 0), null);
  assert.equal(rollDownBp(empty, quote, 731), null);
  assert.equal(
    estimatePortfolio(['cash'], [empty], [quote], date, '1M', [1]),
    null,
  );
});

test('single-leg and curve spread portfolios agree with the desk calculator for all horizons', () => {
  const other: Leg = { ...bond, years: 10, direction: -1, dv01: '900' };
  for (const horizon of horizons) {
    for (const legs of [[bond], [bond, other]]) {
      const quotes = legs.map(() => quote);
      const ref = estimate('cash', legs, quotes, date, horizon, 1)!;
      const result = estimatePortfolio(
        legs.map(() => 'cash'),
        legs,
        quotes,
        date,
        horizon,
        legs.map(() => 1),
      )!;
      assert.equal(result.spread, legs.length === 2);
      assert.equal(result.parts.length, legs.length);
      for (const key of [
        'days',
        'net',
        'carry',
        'roll',
        'cost',
        'parallel',
        'breakeven',
      ] as const)
        assert.equal(result[key], ref[key]);
      assert.deepEqual(result.parts[0], ref.a);
      assert.deepEqual(result.parts[1], ref.b);
    }
  }
});

test('two distinct curves at the same tenor use B minus A but duplicate nodes use parallel risk', () => {
  const pair = estimatePortfolio(
    ['cash', 'irs'],
    [bond, swap],
    [quote, quote],
    date,
    '1W',
    [1, 1],
  )!;
  assert.equal(pair.spread, true);
  assert.equal(pair.parallel, 0);
  near(pair.net + pair.breakeven! * 460, 0);
  const repeated = estimatePortfolio(
    ['cash', 'cash'],
    [bond, bond],
    [quote, quote],
    date,
    '1W',
    [1, 1],
  )!;
  assert.equal(repeated.spread, false);
  near(repeated.net + repeated.breakeven! * repeated.parallel, 0);
  const flat = estimatePortfolio(
    ['cash', 'cash'],
    [bond, { ...bond, direction: -1 }],
    [quote, quote],
    date,
    '1W',
    [1, 1],
  )!;
  assert.equal(flat.breakeven, null);
  assert.equal(flat.net, -460);
  const cross = estimatePortfolio(
    ['cash', 'cash'],
    [bond, { ...bond, country: 'UK' }],
    [quote, quote],
    date,
    '1W',
    [1, 1.25],
  )!;
  assert.equal(cross.spread, true);
  near(cross.net + (cross.breakeven! * (460 - 460 * 1.25)) / 2, 0);
});

test('three mixed currency legs use each whole-leg DV01 and apply FX only once', () => {
  const euros = { ...swap, country: 'EA', dv01: '300' };
  const sterling = { ...bond, country: 'UK', dv01: '100' };
  const result = estimatePortfolio(
    ['cash', 'irs', 'cash'],
    [bond, euros, sterling],
    [quote, quote, quote],
    date,
    '1W',
    [1, 1.1, 1.25],
  )!;
  assert.equal(result.spread, false);
  assert.equal(result.parallel, -460 + 330 - 125);
  near(result.net + result.breakeven! * result.parallel, 0);
  near(result.parts[1].carry, (-1100000 * 0.01 * 7) / 360);
  near(result.parts[1].roll, (-330 * 25 * 7) / (365 * 2));
  near(result.cost, 0.5 * (460 + 330 + 125));
  near(result.carry + result.roll - result.cost, result.net);
});

test('a portfolio must include every leg and valid conversions before publishing a total', () => {
  function price(
    n: number,
    patch: Partial<Leg> = {},
    rates = Array(n).fill(1),
  ) {
    const legs = Array.from({ length: n }, (_, i) =>
      i === n - 1 ? { ...bond, ...patch } : bond,
    );
    return estimatePortfolio(
      legs.map(() => 'cash'),
      legs,
      legs.map(() => quote),
      date,
      '3M',
      rates,
    );
  }
  const single = price(1)!;
  const complete = price(20)!;
  assert.equal(complete.parts.length, 20);
  near(complete.net, single.net * 20);
  assert.equal(price(21), null);
  assert.equal(price(0), null);
  assert.equal(price(20, { funding: '' }), null);
  assert.equal(price(2, {}, [1]), null);
  assert.equal(price(2, {}, [1.1, 1]), null);
  assert.equal(price(2, {}, [1, 0]), null);
  assert.equal(price(2, {}, [1, NaN]), null);
  assert.equal(estimatePortfolio([], [bond], [quote], date, '3M', [1]), null);
  assert.equal(estimatePortfolio(['cash'], [bond], [], date, '3M', [1]), null);
});
