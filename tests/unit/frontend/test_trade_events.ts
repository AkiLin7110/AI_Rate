import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  chartWithEvents,
  tradeEvents,
} from '../../../src/features/backtest/trade-events.ts';

const fixed = {
  signal: { date: '2026-01-06', direction: 1 },
  trades: [
    {
      signal_date: '2026-01-01',
      entry_date: '2026-01-02',
      mark_date: '2026-01-04',
      direction: 1,
      status: 'closed',
    },
    {
      signal_date: '2026-01-04',
      entry_date: '2026-01-05',
      mark_date: '2026-01-06',
      direction: -1,
      status: 'open',
    },
  ],
};
const capital = {
  status: 'ok',
  trades: [
    {
      signal_date: '2026-01-01',
      entry_date: '2026-01-02',
      mark_date: '2026-01-05',
      direction: -1,
      status: 'closed',
      exit_reason: 'stop_loss',
      tranches: [
        { signal_date: '2026-01-01', date: '2026-01-02', capital: 100 },
        { signal_date: '2026-01-03', date: '2026-01-04', capital: 50 },
      ],
    },
  ],
  recommendation: { signal_date: '2026-01-06', capital: 50 },
};

test('fixed events distinguish signal, next-quote execution and closed exit; open marks are not exits', () => {
  const events = tradeEvents(fixed);
  assert.deepEqual(
    events.map((event) => [event.kind, event.date]),
    [
      ['signal', '2026-01-01'],
      ['entry', '2026-01-02'],
      ['exit', '2026-01-04'],
      ['signal', '2026-01-04'],
      ['entry', '2026-01-05'],
    ],
  );
  assert.equal(new Set(events.map((event) => event.id)).size, events.length);
});

test('capital events include every executed batch and stop but exclude pending recommendations', () => {
  const events = tradeEvents(fixed, capital);
  assert.deepEqual(
    events.map((event) => event.kind),
    ['signal', 'entry', 'signal', 'add', 'stop'],
  );
  assert.deepEqual(
    events
      .filter((event) => event.capital !== undefined)
      .map((event) => event.capital),
    [100, 50],
  );
  assert.ok(events.every((event) => event.direction === -1));
  assert.equal(events.at(-1).exitReason, 'bp 停損');
  assert.ok(events.every((event) => event.date !== '2026-01-06'));
  for (const exit_reason of ['holding_period', 'thesis_expired']) {
    const alternative = {
      ...capital,
      trades: [{ ...capital.trades[0], exit_reason }],
    };
    assert.equal(tradeEvents(fixed, alternative).at(-1).kind, 'exit');
  }
  const open = {
    ...capital,
    trades: [
      { ...capital.trades[0], status: 'open', exit_reason: 'end_of_data' },
    ],
  };
  assert.ok(
    tradeEvents(fixed, open).every(
      (event) => !['exit', 'stop'].includes(event.kind),
    ),
  );
});

test('chart alignment keeps all same-day events, zero values and real dates without inventing missing points', () => {
  const points = [
    { date: '2026-01-02', value: 0 },
    { date: '2026-01-04', value: 5 },
    { date: '2026-01-05', value: NaN },
  ];
  const chart = chartWithEvents(points, tradeEvents(fixed));
  assert.deepEqual(
    chart.map((point) => point.date),
    ['2026-01-02', '2026-01-04'],
  );
  assert.equal(chart[0].value, 0);
  assert.deepEqual(
    chart[1].events.map((event) => event.kind),
    ['exit', 'signal'],
  );
});

test('comparison aligns dates, preserves baseline zero and leaves missing or invalid data as gaps', () => {
  const chart = chartWithEvents(
    [
      { date: '2026-01-01', value: 5 },
      { date: '2026-01-02', value: 10 },
      { date: '2026-01-03', value: -5 },
    ],
    [],
    [
      { date: '2026-01-03', value: NaN },
      { date: '2026-01-01', value: 0 },
      { date: '2026-01-04', value: 99 },
    ],
  );
  assert.deepEqual(
    chart.map((point) => point.withoutAdditions),
    [0, null, null],
  );
  assert.equal(chart.length, 3);
});
