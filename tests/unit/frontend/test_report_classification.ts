import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  matchesReportAsset,
  reportAssetLabel,
  isBofaReport,
  isCitiReport,
} from '../../../src/features/research/report-classification.ts';
import { reportSource } from '../../../src/features/research/report-reader.tsx';

test('FX Swap and FOREX remain distinct from the existing FX/EM reports', () => {
  assert.equal(matchesReportAsset('FX_SWAP', 'fx_swap'), true);
  assert.equal(matchesReportAsset('FOREX', 'forex'), true);
  assert.equal(matchesReportAsset('FX', 'fx_swap'), false);
  assert.equal(matchesReportAsset('FOREX', 'fx'), false);
  assert.equal(matchesReportAsset('FX_SWAP', 'forex'), false);
  assert.equal(matchesReportAsset('ALL', 'forex'), true);
  assert.equal(matchesReportAsset('BOND', 'bond'), true);
  assert.equal(reportAssetLabel('fx_swap'), 'FX Swap');
  assert.equal(reportAssetLabel('forex'), 'FOREX');
});

test('Citi provenance resolves its own broker and keeps FX separate from FOREX', () => {
  for (const report of [
    { source_name: 'Citi' },
    { source_name: 'Citigroup' },
    { id: 'download-citi-fixture' },
    { source_url: 'https://www.citivelocity.com/fxcp/#/wire/123' },
  ]) {
    assert.equal(isCitiReport(report), true);
    assert.deepEqual(reportSource(report), { key: 'citi', label: 'Citi' });
  }
  assert.equal(
    isCitiReport({ source_name: 'HSBC', body: 'Citi expects...' }),
    false,
  );
  assert.equal(
    isCitiReport({ source_url: 'https://citivelocity.com.evil.test/' }),
    false,
  );
  assert.equal(matchesReportAsset('FX', 'fx'), true);
  assert.equal(matchesReportAsset('FOREX', 'fx'), false);
});

test('BofA source filtering uses provenance rather than incidental body mentions', () => {
  for (const report of [
    { source_name: 'BofA' },
    { source_name: 'Bank of America' },
    { source_url: 'https://rsch.baml.com/report?q=synthetic' },
    { id: 'download-bofa-fixture' },
  ]) {
    assert.equal(isBofaReport(report), true);
    assert.deepEqual(reportSource(report), { key: 'bofa', label: 'BofA' });
  }
  assert.equal(
    isBofaReport({ source_name: 'HSBC', body: 'BofA expects...' }),
    false,
  );
  assert.equal(
    isBofaReport({ source_url: 'https://example.test/?ref=bofa' }),
    false,
  );
  assert.equal(reportSource({ source_name: 'HSBC' }).key, 'hsbc');
});
