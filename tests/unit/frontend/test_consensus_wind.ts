import { test } from 'node:test';
import assert from 'node:assert/strict';
import { consensusWind } from '../../../src/features/research/consensus-gauge-model.ts';

const row = (
  topic,
  direction,
  support,
  opposition = 0,
  mixed = 0,
  unknown = 0,
) => ({
  id: `US-${topic}`,
  direction,
  supporting_brokers: Array(support).fill('support'),
  opposing_brokers: Array(opposition).fill('oppose'),
  mixed_brokers: Array(mixed).fill('mixed'),
  unclassified_brokers: Array(unknown).fill('unknown'),
});
test('topic endpoints map votes without confusing inflation and growth polarity', () => {
  for (const [topic, left, right] of [
    ['supply', '供給壓力緩解', '供給／期限溢價壓力增加'],
    ['growth', '成長放緩／下行', '成長韌性／加速'],
    ['inflation', '通膨回落', '通膨黏性／上行'],
    ['policy', '寬鬆／降息', '緊縮／升息'],
  ]) {
    const a = consensusWind(row(topic, left, 3, 1)),
      b = consensusWind(row(topic, right, 3, 1));
    assert.equal(a.left, 3);
    assert.equal(a.right, 1);
    assert.equal(a.angle, -35);
    assert.equal(b.left, 1);
    assert.equal(b.right, 3);
    assert.equal(b.angle, 35);
  }
});
test('one directional broker never creates a directional needle', () => {
  const wind = consensusWind(row('growth', '成長韌性／加速', 1, 0, 3));
  assert.equal(wind.showNeedle, false);
  assert.equal(wind.angle, 0);
  assert.equal(wind.reading, '待確認');
});
test('equal opposing votes show division, not a fake preferred direction', () => {
  const wind = consensusWind(row('inflation', '通膨回落', 2, 2));
  assert.equal(wind.showNeedle, false);
  assert.equal(wind.reading, '雙向分歧');
});
test('mixed votes dampen lean while unclassified brokers remain separate', () => {
  const wind = consensusWind(row('policy', '緊縮／升息', 3, 1, 3, 5));
  assert.equal(wind.angle, 20);
  assert.equal(wind.classified, 7);
  assert.equal(wind.unknown, 5);
});
test('zero or unknown directions are finite and have no needle', () => {
  for (const input of [
    row('growth', '成長韌性／加速', 0),
    row('new-topic', 'unknown', 3),
    row('growth', 'unknown', 3),
  ]) {
    const wind = consensusWind(input);
    assert.equal(wind.angle, 0);
    assert.equal(wind.showNeedle, false);
  }
});
