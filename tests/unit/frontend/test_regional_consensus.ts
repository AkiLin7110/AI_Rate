import { test } from 'node:test';
import assert from 'node:assert/strict';
import { regionalConsensus } from '../../../src/features/research/regional-consensus-model.ts';

const row = (market, topic, options = {}) => ({
  id: `${market}-${topic}`,
  market,
  topic,
  direction: '通膨回落',
  status: '偏一致',
  supporting_brokers: ['HSBC', 'Nomura'],
  opposing_brokers: [],
  mixed_brokers: [],
  unclassified_brokers: [],
  broker_count: 2,
  ...options,
});
test('all six regions and four topics stay visible; missing evidence is null', () => {
  const result = regionalConsensus([]);
  assert.equal(result.regions.length, 6);
  assert.equal(result.ranked.length, 0);
  assert.ok(
    result.regions.every(
      (region) =>
        region.cells.length === 4 &&
        region.cells.every((cell) => cell.row === null),
    ),
  );
});
test('different markets remain separate even when directions oppose', () => {
  const result = regionalConsensus([
    row('US', 'inflation'),
    row('UK', 'inflation', { direction: '通膨黏性／上行' }),
  ]);
  assert.equal(result.ranked.length, 2);
  assert.equal(
    result.regions.find((r) => r.id === 'US').candidates[0].wind.reading,
    '通膨回落',
  );
  assert.equal(
    result.regions.find((r) => r.id === 'UK').candidates[0].wind.reading,
    '通膨黏性／上行',
  );
});
test('rank counts consensus topics and deduplicates supporting houses across topics', () => {
  const result = regionalConsensus([
    row('US', 'inflation'),
    row('US', 'growth', { direction: '成長韌性／加速' }),
    row('UK', 'inflation', { supporting_brokers: ['HSBC', 'Nomura', 'ANZ'] }),
  ]);
  assert.deepEqual(
    result.ranked.map((r) => r.id),
    ['US', 'UK'],
  );
  assert.equal(result.ranked[0].consensusTopics, 2);
  assert.equal(result.ranked[0].supportingHouses, 2);
});
test('same topic breadth breaks ties using distinct supporting houses, not document volume', () => {
  const result = regionalConsensus([
    row('US', 'inflation'),
    row('UK', 'inflation', { supporting_brokers: ['HSBC', 'Nomura', 'ANZ'] }),
  ]);
  assert.deepEqual(
    result.ranked.map((r) => r.id),
    ['UK', 'US'],
  );
});
test('one house, mixed, tied, unknown and explicit division never enter the leaders', () => {
  for (const options of [
    { supporting_brokers: ['HSBC'] },
    { mixed_brokers: ['ANZ'] },
    { opposing_brokers: ['JPM', 'ANZ'] },
    { direction: 'unknown' },
    { status: '存在分歧' },
  ])
    assert.equal(
      regionalConsensus([row('US', 'inflation', options)]).ranked.length,
      0,
    );
});
test('two-thirds threshold is inclusive but below it stays out', () => {
  assert.equal(
    regionalConsensus([row('US', 'inflation', { opposing_brokers: ['ANZ'] })])
      .ranked.length,
    1,
  );
  assert.equal(
    regionalConsensus([
      row('US', 'inflation', { opposing_brokers: ['ANZ', 'JPM'] }),
    ]).ranked.length,
    0,
  );
});
test('unclassified coverage remains visible and GLOBAL never becomes a region leader', () => {
  const result = regionalConsensus([
    row('US', 'inflation', {
      unclassified_brokers: ['ANZ', 'JPM'],
      broker_count: 4,
    }),
    row('GLOBAL', 'inflation'),
  ]);
  assert.deepEqual(
    result.ranked.map((r) => r.id),
    ['US'],
  );
  assert.equal(result.ranked[0].candidates[0].wind.unknown, 2);
  assert.equal(result.ranked[0].candidates[0].row.broker_count, 4);
});
