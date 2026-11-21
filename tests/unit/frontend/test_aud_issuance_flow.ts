import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  AudIssuanceFlow,
  signalLabel,
} from '../../../src/features/fx-liquidity/aud-issuance-flow.tsx';
import { audIssuanceFlow } from '../../../src/features/fx-liquidity/fx-liquidity-research.ts';
import { FxLiquidityView } from '../../../src/features/fx-liquidity/fx-liquidity-page.tsx';

test('4.2 tab quotes the report verbatim with page and R7–R9 references', () => {
  const html = renderToStaticMarkup(
    createElement(AudIssuanceFlow, { api: '/api' }),
  );
  assert.match(html, /4\.2 Offshore USD Funding 與 Kangaroo 相反 flow/);
  for (const paragraph of audIssuanceFlow.paragraphs) {
    assert.ok(html.includes(paragraph), paragraph.slice(0, 20));
  }
  assert.match(html, /［p\.6］/);
  assert.match(html, /R7 RBA｜The Road to Australian Dollar Funding/);
  assert.match(html, /Kangaroo 代理/);
  assert.match(html, /尚無資料/);
  assert.match(html, /更新 BIS 與 Bloomberg 資料/);
});

test('signal follows the z threshold in both directions', () => {
  assert.equal(signalLabel(null, 1), '樣本不足');
  assert.equal(signalLabel(1.2, 1), '做多 basis');
  assert.equal(signalLabel(-1, 1), '做空 basis');
  assert.equal(signalLabel(0.4, 1), '不進場');
});

test('FX liquidity page lists the AUD issuance flow tab', () => {
  const html = renderToStaticMarkup(
    createElement(FxLiquidityView, { api: '/api' }),
  );
  assert.match(html, /AUD 發債 Flow 回測/);
});
