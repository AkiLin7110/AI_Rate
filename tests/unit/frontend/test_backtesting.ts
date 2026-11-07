import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  BacktestView,
  BacktestResults,
} from '../../../src/features/backtest/backtest-page.tsx';

const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));
const instrument = {
  country: 'US',
  series_id: 'US_TEST',
  name: 'Test yield',
  ticker: 'TEST',
  points: 50,
};
const parameters = {
  start_date: '2026-01-01',
  end_date: '2026-02-28',
  strategy: 'momentum',
  lookback: 20,
  holding_period: 5,
  threshold_bp: 5,
  cost_bp: 1,
};
const result = {
  instrument,
  status: 'ok',
  observation_count: 50,
  warmup_count: 20,
  first_date: '2026-01-01',
  last_date: '2026-01-31',
  sources: ['user_csv'],
  net_bp: 10,
  realized_bp: 11,
  max_drawdown_bp: 3,
  closed_count: 1,
  open_count: 1,
  win_rate: 1,
  average_trade_bp: 11,
  equity: [],
  signal: {
    date: '2026-01-31',
    direction: 1,
    signal_bp: -10,
    yield_pct: 4.2,
    age_days: 28,
  },
  trades: [
    {
      signal_date: '2026-01-01',
      entry_date: '2026-01-02',
      mark_date: '2026-01-07',
      direction: 1,
      entry_yield: 4.3,
      mark_yield: 4.2,
      cost_bp: 1,
      net_bp: 9,
      status: 'closed',
    },
  ],
};

test('backtesting form exposes strategy, costs and model assumptions without CSV input', () => {
  const html = render(BacktestView);
  for (const label of [
    '回測與機會',
    '利率動能',
    '利率均值回歸',
    '來回成本',
    '下一筆行情進場',
    '未參與調參',
    '商品類別',
    '跨國利差',
    'Curve（長端',
    'Normal Level 樣本筆數',
  ])
    assert.ok(html.includes(label), label);
  assert.match(html, /name="start_date"/);
  assert.match(html, /name="threshold_bp"/);
  assert.doesNotMatch(html, /歷史利率 CSV|name="csv_text"/);
});

test('results show signal age, small sample, open position and CSV provenance', () => {
  const html = render(BacktestResults, {
    data: { parameters, results: [result] },
  });
  for (const label of [
    '做多存續期間',
    '距結束日 28 天',
    '行情偏舊',
    '樣本偏少',
    '尚有持倉',
    '未核實',
    '累積損益',
    '2026-01-02',
    '已實現損益',
    '非投資報酬率',
  ])
    assert.ok(html.includes(label), label);
  assert.match(html, /100\.0%/);
});

test('missing history never renders zero performance as a tested strategy', () => {
  const missing = {
    ...result,
    status: 'insufficient_data',
    signal: null,
    trades: [],
    equity: [],
    observation_count: 0,
    warmup_count: 0,
    first_date: null,
    last_date: null,
    sources: [],
    closed_count: 0,
    open_count: 0,
    win_rate: null,
  };
  const html = render(BacktestResults, {
    data: { parameters, results: [missing] },
  });
  assert.match(html, /0 個商品可回測/);
  assert.match(html, /歷史資料不足/);
  assert.match(html, /沒有符合門檻的訊號/);
  assert.doesNotMatch(html, /含持倉淨損益/);
});

const normal = {
  status: 'ok',
  required_count: 20,
  sample_count: 20,
  as_of: '2026-01-31',
  age_days: 28,
  first_date: '2026-01-01',
  last_date: '2026-01-30',
  current_value: 0.4,
  mean: 0.2,
  lower: 0.1,
  upper: 0.3,
  deviation_bp: 20,
  z_score: 2,
  percentile: 100,
  contributions: [
    {
      name: 'US 10Y',
      weight: 1,
      current_pct: 4.4,
      mean_pct: 4.1,
      contribution_bp: 30,
    },
    {
      name: 'US 2Y',
      weight: -1,
      current_pct: 4,
      mean_pct: 3.9,
      contribution_bp: -10,
    },
  ],
  history: [],
};

test('normal scan includes products with no trading signal and explains aligned leg attribution', () => {
  const html = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          instrument: {
            ...instrument,
            kind: 'curve',
            display_unit: 'bp',
            formula: 'US 10Y − US 2Y',
            legs: [{ name: 'US 10Y' }, { name: 'US 2Y' }],
          },
          signal: null,
          normal,
        },
      ],
    },
  });
  for (const label of [
    '各商品 Normal Level',
    '40.00 bp',
    '20.00 bp',
    '+20.00',
    '+2.00σ',
    'US 10Y 貢獻 +30.00 bp',
    '2026-01-30',
    '排除觀察日',
    '市場原因待驗證',
    '尚未連結當時事件證據',
    'Curve 趨平',
  ])
    assert.ok(html.includes(label), label);
  assert.match(html, /沒有符合門檻的訊號/);
  assert.doesNotMatch(html, /0\.400%/);
});

test('spread opportunity uses narrowing and widening with bp levels, not outright duration', () => {
  for (const [direction, label] of [
    [1, '利差收窄（多 A／空 B）'],
    [-1, '利差擴大（空 A／多 B）'],
  ]) {
    const html = render(BacktestResults, {
      data: {
        parameters,
        results: [
          {
            ...result,
            instrument: {
              ...instrument,
              kind: 'cross_country',
              display_unit: 'bp',
            },
            signal: { ...result.signal, direction, yield_pct: -0.4 },
            trades: [],
            normal,
          },
        ],
      },
    });
    assert.ok(html.includes(label));
    assert.match(html, /-40\.00 bp/);
    assert.doesNotMatch(html, /做多存續期間|做空存續期間/);
  }
});

test('normal zero variance and short sample never pretend to be zero deviation', () => {
  const flat = render(BacktestResults, {
    data: {
      parameters,
      results: [{ ...result, normal: { ...normal, z_score: null } }],
    },
  });
  assert.match(flat, /歷史零波動/);
  const missing = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          normal: {
            ...normal,
            status: 'insufficient_data',
            sample_count: 4,
            mean: null,
            lower: null,
            upper: null,
            deviation_bp: null,
            z_score: null,
            contributions: [],
            history: [],
          },
        },
      ],
    },
  });
  assert.match(missing, /資料不足（4\/20）/);
  assert.match(missing, /需最新觀察之前 20 筆，已有 4 筆/);
  assert.doesNotMatch(missing, /Normal 0\.000%/);
});
