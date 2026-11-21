import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  AudKangarooCalendar,
  reasonSummary,
} from '../../../src/features/fx-liquidity/aud-kangaroo-calendar.tsx';
import { FxLiquidityView } from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';

test('calendar tab states the desk rule, NIM import and control group', () => {
  const html = renderToStaticMarkup(
    createElement(AudKangarooCalendar, { api: '/api' }),
  );
  assert.match(html, /A\$1\.5B 以上 Kangaroo 定價/);
  assert.match(html, /Buy\/Sell\s*1W vs\. Sell\/Buy 1M/);
  assert.match(html, /±0\.2σ/);
  assert.match(html, /不是研究報告原文/);
  assert.match(html, /aria-label="上傳 Kangaroo 交易 CSV"/);
  assert.match(html, /IS_KANGAROO = Y/);
  assert.match(html, /從 Bloomberg 擷取 Kangaroo 交易/);
  assert.match(html, /含之後的增發（tap）/);
  assert.match(html, /Bloomberg（IS_KANGAROO）/);
  assert.match(html, /1W 隱含利率 − AONIA 1W OIS/);
});

test('exit reasons are summarised in order with counts', () => {
  assert.equal(reasonSummary({}), '—');
  assert.equal(
    reasonSummary({ 'Z 收斂': 3, '1W 到期前平倉': 1 }),
    'Z 收斂 3、1W 到期前平倉 1',
  );
});

test('FX liquidity page lists the Kangaroo calendar tab', () => {
  const html = renderToStaticMarkup(
    createElement(FxLiquidityView, { api: '/api' }),
  );
  assert.match(html, /Kangaroo 事件 Calendar/);
});
