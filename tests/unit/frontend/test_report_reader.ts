import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  cleanReportTitle,
  readerWidthBounds,
  reportSource,
  ReportHeading,
  ReportSummary,
} from '../../../src/features/research/report-reader.tsx';

test('reader titles remove only the trailing new-tab annotation without mutating reports', () => {
  const report = {
    title: 'CPI (opens in a new tab) outlook (opens in a new tab)',
  };
  assert.equal(
    cleanReportTitle(report.title),
    'CPI (opens in a new tab) outlook',
  );
  assert.equal(
    report.title,
    'CPI (opens in a new tab) outlook (opens in a new tab)',
  );
  assert.equal(cleanReportTitle('原文 (OPENS IN A NEW TAB) '), '原文');
  assert.equal(cleanReportTitle('一般標題'), '一般標題');
});

test('splitter limits preserve both minimum reading widths across desktop containers', () => {
  for (const width of [960, 1000, 1200, 1440, 1920]) {
    const { min, max } = readerWidthBounds(width);
    assert.ok(min >= 32 && max <= 50 && min <= max);
    assert.ok(((width - 12) * min) / 100 >= 360 - 0.001);
    assert.ok((width - 12) * (1 - max / 100) >= 480 - 0.001);
  }
});

test('source labels and sync keys preserve broker routing and unknown-source fallback', () => {
  assert.deepEqual(
    reportSource({ source_url: 'https://live.barcap.com/report' }),
    { key: 'barclays', label: 'Barclays Live' },
  );
  assert.equal(reportSource({ source_name: 'J.P. Morgan' }).key, 'jpm');
  assert.deepEqual(reportSource({ source_name: 'Desk' }), {
    key: 'all',
    label: 'Desk',
  });
});

test('missing originals have no active download or external link; summaries retain evidence and empty states', () => {
  const html = renderToStaticMarkup(
    createElement(ReportHeading, {
      report: {
        id: 'missing',
        title: 'Missing original',
        pdf_filename: 'missing.pdf',
        pdf_size: 0,
      },
      syncing: false,
      downloading: false,
      onSync() {},
      onDownloadLocal() {},
      onDelete() {},
      onShowAll() {},
    }),
  );
  assert.match(html, /disabled[^>]*>PDF 尚未取得/);
  assert.doesNotMatch(html, /href=/);
  const summary = renderToStaticMarkup(
    createElement(ReportSummary, {
      conclusion: null,
      arguments: ['數值 2.0%'],
      strategy: null,
      evidence: 'Original quotation',
      tables: null,
    }),
  );
  assert.match(summary, /原文未提及/);
  assert.match(summary, /無策略建議/);
  assert.match(summary, /數值 2.0%/);
  assert.match(summary, /Original quotation/);
});
