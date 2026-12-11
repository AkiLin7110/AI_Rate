import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  classifyCurrentRegime,
  seriesTrend,
  periodMonth,
  taipeiSnapshotDate,
} from '../../../src/features/macro/regime-classifier.ts';

const asOf = '2026-10-11T01:00:00Z';
const row = (id, category, values, options = {}) => ({
  country: 'US',
  seriesId: id,
  category,
  label: id,
  value: values.at(-1),
  unit: '% y/y',
  period: '2026-09',
  status: 'verified',
  sourceUrl: 'https://example.com/official',
  history: values.map((value, i) => ({
    period: `2026-${String(7 + i).padStart(2, '0')}`,
    value,
    status: 'verified',
  })),
  ...options,
});
const quarterly = (id, category, values, options = {}) =>
  row(id, category, values, {
    period: '2026-Q3',
    unit: '% q/q, real',
    history: values.map((value, i) => ({
      period: `2026-Q${i + 1}`,
      value,
      status: 'verified',
    })),
    ...options,
  });
const base = (prices = [3.6, 3.3, 3], growth = [0.5, 0.5, 0.5]) => [
  row('PCE_US_CORE', 'inflation', prices),
  row('PCE_US_ALL', 'inflation', prices),
  quarterly('US_GDP', 'growth', growth),
  row('US_UNEMPLOYMENT', 'employment', [4.1, 4.1, 4.1]),
  quarterly('ECI_US', 'wages', [3.8, 3.6, 3.4], { unit: '% y/y' }),
  row('ISM_SERVICES', 'surveys', [53, 53, 53], { unit: 'index' }),
];
const classify = (series, code = 'US', date = asOf) =>
  classifyCurrentRegime(code, series, date);

test('empty, null-only, NaN and unverified inputs have no classification', () => {
  for (const data of [
    [],
    [row('PCE_US_CORE', 'inflation', [null])],
    [row('US_GDP', 'growth', [NaN])],
    base().map((s) => ({ ...s, status: 'unverified' })),
  ])
    assert.equal(classify(data), null);
});
test('missing inflation or GDP cannot be soft landing', () => {
  for (const category of ['inflation', 'growth'])
    assert.equal(
      classify(base().filter((s) => s.category !== category)).id,
      'insufficient',
    );
});
test('PPI, RPI and CPIH cannot stand in for consumer inflation anchor', () => {
  const bad = ['PPI_US', 'RPI_UK', 'CPIH_UK'].map((id) =>
    row(id, 'inflation', [1, 1, 1]),
  );
  assert.equal(
    classify([...base().filter((s) => s.category !== 'inflation'), ...bad]).id,
    'insufficient',
  );
});
test('falling core with resilient GDP is provisional disinflation', () => {
  const result = classify(base());
  assert.equal(result.id, 'disinflation');
  assert.match(result.name, /暫定/);
  assert.equal(result.confidence, '高');
});
test('rising prices and resilient GDP is reflation', () =>
  assert.equal(classify(base([3, 3.3, 3.6])).id, 'reflation'));
test('weak GDP with high prices indicates stagflation risk, not proven supply shock', () => {
  const result = classify(base([3, 3.3, 3.6], [0.1, -0.1, -0.2]));
  assert.equal(result.id, 'stagflation');
  assert.doesNotMatch(result.name, /供給型/);
});
test('weak GDP with low prices indicates demand slowdown', () =>
  assert.equal(classify(base([2.2, 2.2, 2.2], [0, 0, 0])).id, 'slowdown'));
test('near target, steady prices and positive GDP is provisional soft landing', () =>
  assert.equal(classify(base([2.3, 2.3, 2.3])).id, 'soft-landing'));
test('high steady core remains mixed instead of assumed No landing', () =>
  assert.equal(classify(base([3, 3, 3])).id, 'mixed'));
