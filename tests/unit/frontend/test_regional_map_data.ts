import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  mapRegionScope,
  mapStatisticalUnits,
  outsideMapUnits,
  reviewedMapRegion,
  reviewedStatisticalUnits,
  ukEnglishRegions,
} from '../../../src/features/regions/regional-map-data.ts';
import { RegionalMapDetails } from '../../../src/features/regions/regional-map-details.tsx';
import { RegionalMapOverview } from '../../../src/features/regions/regional-map-overview.tsx';

const bundle = JSON.parse(
  readFileSync(
    new URL(
      '../../../backend/reference_data/regional-review-2026-12-12.json',
      import.meta.url,
    ),
    'utf8',
  ),
);
const maps = JSON.parse(
  readFileSync(
    process.env.RATES_WORKSPACE
      ? `${process.env.RATES_WORKSPACE}/config/reference_region_maps.json`
      : new URL(
          '../../../.runtime/workspace/config/reference_region_maps.json',
          import.meta.url,
        ),
    'utf8',
  ),
).markets;

test('all 152 map units use reviewed identities and preserve the Italian grouped selection', () => {
  const totals = { maps: 0, income: 0, wages: 0, politics: 0, direct: 0 };
  for (const [country, map] of Object.entries(maps)) {
    const review = bundle.markets[country];
    assert.equal(
      Object.keys(mapStatisticalUnits[country]).length,
      map.regions.length,
    );
    for (const region of map.regions) {
      const facts = reviewedMapRegion(country, region.name, review);
      assert.ok(facts.codes.length, `${country}/${region.name}`);
      totals.maps++;
      if (facts.codes.length === 1) totals.direct++;
      if (facts.income.length) totals.income++;
      if (facts.wages.length) totals.wages++;
      if (facts.politics.length) totals.politics++;
      assert.ok(
        facts.income.every((fact) => facts.codes.includes(fact.row.code)),
      );
      assert.ok(
        facts.wages.every((fact) => facts.codes.includes(fact.row.code)),
      );
    }
  }
  assert.deepEqual(totals, {
    maps: 152,
    direct: 151,
    income: 152,
    wages: 140,
    politics: 143,
  });
});

test('US postal identities map to FIPS observations, preserving units and dates', () => {
  const facts = reviewedMapRegion('US', 'California', bundle.markets.US);
  assert.deepEqual(facts.codes, ['06']);
  assert.equal(facts.income[0].row.value, 4530521.4);
  assert.equal(facts.income[0].release.unit, 'USD million, SAAR');
  assert.equal(facts.wages[0].row.value, 1875);
  assert.equal(facts.wages[0].release.period, '2026 Q2');
  assert.equal(facts.politics[0].code, '06');
});

test('England has nine distinct ITL1 GVA selections without invented wages or regional heads', () => {
  assert.equal(maps.UK.regions.length, 12);
  assert.equal(ukEnglishRegions.length, 9);
  const codes = ukEnglishRegions.map((name) => {
    const region = maps.UK.regions.find((region) => region.name === name);
    assert.ok(region, name);
    const facts = reviewedMapRegion('UK', name, bundle.markets.UK);
    assert.equal(facts.income.length, 1);
    assert.ok(facts.income[0].release.title.includes('GVA'));
    assert.equal(facts.wages.length, 0);
    assert.equal(facts.politics.length, 0);
    assert.match(mapRegionScope('UK', name), /不代表獨立權力下放政府/);
    return facts.codes[0];
  });
  assert.deepEqual(codes, [
    'UKC',
    'UKD',
    'UKE',
    'UKF',
    'UKG',
    'UKH',
    'UKI',
    'UKJ',
    'UKK',
  ]);
  assert.equal(new Set(maps.UK.regions.map((region) => region.path)).size, 12);
  assert.equal(
    reviewedMapRegion('UK', 'Scotland', bundle.markets.UK).politics.length,
    1,
  );
});

test('Trentino keeps two provincial GDP, pay and office records instead of averaging', () => {
  const facts = reviewedMapRegion(
    'IT',
    'Trentino-Alto Adige',
    bundle.markets.IT,
  );
  assert.deepEqual(facts.codes, ['ITH1', 'ITH2']);
  assert.equal(facts.income.length, 2);
  assert.equal(facts.wages.length, 2);
  assert.equal(facts.politics.length, 2);
  assert.ok(facts.wages.every((fact) => fact.release.period === '2023'));
  assert.match(
    mapRegionScope('IT', 'Trentino-Alto Adige'),
    /分列兩省的 GDP 與工時報酬/,
  );
});

