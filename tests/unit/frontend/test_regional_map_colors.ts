import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import {
  mapStatisticalUnits,
  reviewedMapRegion,
} from '../../../src/features/regions/regional-map-data.ts';
import { regionalMapColors } from '../../../src/features/regions/regional-map-colors.ts';

const bundle = JSON.parse(
  readFileSync(
    new URL(
      '../../../backend/reference_data/regional-review-2026-12-12.json',
      import.meta.url,
    ),
    'utf8',
  ),
);
const regions = (country: string) =>
  Object.keys(mapStatisticalUnits[country]).map((name) =>
    reviewedMapRegion(country, name, bundle.markets[country]),
  );

test('all markets start with a real numeric overview and retain grouped geographies', () => {
  for (const country of Object.keys(mapStatisticalUnits)) {
    const reviews = regions(country);
    const colors = regionalMapColors(reviews, 'income');
    assert.equal(colors.colored, reviews.length - (country === 'IT' ? 1 : 0));
    assert.ok(
      new Set(
        colors.paints
          .filter((paint) => paint.status === 'value')
          .map((paint) => paint.fill),
      ).size > 1,
    );
    assert.equal(
      colors.legend.reduce((sum, item) => sum + item.count, 0),
      reviews.length,
    );
    assert.equal(
      colors.paints.filter((paint) => paint.status === 'grouped').length,
      country === 'IT' ? 1 : 0,
    );
  }
});

test('EA compensation versions do not mix 2024 and latest-available 2023', () => {
  const reviews = regions('EA');
  const current = regionalMapColors(reviews, 'wages');
  assert.equal(current.cohort?.period, '2024');
  assert.equal(current.colored, 11);
  const older = regionalMapColors(
    reviews,
    'wages',
    current.cohorts.find((release) => release.period === '2023')!.id,
  );
  assert.equal(older.colored, 10);
  assert.ok(
    current.paints.every(
      (paint, i) =>
        paint.status !== 'value' || older.paints[i].status === 'missing',
    ),
  );
  assert.equal(regionalMapColors(regions('UK'), 'wages').colored, 0);
});

test('GDP and GVA with the same period and unit stay in separate source versions', () => {
  const review = reviewedMapRegion('FR', 'Île-de-France', bundle.markets.FR);
  const gva = structuredClone(review);
  gva.income[0].release.id = 'separate-gva-source';
  gva.income[0].release.title = 'GVA';
  const result = regionalMapColors(
    [review, gva],
    'income',
    review.income[0].release.id,
  );
  assert.equal(result.cohorts.length, 2);
  assert.equal(result.colored, 1);
  assert.equal(result.paints[1].status, 'missing');
});

test('zero and tied values retain a numeric color while missing records stay gray', () => {
  const zero = reviewedMapRegion('US', 'California', bundle.markets.US);
  zero.income[0] = structuredClone(zero.income[0]);
  zero.income[0].row.value = 0;
  const empty = reviewedMapRegion('US', 'California');
  const colors = regionalMapColors(
    [zero, structuredClone(zero), empty],
    'income',
  );
  assert.equal(colors.colored, 2);
  assert.equal(colors.paints[0].fill, colors.paints[1].fill);
  assert.notEqual(colors.paints[0].fill, colors.paints[2].fill);
  assert.match(colors.paints[0].label, /^0 USD/);
});

test('political color requires party evidence and uses the documented Democratic alias', () => {
  const ca = reviewedMapRegion('US', 'California', bundle.markets.US);
  const wa = reviewedMapRegion('US', 'Washington', bundle.markets.US);
  const tx = reviewedMapRegion('US', 'Texas', bundle.markets.US);
  const noEvidence = structuredClone(ca);
  noEvidence.politics[0].party_source_url = '';
  const colors = regionalMapColors([ca, wa, tx, noEvidence], 'politics');
  assert.equal(colors.paints[0].fill, colors.paints[1].fill);
  assert.notEqual(colors.paints[0].fill, colors.paints[2].fill);
  assert.equal(colors.paints[3].status, 'missing');
  assert.equal(
    colors.legend.find((item) => item.label === 'Democratic')?.count,
    2,
  );
  assert.ok(regionalMapColors(regions('FR'), 'politics').colored > 0);
  assert.equal(
    regionalMapColors(regions('IT'), 'politics').paints.filter(
      (paint) => paint.status === 'grouped',
    ).length,
    1,
  );
});
test('distinct parties beyond six colors stay distinct and non-personal identities stay uncolored', () => {
  const reviews = regions('EA');
  const colors = regionalMapColors(reviews, 'politics');
  const values = colors.paints.filter((paint) => paint.status === 'value');
  assert.ok(values.length > 6);
  assert.equal(
    new Set(values.map((paint) => paint.fill)).size,
    new Set(
      reviews
        .filter((_, i) => colors.paints[i].status === 'value')
        .map((review) => review.politics[0].party),
    ).size,
  );
  const sample = structuredClone(reviews[0]);
  for (const basis of [
    'parliamentary_group',
    'coalition',
    'political_movement',
    'election_party',
  ] as const) {
    sample.politics[0].party_basis = basis;
    assert.equal(
      regionalMapColors([sample], 'politics').paints[0].status,
      'missing',
    );
  }
});
