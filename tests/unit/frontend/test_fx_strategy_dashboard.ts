import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FxLiquidityView } from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';
import { StrategyBacktestDashboard } from '../../../src/features/fx-liquidity/strategy-backtest.tsx';
import {
  csvText,
  money,
  percent,
  selectionKey,
  tradeStatus,
  DEFAULT_SELECTION,
  type ReadyStrategySnapshot,
  type StrategyDescriptor,
  type StrategySummary,
} from '../../../src/features/fx-liquidity/strategy-backtest-data.ts';

function fixture(): ReadyStrategySnapshot {
  const identities = [
    ['rv_EUR_AUD_month_turn', 'EUR／AUD · 月底相對價值'],
    ['rv_EUR_NZD_month_turn', 'EUR／NZD · 月底相對價值'],
    ['rv_EUR_NZD_quarter_turn', 'EUR／NZD · 季底相對價值'],
    ['reference_EUR_USD_month', 'EUR · 月底單幣參考'],
    ['reference_GBP_USD_month', 'GBP · 月底單幣參考'],
    ['reference_AUD_USD_month', 'AUD · 月底單幣參考'],
    ['reference_NZD_USD_month', 'NZD · 月底單幣參考'],
    ['reference_USD_SGD_month', 'SGD · 月底單幣參考'],
  ];
  const strategies: StrategyDescriptor[] = identities.map(([id, label]) => ({
    id,
    label,
    role: id.startsWith('rv_')
      ? 'post_selection_exploratory_RV'
      : 'fixed_direction_currency_reference',
    event: id.includes('quarter') ? 'quarter_turn' : 'month_turn',
    event_label: id.includes('quarter') ? '跨季底視窗' : '跨月底視窗',
    direction_source: 'synthetic-ui-fixture',
    legs: id.startsWith('rv_')
      ? [
          {
            pair: 'EUR/USD',
            direction: 1,
            near_receive: 'EUR',
            near_pay: 'USD',
            far_receive: 'USD',
            far_pay: 'EUR',
          },
          {
            pair: 'AUD/USD',
            direction: -1,
            near_receive: 'USD',
            near_pay: 'AUD',
            far_receive: 'AUD',
            far_pay: 'USD',
          },
        ]
      : [
          {
            pair: 'EUR/USD',
            direction: 1,
            near_receive: 'EUR',
            near_pay: 'USD',
            far_receive: 'USD',
            far_pay: 'EUR',
          },
        ],
  }));
  const summary: StrategySummary = {
    ...DEFAULT_SELECTION,
    role: 'post_selection_exploratory_RV',
    total_net_pnl_usd: -10,
    closed_net_pnl_usd: -8,
    closed_gross_pnl_usd: -4,
    closed_spread_drag_usd: 4,
    max_drawdown_pct: -0.0002,
    daily_nav_sharpe_252: -0.5,
    closed_trades: 1,
    open_trades: 1,
    signals: 2,
    rejected_entries: 0,
    blocked_after_entry: 0,
    complete_nav: true,
    closed_win_rate: 0,
    mean_closed_net_pnl_usd: -8,
    median_closed_net_pnl_usd: -8,
  };
  const daily = [
    { day: '2024-12-30', net: 9999990, gross: 9999995, change: -10 },
    { day: '2024-12-31', net: 9999980, gross: 9999990, change: -10 },
    { day: '2025-01-02', net: 9999990, gross: 9999996, change: 10 },
  ].map((r) => ({
    day: r.day,
    net_nav_usd: r.net,
    gross_nav_usd: r.gross,
    cumulative_net_pnl_usd: r.net - 10000000,
    cumulative_gross_pnl_usd: r.gross - 10000000,
    daily_pnl_usd: r.change,
    gross_daily_pnl_usd: r.change,
    drawdown_pct: -0.0002,
    drawdown_usd: -20,
    active_trades: 1,
    reference_notional_usd: 2000000,
    funded_debt_usd: 2000000,
  }));
  return {
    status: 'ready',
    selection: DEFAULT_SELECTION,
    options: {
      horizons: [1, 3, 5, 10],
      spread_multipliers: [1, 2, 3],
      stub_shifts_bp: [0, -25, 25],
    },
    strategies,
    comparison: strategies.map((s) => ({
      ...summary,
      strategy: s.id,
      role: s.role,
    })),
    created_at_taipei: '2026-11-29T18:00:00+08:00',
    version: 'synthetic123',
    assumptions: {
      notional_usd_per_leg: 1000000,
      initial_research_capital_usd: 10000000,
      sharpe_benchmark_daily: 0,
    },
    period: {
      training_start: '2020-01-01',
      training_end: '2023-12-31',
      requested_start: '2024-01-01',
      requested_end: '2026-11-26',
      first: '2024-12-30',
      last: '2025-01-02',
    },
    detail: {
      summary,
      daily,
      monthly: [
        {
          month: '2024-12',
          first: '2024-12-30',
          last: '2024-12-31',
          net_pnl_usd: -20,
          gross_pnl_usd: -10,
          starting_net_nav_usd: 10000000,
          ending_net_nav_usd: 9999980,
          complete: true,
          observations: 2,
          entries: 1,
          closed: 0,
        },
        {
          month: '2025-01',
          first: '2025-01-02',
          last: '2025-01-02',
          net_pnl_usd: 10,
          gross_pnl_usd: 6,
          starting_net_nav_usd: 9999980,
          ending_net_nav_usd: 9999990,
          complete: true,
          observations: 1,
          entries: 1,
          closed: 1,
        },
      ],
      trades: [],
      max_drawdown_usd: -20,
      reconciliation: {
        complete: true,
        sum_daily_pnl_usd: -10,
        sum_monthly_pnl_usd: -10,
        total_net_pnl_usd: -10,
      },
    },
    scope: {
      artifact_hashes_checked: true,
      exploratory_model: true,
      actual_execution_verified: false,
      actual_csa_verified: false,
      causal_established: false,
      recomputed_or_sent_orders: false,
    },
  };
}

