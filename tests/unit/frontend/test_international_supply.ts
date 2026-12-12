import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  auctionHistory,
  InternationalAuctionsView,
} from '../../../src/features/desk/international-auctions.tsx';
import { IssuerFlowsView } from '../../../src/features/desk/issuer-flows.tsx';
import { CountryBondSupply } from '../../../src/features/desk/desk-indicators.tsx';

const sale = {
  auction: '2026-04-30',
  instrument: 'Bund',
  tenor: '10Y',
  isin: 'TEST01',
  maturity: '2036-04-15',
  result: true,
  awarded: 2,
  bids: 4,
  cover: 2,
  rate: 2.7,
  url: 'https://example.com',
};
const data = {
  asOf: sale.auction,
  url: sale.url,
  note: '資料說明',
  source: 'Source',
  rows: [
    { ...sale, auction: '2026-03-31', awarded: 99 },
    {
      ...sale,
      result: false,
      auction: '2099-05-15',
      offer: 100,
      awarded: null,
      bids: null,
      rate: null,
      cover: null,
    },
    { ...sale, auction: '2026-04-01', awarded: 1 },
    sale,
    { ...sale, isin: 'TEST02', instrument: 'Green', awarded: 3 },
  ],
};
test('auction totals exclude future announcements and retain multiple ISINs on the same day', () => {
  const { rows, recent, upcoming, awarded } = auctionHistory(data, '');
  assert.equal(rows.length, 4);
  assert.equal(recent.length, 3);
  assert.equal(upcoming.length, 1);
  assert.equal(awarded, 6);
  assert.equal(auctionHistory(data, 'Bund · 10Y').awarded, 3);
  assert.equal(
    auctionHistory({ ...data, rows: [sale, { ...sale, awarded: null }] }, '')
      .awarded,
    null,
  );
  const html = renderToStaticMarkup(
    createElement(InternationalAuctionsView, { data, country: 'EA' }),
  );
  for (const label of [
    '歐盟共同發債',
    '十億歐元',
    '已公告待標',
    'TEST01',
    'TEST02',
    '100.000',
  ])
    assert.ok(html.includes(label), label);
});
test('expired notices in an offline snapshot are not shown as upcoming', () => {
  const html = renderToStaticMarkup(
    createElement(InternationalAuctionsView, {
      country: 'FR',
      data: {
        ...data,
        rows: [sale, { ...sale, result: false, auction: '2023-01-01' }],
      },
    }),
  );
  assert.match(html, /尚待核對結果/);
  assert.doesNotMatch(html, /已公告待標/);
});

test('non-US markets do not fall back to US Treasury figures', () => {
  const render = (country: string) =>
    renderToStaticMarkup(createElement(CountryBondSupply, { country }));
  assert.equal(render('XX'), '');
  for (const market of ['UK', 'EA', 'DE', 'FR', 'IT', 'ES']) {
    const html = render(market);
    assert.match(html, /公債供需與資金流/);
    assert.doesNotMatch(html, /TreasuryDirect/);
  }
  assert.match(render('US'), /TreasuryDirect/);
});
test('US residents and all non-residents use distinct geographic scopes and units', () => {
  const render = (ecb: boolean) =>
    renderToStaticMarkup(
      createElement(IssuerFlowsView, {
        country: 'ES',
        ecb,
        data: {
          asOf: '2026-09-30',
          months: ['2026-08', '2026-09'],
          issuers: {
            ES: ecb
              ? [
                  { net: -900, status: 'E' },
                  { net: null, status: 'Q' },
                ]
              : [{ net: 500 }, { net: 0, holding: 12000, valuation: -1000 }],
            DE: [{ net: 123456 }, { net: 123456 }],
          },
        },
      }),
    );
  const tic = render(false);
  assert.match(tic, /美國投資人 · 西班牙中長期公債/);
  assert.match(tic, /十億美元/);
  assert.match(tic, /12\.000/);
  assert.match(tic, /-1\.000/);
  assert.doesNotMatch(tic, /123\.456|未公布/);
  const ecb = render(true);
  assert.match(ecb, /十億歐元/);
  assert.match(ecb, /估計/);
  assert.match(ecb, /無公開值/);
  assert.match(ecb, /-0\.900/);
  assert.doesNotMatch(ecb, /月底持有額|十億美元/);
});
