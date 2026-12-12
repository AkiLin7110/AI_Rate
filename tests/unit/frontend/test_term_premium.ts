import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { TermPremiumView } from '../../../src/features/desk/term-premium.tsx';
import {
  summarizePremium,
  maturities,
} from '../../../src/features/desk/term-premium-model.ts';

function row(date: string, premium: number, expected = 4) {
  return {
    date,
    premium: maturities.map((n) => n * premium),
    expected: maturities.map(() => expected),
    fitted: maturities.map((n) => expected + n * premium),
  };
}

test('tenor selection converts percentages to bp once and adds contributions', () => {
  const rows = [row('2026-12-03', 0.02), row('2026-12-10', -0.01, 4.1)];
  const { curve, selected, points } = summarizePremium(rows, 1, 5);
  assert.equal(curve.length, 10);
  assert.equal(selected.premium, -5);
  assert.equal(points[0].premium, 10);
  assert.equal(curve[9].premium, -10);
  assert.deepEqual(selected.changes[1].delta, {
    date: '2026-12-03',
    premium: -15,
    expected: 10,
    fitted: -5,
  });
  assert.equal(selected.rank, null);
});

test('calendar reference marks clamp to month-end and never look forward or bridge long gaps', () => {
  const rows = [
    '2023-12-29',
    '2024-02-29',
    '2024-03-01',
    '2024-03-28',
    '2024-03-31',
  ].map((day) => row(day, 0));
  const deltas = summarizePremium(rows, 1, 10).selected.changes;
  assert.deepEqual(
    deltas.map((x) => x.delta?.date),
    ['2024-03-28', undefined, '2024-02-29', '2023-12-29', '2023-12-29'],
  );
  assert.equal(deltas[2].delta?.premium, 0);
});

test('lookback excludes latest mark, handles ties and filters dates before ranking', () => {
  const history = Array.from({ length: 20 }, (_, i) =>
    row('2026-11-' + String(i + 1).padStart(2, '0'), i < 10 ? -0.01 : 0),
  );
  const rows = [row('2026-01-01', 1), ...history, row('2026-12-10', 0)];
  const short = summarizePremium(rows, 0.25, 10);
  assert.equal(short.selected.rank, 75);
  assert.equal(short.points.length, 21);
  assert.equal(summarizePremium(rows, 1, 10).selected.rank, 1500 / 21);
  assert.equal(summarizePremium(history, 1, 10).selected.rank, null);
});

test('the default 10Y view identifies the ACM model, source, change table and date', () => {
  const data = { asOf: '2026-12-10', rows: [row('2026-12-10', -0.01)] };
  const markup = renderToStaticMarkup(createElement(TermPremiumView, { data }));
  assert.match(markup, /10Y 殖利率分解/);
  assert.match(markup, /-10.00 bp/);
  assert.match(markup, /ACM 模型/);
  assert.match(markup, /ACMTermPremium.xls/);
  assert.match(markup, /2026-12-10/);
  assert.match(markup, /aria-label="殖利率變動分解"/);
  assert.doesNotMatch(markup, /NaN|Infinity/);
  assert.match(
    renderToStaticMarkup(
      createElement(TermPremiumView, { data: { ...data, rows: [] } }),
    ),
    /尚無/,
  );
});
