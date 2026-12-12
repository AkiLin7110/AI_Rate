import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NationalPoliticalContext } from '../../../src/features/politics/national-political-context.tsx';
import { verifiedPersonalParty } from '../../../src/features/regions/regional-party-data.ts';
import { RegionalMapDetails } from '../../../src/features/regions/regional-map-details.tsx';
import { reviewedMapRegion } from '../../../src/features/regions/regional-map-data.ts';

const bundle = JSON.parse(
  readFileSync(
    new URL(
      '../../../backend/reference_data/regional-review-2026-12-12.json',
      import.meta.url,
    ),
    'utf8',
  ),
);
test('all seven political panels expose sourced institutions, current leadership and party roles', () => {
  for (const [country, review] of Object.entries(bundle.markets) as [
    string,
    any,
  ][]) {
    assert.ok(review.national, country);
    assert.ok(
      review.national.structure.length && review.national.leadership.length,
    );
    assert.ok(
      review.national.governing.length && review.national.opposition.length,
    );
    const html = renderToStaticMarkup(
      createElement(NationalPoliticalContext, { country, review }),
    );
    assert.ok(html.includes(review.national.leadership[0].holder));
    assert.ok(html.includes('2026-12-12'));
    assert.ok(html.includes('政黨角色來源'));
  }
  const es = renderToStaticMarkup(
    createElement(NationalPoliticalContext, {
      country: 'ES',
      review: bundle.markets.ES,
    }),
  );
  assert.match(es, /看守/);
  const ea = renderToStaticMarkup(
    createElement(NationalPoliticalContext, {
      country: 'EA',
      review: bundle.markets.EA,
    }),
  );
  assert.match(ea, /其他主要議會黨團/);
  assert.match(ea, /不是全區內閣/);
});

test('149 local or member-country offices retain evidence and separate personal affiliation from other bases', () => {
  const rows = Object.values(bundle.markets).flatMap(
    (market: any) => market.politics,
  );
  assert.equal(rows.length, 149);
  assert.equal(rows.filter(verifiedPersonalParty).length, 140);
  for (const row of rows.filter((row) => row.party))
    assert.ok(row.party_source_url && row.evidence_ids.length);
  const personal = reviewedMapRegion('US', 'California', bundle.markets.US);
  const group = structuredClone(personal);
  group.politics[0].party = '聯盟測試';
  group.politics[0].party_basis = 'coalition';
  const html = renderToStaticMarkup(
    createElement(RegionalMapDetails, { title: 'Test', review: group }),
  );
  assert.match(html, /政治聯盟：聯盟測試/);
  assert.ok(!html.includes('黨籍：聯盟測試'));
  assert.match(html, /不等同個人黨籍/);
});

test('missing national evidence renders a visible gap instead of inferring government from a regional party', () => {
  const review = structuredClone(bundle.markets.US);
  delete review.national;
  const html = renderToStaticMarkup(
    createElement(NationalPoliticalContext, { country: 'US', review }),
  );
  assert.match(html, /不由地方首長黨籍推定/);
  assert.ok(!html.includes('Donald'));
});
