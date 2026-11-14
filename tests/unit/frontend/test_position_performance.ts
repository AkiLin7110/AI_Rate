import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  PositionPerformance,
  rankPositions,
  type PositionContributor,
} from '../../../src/features/trading/position-performance.tsx';

const rows: PositionContributor[] = [30, null, -50, 0].map((v, i) => ({
  position_id: String(i),
  ticker: `Product ${i}`,
  book: 'Test',
  external_position_id: `EXT-${i}`,
  direction: i % 2 ? -1 : 1,
  status: 'active',
  group_name: null,
  values: { day: v, week: v, month: v, year: v },
}));
test('ranking puts gains or losses first while missing stays last and real zero stays numeric', () => {
  assert.deepEqual(
    rankPositions(rows, 'week').map((r) => r.position_id),
    ['0', '3', '2', '1'],
  );
  assert.deepEqual(
    rankPositions(rows, 'week', true).map((r) => r.position_id),
    ['2', '3', '0', '1'],
  );
  assert.deepEqual(
    rows.map((r) => r.position_id),
    ['0', '1', '2', '3'],
  );
});
test('performance identifies winning and losing positions and explains one observed day', () => {
  const html = renderToStaticMarkup(
    createElement(PositionPerformance, {
      amount: {
        currency: 'GBP',
        contributors: rows,
        cumulative: [
          {
            date: '2026-11-13',
            value: -20,
            daily_pnl: -20,
            observed: 3,
            available: 3,
            total: 4,
          },
        ],
      },
      period: 'week',
      onPeriod: () => {},
    }),
  );
  assert.match(html, /Product 0/);
  assert.match(html, /Product 2/);
  assert.match(html, /text-emerald-700/);
  assert.match(html, /text-red-700/);
  assert.match(html, /0\.00/);
  assert.match(html, /未估值/);
  assert.match(html, /目前僅一個有效資料日/);
  assert.match(html, /2026-11-13/);
});
