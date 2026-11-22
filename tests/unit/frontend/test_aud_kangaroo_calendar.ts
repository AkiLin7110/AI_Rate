import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  AudKangarooCalendar,
  reasonSummary,
} from '../../../src/features/fx-liquidity/aud-kangaroo-calendar.tsx';
import {
  CAPITAL_DEFAULTS,
  CalendarBacktestDetail,
  chartEvents,
  type CapitalView,
  type DetailTrade,
} from '../../../src/features/fx-liquidity/calendar-capital.tsx';
import { FxLiquidityView } from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';

const trade: DetailTrade = {
  entry_date: '2025-03-03',
  exit_date: '2025-03-07',
  direction: 'LONG',
  entry_z: -1.6,
  exit_z: -0.1,
  entry_spread: 0,
  exit_spread: 2,
  hold_days: 4,
  net_bps: 1.2,
  pnl_aud: 46,
  exit_reason: 'REVERT',
};
const scenario = (adjusted: boolean) => ({
  net_pnl: adjusted ? 130 : 46,
  max_drawdown: adjusted ? 215 : 146,
  add_count: adjusted ? 1 : 0,
  reduce_count: adjusted ? 1 : 0,
  stop_count: 0,
  peak_capital: adjusted ? 40e6 : 20e6,
  trades: [
    {
      entry_date: '2025-03-03',
      exit_date: '2025-03-07',
      direction: 'LONG' as const,
      exit_reason: 'REVERT',
      hold_days: 4,
      tranches: [
        {
          date: '2025-03-03',
          kind: 'initial' as const,
          capital: 20e6,
          spread: 0,
          z: -1.6,
        },
        ...(adjusted
          ? [
              {
                date: '2025-03-04',
                kind: 'add' as const,
                capital: 20e6,
                spread: -2,
                z: -2.2,
              },
              {
                date: '2025-03-06',
                kind: 'reduce' as const,
                capital: -20e6,
                spread: 1,
                z: -0.5,
              },
            ]
          : []),
      ],
      closing_capital: 20e6,
      peak_capital: adjusted ? 40e6 : 20e6,
      net_pnl: adjusted ? 130 : 46,
      return_pct: 0.0003,
      desk_pnl: 46,
    },
  ],
});
const capital: CapitalView = {
  with_adjust: scenario(true),
  without_adjust: scenario(false),
  chart: [
    '2025-03-03',
    '2025-03-04',
    '2025-03-05',
    '2025-03-06',
    '2025-03-07',
  ].map((date, index) => ({
    date,
    spread: index,
    z: -1,
    with_adjust: index * 30,
    without_adjust: index * 10,
  })),
};

test('calendar tab states the replicated FX Swap_AUD rules and the sign caveat', () => {
  const html = renderToStaticMarkup(
    createElement(AudKangarooCalendar, { api: '/api' }),
  );
  assert.match(html, /複製 FX Swap_AUD 策略一/);
  assert.match(html, /\(\(F\/S\) × \(1 \+ SOFR 隔夜 × d\/360\) − 1\) × 365\/d/);
  assert.match(html, /最近 20 列（含當日）/);
  assert.match(html, /Z ≤ −1\.5 做 LONG、Z ≥ \+1\.5 做 SHORT/);
  assert.match(html, /7\/365/);
  assert.match(html, /55\s*筆交易的日期、方向、出場原因與損益/);
  assert.match(html, /應使用 S\/F/);
  assert.match(html, /原版回測本身不含此條件/);
  assert.match(html, /不是研究報告原文/);
  assert.match(html, /value="0\.8"/);
  assert.match(html, /雙向（原版）/);
  assert.match(html, /還原原版參數/);
  assert.match(html, /IS_KANGAROO = Y/);
  assert.match(html, /aria-label="上傳 Kangaroo 交易 CSV"/);
});

test('exit reasons are summarised in order with counts', () => {
  assert.equal(reasonSummary({}), '—');
  assert.equal(
    reasonSummary({ REVERT: 28, TIME: 26, STOP: 1 }),
    'REVERT 28、TIME 26、STOP 1',
  );
});

test('FX liquidity page lists the Kangaroo calendar tab', () => {
  const html = renderToStaticMarkup(
    createElement(FxLiquidityView, { api: '/api' }),
  );
  assert.match(html, /Kangaroo 事件 Calendar/);
});

test('full backtest section shows capital mode with scale-in and scale-out', () => {
  const html = renderToStaticMarkup(
    createElement(CalendarBacktestDetail, {
      label: '原版規則（FX Swap_AUD 策略一）',
      trades: [trade],
      winRate: 100,
      capital,
      form: CAPITAL_DEFAULTS,
      onFormChange: () => {},
      onApply: () => {},
    }),
  );
  assert.match(html, /加減碼設定/);
  assert.match(html, /value="0\.5"/);
  assert.match(html, /value="0\.75"/);
  assert.match(html, /固定單位回測/);
  assert.match(html, /本金模擬（含加減碼）/);
  assert.match(html, /有加減碼淨損益/);
  assert.match(html, /\+A\$84/);
  assert.match(html, /有加減碼／無加減碼損益比較/);
  assert.match(html, /本金逐筆交易（1 筆）/);
  assert.match(html, /加碼 2025-03-04 · A\$20M/);
  assert.match(html, /減碼 2025-03-06 · A\$20M/);
  assert.match(html, /A\$40M/);
});

test('chart events follow tranches in capital mode and trades otherwise', () => {
  assert.deepEqual(
    chartEvents([trade], null).map((event) => event.kind),
    ['entry', 'exit'],
  );
  assert.deepEqual(
    chartEvents([trade], capital.with_adjust).map((event) => event.kind),
    ['entry', 'add', 'reduce', 'exit'],
  );
  assert.equal(
    chartEvents([{ ...trade, exit_reason: 'STOP' }], null)[1].kind,
    'stop',
  );
});
