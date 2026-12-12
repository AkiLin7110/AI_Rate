import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import type { SurpriseRecord } from '../../../src/features/desk/desk-types.ts';
import { SurpriseView } from '../../../src/features/desk/surprise.tsx';
import {
  checkSurpriseFeed,
  readSurpriseCache,
  pollDelay,
  type SurpriseFeed,
  marketIndex,
  similarReleases,
  surpriseResults,
  taipeiMinute,
} from '../../../src/features/desk/surprise-data.ts';

const now = Date.parse('2026-12-13T18:00+08:00');

test('surprises render only the Bloomberg view with no manual, CSV or public fallback', () => {
  const markup = renderToStaticMarkup(createElement(SurpriseView));
  assert.match(markup, /Bloomberg 同步狀態/);
  assert.match(markup, /自動回補歷史行情/);
  assert.doesNotMatch(markup, /更新 Bloomberg|點選上方指標|120 天/);
  assert.match(markup, /驚喜指數標準化方式/);
  for (const country of [
    '美國',
    '英國',
    '歐元區',
    '德國',
    '法國',
    '義大利',
    '西班牙',
  ]) {
    assert.match(markup, new RegExp(country));
  }
  assert.doesNotMatch(
    markup,
    /登錄|匯入|帶入|公開歷史快照|Macro|Scotiabank|BLS/,
  );
  assert.doesNotMatch(markup, /<table[^>]+aria-label="公布與預期差"/);
});

function release(
  day: number,
  changes: Partial<SurpriseRecord> = {},
): SurpriseRecord {
  const date = '2026-12-' + String(day).padStart(2, '0');
  return {
    market: 'US',
    indicator: 'Test',
    period: date,
    unit: '%',
    source: 'Bloomberg',
    ticker: 'TEST Index',
    fetchedAt: '2026-12-13T08:00:00Z',
    moveStatus: 'partial',
    moveSources: ['BBG'],
    movesAt: '2026-12-13T08:02:00Z',
    releaseAt: date + 'T12:00',
    consensusAt: null,
    direction: 1,
    previous: 0.2,
    revised: 0.1,
    consensus: 0,
    actual: 0.2,
    low: -0.1,
    high: 0.1,
    sd: 0.1,
    surveyCount: 20,
    policyLabel: 'next',
    two5: 2,
    two30: 4,
    two120: null,
    twoClose: 5,
    ten5: 1.2,
    ten30: null,
    ten120: 4,
    tenClose: 2,
    policy5: 0,
    policy30: 1,
    policy120: 2,
    policyClose: null,
    ...changes,
  };
}

test('surprise, revisions and event changes preserve zeros and missing legs', () => {
  const [row] = surpriseResults([release(12)], now);
  assert.equal(row.error, 0.2);
  assert.equal(row.revision, -0.1);
  assert.equal(row.range, '高於上緣');
  assert.equal(row.surveyZ, 2);
  assert.equal(row.historyZ, null);
  assert.deepEqual(
    row.moves.map((m) => m.slope),
    [-0.8, null, null],
  );
  assert.deepEqual(
    row.moves.map((m) => m.policy),
    [0, 1, 2],
  );
  const [zero] = surpriseResults(
    [release(12, { actual: 0, sd: 0, previous: null })],
    now,
  );
  assert.equal(zero.error, 0);
  assert.equal(zero.surveyZ, null);
  assert.equal(zero.revision, null);
  assert.equal(zero.range, '區間內');
});

