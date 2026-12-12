import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import type { CurveRow } from '../../../src/features/desk/carry-model.ts';
import { TradeCarry } from '../../../src/features/trading/trade-carry.tsx';
import {
  appendTradeLeg,
  editTradeLeg,
  planHorizon,
  removeTradeLeg,
  tradeCarryLeg,
  tradeCarryPreview,
} from '../../../src/features/trading/trade-carry-model.ts';
import type { ManualLeg } from '../../../src/features/workspace/workspace-types.ts';

const today = '2026-12-13';
const bond: ManualLeg = {
  country: 'US',
  asset_class: 'bond',
  tenor: '5Y',
  currency: 'USD',
  ticker: 'US 5Y',
  direction: 1,
  entry_price: '99',
  quantity: '4',
  notional: '1000000',
};
const inputs: ManualLeg = {
  ...bond,
  carry_mode: 'manual',
  carry_rate: '4.5',
  carry_short_rate: '4',
  carry_price: '101',
  carry_coupon: '3',
  carry_dv01: '460',
  carry_size: '1000000',
  carry_cost: '0.5',
  carry_funding: '3.5',
};
function node(tenor: string, rate: number): CurveRow {
  return {
    country: 'US',
    asset_class: 'cash',
    tenor,
    ticker: tenor,
    series_id: tenor,
    history: [
      { date: '2026-11-02', value: rate },
      { date: '2026-12-12', value: rate + 1 },
      { date: '2026-12-14', value: 99 },
    ],
  };
}
const curves = [node('5Y', 4.5), node('3Y', 4)];

test('draft and confirmation show signed roll without fake coupon, dirty price, DV01 or costs', () => {
  const result = tradeCarryPreview([bond], curves, today);
  assert.equal(result.aligned?.date, '2026-12-12');
  const preview = result.previews[0]!;
  assert.equal(preview.leg.price, '');
  assert.equal(preview.leg.coupon, '');
  assert.equal(preview.leg.dv01, '');
  assert.equal(preview.leg.cost, '');
  assert.ok(Math.abs(preview.rolls[0]! - (50 * 7) / (2 * 365)) < 1e-8);
  assert.ok(result.results.every((row) => row.value === null));
  const short = tradeCarryPreview([{ ...bond, direction: -1 }], curves, today);
  assert.equal(short.previews[0]?.rolls[0], -preview.rolls[0]!);
  const noSize = tradeCarryPreview([{ ...inputs, notional: '' }], null, today);
  assert.ok(noSize.previews[0]?.missing.includes('本金'));
  assert.equal(noSize.results[0].value, null);
});

test('a fill date limits all legs, and clearing the date disables the estimate safely', () => {
  const first = { ...inputs, carry_mode: 'daily', trade_date: '2026-11-05' };
  const second = { ...first, trade_date: '2026-11-28' };
  const result = tradeCarryPreview([first, second], curves, today, true);
  assert.equal(result.cutoff, '2026-11-05');
  assert.equal(result.aligned?.date, '2026-11-02');
  assert.equal(result.previews[0]?.quote?.rate, 4.5);
  assert.ok(result.results[0].value);
  for (const invalid of ['', '2026-02-31', '2026-1']) {
    const blocked = tradeCarryPreview(
      [{ ...first, trade_date: invalid }],
      curves,
      today,
      true,
    );
    assert.equal(blocked.dateOk, false);
    assert.equal(blocked.aligned, null);
    assert.equal(blocked.results[0].value, null);
  }
  const future = tradeCarryPreview(
    [{ ...first, trade_date: '2027-01-01' }],
    curves,
    today,
    true,
  );
  assert.equal(future.cutoff, today);
});

test('manual DV01 is rebased on edit without corrupting the plan or accumulating rounding errors', () => {
  const draft = editTradeLeg([bond], 0, 'carry_dv01', '460');
  const blank = editTradeLeg(draft, 0, 'notional', '');
  const execution = editTradeLeg(blank, 0, 'notional', '2000000');
  assert.equal(tradeCarryLeg(execution[0])?.leg.dv01, '920');
  assert.equal(tradeCarryLeg(execution[0])?.scaled, true);
  const updated = editTradeLeg(execution, 0, 'carry_dv01', '900');
  assert.equal(tradeCarryLeg(updated[0])?.scaled, false);
  assert.equal(
    tradeCarryLeg(editTradeLeg(updated, 0, 'notional', '1000000')[0])?.leg.dv01,
    '450',
  );
  assert.equal(draft[0].carry_dv01, '460');
  assert.equal(draft[0].notional, '1000000');
  assert.equal(bond.carry_dv01, undefined);
  const replacement = editTradeLeg([inputs], 0, 'ticker', 'Replacement');
  assert.equal(replacement[0].carry_mode, 'manual');
  assert.equal(replacement[0].carry_dv01, undefined);
  assert.equal(replacement[0].carry_price, undefined);
});

test('swap rate uses the current leg input including zero, then falls back to curve par when empty', () => {
  for (const asset_class of ['swap', 'irs', 'OIS']) {
    const swap = {
      ...inputs,
      asset_class,
      country: 'FR',
      currency: 'EUR',
      entry_price: '0',
      carry_fixed_basis: 365,
    };
    const result = tradeCarryPreview([swap], null, today);
    assert.equal(result.previews[0]?.asset, 'irs');
    assert.equal(result.previews[0]?.leg.country, 'EA');
    assert.equal(result.previews[0]?.leg.fixedBasis, 365);
    assert.equal(result.results[0].value?.parts[0].income, 0);
    const par = tradeCarryPreview([{ ...swap, entry_price: '' }], null, today);
    assert.ok(
      Math.abs(par.results[0].value!.parts[0].income - (45000 * 7) / 365) <
        1e-8,
    );
  }
});

