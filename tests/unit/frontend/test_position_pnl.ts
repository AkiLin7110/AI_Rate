import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ContributionBars } from '../../../src/features/trading/position-pnl-panel.tsx';
import { pnlMoney } from '../../../src/features/trading/position-pnl-types.ts';

test('P&L displays missing observations differently from real zero and signed amounts', () => {
  assert.equal(pnlMoney(null), '尚未登錄');
  assert.equal(pnlMoney(undefined), '尚未登錄');
  assert.equal(pnlMoney(0), '0.00');
  assert.equal(pnlMoney(-12.5), '-12.50');
  assert.equal(pnlMoney(1200), '+1,200.00');
});

test('P&L composition separates positive and negative contributions around zero', () => {
  const html = renderToStaticMarkup(
    createElement(ContributionBars, {
      rows: [
        { label: 'Gain', value: 100 },
        { label: 'Cost', value: -100 },
        { label: 'Missing', value: null },
        { label: 'Zero', value: 0 },
      ],
    }),
  );
  assert.match(html, /width:50%;left:0%/);
  assert.match(html, /width:50%;left:50%/);
  assert.match(html, /-100.00/);
  assert.match(html, /尚未登錄/);
  assert.match(html, /0.00/);
});
