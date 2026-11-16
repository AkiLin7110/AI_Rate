import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  directionLabel,
  isReturn,
  levelLabel,
  pnlLabel,
  basisLabel,
} from '../../../src/features/backtest/normal-level-panel.tsx';
import { ReasonCapitalPanel } from '../../../src/features/backtest/reason-capital-panel.tsx';
import {
  CapitalTrades,
  CapitalMetrics,
} from '../../../src/features/backtest/capital-results.tsx';
import { BacktestCharts } from '../../../src/features/backtest/backtest-charts.tsx';
import { BacktestView } from '../../../src/features/backtest/backtest-page.tsx';
import { ResultsWorkbench } from '../../../src/features/backtest/results-workbench.tsx';
import {
  sortResults,
  profitBasis,
} from '../../../src/features/backtest/result-order.ts';
import {
  AnomalyDetail,
  DailyAnomalyView,
} from '../../../src/features/market/daily-anomaly-view.tsx';
const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));
const item = {
  country: 'UK',
  series_id: 'FX_GBP',
  name: 'GBP/USD FX Swap 1M',
  ticker: 'GBP1M Curncy',
  unit: 'points',
  display_unit: 'points',
  kind: 'fx_swap',
  fx_pair: 'GBP/USD',
  points: 30,
};
const parameters = {
  start_date: '2026-09-01',
  end_date: '2026-09-30',
  strategy: 'momentum',
  lookback: 2,
  holding_period: 3,
  threshold_bp: 5,
  cost_bp: 1,
  threshold_points: 2,
  point_cost: 0.5,
};
const result = {
  instrument: item,
  status: 'ok',
  sources: ['bloomberg'],
  pnl_basis: 'forward_points',
  net_bp: 2,
  normal: { as_of: '2026-09-30' },
  last_date: '2026-09-30',
  trades: [],
  equity: [
    { date: '2026-09-29', value: -2, net_bp: 0 },
    { date: '2026-09-30', value: 0, net_bp: 2 },
  ],
  bp_defaults: {
    status: 'ok',
    as_of: '2026-09-30',
    unit: 'points',
    suggested_bp: 1.03,
    std_bp: 1.025,
    sample_count: 20,
  },
};

test('forward point levels, direction and P&L never become percent returns or duration', () => {
  assert.equal(isReturn(item), false);
  assert.equal(levelLabel(item, -2), '-2.00 點');
  assert.equal(pnlLabel(item, 2), '+2.00 點');
  assert.match(directionLabel(1, item), /做多遠期點/);
  assert.match(directionLabel(-1, item), /做空遠期點/);
  assert.match(basisLabel(item), /GBP\/USD/);
  for (const [strategy, label] of [
    ['momentum', '遠期點動能'],
    ['mean_reversion', '遠期點均值回歸'],
  ]) {
    assert.ok(
      render(ResultsWorkbench, {
        data: { parameters: { ...parameters, strategy }, results: [result] },
        renderDetail: () => null,
      }).includes(label),
    );
  }
  const html = render(BacktestCharts, { result });
  assert.match(html, /多空指遠期點數方向/);
  assert.doesNotMatch(html, /多空指存續期間曝險/);
});

test('capital inputs use per-point sensitivity and point-based defaults', () => {
  const html = render(ReasonCapitalPanel, { result, parameters });
  for (const label of [
    '加碼最低 點 變動',
    '單筆含加碼 點 停損',
    '每100萬本金的每點損益敏感度',
    'point_value_per_million',
    '1σ',
    '1.03 點',
  ])
    assert.ok(html.includes(label), label);
  assert.ok(!html.includes('name="dv01_per_million"'));
  assert.doesNotMatch(html, /加碼最低 bp|單筆含加碼 bp|預填[^<]*bp/);
});

test('point-based capital trade and stop labels remain points', () => {
  const capital = {
    status: 'ok',
    parameters: { initial_capital: 1000000, move_unit: 'points' },
    trades: [
      {
        entry_date: '2026-09-01',
        mark_date: '2026-09-03',
        invested_capital: 2000000,
        stop_budget: 400,
        net_pnl: -600,
        return_pct: -0.03,
        move_bp: -3,
        exit_reason: 'stop_loss',
        tranches: [],
      },
    ],
  };
  assert.match(render(CapitalMetrics, { capital }), /點數 停損次數/);
  const html = render(CapitalTrades, { capital, instrument: item });
  assert.match(html, /獲利方向變動（點）/);
  assert.match(html, /點 停損對應損失/);
  assert.doesNotMatch(html, /bp 停損/);
});

test('profit ranking separates forward pairs and sorts within each pair', () => {
  const eur = { ...item, fx_pair: 'EUR/USD', series_id: 'EUR' };
  const rows = [
    { ...result, instrument: { ...item, series_id: 'GBP-low' }, net_bp: 1 },
    { ...result, instrument: eur, net_bp: 100 },
    { ...result, instrument: { ...item, series_id: 'GBP-high' }, net_bp: 5 },
  ];
  assert.notEqual(profitBasis(rows[0]), profitBasis(rows[1]));
  assert.deepEqual(
    sortResults(rows, { key: 'net_bp', direction: 'desc' }).map(
      (x) => x.instrument.series_id,
    ),
    ['EUR', 'GBP-high', 'GBP-low'],
  );
});

test('daily point anomaly displays negative levels and point differences', () => {
  const row = {
    instrument: item,
    status: 'ok',
    is_anomaly: true,
    as_of: '2026-09-30',
    previous_date: '2026-09-29',
    previous_value: -3,
    current_value: 2,
    unit: 'points',
    move_bp: 5,
    mean_abs_bp: 1,
    ratio: 5,
    threshold_bp: 2,
    required_count: 20,
    history: [{ date: '2026-09-30', move_bp: 5 }],
    contributions: [],
    explanation: { status: 'no_match', coverage: [] },
  };
  const html = render(AnomalyDetail, { row });
  assert.match(html, /-3.00 點/);
  assert.match(html, /5.00 點/);
  assert.doesNotMatch(html, /5.00 bp|5.00 %/);
  assert.match(render(DailyAnomalyView), /FX Swap 最低變動（點）/);
  assert.match(render(BacktestView), /FX Swap 觸發門檻（點）/);
});
