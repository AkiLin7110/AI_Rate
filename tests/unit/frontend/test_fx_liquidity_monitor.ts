import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  checklistStatus,
  formatChange,
  formatLevel,
  MetricRows,
  MonitorDataStatus,
  OfficialOperationsPanel,
  pairKey,
  scenarioLinks,
  type MonitorMetric,
  type MonitorSnapshot,
} from '../../../src/features/fx-liquidity/monitor-data.tsx';
import {
  monitorItems,
  scenarios,
} from '../../../src/features/fx-liquidity/fx-liquidity-research.ts';

const metric = (
  label: string,
  unit: MonitorMetric['unit'],
  latest: number,
  source: MonitorMetric['source'] = 'bloomberg',
): MonitorMetric => ({
  label,
  group: 'EUR/USD',
  unit,
  source,
  note: '',
  date: '2026-11-20',
  latest,
  prev_date: '2026-11-19',
  change_1: unit === 'pct' ? 0.012 : 1.5,
  change_5: -2,
  change_20: null,
  z_1y: 1.23,
  observations: 250,
  history: [],
});

const snapshot: MonitorSnapshot = {
  metrics: {
    'usd.sofr_iorb': metric('SOFR − IORB', 'bp', 1, 'official'),
    'usd.tgcr': metric('TGCR', 'pct', 3.88, 'official'),
    'usd.rrp': metric('ON RRP 承作量', 'usd_bn', 0.401, 'official'),
    'eur.basis_1M': metric('EUR Local Funding Basis 1M', 'bp', 12.3),
    'eur.points_ON': metric('EUR/USD O/N points', 'pips', 1.356),
    'eur.mp_securities': metric(
      '貨幣政策持有證券（APP／PEPP）',
      'eur_bn',
      3273.2,
      'official',
    ),
  },
  operations: {
    fed_treasury: [
      {
        op_id: 'OR 111826 25',
        kind: 'fed_treasury',
        op_date: '2026-11-18',
        settle_date: '2026-11-19',
        label: 'Outright Bill Purchase',
        direction: '購入',
        amount: 24437000000,
        accepted: 1756000000,
        detail: { maturity_start: '2027-03-25', maturity_end: '2027-10-28' },
      },
    ],
    ust_auction: [
      {
        op_id: 'ust_auction:91282CRE3:2026-11-19',
        kind: 'ust_auction',
        op_date: '2026-11-19',
        settle_date: '2026-11-30',
        label: '9-Year 8-Month TIPS',
        direction: '發行',
        amount: 19000000000,
        accepted: null,
        detail: { bid_to_cover: 2.43, high_yield: 2.903 },
      },
    ],
    ust_upcoming: [],
  },
  sources: {
    bloomberg: [],
    official: [],
    unavailable: [
      {
        source: 'RBNZ',
        items: 'Settlement cash（D12）',
        url: 'https://www.rbnz.govt.nz/statistics',
        reason: '官網對自動擷取回應 HTTP 403',
        substitute: 'NZOCRS',
      },
    ],
  },
  captures: [
    {
      captured_at: '2026-11-23T01:00:00+00:00',
      source: 'bloomberg',
      series: 'SIBCSORA Index',
      rows: 0,
      status: 'error',
      detail: 'Parallels dropped the request',
    },
  ],
  capture: { running: false },
};

test('levels and changes keep each unit (pct changes shown in bp)', () => {
  assert.equal(formatLevel(3.91, 'pct'), '3.910%');
  assert.equal(formatLevel(-7.04, 'bp'), '-7.0 bp');
  assert.equal(formatLevel(0.401, 'usd_bn'), '$0.401 bn');
  assert.equal(formatChange(-0.004, 'usd_bn'), '-0.004');
  assert.equal(formatLevel(3273.2, 'eur_bn'), '€3,273 bn');
  assert.equal(formatLevel(null, 'pct'), '—');
  assert.equal(formatChange(0.012, 'pct'), '+1.2bp');
  assert.equal(formatChange(-0.43, 'pips'), '-0.43');
  assert.equal(pairKey('USD/SGD'), 'sgd');
  assert.equal(pairKey('AUD/USD'), 'aud');
});

test('every report scenario links to data indicators', () => {
  for (const [seen, , , pairs] of scenarios) {
    const link = scenarioLinks[seen];
    assert.ok(link, seen);
    assert.ok(link.keys(pairs).length > 0, seen);
  }
  const keys = scenarioLinks['四組 Local/USD points ↑，basis 不變'].keys([
    'EUR/USD',
  ]);
  assert.ok(keys.includes('eur.basis_1M'));
  assert.ok(!keys.some((key) => key.startsWith('gbp.')));
});

test('checklist uses captured data and falls back to the old text', () => {
  const sources = monitorItems.map(([, , , source]) => source as string);
  assert.ok(sources.includes('usdrepo') && sources.includes('localrepo'));
  assert.match(
    checklistStatus('usdrepo', snapshot, '尚未擷取'),
    /SOFR−IORB \+1\.0 bp、TGCR 3\.880%（2026-11-20）/,
  );
  assert.match(
    checklistStatus('points', snapshot, 'x'),
    /Bloomberg O\/N、T\/N、1M、3M：1／20/,
  );
  assert.equal(checklistStatus('usdrepo', null, '尚未擷取'), '尚未擷取');
  assert.equal(
    checklistStatus('rfq', snapshot, '需逐筆 RFQ 紀錄'),
    '需逐筆 RFQ 紀錄',
  );
});

test('metric rows show source badges, changes and missing indicators', () => {
  const html = renderToStaticMarkup(
    createElement(MetricRows, {
      keys: ['usd.sofr_iorb', 'eur.basis_1M', 'gbp.basis_1M'],
      metrics: snapshot.metrics,
    }),
  );
  assert.match(html, /官方/);
  assert.match(html, /BBG/);
  assert.match(html, /\+12\.3 bp/);
  assert.match(html, /1\.2/);
  assert.match(html, /尚無資料：gbp\.basis_1M/);
});

test('official panel lists Fed purchases, Treasury auctions and blocked sources', () => {
  const html = renderToStaticMarkup(
    createElement(OfficialOperationsPanel, { data: snapshot }),
  );
  assert.match(html, /政府與央行操作 · 發債 · 購債/);
  assert.match(html, /Outright Bill Purchase（購入）/);
  assert.match(html, /\$1\.8 bn/);
  assert.match(html, /9-Year 8-Month TIPS/);
  assert.match(html, /2\.903%/);
  assert.match(html, /€3,273 bn/);
  assert.match(html, /RBNZ/);
  const empty = renderToStaticMarkup(
    createElement(OfficialOperationsPanel, { data: null }),
  );
  assert.match(empty, /尚無資料/);
});

test('status row offers Bloomberg and official-only refresh and lists failures', () => {
  const html = renderToStaticMarkup(
    createElement(MonitorDataStatus, {
      data: snapshot,
      error: '',
      running: false,
      refresh: async () => undefined,
    }),
  );
  assert.match(html, /更新 Bloomberg 與官方資料/);
  assert.match(html, /只更新官方資料/);
  assert.match(html, /未取得：SIBCSORA Index/);
});
