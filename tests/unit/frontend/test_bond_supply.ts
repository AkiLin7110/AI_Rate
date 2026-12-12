import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { BondSupplyView } from '../../../src/features/desk/bond-supply.tsx';
import {
  demandHistory,
  supplyTotals,
  yieldName,
  type Auction,
} from '../../../src/features/desk/bond-supply-model.ts';

const day = '2026-12-12';
function row(age: number, changes: Partial<Auction> = {}): Auction {
  return {
    auction: new Date(Date.parse(day) - age * 86_400_000)
      .toISOString()
      .slice(0, 10),
    issue: '2026-12-17',
    announcement: '2026-11-01',
    close: '01:00 PM',
    cusip: '91282CRX1',
    kind: 'Nominal',
    tenor: '10Y',
    reopening: true,
    offer: 39000000000,
    result: true,
    rate: 4.9,
    cover: 2.5,
    indirect: 68,
    direct: 20,
    dealer: 12,
    ...changes,
  };
}
const pending = row(-2, {
  result: false,
  rate: null,
  cover: null,
  dealer: null,
  direct: null,
  indirect: null,
});

test('calendar totals use distinct 30-day auction windows without adding pending offers', () => {
  const data = supplyTotals({
    observedOn: day,
    asOf: day,
    rows: [
      row(0),
      row(29),
      row(30),
      row(59),
      row(60),
      pending,
      row(-1, { ...pending, auction: '2026-12-13' }),
    ],
  });
  assert.equal(data.last30, 78e9);
  assert.equal(data.prior30, 78e9);
  assert.equal(data.awaiting, 78e9);
  assert.deepEqual(
    data.announced.map((r) => r.auction),
    ['2026-12-13', '2026-12-14'],
  );
});

test('demand compares the latest with its previous six auctions of the same series', () => {
  const prior = Array.from({ length: 6 }, (_, i) => row(i + 2));
  const demand = demandHistory(
    [
      ...prior,
      row(0, { kind: 'TIPS', rate: -1, cover: 7 }),
      pending,
      row(1, { rate: 5.0, cover: 2.75, indirect: 72, dealer: 8 }),
      row(8, { cover: 0.5 }),
    ],
    '10Y',
  );
  assert.equal(demand.history.length, 8);
  assert.equal(demand.cover, 0.25);
  assert.equal(demand.indirect, 4);
  assert.equal(demand.dealer, -4);
  assert.ok(Math.abs(demand.rateBp! - 10) < 1e-9);
  assert.equal(prior[0].auction, '2026-12-10');
});

test('an incomplete comparison does not silently change its benchmark', () => {
  const items = Array.from({ length: 8 }, (_, i) => row(i));
  items[1].rate = null;
  items[3].cover = null;
  const result = demandHistory(items, '10Y');
  assert.equal(result.rateBp, null);
  assert.equal(result.cover, null);
  assert.equal(result.dealer, 0);
  assert.equal(demandHistory(items.slice(0, 6), '10Y').indirect, null);
  assert.equal(yieldName('FRN'), '得標折現利差');
  assert.equal(yieldName('TIPS'), '得標實質殖利率');
  assert.equal(yieldName('Bill'), '得標貼現率');
});

test('auction view displays both announcement and results and distinguishes TIPS', () => {
  const html = renderToStaticMarkup(
    createElement(BondSupplyView, {
      data: {
        observedOn: day,
        asOf: day,
        rows: [pending, row(2), row(1, { kind: 'TIPS' })],
      },
    }),
  );
  assert.match(html, /已公告標售/);
  assert.match(html, /標售結果/);
  assert.match(html, /TIPS 10Y/);
  assert.match(html, /4\.900/);
  assert.match(
    html,
    /www\.treasurydirect\.gov\/auctions\/auction-query\/\?cusip=91282CRX1/,
  );
  assert.doesNotMatch(html, /NaN|undefined|Infinity/);
});
