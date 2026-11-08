import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  BacktestView,
  BacktestResults,
} from '../../../src/features/backtest/backtest-page.tsx';

import { sortResults } from '../../../src/features/backtest/result-order.ts';
import { ReasonCapitalPanel } from '../../../src/features/backtest/reason-capital-panel.tsx';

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
    'Swap Spread',
    '股市',
    '匯率',
    'Credit（OAS／CDS／總報酬）',
    '股匯／總報酬門檻（%）',
  ])
    assert.ok(html.includes(label), label);
  assert.match(html, /name="start_date"/);
  assert.match(html, /name="threshold_bp"/);
  assert.doesNotMatch(html, /歷史利率 CSV|name="csv_text"/);
});

test('capital thresholds use editable bp inputs and explain each instruments units', () => {
  const bp_defaults = {
    status: 'ok',
    as_of: result.last_date,
    required_count: 20,
    sample_count: 20,
    first_date: '2026-01-10',
    last_date: '2026-01-30',
    unit: 'market_bp',
    std_bp: 3.1415,
    suggested_bp: 3.15,
  };
  const html = render(ReasonCapitalPanel, {
    result: { ...result, bp_defaults },
    parameters,
  });
  assert.match(html, /加碼最低 bp 變動（獲利方向）/);
  assert.match(html, /單筆含加碼 bp 停損（損失方向）/);
  for (const name of ['add_profit_bp', 'stop_loss_bp']) {
    const input = html.match(
      new RegExp(`<input[^>]*name="${name}"[^>]*>`),
    )?.[0];
    assert.ok(input, name);
    assert.match(input, /value="3.15"/);
    assert.doesNotMatch(input, /readonly/i);
  }
  assert.match(html, /2 bp = 0.02 個百分點/);
  assert.match(html, /成本另扣金額損益，不計入 bp 變動/);
  assert.match(html, /20 個交易日/);
  assert.match(html, /1 個樣本標準差/);
  assert.match(html, /2026-01-10/);
  assert.match(html, /2026-01-30/);
  assert.match(
    html.match(/<input[^>]*name="max_multiple"[^>]*>/)?.[0],
    /value="2"/,
  );
  assert.doesNotMatch(html, /add_profit_pct|stop_loss_pct|−30%/);
  const priceHtml = render(ReasonCapitalPanel, {
    result: { ...result, instrument: { ...instrument, unit: 'index' } },
    parameters,
  });
  assert.match(priceHtml, /2 bp = 0.02% 報酬/);
  assert.doesNotMatch(priceHtml, /name="dv01_per_million"/);
});

test('missing and zero daily volatility require explicit manual bp thresholds', () => {
  for (const status of ['insufficient_data', 'zero_volatility']) {
    const html = render(ReasonCapitalPanel, {
      result: {
        ...result,
        bp_defaults: {
          status,
          as_of: result.last_date,
          required_count: 20,
          sample_count: 19,
          first_date: null,
          last_date: null,
          unit: 'market_bp',
          std_bp: null,
          suggested_bp: null,
        },
      },
      parameters,
    });
    for (const name of ['add_profit_bp', 'stop_loss_bp']) {
      const input = html.match(
        new RegExp(`<input[^>]*name="${name}"[^>]*>`),
      )?.[0];
      assert.match(input, /value=""/);
    }
    assert.match(html, /請手動填寫/);
  }
});

test('capital results also populate lower backtest metrics, money charts and batch trades', () => {
  const capital = {
    status: 'ok',
    parameters: {
      initial_capital: 100,
      add_profit_bp: 1000,
      stop_loss_bp: 2000,
    },
    net_pnl: -90,
    realized_pnl: -90,
    max_drawdown: 110,
    add_count: 1,
    stop_count: 1,
    equity: [
      { date: '2026-01-02', net_pnl: 0, value: 100 },
      { date: '2026-01-07', net_pnl: -90, value: 60 },
    ],
    trades: [
      {
        entry_date: '2026-01-02',
        signal_date: '2026-01-01',
        mark_date: '2026-01-07',
        direction: 1,
        status: 'closed',
        exit_reason: 'stop_loss',
        invested_capital: 200,
        net_pnl: -90,
        return_pct: -45,
        move_bp: -4500,
        cost: 0,
        stop_budget: 40,
        tranches: [
          {
            date: '2026-01-02',
            signal_date: '2026-01-01',
            value: 100,
            capital: 100,
          },
          {
            date: '2026-01-06',
            signal_date: '2026-01-05',
            value: 120,
            capital: 100,
          },
        ],
      },
    ],
  };
  const html = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          capital,
          equity: [
            { date: '2026-01-02', net_bp: 0, value: 100 },
            { date: '2026-01-07', net_bp: -4000, value: 60 },
          ],
        },
      ],
    },
  });
  assert.match(html, /下方本金回測內容/);
  assert.match(html, /本金回測結果 · 含初始投入與加碼/);
  assert.match(html, /本金累積損益（本金幣別，含未平倉評價）/);
  assert.match(html, /已實現損益（本金幣別）/);
  assert.equal((html.match(/-45.00%/g) ?? []).length, 2);
  assert.equal((html.match(/aria-label="本金逐筆交易"/g) ?? []).length, 2);
  assert.match(html, /訊號日與成交日分開標示/);
  assert.doesNotMatch(html, /服務未提供完整行情水準/);
  assert.match(html, /服務尚未提供無加碼比較/);
  const withComparison = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          capital: {
            ...capital,
            without_additions: {
              ...capital,
              net_pnl: -40,
              realized_pnl: -40,
              max_drawdown: 60,
              add_count: 0,
              equity: [
                { date: '2026-01-02', net_pnl: 0, value: 100 },
                { date: '2026-01-07', net_pnl: -40, value: 60 },
              ],
              trades: [
                {
                  ...capital.trades[0],
                  invested_capital: 100,
                  net_pnl: -40,
                  return_pct: -40,
                  move_bp: -4000,
                  tranches: [capital.trades[0].tranches[0]],
                },
              ],
            },
          },
        },
      ],
    },
  });
  assert.match(withComparison, /無加碼淨損益（本金幣別）/);
  assert.match(withComparison, /加碼損益差額（有−無）/);
  assert.match(withComparison, />-50</);
  assert.match(withComparison, /最高實際投入本金/);
  assert.match(withComparison, /虛線：無加碼/);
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

