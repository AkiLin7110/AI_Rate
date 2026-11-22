import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  AudKangarooCalendar,
  reasonSummary,
} from '../../../src/features/fx-liquidity/aud-kangaroo-calendar.tsx';
import { FxLiquidityView } from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';

test('calendar tab states the replicated FX Swap_AUD rules and the sign caveat', () => {
  const html = renderToStaticMarkup(
    createElement(AudKangarooCalendar, { api: '/api' }),
  );
  assert.match(html, /複製 FX Swap_AUD 策略一/);
  assert.match(html, /\(\(F\/S\) × \(1 \+ SOFR 隔夜 × d\/360\) − 1\) × 365\/d/);
  assert.match(html, /最近 20 列（含當日）/);
  assert.match(html, /Z ≤ −1\.5 做 LONG、Z ≥ \+1\.5 做 SHORT/);
  assert.match(html, /7\/365/);
  assert.match(html, /55\s*筆交易的日期、方向、出場原因與損益/);
  assert.match(html, /應使用 S\/F/);
  assert.match(html, /原版回測本身不含此條件/);
  assert.match(html, /不是研究報告原文/);
  assert.match(html, /value="0\.8"/);
  assert.match(html, /雙向（原版）/);
  assert.match(html, /還原原版參數/);
  assert.match(html, /IS_KANGAROO = Y/);
  assert.match(html, /aria-label="上傳 Kangaroo 交易 CSV"/);
});

test('exit reasons are summarised in order with counts', () => {
  assert.equal(reasonSummary({}), '—');
  assert.equal(
    reasonSummary({ REVERT: 28, TIME: 26, STOP: 1 }),
    'REVERT 28、TIME 26、STOP 1',
  );
});

test('FX liquidity page lists the Kangaroo calendar tab', () => {
  const html = renderToStaticMarkup(
    createElement(FxLiquidityView, { api: '/api' }),
  );
  assert.match(html, /Kangaroo 事件 Calendar/);
});