test('shared manual nodes and FX stay consistent across edits, additions and base-leg deletion', () => {
  const both = appendTradeLeg([inputs], { ...bond, tenor: '3Y' });
  assert.equal(both[1].carry_mode, 'manual');
  const synced = editTradeLeg(both, 1, 'carry_rate', '4.1');
  assert.equal(synced[0].carry_short_rate, '4.1');
  const eur = { ...inputs, country: 'FR', currency: 'EUR' };
  const three = editTradeLeg(
    [inputs, eur, { ...eur, country: 'ES' }],
    2,
    'carry_fx',
    '1.2',
  );
  assert.equal(three[1].carry_fx, '1.2');
  assert.ok(tradeCarryPreview(three, null, today).results[0].value);
  assert.ok(removeTradeLeg(three, 0).every((leg) => leg.carry_fx == null));
  assert.equal(removeTradeLeg(three, 1)[1].carry_fx, '1.2');
  assert.equal(editTradeLeg(three, 0, 'country', 'UK')[1].carry_fx, undefined);
  assert.equal(
    editTradeLeg(three, 0, 'carry_mode', 'daily')[2].carry_mode,
    'daily',
  );
});

test('missing nodes and unsupported legs leave partial roll visible but never appear as a complete trade', () => {
  const mixed = tradeCarryPreview(
    [
      { ...inputs, carry_mode: 'daily' },
      { ...bond, tenor: '10Y' },
    ],
    curves,
    today,
  );
  assert.equal(mixed.aligned, null);
  assert.ok(mixed.previews[0]?.rolls[0]);
  assert.equal(mixed.previews[1]?.rolls[0], null);
  assert.equal(mixed.results[0].value, null);
  for (const leg of [
    { asset_class: 'fx_swap' },
    { currency: 'EUR' },
    { tenor: '2s10s' },
  ]) {
    const result = tradeCarryPreview(
      [inputs, { ...inputs, ...leg }],
      null,
      today,
    );
    assert.equal(result.previews[1], null);
    assert.equal(result.results[0].value, null);
  }
});

test('US 10Y future shows cash roll before sizing, then matches a bond in draft and confirmation', () => {
  const rows = [node('7Y', 4), node('10Y', 4.5)];
  const future = {
    country: 'US',
    asset_class: 'future',
    tenor: '10Y',
    direction: 1,
  };
  const draft = tradeCarryPreview([future], rows, today);
  const item = draft.previews[0]!;
  assert.equal(item.isFuture, true);
  assert.equal(item.ccy, 'USD');
  assert.equal(draft.aligned?.date, '2026-12-12');
  assert.ok(Math.abs(item.rolls[0]! - (50 * 7) / (3 * 365)) < 1e-8);
  assert.ok(draft.results.every(({ value }) => value === null));

  for (const carry_mode of ['daily', 'manual']) {
    const raw = {
      ...inputs,
      ...future,
      carry_mode,
      trade_date: '2026-11-05',
      direction: -1,
      entry_price: '112.5',
    };
    const cash = { ...raw, asset_class: 'bond' };
    for (const execution of [false, true]) {
      const result = tradeCarryPreview([raw], rows, today, execution);
      const reference = tradeCarryPreview([cash], rows, today, execution);
      assert.ok(result.results.every(({ value }) => value && value.roll < 0));
      assert.deepEqual(result.results, reference.results);
      assert.equal(result.previews[0]?.leg.price, '101');
      assert.equal(raw.asset_class, 'future');
    }
  }
  const markup = renderToStaticMarkup(
    createElement(TradeCarry, {
      api: '/api',
      legs: [future],
      onChange: () => {},
    }),
  );
  assert.match(markup, /期貨/);
  assert.match(markup, /公債現券/);
  assert.match(markup, /第1腿 Repo 年率 %/);
  assert.doesNotMatch(markup, /尚無可用曲線/);
});

test('a 2s10s futures pair uses the same dated endpoints and spread estimate as two cash legs', () => {
  const rows = [
    node('1Y', 3),
    node('2Y', 3.5),
    node('7Y', 4),
    node('10Y', 4.5),
  ];
  const legs = ['2Y', '10Y'].map((tenor, i) => ({
    ...inputs,
    asset_class: 'future',
    carry_mode: 'daily',
    tenor,
    direction: i ? -1 : 1,
  }));
  const result = tradeCarryPreview(legs, rows, today);
  assert.equal(result.results[0].value?.spread, true);
  assert.deepEqual(
    result.results,
    tradeCarryPreview(
      legs.map((leg) => ({ ...leg, asset_class: 'bond' })),
      rows,
      today,
    ).results,
  );
  const incomplete = tradeCarryPreview(legs, rows.slice(1), today);
  assert.equal(incomplete.aligned, null);
  assert.equal(incomplete.results[0].value, null);
  assert.ok(incomplete.previews[1]?.rolls[0]! < 0);
});

test('preview is advisory, is not a nested form and highlights only a matching holding period', () => {
  assert.equal(planHorizon('1 週'), '1W');
  assert.equal(planHorizon('3個月'), '3M');
  assert.equal(planHorizon('6m'), '6M');
  assert.equal(planHorizon('1M - 3M'), undefined);
  const markup = renderToStaticMarkup(
    createElement(TradeCarry, {
      api: '/api',
      legs: [inputs],
      holdingPeriod: '1M',
      onChange: () => {},
    }),
  );
  assert.match(markup, /開倉前 Carry &amp; Roll-down/);
  assert.match(markup, /1M 預計淨收益/);
  assert.match(markup, /持有期試算/);
  assert.match(markup, /第1腿 每百元全價/);
  assert.doesNotMatch(markup, /<form|type="submit"|required=""/);
});
