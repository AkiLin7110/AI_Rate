import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { CountryOverview } from '../../../src/features/workspace/country-overview.tsx';
import {
  overviewCalendar,
  overviewDecision,
} from '../../../src/features/workspace/country-overview-data.ts';
import type { Workspace } from '../../../src/features/workspace/workspace-types.ts';
import type { MacroGuideSeries } from '../../../src/features/macro/regime-classifier.ts';
import type { CalendarEvent } from '../../../src/features/calendar/calendar-types.ts';

const asOf = '2026-12-12';
const decision = (country: string, date: string, extra = {}) => ({
  id: country + date,
  country,
  bank: country === 'EA' ? 'ECB' : country,
  date,
  speaker: 'Official',
  title: 'Decision',
  summary: 'Reviewed decision',
  original_excerpt: '',
  source_url: 'https://example.gov/decision',
  verified_at: asOf,
  verification_scope: 'reviewed_decision_facts',
  source_section: '',
  date_scope: '',
  ...extra,
});
const event = (
  id: string,
  country: 'US' | 'EA' | 'DE',
  date: string,
  extra = {},
): CalendarEvent => ({
  id,
  country,
  date,
  type: 'economic',
  title: id,
  detail: '',
  precision: 'day',
  status: 'published',
  dateVerification: 'verified',
  checkedAt: asOf,
  sources: [{ name: 'Source', url: 'https://example.gov/calendar' }],
  dateEvidence: 'Checked',
  ...extra,
});
const data: Pick<Workspace, 'generated_at' | 'decisions' | 'updates'> = {
  generated_at: '2026-12-12T01:00:00Z',
  decisions: [decision('US', '2026-12-09'), decision('EA', '2026-12-10')],
  updates: {
    day: '2026-12-11',
    last_run: null,
    counts: {},
    items: Array.from({ length: 8 }, (_, index) => ({
      country: index === 7 ? 'UK' : 'US',
      entity_key: `update-${index}`,
      kind: index === 6 ? 'report' : 'observation',
      label: index === 6 ? '券報刷新通知' : `update-${index}`,
      period: '2026-11',
      display: String(index),
      source_url: 'https://example.gov/data',
      change_type: 'changed',
      refreshed_at: '2026-12-11T01:00:00Z',
    })),
  },
};
const series = (
  seriesId: string,
  category: string,
  values: number[],
  extra = {},
): MacroGuideSeries => ({
  country: 'US',
  seriesId,
  category,
  label: seriesId,
  value: values.at(-1)!,
  period: '2026-11',
  unit: '% y/y',
  status: 'verified',
  sourceUrl: 'https://example.gov/statistic',
  history: values.map((value, index) => ({
    period: `2026-${String(9 + index).padStart(2, '0')}`,
    value,
    status: 'verified',
  })),
  ...extra,
});
const base = [
  series('PCE_US_CORE', 'inflation', [3.6, 3.3, 3]),
  series('US_GDP', 'growth', [0.5], { period: '2026-Q3', unit: '% q/q, real' }),
  series('US_UNEMPLOYMENT', 'employment', [4.1, 4.2, 4.3]),
  series('US_AHE', 'wages', [4, 3.9, 3.8]),
];

test('country overview keeps four sourced anchors and bounded updates without reproducing the full Macro screen', () => {
  const html = renderToStaticMarkup(
    createElement(CountryOverview, {
      country: 'US',
      data,
      series: base,
      onOpenMacro() {},
      onOpenTab() {},
    }),
  );
  assert.equal((html.match(/data-overview-category=/g) ?? []).length, 4);
  assert.ok(html.includes('% q/q, real'));
  assert.ok(html.includes('https://example.gov/statistic'));
  assert.ok(html.includes('2026-12-11') && html.includes('7 筆實際變更'));
  const start = html.indexOf('aria-label="本國刷新變更摘要"');
  const visible = html.slice(start, html.indexOf('</ul>', start));
  assert.ok(visible.includes('update-4') && !visible.includes('update-5'));
  assert.ok(
    html.includes('查看其餘 2 筆刷新變更') && html.includes('券報刷新通知'),
  );
  assert.ok(!html.includes('update-7'));
  for (const absent of [
    '經濟數據分類',
    '已核實歷史趨勢',
    '政策環境 Heatmap',
    '如何將這些指標結合起來看',
  ])
    assert.ok(!html.includes(absent), absent);
  for (const label of [
    '查看通膨完整資料',
    '查看央行決議與分析',
    '開啟完整 Calendar',
  ])
    assert.ok(html.includes(label), label);
});