test('explicit late survey timestamps and future release windows are rejected', () => {
  for (const changes of [
    { consensusAt: '2026-12-12T11:15-invalid' },
    { consensusAt: '2026-12-12T12:00' },
    { consensusAt: '2026-12-12T12:01' },
    { low: 0.01 },
    { consensus: null },
  ]) {
    const [row] = surpriseResults([release(12, changes)], now);
    assert.equal(row.error, null);
    assert.equal(row.surveyZ, null);
  }
  const [pending] = surpriseResults([release(14)], now);
  assert.equal(pending.actual, null);
  assert.equal(pending.revision, null);
  assert.ok(
    pending.moves.every(
      (m) => m.two == null && m.ten == null && m.policy == null,
    ),
  );
  const [live] = surpriseResults(
    [release(13, { twoClose: null, tenClose: null })],
    Date.parse('2026-12-13T04:05Z'),
  );
  assert.equal(live.moves[0].two, 2);
  assert.equal(live.moves[1].two, null);
  assert.equal(live.moves[2].ten, null);
});

test('the selected and similar releases include older Bloomberg cache rows without an age cutoff', () => {
  const [current, old] = surpriseResults(
    [
      release(13, { actual: 0.4, two30: 0, ten30: -2, moveStatus: 'ready' }),
      release(1, { releaseAt: '2025-04-04T20:30', two30: 1.2, ten30: 0.5 }),
    ],
    now,
  );
  assert.equal(current.moves[1].slope, -2);
  assert.match(current.moveMessage, /已取得/);
  assert.deepEqual(similarReleases([current, old], current), [old]);
  assert.equal(old.moves[1].slope, -0.7);
  assert.match(old.moveMessage, /部分事件窗/);
});

test('intraday status distinguishes missing clocks, unready windows, pending queries and no prices', () => {
  for (const [changes, message] of [
    [{ actual: null }, /尚未取得公布值/],
    [{ releaseAt: '2026-12-13T17:56' }, /滿 5 分鐘/],
    [{ releaseAt: '2026-12-14T18:00' }, /待公布/],
    [{ releaseAt: '2026-12-13', moveStatus: 'no_time' }, /缺少公布時刻/],
  ] as const) {
    const [row] = surpriseResults([release(13, changes)], now);
    assert.match(row.moveMessage, message);
    assert.ok(
      row.moves.every(
        (m) => m.two == null && m.ten == null && m.policy == null,
      ),
    );
  }
  const [pending] = surpriseResults(
    [release(10, { moveStatus: 'pending', two5: 0 })],
    now,
  );
  assert.match(pending.moveMessage, /等待背景更新/);
  assert.equal(pending.moves[0].two, 0);
  const [empty] = surpriseResults(
    [
      release(10, {
        moveStatus: 'empty',
        two5: null,
        two30: null,
        ten5: null,
        ten120: null,
        policyLabel: null,
      }),
    ],
    now,
  );
  assert.match(empty.moveMessage, /未提供可配對/);
  assert.ok(
    empty.moves.every(
      (m) => m.two == null && m.ten == null && m.policy == null,
    ),
  );
});

test('historical Z and similar releases exclude concurrent events, other units, markets, series and later data', () => {
  const current = release(10, { actual: 3 });
  const rows = surpriseResults(
    [
      current,
      release(11, { actual: 3 }),
      release(10, { period: 'other', actual: 20 }),
      release(1, { market: 'UK' }),
      release(1, { unit: 'k' }),
      release(1, { ticker: 'OTHER Index' }),
      release(2, { indicator: 'Other' }),
      ...[-2, -1, 0, 1, 2].map((actual, i) => release(i + 3, { actual })),
    ],
    now,
  );
  const row = rows.find((item) => item.record === current)!;
  assert.equal(row.sample, 5);
  assert.equal(row.historyZ, 3 / Math.sqrt(2.5));
  assert.deepEqual(
    similarReleases(rows, row).map((item) => item.error),
    [2, 1],
  );
  const [constant] = surpriseResults(
    Array.from({ length: 6 }, (_, i) => release(i + 1)),
    now,
  );
  assert.equal(constant.historyZ, null);
});

