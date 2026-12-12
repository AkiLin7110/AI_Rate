import { RegionalPoliticalSnapshot } from '../../../src/features/politics/regional-political-snapshot.tsx';
import { CurrentRegionalGovernance } from '../../../src/features/politics/regional-political-snapshot.tsx';
import { PoliticalRiskMap } from '../../../src/features/politics/risk-map.tsx';
import {
  ReviewedCompanies,
  ReviewedEconomics,
} from '../../../src/features/regions/reviewed-regional-data.tsx';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  RegionalIndustryWorkspace,
  RestoredRegionalTables,
} from '../../../src/features/regions/regional-industry-panel.tsx';
import { regionalRestorationInventory } from '../../../src/features/regions/regional-restoration.ts';

const map = {
  title: '英國區域地圖',
  classification: '4 countries, not 12 ITL1',
  unit_count: 4,
  note: '',
  sources: [],
};
const market = {
  name: '英國',
  map,
  equity: { benchmark: 'FTSE 100', period: '2026-08-31', sectors: [] },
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
const review = JSON.parse(
  readFileSync(
    new URL(
      '../../../backend/reference_data/regional-review-2026-12-12.json',
      import.meta.url,
    ),
    'utf8',
  ),
);

test('inventory describes the selected market, counts and actual recovery boundaries', () => {
  const rows = regionalRestorationInventory(market, snapshot);
  assert.equal(rows.length, 8);
  assert.match(rows.find((r) => r.section === 'map').detail, /4 區/);
  assert.equal(
    rows.find((r) => r.title === '全國人口與名目 GDP 總量').status,
    'snapshot',
  );
  assert.match(
    rows.find((r) => r.destination === 'political-risk').detail,
    /1 區.*2026-08-30/,
  );
  assert.equal(
    rows.find((r) => r.title === 'GDP／人口占比比值').status,
    'analysis',
  );
  assert.equal(
    rows.find((r) => r.title === '代表公司營收明細').status,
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

test('workspace opens the market overview and keeps the archive as a separate option', () => {
  const html = render(RegionalIndustryWorkspace, {
    country: 'UK',
    data: {
      verified_at: '2026-10-06',
      markets: { UK: market },
      legacy_inventory: [{ title: 'STALE INVENTORY' }],
      excluded_claims: [],
    },
    snapshotData: { markets: { UK: snapshot } },
    onOpenPolitics: () => {},
  });
  assert.ok(html.includes('市場產業重點'));
  assert.ok(html.includes('查看政治風險地圖'));
  assert.ok(html.includes('原先有哪些內容'));
  assert.ok(!html.includes('原先放在「區域與產業」的內容'));
  assert.ok(!html.includes('逐項審查完成'));
  assert.ok(!html.includes('STALE INVENTORY'));
  assert.ok(!html.includes('地方政治舊快照'));
  assert.ok(!html.includes('Old opposition'));
});

test('political risk map receives both the dated current review and preserved historical records', () => {
  const html = render(PoliticalRiskMap, {
    country: 'UK',
    map: { ...map, sources: [] },
    snapshot,
    review: review.markets.UK,
  });
  for (const text of [
    '本次核對政治首長',
    'Rhun ap Iorwerth',
    '地方政治歷史快照',
    'Old opposition',
    '2026-08-30',
    '九個英格蘭ITL1',
  ])
    assert.ok(html.includes(text), text);
  const unknownParty = render(CurrentRegionalGovernance, {
    review: {
      ...review.markets.UK,
      politics: [{ ...review.markets.UK.politics[0], party: null }],
    },
  });
  assert.match(unknownParty, /待逐筆核實/);
});

test('company details preserve actual fiscal periods, signed eliminations and registered-office qualifiers', () => {
  const italy = render(ReviewedCompanies, { review: review.markets.IT });
  for (const text of [
    'Enel',
    '65,022',
    '-13,572',
    'Eliminations and adjustments',
    '分項營收',
    '不是完整指數成分',
  ]) {
    // The representative-list disclaimer uses the equivalent phrase below.
    if (text === '不是完整指數成分') assert.match(italy, /並非完整指數成分/);
    else assert.ok(italy.includes(text), text);
  }
  const france = render(ReviewedCompanies, { review: review.markets.FR });
  assert.match(france, /Nanterre/);
  assert.match(france, /營運總部另待核實/);
  assert.match(
    render(ReviewedCompanies, { review: review.markets.EA }),
    /2026-09-27/,
  );
});

test('economic display separates the latest available years and exposes missing cells and provisional flags', () => {
  const html = render(ReviewedEconomics, { review: review.markets.DE });
  for (const text of [
    '最新可用 2023',
    '本版缺值',
    '96',
    '發布／更新',
    '不補零',
    '未提供所選地區的可用數值',
    '來源旗標',
  ])
    assert.ok(html.includes(text), text);
  const rows = regionalRestorationInventory(
    market,
    snapshot,
    review.markets.UK,
  );
  assert.equal(
    rows.find((row) => row.section === 'companies').status,
    'restored',
  );
  assert.equal(
    rows.find((row) => row.destination === 'political-risk').status,
    'moved',
  );
});
