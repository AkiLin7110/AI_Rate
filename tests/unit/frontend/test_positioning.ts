import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  summarizePosition,
  type TreasuryContract,
  type WeeklyPositions,
} from '../../../src/features/desk/positioning-model.ts';
import { PositioningView } from '../../../src/features/desk/positioning.tsx';

function point(index: number, amount: number, oi = 100): WeeklyPositions {
  const long = Math.max(0, amount);
  const short = Math.max(0, -amount);
  return {
    date: new Date(Date.UTC(2023, 1, 7 + index * 7)).toISOString().slice(0, 10),
    oi,
    long4: 22.3,
    short4: null,
    positions: {
      funds: [long, short],
      managers: [short, long],
      dealers: [0, 0],
      other: [0, 0],
      nonreportable: [0, 0],
    },
  };
}
function series(prior: number, latest: number, oi = 100): TreasuryContract {
  return {
    name: '10Y',
    code: '043602',
    history: [
      ...Array.from({ length: 156 }, (_, i) => point(i, prior)),
      point(156, latest, oi),
    ],
  };
}
test('rank compares net as a fraction of OI and excludes the current period', () => {
  const contract = series(-20, -10, 25);
  const funds = summarizePosition(contract, 'funds', 156);
  assert.equal(funds.net, -10);
  assert.equal(funds.share, -40);
  assert.equal(funds.change, 10);
  assert.equal(funds.rank, 0);
  assert.equal(funds.signal, '空方擁擠');
  const manager = summarizePosition(contract, 'managers', 156);
  assert.equal(manager.rank, 100);
  assert.equal(manager.signal, '多方擁擠');
  assert.equal(manager.change, -10);
});
test('ties use midrank and directionally inconsistent extremes are not called crowded', () => {
  assert.equal(summarizePosition(series(-10, -10), 'funds', 52).rank, 50);
  assert.equal(
    summarizePosition(series(20, 10), 'funds', 52).signal,
    '相對低位',
  );
  assert.equal(
    summarizePosition(series(-20, -10), 'funds', 52).signal,
    '相對高位',
  );
  assert.equal(summarizePosition(series(0, 0), 'funds', 52).signal, '區間內');
});
test('52 and 156 periods use distinct, comparable samples', () => {
  const contract = series(20, 10);
  for (let i = 104; i < 156; i++) contract.history[i] = point(i, 5);
  const short = summarizePosition(contract, 'funds', 52);
  assert.equal(short.weeks.length, 53);
  assert.equal(short.signal, '多方擁擠');
  const full = summarizePosition(contract, 'funds', 156);
  assert.ok(Math.abs(full.rank! - 100 / 3) < 1e-8);
  assert.equal(full.signal, '區間內');
});
test('gaps do not produce a false weekly change and insufficient histories get no rank', () => {
  const contract = series(20, 10);
  contract.history.splice(0, 155);
  contract.history[0] = point(154, 30);
  const result = summarizePosition(contract, 'funds', 52);
  assert.equal(result.change, null);
  assert.equal(result.rank, null);
  assert.equal(result.signal, '樣本不足');
});
test('initial view shows futures-only report dates, both sides of concentration and methodology', () => {
  const contract = series(-20, -40);
  const view = renderToStaticMarkup(
    createElement(PositioningView, {
      data: { asOf: contract.history.at(-1)!.date, contracts: [contract] },
    }),
  );
  assert.match(view, /美債期貨部位/);
  assert.match(view, /各類投資人淨部位/);
  assert.match(view, /22.3%/);
  assert.match(view, /總空方 <b>—/);
  assert.match(view, /空方擁擠/);
  assert.match(view, /CFTC TFF Futures Only/);
});
