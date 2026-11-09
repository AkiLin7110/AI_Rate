import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  BacktestCharts,
  TradeMarker,
} from '../../../src/features/backtest/backtest-charts.tsx';

const marker = (kind, direction) =>
  renderToStaticMarkup(
    createElement(
      'svg',
      null,
      createElement(TradeMarker, {
        cx: 20,
        cy: 20,
        offset: 0,
        description: '方向標記',
        event: { id: 'test', date: '2026-01-01', kind, direction },
      }),
    ),
  );
const paths = (html) =>
  [...html.matchAll(/<path[^>]*\sd="([^"]+)"/g)].map((match) => match[1]);
const coordinates = (path) => path.match(/-?\d+(?:\.\d+)?/g).map(Number);

test('long entry points upward and short entry points downward using trade direction', () => {
  const long = marker('entry', 1);
  const short = marker('entry', -1);
  const longPoints = coordinates(paths(long)[0]);
  const shortPoints = coordinates(paths(short)[0]);
  assert.ok(longPoints[1] < longPoints[3]);
  assert.ok(shortPoints[1] > shortPoints[3]);
  assert.match(long, /data-trade-side="long"/);
  assert.match(short, /data-trade-side="short"/);
});

test('additions preserve their diamond and show opposite internal direction arrows', () => {
  const long = paths(marker('add', 1));
  const short = paths(marker('add', -1));
  assert.equal(long.length, 2);
  assert.equal(short.length, 2);
  assert.equal(long[0], short[0]);
  const longArrow = coordinates(long[1]);
  const shortArrow = coordinates(short[1]);
  assert.ok(longArrow[3] < longArrow[1]);
  assert.ok(shortArrow[3] > shortArrow[1]);
});

test('legend explains both entry and add directions without creating plotted trade events', () => {
  const html = renderToStaticMarkup(
    createElement(BacktestCharts, {
      result: { instrument: { unit: 'pct' }, equity: [], trades: [] },
    }),
  );
  for (const label of ['做多進場', '做空進場', '做多加碼', '做空加碼'])
    assert.ok(html.includes(label));
  assert.match(html, /多空指存續期間曝險/);
  assert.doesNotMatch(html, /data-trade-event=/);
});
