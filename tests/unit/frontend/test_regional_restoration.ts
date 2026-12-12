import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  RegionalIndustryWorkspace,
  RegionalPoliticalSnapshot,
  RestoredRegionalTables,
} from '../../../src/features/regions/regional-industry-panel.tsx';
import { regionalRestorationInventory } from '../../../src/features/regions/regional-restoration.ts';

const map = { classification: '4 countries, not 12 ITL1', unit_count: 4 };
const market = {
  name: '英國',
  map,
  equity: { benchmark: 'FTSE 100', period: '2026-08-31' },
  labor: { period: '2026-08' },
};
const snapshot = {
  administration: {
    level: '12 ITL1 regions',
    politics_as_of: '2026-08-30',
    politics_source_url: 'https://www.gov.uk/',
    regions: [
      {
        code: 'ONE',
        name: 'Region One',
        governing_party: '<script>old party</script>',
        opposition: 'Old opposition',
        dominant_industry: 'Services',
        industry_mix: [],
        wage_level: 100,
        wage_unit: 'GBP/week',
        economic_period: '2025',
      },
    ],
  },
  demographics: {
    national_population: { total: 10, unit: 'million', period: '2024' },
    national_gdp: { total: 2, unit: 'trillion GBP', period: '2025' },
    regions: [
      {
        name: 'Region One',
        population: '1M',
        pop_share_pct: 10,
        gdp_share_pct: 20,
        main_industries: 'Services',
      },
      {
        name: 'Missing denominator',
        population: '',
        pop_share_pct: 0,
        gdp_share_pct: 1,
        main_industries: '',
      },
    ],
  },
};
const render = (component, props) =>
  renderToStaticMarkup(createElement(component, props));

test('inventory describes the selected market, counts and actual recovery boundaries', () => {
  const rows = regionalRestorationInventory(market, snapshot);
  assert.equal(rows.length, 8);
  assert.match(rows.find((r) => r.section === 'map').detail, /4 區/);
  assert.equal(
    rows.find((r) => r.title === '全國人口與名目 GDP 總量').status,
    'snapshot',
  );
  assert.match(
    rows.find((r) => r.section === 'politics').detail,
    /1 區.*2026-08-30/,
  );
  assert.equal(
    rows.find((r) => r.title === 'GDP／人口占比比值').status,
    'analysis',
  );
  assert.equal(
    rows.find((r) => r.title === '公司營收／GDP proxy').status,
    'pending',
  );
});

test('France and absent snapshots cannot inherit another market’s restoration claims', () => {
  const rows = regionalRestorationInventory({
    ...market,
    equity: { status: 'unverified', reason: 'No complete weights' },
  });
  for (const title of [
    '大型股指數產業權重',
    '區域 GDP／GVA 與產業分解',
    '全國人口與名目 GDP 總量',
    '地方執政／反對黨',
    'GDP／人口占比比值',
  ]) {
    assert.equal(rows.find((r) => r.title === title).status, 'pending', title);
  }
});

test('political history preserves old text and date, escapes HTML and disclaims current verification', () => {
  const html = render(RegionalPoliticalSnapshot, { snapshot });
  for (const text of [
    '2026-08-30',
    'Old opposition',
    '尚未逐區重新核實',
    '不代表現任政府',
    '非逐筆證據',
  ])
    assert.ok(html.includes(text), text);
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(!html.includes('<script>'));
  assert.match(render(RegionalPoliticalSnapshot, {}), /沒有可恢復/);
});

test('regional history retains totals and periods and exposes ratio inputs without fabricating zero', () => {
  const html = render(RestoredRegionalTables, { snapshot, country: 'UK', map });
  for (const text of [
    '10 million',
    '2 trillion GBP',
    '2024',
    '2025',
    '20% ÷ 10%',
    '2.00x',
    '尚未逐列重新核實',
    '不是官方勞動生產力',
  ])
    assert.ok(html.includes(text), text);
  assert.ok(!html.includes('0.00x'));
  assert.match(
    render(RestoredRegionalTables, { country: 'UK', map }),
    /找不到原始區域資料快照/,
  );
});

test('workspace opens the review inventory and ignores stale blanket legacy statuses', () => {
  const html = render(RegionalIndustryWorkspace, {
    country: 'UK',
    data: {
      verified_at: '2026-10-06',
      markets: { UK: market },
      legacy_inventory: [{ title: 'STALE INVENTORY' }],
      excluded_claims: [],
    },
    snapshotData: { markets: { UK: snapshot } },
  });
  assert.ok(html.includes('原先放在「區域與產業」的內容'));
  assert.ok(html.includes('查看地方執政／反對黨'));
  assert.ok(html.includes('歷史快照'));
  assert.ok(!html.includes('逐項審查完成'));
  assert.ok(!html.includes('STALE INVENTORY'));
});
