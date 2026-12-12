import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { wageBargainingMarkets } from '../../../src/features/macro/wage-bargaining-data.ts';
import { WageBargainingPanel } from '../../../src/features/macro/wage-bargaining-panel.tsx';

test('seven markets expose their own sourced bargaining cycles and actionable comparisons', () => {
  assert.deepEqual(Object.keys(wageBargainingMarkets), [
    'US',
    'UK',
    'EA',
    'DE',
    'FR',
    'IT',
    'ES',
  ]);
  for (const [country, market] of Object.entries(wageBargainingMarkets)) {
    const html = renderToStaticMarkup(
      createElement(WageBargainingPanel, { country, onCountry: () => {} }),
    );
    assert.ok(html.includes(market.system));
    assert.ok(html.includes(market.cycle));
    assert.ok(html.includes('2026-12-12'));
    assert.equal(
      (html.match(/aria-label="查看[^"]+調薪協商"/g) || []).length,
      7,
    );
    for (const row of market.schedule) {
      assert.ok(html.includes(row.title));
      assert.ok(html.includes(row.when));
      assert.ok(row.source.url.startsWith('https://'));
      assert.ok(market.sources.some((source) => source.url === row.source.url));
    }
  }
});

test('expiry and statistical releases are distinct from negotiations and pay implementation', () => {
  assert.ok(
    wageBargainingMarkets.DE.schedule.every(
      (row) => row.kind === '協約到期' && row.status === '已公布',
    ),
  );
  assert.deepEqual(
    wageBargainingMarkets.DE.schedule.map((row) => row.when),
    [
      '2026-12',
      '2027-01',
      '2027-02',
      '2027-03',
      '2027-04',
      '2027-05',
      '2027-06',
      '2027-09',
    ],
  );
  const it = wageBargainingMarkets.IT.schedule.find(
    (row) => row.when === '2027-01-28',
  );
  assert.equal(it?.kind, '統計發布');
  const ea = wageBargainingMarkets.EA.schedule[0];
  assert.equal(ea.kind, '統計發布');
  assert.equal(ea.status, '日期待核實');
  assert.match(ea.detail, /未核實確切發布日與完成狀態/);
});

test('country-specific exceptions do not imply annual guaranteed raises or fabricated dates', () => {
  assert.match(wageBargainingMarkets.UK.cycle, /不保證年度加薪/);
  assert.match(
    wageBargainingMarkets.UK.schedule[0].detail,
    /未列固定報告截止日/,
  );
  assert.match(wageBargainingMarkets.FR.cycle, /無週期協議時原則每年/);
  assert.match(wageBargainingMarkets.FR.cycle, /最長 4 年/);
  assert.match(wageBargainingMarkets.US.system, /沒有全國統一調薪月份/);
  assert.match(
    wageBargainingMarkets.ES.schedule[1].detail,
    /不能保證每年 1 月 1 日實際公布/,
  );
});