test('ninety day market index uses explicit direction and one scale only', () => {
  const rows = surpriseResults(
    [
      release(13),
      release(12, { direction: -1 }),
      release(10, { sd: null }),
      release(9, { market: 'EA' }),
      release(8, {
        releaseAt: '2026-09-14T18:00',
        consensusAt: '2026-09-14T12:00',
      }),
    ],
    now,
  );
  assert.deepEqual(marketIndex(rows, 'US', 'surveyZ', now), {
    value: 0,
    count: 2,
  });
  assert.deepEqual(marketIndex(rows, 'EA', 'surveyZ', now), {
    value: 2,
    count: 1,
  });
  assert.deepEqual(marketIndex(rows, 'US', 'historyZ', now), {
    value: null,
    count: 0,
  });
});

test('Bloomberg dates without a clock support surprises but not intraday windows or same-day ordering', () => {
  const observed = release(10, { releaseAt: '2026-12-10', period: '' });
  const rows = surpriseResults(
    [
      observed,
      release(10, { period: 'another series vintage' }),
      release(9, { releaseAt: '2026-12-09' }),
      release(14, { releaseAt: '2026-12-14' }),
    ],
    now,
  );
  const row = rows.find((r) => r.record === observed)!;
  assert.equal(row.error, 0.2);
  assert.equal(row.sample, 1);
  assert.equal(row.time, null);
  assert.ok(
    row.moves.every((m) => m.two == null && m.ten == null && m.policy == null),
  );
  assert.equal(rows[0].error, null);
  assert.equal(rows[1].sample, 1);
  assert.equal(similarReleases(rows, rows[1]).length, 1);
  assert.deepEqual(marketIndex(rows, 'US', 'surveyZ', now), {
    count: 3,
    value: 2,
  });
  assert.equal(
    taipeiMinute(Date.parse('2026-12-12T16:00Z')),
    '2026-12-13T00:00',
  );
});

const feed: SurpriseFeed = {
  rows: [release(10)],
  refreshing: false,
  updatedAt: '2026-12-13T08:00:00Z',
  attemptedAt: '2026-12-13T07:58:00Z',
  message: '',
  total: 2,
  covered: 1,
  missing: ['OTHER Index'],
  intraday: {
    total: 1,
    complete: 1,
    available: 1,
    updatedAt: '2026-12-13T08:02:00Z',
    message: '',
  },
};

test('old desk input payloads and rows without a ticker or Bloomberg receipt are rejected', () => {
  assert.throws(() =>
    checkSurpriseFeed({ rows: [], revision: 'v' } as unknown as SurpriseFeed),
  );
  for (const changes of [{ ticker: '' }, { fetchedAt: '' }]) {
    assert.throws(() =>
      checkSurpriseFeed({ ...feed, rows: [release(10, changes)] }),
    );
  }
});

test('initial load and subsequent polls issue only read-only GETs for the local cache', async (t) => {
  const calls: unknown[] = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push([
      new URL(url).pathname,
      options.method ?? 'GET',
      options.cache,
      options.body,
    ]);
    return Response.json(feed);
  });
  const signal = new AbortController().signal;
  for (let i = 0; i < 2; i++) {
    assert.deepEqual(await readSurpriseCache(signal), feed);
  }
  const get = ['/api/desk/surprise', 'GET', 'no-store', undefined];
  assert.deepEqual(calls, [get, get]);
  assert.equal(pollDelay(feed), 60_000);
  assert.equal(pollDelay({ ...feed, refreshing: true }), 5000);
  assert.equal(
    pollDelay({ ...feed, intraday: { ...feed.intraday, complete: 0 } }),
    5000,
  );
  assert.equal(
    pollDelay({ ...feed, intraday: { ...feed.intraday, available: 0 } }),
    60_000,
  );
});

test('cache errors never start a Bloomberg request and aborted views ignore late responses', async (t) => {
  const controller = new AbortController();
  const mock = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ error: '離線' }, { status: 503 }),
  );
  await assert.rejects(readSurpriseCache(controller.signal), /離線/);
  mock.mock.mockImplementation(async () => {
    controller.abort();
    return Response.json(feed);
  });
  assert.equal(await readSurpriseCache(controller.signal), undefined);
  assert.equal(mock.mock.callCount(), 2);
});
