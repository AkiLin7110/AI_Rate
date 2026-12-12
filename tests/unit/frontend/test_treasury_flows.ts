import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  cumulativeFlow,
  TreasuryFlowsView,
} from '../../../src/features/desk/treasury-flows.tsx';

const months = ['2025-11', '2025-12', '2026-01'];
const resident = {
  code: '99996',
  name: '全部境外投資人',
  history: [-1800, 0, 1200].map((net) => ({
    net,
    holding: 7000000,
    valuation: -5000,
  })),
};
test('TIC rolls across December, distinguishes zero and refuses series with gaps', () => {
  assert.equal(cumulativeFlow(months, resident, 3), -600);
  assert.equal(cumulativeFlow(months, resident, 12), null);
  assert.equal(
    cumulativeFlow(['2025-10', ...months.slice(1)], resident, 3),
    null,
  );
  assert.equal(
    cumulativeFlow(
      months,
      { ...resident, history: [null, ...resident.history.slice(1)] },
      3,
    ),
    null,
  );
});
test('TIC presents net sales and valuations separately in USD billions', () => {
  const html = renderToStaticMarkup(
    createElement(TreasuryFlowsView, {
      data: { months, asOf: '2026-01-31', residents: [resident] },
    }),
  );
  for (const label of [
    '+1.200',
    '-0.600',
    '-5.000',
    '7,000.000',
    '十億美元',
    '境外投資人資金流',
    '—',
  ])
    assert.ok(html.includes(label), label);
});
