import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  ProductReactions,
  ProductTable,
  ProductTrend,
  CreditMarkets,
  FxSwapMarkets,
} from '../../../src/features/products/product-reactions.tsx';
import {
  productPeriods,
  type ProductRow,
} from '../../../src/features/products/product-types.ts';

const points = [
  { date: '2026-11-05', value: 4 },
  { date: '2026-11-06', value: 4.1 },
];
const item = {
  series_id: 'PRODUCT_US_GOVT_10Y',
  country: 'US',
  markets: ['US'],
  asset_class: 'cash',
  name: 'US 公債 10Y',
  ticker: 'USGG10YR Index',
  field: 'PX_LAST',
  tenor: '10Y',
  unit: 'pct',
  latest: {
    ...points[1],
    received_at: '2026-11-07T01:00:00Z',
    source_run_id: 'receipt-123',
  },
  status: 'stale',
  age_days: 10,
  changes: Object.fromEntries(
    productPeriods.map(([key]) => [
      key,
      {
        value: key === '3m' ? null : 10,
        unit: 'bp',
        baseline_date: key === '3m' ? null : points[0].date,
        target_date: points[0].date,
      },
    ]),
  ),
  trends: Object.fromEntries(
    productPeriods.map(([key]) => [key, key === '3m' ? [] : points]),
  ),
} as ProductRow;

test('FX Swap table preserves signed points and explains point differences', () => {
  const fx = {
    ...item,
    series_id: 'PRODUCT_FXSWAP_USDJPY_1M',
    country: 'US',
    asset_class: 'fx_swap',
    fx_pair: 'USD/JPY',
    name: 'USD/JPY FX Swap 1M',
    tenor: '1M',
    ticker: 'JPY1M Curncy',
    unit: 'points',
    latest: { ...item.latest!, value: -95 },
    changes: Object.fromEntries(
      productPeriods.map(([key]) => [
        key,
        { ...item.changes[key], value: 5, unit: 'points' },
      ]),
    ),
  } as ProductRow;
  const html = renderToStaticMarkup(
    createElement(FxSwapMarkets, { items: [fx] }),
  );
  for (const text of [
    'FX Swap 市場',
    'FX Swap 幣對',
    '-95.00 點',
    '+5.00 點',
    'JPY1M Curncy',
    '未換算年化利率',
  ])
    assert.ok(html.includes(text), text);
  assert.ok(!html.includes('+5.00 %'));
});

test('products exposes refresh and explains daily frequency before cache loads', () => {
  const html = renderToStaticMarkup(
    createElement(ProductReactions, { api: '/api' }),
  );
  assert.match(html, /商品行情與反應/);
  assert.match(html, /更新 Bloomberg 行情/);
  assert.match(html, /Bloomberg 日頻行情/);
});

test('product table shows four returns with charts, source, dates and missing history', () => {
  const html = renderToStaticMarkup(
    createElement(ProductTable, { items: [item] }),
  );
  for (const [, label] of productPeriods) assert.ok(html.includes(label));
  assert.match(html, /4\.100%/);
  assert.match(html, /\+10\.00 bp/);
  assert.match(html, /USGG10YR Index/);
  assert.match(html, /receipt-123/);
  assert.match(html, /基準 2026-11-05/);
  assert.match(html, /資料已逾 10 天/);
  assert.match(html, /比較資料不足/);
  assert.equal((html.match(/<svg/g) || []).length, 3);
});

test('flat trends are finite and missing data never draws a fake line', () => {
  const html = renderToStaticMarkup(
    createElement(ProductTrend, {
      points: points.map((point) => ({ ...point, value: 4 })),
      label: '平盤',
    }),
  );
  assert.match(html, /aria-label="平盤"/);
  assert.ok(
    html.includes(
      `<title>平盤：${points[0].date} 至 ${points[points.length - 1].date}；4.0000 → 4.0000</title>`,
    ),
  );
  assert.doesNotMatch(html, /NaN|Infinity/);
  assert.match(html, /3\.00,16\.00 101\.00,16\.00/);
  assert.doesNotMatch(
    renderToStaticMarkup(
      createElement(ProductTrend, { points: [], label: '缺值' }),
    ),
    /<svg/,
  );
});