test('CPI and PCE are not averaged; PCE gets priority', () => {
  const result = classify([
    ...base(),
    row('CPI_US_CORE', 'inflation', [99, 99, 99]),
  ]);
  assert.equal(result.evidence[0].value, '3%');
  assert.equal(result.id, 'disinflation');
});
test('headline rebound with flat core stays mixed', () => {
  const data = base([2.4, 2.4, 2.4]);
  data[1] = row('PCE_US_ALL', 'inflation', [2.5, 3, 3.5]);
  const result = classify(data);
  assert.equal(result.id, 'mixed');
  assert.ok(result.limitations.some((s) => s.includes('整體通膨上行')));
});
test('high PPI does not alter a valid regime', () =>
  assert.equal(
    classify([...base(), row('PPI_US', 'inflation', [1, 99, 199])]).id,
    'disinflation',
  ));
test('SAAR is converted to quarter-on-quarter before GDP classification', () => {
  const data = base([3, 3.3, 3.6]);
  data[2] = quarterly('US_GDP', 'growth', [1, 1, 1], {
    unit: '% q/q, SAAR, real',
  });
  assert.equal(classify(data).id, 'mixed');
  data[2].value = 2.2;
  assert.equal(classify(data).id, 'reflation');
});
test('quarterly GDP zero is weak, monthly GDP uses its own threshold', () => {
  const data = base([3, 3.3, 3.6]);
  data[2] = row('US_GDP_MONTHLY', 'growth', [0.1, 0.2, 0.3], {
    unit: '% m/m, real',
  });
  assert.equal(classify(data).id, 'reflation');
});
test('YTD inflation is background only, not current momentum', () => {
  const data = base().filter((s) => s.category !== 'inflation');
  data.push(
    row('MACRO_US_INFLATION_HEADLINE', 'inflation', [2, 3, 4], {
      period: '2026 YTD',
      cutoffPeriod: '2026-08',
    }),
  );
  const result = classify(data);
  assert.equal(result.id, 'mixed');
  assert.equal(result.confidence, '低');
  assert.match(result.evidence[0].reading, /不推算/);
});
test('YTD fallback cannot override missing growth', () =>
  assert.equal(
    classify([
      row('MACRO_US_INFLATION_HEADLINE', 'inflation', [2, 3, 4], {
        period: '2026 YTD',
      }),
    ]).id,
    'insufficient',
  ));
test('real GDP takes priority over YTD annual headline', () =>
  assert.equal(
    classify([
      ...base(),
      row('MACRO_US_GROWTH_HEADLINE', 'growth', [-3, -2, -1], {
        period: '2026 YTD',
      }),
    ]).id,
    'disinflation',
  ));