test('an old service response with existing history is not mislabeled as zero normal samples', () => {
  const html = render(BacktestResults, {
    data: { parameters, results: [result] },
  });
  assert.match(html, /回測服務尚未載入新版/);
  assert.match(html, /未回傳 1 個商品的 Normal Level 資料/);
  assert.match(html, /服務未提供正常水準/);
  assert.match(html, /2026-01-31/);
  assert.doesNotMatch(html, /資料不足（0\/60）|待補足正常水準樣本/);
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
  assert.match(html.replace(/<[^>]*>/g, ''), /0 個商品可回測/);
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

test('equity and total-return results use index levels, percentage P&L and long-price direction', () => {
  for (const asset of ['equity', 'credit']) {
    const html = render(BacktestResults, {
      data: {
        parameters,
        results: [
          {
            ...result,
            instrument: {
              ...instrument,
              kind: asset,
              unit: 'index',
              display_unit: 'index',
              credit_group: 'total_return',
            },
            pnl_basis: 'return_bp',
            net_bp: 250,
            realized_bp: 250,
            normal: {
              ...normal,
              current_value: 5000,
              mean: 4000,
              lower: 3900,
              upper: 4100,
              deviation_bp: 2500,
              contributions: [
                {
                  name: 'Index',
                  weight: 1,
                  current_pct: 5000,
                  mean_pct: 4000,
                  current_value: 5000,
                  mean_value: 4000,
                  unit: 'index',
                  contribution_bp: 2500,
                },
              ],
            },
            signal: {
              ...result.signal,
              direction: 1,
              yield_pct: 5000,
              signal_bp: 150,
            },
            trades: [],
          },
        ],
      },
    });
    for (const label of [
      '5000.00 點',
      '4000.00 點',
      '+25.00 %',
      '+2.50 %',
      '名目本金報酬 %',
      '做多（報價上升）',
    ])
      assert.ok(html.includes(label), label);
    assert.doesNotMatch(html, /5000\.000%|做多存續期間|500000\.00 bp/);
  }
});

test('native credit spreads and FX quotes preserve levels and the correct deviation unit', () => {
  const credit = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          instrument: {
            ...instrument,
            kind: 'credit',
            credit_group: 'oas',
            unit: 'bp',
            display_unit: 'bp',
          },
          normal: {
            ...normal,
            current_value: 230,
            mean: 200,
            deviation_bp: 30,
            contributions: [
              {
                name: 'OAS',
                weight: 1,
                current_pct: 230,
                mean_pct: 200,
                unit: 'bp',
                contribution_bp: 30,
              },
            ],
          },
          signal: { ...result.signal, yield_pct: 230 },
          trades: [],
        },
      ],
    },
  });
  assert.match(credit, /230\.00 bp/);
  assert.match(credit, /Credit OAS/);
  assert.match(credit, /利差收窄曝險/);
  assert.doesNotMatch(credit, /23000\.00 bp|230\.000%/);
  const fx = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          instrument: {
            ...instrument,
            kind: 'fx',
            unit: 'fx',
            display_unit: 'fx',
          },
          normal: {
            ...normal,
            current_value: 1.23456,
            mean: 1.2,
            deviation_bp: 288,
            contributions: [],
          },
          trades: [],
          signal: null,
        },
      ],
    },
  });
  assert.match(fx, /1\.2346/);
  assert.match(fx, /\+2\.88 %/);
});

