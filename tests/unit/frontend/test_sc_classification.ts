import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  isScReport,
  matchesReportAsset,
} from '../../../src/features/research/report-classification.ts';
import { reportSource } from '../../../src/features/research/report-reader.tsx';

test('SC provenance uses publisher identity rather than body mentions', () => {
  for (const r of [
    { source_name: 'Standard Chartered' },
    { source_name: '渣打' },
    { id: 'download-sc-test' },
    {
      source_url:
        'https://research.sc.com/research/api/application/static/reports/1',
    },
  ]) {
    assert.equal(isScReport(r), true);
    assert.deepEqual(reportSource(r), {
      key: 'sc',
      label: 'Standard Chartered',
    });
  }
  assert.equal(
    isScReport({
      source_name: 'Citi',
      body: 'Standard Chartered forecasts...',
    }),
    false,
  );
  assert.equal(
    isScReport({ source_url: 'https://research.sc.com.evil.test/' }),
    false,
  );
});

test('SC cross-listed reports appear in FX and Rate while retaining one original', () => {
  const r = {
    id: 'download-sc-test',
    asset_class: 'multi_asset',
    source_asset_classes: [
      { id: 'fx', label: 'FX' },
      { id: 'rates', label: 'Rate' },
    ],
  };
  assert.equal(matchesReportAsset('FX', r.asset_class, r), true);
  assert.equal(matchesReportAsset('BOND', r.asset_class, r), true);
  assert.equal(matchesReportAsset('STOCK', r.asset_class, r), false);
  assert.equal(
    matchesReportAsset('FX', 'bond', {
      id: 'other',
      source_asset_classes: r.source_asset_classes,
    }),
    false,
  );
});
