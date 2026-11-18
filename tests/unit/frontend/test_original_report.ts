import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  hasReportPdf,
  splitOriginalPages,
  isNumericText,
  fetchOriginalPdf,
  OriginalReport,
} from '../../../src/features/research/original-report.tsx';

test('verified attachment availability overrides stale size and filename metadata', () => {
  assert.equal(
    hasReportPdf({
      pdf_available: false,
      pdf_size: 200,
      pdf_filename: 'stale.pdf',
    }),
    false,
  );
  assert.equal(hasReportPdf({ pdf_available: true }), true);
  assert.equal(hasReportPdf({ pdf_filename: 'legacy.pdf' }), true);
  assert.equal(hasReportPdf({ pdf_size: 200 }), true);
  assert.equal(hasReportPdf({}), false);
});

test('verified web originals show full text without PDF requests or missing-PDF controls', () => {
  const report = {
    id: 'synthetic-citi',
    original_format: 'html',
    pdf_available: true,
    pdf_filename: 'stale.pdf',
    pdf_size: 100,
    body: 'Complete synthetic Citi original text.',
    source_url:
      'https://www.citivelocity.com/cv2/smartlink/commentary/API-synthetic',
  };
  assert.equal(hasReportPdf(report), false);
  const html = renderToStaticMarkup(
    createElement(OriginalReport, {
      report,
      focused: false,
      onToggleFocus: () => {},
      onCopy: () => {},
      copied: false,
    }),
  );
  assert.ok(html.includes('Complete synthetic Citi original text.'));
  assert.ok(html.includes('網頁原文'));
  assert.ok(!html.includes('重試 PDF'));
  assert.ok(!html.includes('另開 PDF'));
  assert.ok(!html.includes('尚無可用的原版 PDF'));
});

test('page segmentation preserves text, page numbers and numeric alignment without inventing structure', () => {
  const body =
    'Before pages\r\n[Page 2]\r\nFirst paragraph\r\n\r\n[Page 7]\r\n2Y    2.0  -1\r\n10Y   2.2  +3\r\n';
  const pages = splitOriginalPages(body);
  assert.deepEqual(
    pages.map((page) => page.page),
    [null, 2, 7],
  );
  assert.equal(
    pages.map((page) => page.text).join(''),
    body.replace(/^\[Page \d+\][ \t]*\r?$/gm, ''),
  );
  assert.ok(isNumericText(pages[2].text));
  assert.equal(
    isNumericText('A sentence with 2.0% inflation.\nAnother sentence.'),
    false,
  );
  assert.deepEqual(splitOriginalPages('No page markers\nKeep this line'), [
    { page: null, text: 'No page markers\nKeep this line' },
  ]);
});

test('PDF requests preserve cancellation and reject HTTP errors, HTML and truncated documents', async () => {
  const controller = new AbortController();
  const url = 'http://localhost/api/reports/example/pdf';
  const valid = '%PDF-1.7\nsynthetic fixture\nstartxref\n12\n%%EOF';
  const blob = await fetchOriginalPdf(
    url,
    controller.signal,
    async (input, init) => {
      assert.equal(input, url);
      assert.equal(init?.signal, controller.signal);
      return new Response(valid, {
        headers: { 'Content-Type': 'application/pdf; charset=binary' },
      });
    },
  );
  assert.equal(await blob.text(), valid);
  await assert.rejects(
    fetchOriginalPdf(
      url,
      controller.signal,
      async () =>
        new Response(JSON.stringify({ error: 'Original unavailable' }), {
          status: 404,
        }),
    ),
    /Original unavailable/,
  );
  await assert.rejects(
    fetchOriginalPdf(
      url,
      controller.signal,
      async () =>
        new Response('<html>Login</html>', {
          headers: { 'Content-Type': 'text/html' },
        }),
    ),
    /未回傳 PDF/,
  );
  await assert.rejects(
    fetchOriginalPdf(
      url,
      controller.signal,
      async () =>
        new Response('%PDF-1.7\ntruncated', {
          headers: { 'Content-Type': 'application/pdf' },
        }),
    ),
    /不完整或格式損壞/,
  );
  controller.abort();
  await assert.rejects(
    fetchOriginalPdf(url, controller.signal, async (_, init) => {
      init?.signal?.throwIfAborted();
      return new Response(valid);
    }),
    { name: 'AbortError' },
  );
});