test('swap spread table shows bp values and both dated Bloomberg source legs', () => {
  const spread = {
    ...item,
    series_id: 'PRODUCT_US_SWAP_SPREAD_10Y',
    asset_class: 'swap_spread',
    name: 'US Swap Spread 10Y',
    unit: 'bp',
    latest: {
      ...item.latest!,
      value: -15,
      components: [
        {
          ...item.latest!,
          value: 4.2,
          name: 'USD SOFR OIS 10Y',
          ticker: 'USOSFR10 Curncy',
          field: 'PX_LAST',
          source_run_id: 'swap-receipt',
        },
        {
          ...item.latest!,
          value: 4.35,
          name: 'US 公債 10Y',
          ticker: 'USGG10YR Index',
          field: 'PX_LAST',
          source_run_id: 'bond-receipt',
        },
      ],
    },
  } as ProductRow;
  const html = renderToStaticMarkup(
    createElement(ProductTable, { items: [spread] }),
  );
  assert.match(html, /-15\.00 bp/);
  assert.match(html, /4\.200%/);
  assert.match(html, /4\.350%/);
  for (const source of [
    'USOSFR10 Curncy',
    'USGG10YR Index',
    'swap-receipt',
    'bond-receipt',
  ])
    assert.ok(html.includes(source));
  assert.doesNotMatch(html, /-15\.000%/);
  const zero = { ...spread, latest: { ...spread.latest!, value: 0 } };
  assert.match(
    renderToStaticMarkup(createElement(ProductTable, { items: [zero] })),
    /0\.00 bp/,
  );
});

test('credit panel distinguishes spread bp from total-return percentages', () => {
  const spread = {
    ...item,
    series_id: 'credit-oas',
    asset_class: 'credit',
    credit_group: 'oas',
    name: 'USD IG 公司債 OAS',
    ticker: 'LUACOAS Index',
    unit: 'bp',
    latest: { ...item.latest!, value: 91 },
  } as ProductRow;
  const totalReturn = {
    ...item,
    series_id: 'credit-return',
    asset_class: 'credit',
    credit_group: 'total_return',
    name: 'USD IG 公司債總報酬',
    ticker: 'LUACTRUU Index',
    unit: 'index',
    changes: Object.fromEntries(
      productPeriods.map(([period]) => [
        period,
        { ...item.changes[period], value: 1.5, unit: '%' },
      ]),
    ),
  } as ProductRow;
  const html = renderToStaticMarkup(
    createElement(CreditMarkets, {
      items: [
        spread,
        totalReturn,
        {
          ...spread,
          series_id: 'credit-cds',
          credit_group: 'cds',
          name: 'CDX IG 5Y',
        },
      ],
      regionLabel: '美國 Credit',
    }),
  );
  assert.match(html, /Credit 市場表現/);
  assert.match(html, /91\.00 bp/);
  assert.match(html, /\+1\.50 %/);
  assert.match(html, /公司債利差 OAS/);
  assert.match(html, /CDX／iTraxx/);
  assert.doesNotMatch(html, /91\.00%/);
  assert.match(html, /美國 Credit 市場表現/);
});

test('regional credit hides indicator filters absent from that region', () => {
  const sterling = {
    ...item,
    asset_class: 'credit',
    credit_group: 'oas',
    country: 'UK',
    name: 'GBP IG 公司債 OAS',
    unit: 'bp',
  } as ProductRow;
  const html = renderToStaticMarkup(
    createElement(CreditMarkets, {
      items: [sterling],
      regionLabel: '英國 Credit',
    }),
  );
  assert.match(html, /英國 Credit 市場表現/);
  assert.match(html, /公司債利差 OAS/);
  assert.doesNotMatch(html, /CDX／iTraxx/);
  assert.doesNotMatch(html, /<button[^>]*>公司債總報酬/);
});