test('latest available compensation keeps the explicit older year and missing-period reason', () => {
  const germany = reviewedMapRegion('EA', 'Germany', bundle.markets.EA);
  assert.equal(germany.wages[0].release.period, '2023');
  assert.deepEqual(germany.wages[0].missingPeriods, ['2024']);
  const france = reviewedMapRegion('EA', 'France', bundle.markets.EA);
  assert.equal(france.wages[0].release.period, '2024');
  assert.deepEqual(france.wages[0].missingPeriods, []);
});

test('French overseas data stay outside the 13 mainland boundaries and remain selectable', () => {
  const outside = outsideMapUnits('FR', bundle.markets.FR);
  assert.deepEqual(outside.map((row) => row.code).sort(), [
    'FRY1',
    'FRY2',
    'FRY3',
    'FRY4',
    'FRY5',
  ]);
  assert.equal(
    reviewedMapRegion('FR', 'Île-de-France', bundle.markets.FR).codes[0],
    'FR1',
  );
  assert.equal(
    reviewedStatisticalUnits(['FRY1'], bundle.markets.FR).income.length,
    1,
  );
  assert.equal(outsideMapUnits('UK', bundle.markets.UK).length, 0);
  assert.equal(outsideMapUnits('IT', bundle.markets.IT).length, 0);
});

test('unknown identity or unavailable review never falls back to national or historical values', () => {
  assert.deepEqual(
    reviewedMapRegion('FR', 'ile de france', bundle.markets.FR).codes,
    [],
  );
  const empty = reviewedMapRegion('US', 'California');
  assert.equal(empty.income.length, 0);
  assert.equal(empty.wages.length, 0);
  assert.equal(empty.politics.length, 0);
});

test('selected-region display exposes period, source, scope and missing data', () => {
  const facts = reviewedMapRegion('EA', 'Germany', bundle.markets.EA);
  const html = renderToStaticMarkup(
    createElement(RegionalMapDetails, {
      title: 'Germany',
      review: facts,
      onOpenPolitics: () => {},
    }),
  );
  for (const text of [
    '2024',
    '2023',
    '2026-12-12',
    'EUR/hour',
    '未提供此區數值',
    '查看此區政治資料',
    'https://ec.europa.eu/',
  ])
    assert.ok(html.includes(text), text);
  const absent = renderToStaticMarkup(
    createElement(RegionalMapDetails, {
      title: 'California',
      review: reviewedMapRegion('US', 'California'),
    }),
  );
  assert.match(absent, /不以全國薪資代替/);
  assert.ok(!absent.includes('0 USD'));
});

test('overview compares all regions with real values, periods and actionable names', () => {
  const rows = maps.US.regions.map((region) => ({
    id: region.id,
    name: region.name,
    review: reviewedMapRegion('US', region.name, bundle.markets.US),
  }));
  const html = renderToStaticMarkup(
    createElement(RegionalMapOverview, {
      countryName: '美國',
      rows,
      onSelect: () => {},
    }),
  );
  for (const text of [
    '美國 · 區域概覽',
    '51 個地圖選區',
    '4,530,521.4',
    '1,875',
    '2026 Q2',
    '查看 California 區域明細',
    'https://apps.bea.gov/',
  ])
    assert.ok(html.includes(text), text);
  assert.doesNotMatch(html, /Gavin Newsom|已核對首長/);
  assert.equal((html.match(/查看 [^"]+ 區域明細/g) || []).length, 51);
});

test('UK overview lists twelve regions and does not fill absent pay or offices', () => {
  const rows = maps.UK.regions.map((region) => ({
    id: region.id,
    name: region.name,
    review: reviewedMapRegion('UK', region.name, bundle.markets.UK),
  }));
  const html = renderToStaticMarkup(
    createElement(RegionalMapOverview, {
      countryName: '英國',
      rows,
      onSelect: () => {},
    }),
  );
  assert.match(html, /12 個地圖選區/);
  assert.ok(!html.includes('9 個統計區分列'));
  assert.match(html, /待核實／未提供/);
  assert.doesNotMatch(html, /首長|政治概覽/);
  assert.ok(!html.includes('0 USD'));
});
