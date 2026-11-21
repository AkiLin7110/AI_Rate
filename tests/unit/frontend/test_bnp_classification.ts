import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  isBnpReport,
  officialLabels,
  matchesOfficial,
  toggleOfficial,
} from '../../../src/features/research/report-classification.ts';
import { reportSource } from '../../../src/features/research/report-reader.tsx';

test('BNP provenance uses publisher identity rather than body mentions', () => {
  for (const r of [
    { source_name: 'BNP Paribas' },
    { id: 'download-bnp-test' },
    { source_url: 'https://markets360.bnpparibas.com/evo/slink/neutral' },
  ]) {
    assert.equal(isBnpReport(r), true);
    assert.deepEqual(reportSource(r), { key: 'bnp', label: 'BNP Paribas' });
  }
  assert.equal(
    isBnpReport({ source_name: 'Citi', body: 'BNP forecasts...' }),
    false,
  );
  assert.equal(
    isBnpReport({ source_url: 'https://markets360.bnpparibas.com.evil.test/' }),
    false,
  );
});
test('official publication types are independent AND filters with OR selections', () => {
  const r = {
    source_asset_classes: [{ id: 'rates', label: 'RATES' }],
    source_publication_types: [{ id: 'p', label: 'PERIODICAL' }],
  };
  assert.deepEqual(officialLabels(r, 'source_asset_classes'), ['RATES']);
  assert.equal(
    matchesOfficial(r, 'source_asset_classes', ['FX', 'RATES']),
    true,
  );
  assert.equal(
    matchesOfficial(r, 'source_publication_types', ['DATA WATCH']),
    false,
  );
  assert.equal(matchesOfficial(r, 'source_publication_types', ['ALL']), true);
  assert.deepEqual(toggleOfficial(['ALL'], 'PERIODICAL'), ['PERIODICAL']);
  assert.deepEqual(toggleOfficial(['PERIODICAL'], 'PERIODICAL'), ['ALL']);
  assert.deepEqual(
    officialLabels(
      { source_publication_types_json: '[{"label":"NEW TYPE"}]' },
      'source_publication_types',
    ),
    ['NEW TYPE'],
  );
  assert.deepEqual(
    officialLabels(
      { source_publication_types_json: 'invalid' },
      'source_publication_types',
    ),
    [],
  );
});