const render = (data: ReadyStrategySnapshot) =>
  renderToStaticMarkup(
    createElement(StrategyBacktestDashboard, {
      api: '/api',
      initialData: data,
    }),
  );

test('dashboard tab is discoverable in the existing FX workbench', () => {
  assert.match(
    renderToStaticMarkup(createElement(FxLiquidityView, { api: '/api' })),
    /策略回測 Dashboard/,
  );
});

test('dashboard renders all strategies, four selectors and the six requested performance outputs', () => {
  const data = fixture(),
    html = render(data);
  for (const strategy of data.strategies)
    assert.ok(html.includes(strategy.label));
  for (const label of [
    '回測策略',
    '回測持有期',
    '回測價差倍數',
    '回測短端位移',
    '累計淨損益 USD',
    '最新日損益 USD',
    '最新月損益 USD',
    'MDD 最大回撤',
    '交易次數',
    'Sharpe Ratio',
  ])
    assert.ok(html.includes(`aria-label="${label}"`), label);
  for (const title of [
    '進出場訊號及邏輯',
    '損益計算與回測期間',
    '累計損益圖，美元',
    '每日損益圖，美元',
    '每月損益圖，美元',
    '各策略績效比較',
  ])
    assert.ok(html.includes(title), title);
  assert.match(html, /10個共同銀行日/);
  assert.match(html, /3倍價差/);
  assert.match(html, /−25 bp/);
  assert.match(html, /\+25 bp/);
});

test('period, money units, cashflow direction and model constraints remain explicit', () => {
  const html = render(fixture());
  for (const text of [
    '2020-01-01',
    '2023-12-31',
    '2024-01-01',
    '2026-11-26',
    '2025-01-02',
    '探索性模型',
    '近端收EUR、付USD',
    '遠端收AUD、付USD',
    '252年化、零基準',
    '包含未平倉估值',
    '空置研究資本不計息',
    '跨年連續',
    '非DV01中性',
  ])
    assert.ok(html.includes(text), text);
  assert.match(html, /-10\.00/);
  assert.match(html, /-0\.00020%/);
  assert.match(html, /-0\.500/);
  assert.match(html, /下載每日損益 CSV/);
});

test('missing metrics remain empty indicators rather than fabricated zero returns', () => {
  const data = fixture();
  data.detail.summary.total_net_pnl_usd = null;
  data.detail.summary.max_drawdown_pct = null;
  data.detail.summary.daily_nav_sharpe_252 = null;
  data.detail.summary.complete_nav = false;
  const html = render(data);
  for (const label of ['累計淨損益 USD', 'MDD 最大回撤', 'Sharpe Ratio']) {
    const article = html.match(
      new RegExp(`<article aria-label="${label}"[^>]*>(.*?)</article>`, 's'),
    )?.[1];
    assert.ok(article?.includes('—'), label);
  }
  assert.match(html, /缺值保持空白/);
});

test('formatting preserves real zero, null, signed USD and percent precision', () => {
  assert.equal(money(0), '0.00');
  assert.equal(money(null), '—');
  assert.equal(money(NaN), '—');
  assert.equal(money(-1234.5), '-1,234.50');
  assert.equal(money(10), '+10.00');
  assert.equal(percent(-0.00221), '-0.00221%');
  assert.equal(tradeStatus('open_at_cutoff'), '期末未平倉');
  assert.notEqual(
    selectionKey(DEFAULT_SELECTION),
    selectionKey({ ...DEFAULT_SELECTION, stub_shift_bp: 25 }),
  );
});

test('CSV export quotes fields and preserves missing versus zero values', () => {
  const csv = csvText(
    ['day', 'pnl', 'note'],
    [
      ['2024-12-31', 0, 'a"b'],
      ['2025-01-02', null, '跨年'],
    ],
  );
  assert.ok(csv.startsWith('\uFEFF'));
  assert.ok(csv.includes('"2024-12-31","0","a""b"'));
  assert.ok(csv.includes('"2025-01-02","","跨年"'));
});