test('actual ECI takes priority over annual YTD wage proxy', () => {
  const result = classify([
    ...base(),
    row('MACRO_US_WAGES_HEADLINE', 'wages', [1, 2, 99], { period: '2026 YTD' }),
  ]);
  assert.equal(result.evidence[3].indicator, 'ECI_US');
});
test('missing wages or labor lowers confidence', () => {
  for (const category of ['wages', 'employment'])
    assert.notEqual(
      classify(base().filter((s) => s.category !== category)).confidence,
      '高',
    );
});
test('two negative real high-frequency demand signals block soft landing', () => {
  const data = [
    ...base([2.3, 2.3, 2.3]),
    row('US_INDUSTRIAL_PRODUCTION', 'growth', [-1, -1, -1]),
    row('US_RETAIL_SALES', 'growth', [-1, -1, -1], { unit: '% m/m, volume' }),
  ];
  assert.equal(classify(data).id, 'mixed');
});
test('nominal retail is identified as a limitation', () => {
  const result = classify([
    ...base(),
    row('US_RETAIL_SALES', 'growth', [1, 1, 1], {
      unit: '% m/m, current-dollar, SA',
    }),
  ]);
  assert.ok(result.limitations.some((s) => s.includes('名目')));
});
test('inflation expectations are not confused with activity PMI', () => {
  const result = classify([
    ...base(),
    row('UMICH_1Y_INFL', 'surveys', [4, 4, 4.6]),
  ]);
  assert.equal(result.id, 'disinflation');
  assert.equal(result.confidence, '中等');
  assert.match(result.evidence[4].reading, /1\/1.*預期上行/);
});
test('ifo compares its own trend rather than a PMI threshold of 50', () => {
  const data = base().filter((s) => s.category !== 'surveys');
  data.push(
    row('IFO_GERMANY_BUSINESS', 'surveys', [87, 89, 90], { unit: 'index' }),
  );
  assert.match(classify(data).evidence[4].reading, /0\/1.*偏弱/);
});
test('weak CBI balances confirm activity weakness without treating them as inflation', () => {
  const data = base().filter((s) => s.category !== 'surveys');
  data.push(
    row('CBI_UK_INDUSTRIAL_ORDERS', 'surveys', [-20, -15, -10], {
      unit: 'balance',
    }),
    row('CBI_UK_OUTPUT_EXPECTATIONS', 'surveys', [-10, -8, -6], {
      unit: 'balance',
    }),
  );
  assert.equal(classify(data).id, 'mixed');
});
test('stale principal data stops classification even if refreshed today', () => {
  const data = base().filter((s) => s.seriesId !== 'PCE_US_ALL');
  data[0] = row('PCE_US_CORE', 'inflation', [3.6, 3.3, 3], {
    period: '2025-09',
  });
  assert.equal(classify(data).id, 'insufficient');
});
test('monthly freshness boundary is four months, quarterly is six', () => {
  assert.notEqual(classify(base(), 'US', '2027-01-11').id, 'insufficient');
  assert.equal(classify(base(), 'US', '2027-02-11').id, 'insufficient');
  const data = base();
  data[2].period = '2026-Q1';
  assert.notEqual(classify(data, 'US', '2026-09-11').id, 'insufficient');
  assert.equal(classify(data).id, 'insufficient');
});
test('future principal observations cannot classify the current regime', () => {
  const data = base();
  data[2].period = '2027-Q1';
  assert.equal(classify(data).id, 'insufficient');
});
test('null gaps or skipped periods do not create a trend across missing data', () => {
  assert.equal(
    seriesTrend(row('PCE_US_CORE', 'inflation', [3.5, null, 3])).direction,
    'unknown',
  );
  const s = row('PCE_US_CORE', 'inflation', [3.5, 3.2, 3]);
  s.history[1].period = '2026-06';
  assert.equal(seriesTrend(s).direction, 'unknown');
});
test('single observation cannot imply a flat trend', () =>
  assert.equal(
    seriesTrend(row('PCE_US_CORE', 'inflation', [3])).direction,
    'unknown',
  ));
test('two observations label the actual comparison length', () =>
  assert.match(
    seriesTrend(
      row('PCE_US_CORE', 'inflation', [3.5, 3], { period: '2026-08' }),
    ).description,
    /2期比較/,
  ));
test('unsorted monthly history is sorted before comparison', () => {
  const s = row('PCE_US_CORE', 'inflation', [3.5, 3.2, 3]);
  s.history.reverse();
  assert.equal(seriesTrend(s).direction, 'down');
});
test('history later than current observation is excluded', () => {
  const s = row('PCE_US_CORE', 'inflation', [3.5, 3.2, 3]);
  s.history.push({ period: '2026-10', value: 99 });
  assert.equal(seriesTrend(s).direction, 'down');
});
test('unverified history cannot confirm a trend', () => {
  const s = row('PCE_US_CORE', 'inflation', [3.5, 3.2, 3]);
  s.history[1].status = 'unverified';
  assert.equal(seriesTrend(s).direction, 'unknown');
});
test('floating point threshold exactly 0.1 pp is flat', () =>
  assert.equal(
    seriesTrend(row('US_UNEMPLOYMENT', 'employment', [4.1, 4.1, 4.2]), 0.1)
      .direction,
    'flat',
  ));
