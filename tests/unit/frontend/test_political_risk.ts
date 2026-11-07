import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import {
  getPoliticalRiskRegion,
  politicalRiskLevel,
  usElectionVotes,
} from '../../../src/features/politics/risk-model.ts';

const localMaps = new URL(
  '../../../config/reference_region_maps.json',
  import.meta.url,
);
const workspaceMaps = process.env.RATES_WORKSPACE
  ? `${process.env.RATES_WORKSPACE}/config/reference_region_maps.json`
  : new URL(
      '../../../.runtime/workspace/config/reference_region_maps.json',
      import.meta.url,
    );
const maps = JSON.parse(
  readFileSync(existsSync(localMaps) ? localMaps : workspaceMaps, 'utf8'),
).markets;

test('every displayed boundary has a risk profile and dated source evidence', () => {
  for (const [country, map] of Object.entries(maps)) {
    for (const { id, name } of map.regions) {
      const row = getPoliticalRiskRegion(country, id, name);
      assert.ok(
        row.fact && row.trigger && row.transmission,
        `${country}/${name}`,
      );
      assert.ok(row.sources.length > 0, `${country}/${name}`);
      assert.ok(
        row.sources.every((s) => s.url.startsWith('https://') && s.period),
      );
      assert.ok(
        Object.values(row.levels).every(
          (level) => Number.isInteger(level) && level >= 0 && level <= 3,
        ),
      );
    }
  }
});

test('FEC state counts reconcile to the official national totals', () => {
  assert.deepEqual(
    Object.keys(usElectionVotes).sort(),
    maps.US.regions.map((r) => r.id).sort(),
  );
  const totals = Object.values(usElectionVotes).reduce(
    (sum, votes) => sum.map((v, i) => v + votes[i]),
    [0, 0, 0],
  );
  assert.deepEqual(totals, [77302580, 75017613, 155238302]);
  for (const [trump, harris, total] of Object.values(usElectionVotes))
    assert.ok(trump + harris <= total);
});

test('historical margin uses all votes as denominator and does not infer party control', () => {
  const row = getPoliticalRiskRegion('US', 'WI', 'Wisconsin');
  assert.ok(Math.abs(row.election.margin - (29397 / 3422918) * 100) < 1e-10);
  assert.equal(row.levels.governance, 3);
  assert.equal(
    getPoliticalRiskRegion('US', 'GA', 'Georgia').levels.governance,
    2,
  );
  assert.equal(
    getPoliticalRiskRegion('US', 'AZ', 'Arizona').levels.governance,
    1,
  );
  assert.equal(
    getPoliticalRiskRegion('US', 'UNKNOWN', 'Unknown').levels.governance,
    0,
  );
  assert.equal('governing_party' in row, false);
});

test('autonomy profiles match the current reference boundary names', () => {
  const rows = (country) =>
    maps[country].regions.map((r) =>
      getPoliticalRiskRegion(country, r.id, r.name),
    );
  assert.equal(rows('IT').filter((r) => r.levels.autonomy === 2).length, 5);
  assert.equal(rows('ES').filter((r) => r.levels.autonomy === 2).length, 3);
  assert.equal(rows('FR').filter((r) => r.levels.autonomy === 2).length, 1);
  assert.equal(rows('DE').filter((r) => r.levels.governance === 2).length, 4);
  assert.equal(rows('UK').filter((r) => r.levels.governance === 3).length, 1);
});

test('EDP snapshot covers seven EA members, excludes closed Malta, and leaves other layers unevaluated', () => {
  const monitored = maps.EA.regions
    .filter(
      (r) => getPoliticalRiskRegion('EA', r.id, r.name).levels.fiscal === 3,
    )
    .map((r) => r.id)
    .sort();
  assert.deepEqual(monitored, ['AT', 'BE', 'BG', 'FI', 'FR', 'IT', 'SK']);
  assert.equal(getPoliticalRiskRegion('EA', 'MT', 'Malta').levels.fiscal, 1);
  assert.equal(
    getPoliticalRiskRegion('EA', 'FR', 'France').levels.governance,
    0,
  );
  const empty = getPoliticalRiskRegion('UNKNOWN', '', '');
  assert.equal(politicalRiskLevel(empty, 'overall'), 0);
});