test('all four product-reaction periods show changes, baseline dates and trends in backtest detail', () => {
  const changes = Object.fromEntries(
    ['daily', 'weekly', 'monthly', '3m'].map((key, index) => [
      key,
      {
        value: index === 3 ? null : index + 1,
        unit: '%',
        baseline_date: index === 3 ? null : '2026-01-01',
        target_date: '2026-01-01',
      },
    ]),
  );
  const trends = Object.fromEntries(
    ['daily', 'weekly', 'monthly', '3m'].map((key) => [
      key,
      [
        { date: '2026-01-01', value: 100 },
        { date: '2026-01-31', value: 110 },
      ],
    ]),
  );
  const html = render(BacktestResults, {
    data: {
      parameters,
      results: [
        {
          ...result,
          market_reaction: {
            changes,
            trends,
            latest: { date: '2026-01-31', value: 110 },
          },
        },
      ],
    },
  });
  for (const label of [
    'Daily／Weekly／Monthly／3M',
    'Weekly',
    'Monthly',
    '3M',
    '+1.00 %',
    '+3.00 %',
    '基準 2026-01-01',
    '比較資料不足',
    '歷史回測不引用未來行情',
  ])
    assert.ok(html.includes(label), label);
});

test('deviation order uses absolute Z-scores and keeps unavailable values last in both directions', () => {
  const rows = [
    {
      ...result,
      instrument: { ...instrument, series_id: 'missing' },
      normal: undefined,
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'negative' },
      normal: { ...normal, z_score: -3 },
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'zero' },
      normal: { ...normal, z_score: 0 },
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'flat' },
      normal: { ...normal, z_score: null },
    },
  ];
  const ids = (direction) =>
    sortResults(rows, { key: 'z_score', direction }).map(
      (r) => r.instrument.series_id,
    );
  assert.deepEqual(ids('desc'), ['negative', 'zero', 'flat', 'missing']);
  assert.deepEqual(ids('asc'), ['zero', 'negative', 'flat', 'missing']);
  assert.equal(
    rows[0].instrument.series_id,
    'missing',
    'API order must remain untouched',
  );
});

test('profit and drawdown ordering never interleave incompatible units or treat missing data as zero', () => {
  const rows = [
    {
      ...result,
      instrument: { ...instrument, series_id: 'index-low', unit: 'index' },
      net_bp: 100,
      max_drawdown_bp: 5,
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'missing' },
      status: 'insufficient_data',
      net_bp: 0,
      max_drawdown_bp: 0,
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'yield-low' },
      net_bp: -10,
      max_drawdown_bp: 4,
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'index-high', unit: 'index' },
      net_bp: 900,
      max_drawdown_bp: 10,
    },
    {
      ...result,
      instrument: { ...instrument, series_id: 'yield-high' },
      net_bp: 20,
      max_drawdown_bp: 2,
    },
  ];
  for (const [key, direction, expected] of [
    [
      'net_bp',
      'desc',
      ['yield-high', 'yield-low', 'index-high', 'index-low', 'missing'],
    ],
    [
      'net_bp',
      'asc',
      ['yield-low', 'yield-high', 'index-low', 'index-high', 'missing'],
    ],
    [
      'max_drawdown_bp',
      'asc',
      ['yield-high', 'yield-low', 'index-low', 'index-high', 'missing'],
    ],
    [
      'max_drawdown_bp',
      'desc',
      ['yield-low', 'yield-high', 'index-high', 'index-low', 'missing'],
    ],
  ]) {
    assert.deepEqual(
      sortResults(rows, { key, direction }).map((r) => r.instrument.series_id),
      expected,
    );
  }
});

test('win rate, trade count, date and text orders follow the chosen direction with stable ties', () => {
  const rows = [
    {
      ...result,
      instrument: {
        ...instrument,
        series_id: 'B',
        name: 'Bond 10',
        country: 'US',
        kind: 'yield',
      },
      win_rate: null,
      closed_count: 0,
      last_date: null,
    },
    {
      ...result,
      instrument: {
        ...instrument,
        series_id: 'A',
        name: 'Bond 2',
        country: 'DE',
        kind: 'curve',
      },
      win_rate: 0,
      closed_count: 2,
      last_date: '2026-01-02',
    },
    {
      ...result,
      instrument: {
        ...instrument,
        series_id: 'C',
        name: 'Bond 3',
        country: 'UK',
        kind: 'fx',
      },
      win_rate: 1,
      closed_count: 5,
      last_date: '2026-01-03',
    },
  ];
  for (const [key, expected] of [
    ['name', ['A', 'C', 'B']],
    ['country', ['A', 'C', 'B']],
    ['kind', ['A', 'C', 'B']],
    ['win_rate', ['A', 'C', 'B']],
    ['latest', ['A', 'C', 'B']],
    ['closed_count', ['B', 'A', 'C']],
  ])
    assert.deepEqual(
      sortResults(rows, { key, direction: 'asc' }).map(
        (r) => r.instrument.series_id,
      ),
      expected,
      key,
    );
  assert.deepEqual(
    sortResults(rows, { key: 'win_rate', direction: 'desc' }).map(
      (r) => r.instrument.series_id,
    ),
    ['C', 'A', 'B'],
  );
  const tied = rows.map((r) => ({ ...r, net_bp: 10 }));
  assert.deepEqual(
    sortResults(tied, { key: 'net_bp', direction: 'asc' }).map(
      (r) => r.instrument.series_id,
    ),
    ['A', 'C', 'B'],
  );
});