test('mixed countries cannot bleed into the selected country', () => {
  assert.equal(classify(base(), 'UK'), null);
  assert.equal(
    classify([
      ...base(),
      row('PCE_US_CORE', 'inflation', [99, 99, 99], { country: 'UK' }),
    ]).id,
    'disinflation',
  );
});
test('period parsing handles monthly, quarterly, LFS ranges and invalid periods', () => {
  assert.equal(periodMonth('2026Q3'), periodMonth('2026-Q3'));
  assert.equal(periodMonth('2026-05/07'), periodMonth('2026-07'));
  for (const period of ['2026 YTD', '2025', '', '2026-00', '2026-13', 'bad'])
    assert.equal(periodMonth(period), null);
});
test('UK and EA use their own core index', () => {
  for (const [code, coreId, headlineId] of [
    ['UK', 'CPI_UK_CORE', 'CPI_UK'],
    ['EA', 'HICP_EA_CORE', 'HICP_EA_ALL'],
  ]) {
    const data = base().map((s) => ({
      ...s,
      country: code,
      seriesId:
        s.category === 'growth'
          ? `${code}_GDP`
          : s.category === 'employment'
            ? `${code}_UNEMPLOYMENT`
            : s.seriesId,
    }));
    data[0].seriesId = coreId;
    data[1].seriesId = headlineId;
    assert.equal(classify(data, code).evidence[0].sourceUrl, data[0].sourceUrl);
    assert.equal(classify(data, code).evidence[0].value, '3%');
    data[0].value = 3.7;
    assert.equal(classify(data, code).evidence[0].value, '3.7%');
  }
});
test('source and actual statistic period remain visible', () => {
  const result = classify(base());
  assert.equal(result.evidence[0].sourceUrl, 'https://example.com/official');
  assert.match(result.evidence[0].period, /2026-09/);
  assert.equal(result.evidence.length, 5);
});
test('snapshot date uses Taipei and rejects malformed dates', () => {
  assert.equal(taipeiSnapshotDate('2026-10-10T18:00:00Z'), '2026-10-11');
  assert.equal(taipeiSnapshotDate('bad'), undefined);
});
test('unknown snapshot date cannot imply high confidence', () => {
  assert.equal(classifyCurrentRegime('US', base()).confidence, '低');
  assert.equal(classifyCurrentRegime('US', base(), 'bad').confidence, '低');
});
test('invalid principal observation period blocks classification', () => {
  for (const index of [0, 2]) {
    const data = base();
    data[index].period = 'bad';
    assert.equal(
      classify(data.filter((s) => s.seriesId !== 'PCE_US_ALL')).id,
      'insufficient',
    );
  }
});
test('stale or future peripheral activity cannot override current GDP', () => {
  for (const period of ['2025-09', '2027-03']) {
    const data = [
      ...base(),
      row('US_INDUSTRIAL_PRODUCTION', 'growth', [-1, -1, -1], { period }),
      row('US_RETAIL_SALES', 'growth', [-1, -1, -1], { period }),
      row('CBI_UK_INDUSTRIAL_ORDERS', 'surveys', [-20, -15, -10], {
        period,
        unit: 'balance',
      }),
      row('CBI_UK_OUTPUT_EXPECTATIONS', 'surveys', [-10, -8, -6], {
        period,
        unit: 'balance',
      }),
    ];
    assert.equal(classify(data).id, 'disinflation');
  }
});

// Optional integration verification against the live workspace projection (no network in unit tests).
if (process.env.MACRO_WORKSPACE_FIXTURE) {
  const fixture = JSON.parse(
    readFileSync(process.env.MACRO_WORKSPACE_FIXTURE, 'utf8'),
  );
  for (const country of fixture.countries)
    test(`workspace integration: ${country}`, () => {
      const input = fixture.series
        .filter((s) => s.country === country)
        .map((s) => ({
          country,
          category: s.category,
          seriesId: s.series_id,
          label: s.label,
          value: s.latest.value,
          unit: s.latest.unit,
          period: s.latest.period,
          sourceUrl: s.latest.source_url,
          cutoffPeriod: s.latest.calculation?.cutoff_period,
          status: s.latest.status,
          history: s.history,
        }));
      const result = classifyCurrentRegime(
        country,
        input,
        fixture.generated_at,
      );
      assert.ok(result);
      assert.equal(result.evidence.length, 5);
      assert.ok(
        result.evidence.every(
          (e) => !/NaN|undefined/.test(e.value + e.period + e.reading),
        ),
      );
      if (
        ['DE', 'FR', 'IT', 'ES'].includes(country) &&
        !input.some(
          (s) => s.category === 'inflation' && !s.seriesId.startsWith('MACRO_'),
        )
      )
        assert.equal(result.confidence, '低');
      console.log(`${country}: ${result.name} / ${result.confidence}`);
    });
}