test('overview uses the newest eligible local decision and the common ECB for member states', () => {
  const rows = [
    decision('US', '2026-12-09'),
    decision('US', '2026-12-10'),
    decision('US', '2026-12-11', {
      verification_scope: 'official_page_description_only',
    }),
    decision('US', '2026-12-12', { verified_at: '2026-12-13' }),
    decision('US', '2026-12-14'),
    decision('EA', '2026-12-11'),
  ];
  assert.equal(overviewDecision('US', rows, asOf)?.date, '2026-12-10');
  for (const country of ['EA', 'DE', 'FR', 'IT', 'ES'])
    assert.equal(overviewDecision(country, rows, asOf)?.country, 'EA');
  assert.equal(overviewDecision('UK', rows, asOf), undefined);
  assert.equal(overviewDecision('US', rows, 'invalid'), undefined);
  const html = renderToStaticMarkup(
    createElement(CountryOverview, {
      country: 'DE',
      data,
      series: base,
      onOpenMacro() {},
      onOpenTab() {},
    }),
  );
  assert.ok(html.includes('ECB 歐元區共通政策'));
  assert.ok(!html.includes('PCE_US_CORE'));
});

test('upcoming overview events preserve ongoing shared meetings and isolate month-only schedules', () => {
  const rows = [
    event('old', 'DE', '2026-12-10'),
    event('shared', 'EA', '2026-12-11', {
      endDate: '2026-12-13',
      appliesTo: ['DE'],
    }),
    event('monthly', 'DE', '2026-12', { precision: 'month' }),
    event('unrelated', 'US', '2026-12-14'),
    event('not-yet-checked', 'DE', '2026-12-14', { checkedAt: '2026-12-13' }),
    ...[20, 21, 22, 23, 24].map((day) =>
      event(`next-${day}`, 'DE', `2026-12-${day}`),
    ),
  ];
  const result = overviewCalendar('DE', asOf, rows);
  assert.deepEqual(
    result.days.map((row) => row.id),
    ['shared', 'next-20', 'next-21', 'next-22'],
  );
  assert.deepEqual(
    result.monthly.map((row) => row.id),
    ['monthly'],
  );
  assert.deepEqual(overviewCalendar('DE', 'invalid', rows), {
    days: [],
    monthly: [],
  });
  assert.deepEqual(overviewCalendar('DE', '2026-12-01', rows), {
    days: [],
    monthly: [],
  });
});

test('stale or absent economic inputs remain gaps instead of current summary values', () => {
  const stale = base.map((row) => ({ ...row, period: '2020-01', value: 999 }));
  for (const input of [[], stale]) {
    const html = renderToStaticMarkup(
      createElement(CountryOverview, {
        country: 'US',
        data,
        series: input,
        onOpenMacro() {},
        onOpenTab() {},
      }),
    );
    assert.equal((html.match(/data-overview-category=/g) ?? []).length, 4);
    assert.ok(html.includes('資料不足') || html.includes('尚無'));
    assert.ok(!html.includes('999%'));
  }
});

test('a current verified value remains visible when only its directional history is insufficient', () => {
  const input = base.map((row) => ({ ...row, history: [] }));
  const html = renderToStaticMarkup(
    createElement(CountryOverview, {
      country: 'US',
      data,
      series: input,
      onOpenMacro() {},
      onOpenTab() {},
    }),
  );
  assert.ok(html.includes('3%'));
  assert.ok(html.includes('短期歷史不足'));
  assert.ok(html.includes('資料不足'));
});
