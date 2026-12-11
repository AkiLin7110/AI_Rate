import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  BriefContents,
  BriefMarketSummaries,
  BriefNewsCard,
  BriefReactionCard,
  BriefSources,
  MarketBriefView,
  briefTime,
  briefUrl,
} from '../../../src/features/market/market-brief-page.tsx';
import {
  briefSummaryText,
  summarizeBriefMarket,
} from '../../../src/features/market/market-brief-summary.ts';

const reaction = {
  name: 'UK 公債 10Y',
  ticker: 'GUKG10 Index',
  field: 'PX_LAST',
  source: 'Bloomberg',
  status: 'available',
  date: '2026-12-03',
  previous_date: '2026-12-02',
  latest_date: '2026-12-03',
  value: 4.032,
  previous_value: 4,
  change: 3.2,
  unit: 'bp',
  received_at: '2026-12-03T17:30:00Z',
  source_run_id: 'test-receipt-123',
};
const item = {
  id: 'news-1',
  title: 'Bank of England announcement',
  summary: 'The official policy announcement and its published summary.',
  url: 'https://www.bankofengland.co.uk/news/2026/example',
  region: 'UK',
  source_name: 'Bank of England',
  published_at: '2026-12-03T20:30:00Z',
  published_date: '2026-12-04',
  market_date: '2026-12-03',
  market_timezone: 'Europe/London',
  first_seen_at: '2026-12-03T21:00:00Z',
  reactions: [reaction],
};
const source = {
  id: 'boe',
  label: 'BoE',
  region: 'UK',
  url: 'https://www.bankofengland.co.uk/news',
  feed_url: 'https://www.bankofengland.co.uk/rss/news',
  status: 'error',
  last_success: '2026-12-03T08:00:00Z',
  attempted_at: '2026-12-03T09:00:00Z',
  error: 'Source request failed',
  newest_at: '2026-12-03T07:00:00Z',
  item_count: 3,
  stale: true,
};
const data = {
  as_of: '2026-12-04',
  start_date: '2026-11-28',
  days: 7,
  generated_at: '2026-12-03T21:01:00Z',
  warnings: [],
  refresh: { running: false, message: '' },
  sources: [source],
  items: [
    item,
    { ...item, id: 'news-eur', title: 'ECB announcement', region: 'EUR' },
  ],
  reports: [
    {
      id: 'report-1',
      title: 'UK rates daily',
      published_at: '2026-12-04',
      source_name: 'Broker',
      url: 'https://example.com/report',
      regions: ['UK'],
    },
  ],
};
const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));

test('publication date discrepancy remains visible and has no reported market move', () => {
  const html = render(BriefNewsCard, {
    item: {
      ...item,
      publication_date_warning: 'RSS 與原文日期不同，實際時點待核對。',
      reactions: [
        { ...reaction, status: 'publication_date_mismatch', change: null },
      ],
    },
  });
  assert.match(html, /RSS 與原文日期不同/);
  assert.match(html, /消息日期待核對/);
  assert.doesNotMatch(html, /\+3\.20 bp/);
});

test('market brief exposes regional tabs, date controls and the independent-market-context limitation', () => {
  const html = render(MarketBriefView, { onOpenProducts: () => {} });
  for (const text of [
    '每日市場快訊',
    'Global',
    'UK',
    'EUR',
    '快訊截至日期',
    '快訊查詢期間',
    '更新快訊',
    '查看商品行情',
    '同日市場表現，不代表消息造成的即時反應',
    '正在讀取快訊與來源狀態',
  ])
    assert.ok(html.includes(text), text);
  assert.match(html, /<option value="7" selected="">近 7 日<\/option>/);
  assert.equal((html.match(/role="tab"/g) || []).length, 4);
});

test('official headline and summary escape markup while keeping publication time and source link', () => {
  const html = render(BriefNewsCard, {
    item: {
      ...item,
      title: '<script>alert(1)</script>',
      summary: '<img src=x onerror=alert(1)>',
    },
  });
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('&lt;img'));
  assert.ok(!html.includes('<script>'));
  assert.ok(!html.includes('<img'));
  for (const text of [
    '2026-12-04 04:30:00',
    '當地日期：2026-12-03',
    'Europe/London',
    item.url,
    'noopener noreferrer',
    '官方消息原文',
  ])
    assert.ok(html.includes(text), text);
});

test('available market move preserves direction, units, matching dates and retrieval receipt', () => {
  const html = render(BriefReactionCard, { row: reaction });
  for (const text of [
    '+3.20 bp',
    '2026-12-02 → 2026-12-03',
    'GUKG10 Index',
    'Bloomberg',
    'PX_LAST',
    '2026-12-04 01:30:00',
    'test-receipt-123',
  ])
    assert.ok(html.includes(text), text);
  const zero = render(BriefReactionCard, { row: { ...reaction, change: 0 } });
  assert.ok(zero.includes('0.00 bp'));
  assert.ok(!zero.includes('行情待補'));
  const fx = render(BriefReactionCard, {
    row: { ...reaction, ticker: 'GBPUSD Curncy', unit: '%', change: -0.18 },
  });
  assert.ok(fx.includes('-0.18 %'));
});

test('missing or mismatched market data never displays a stale numeric change', () => {
  for (const patch of [
    { status: 'missing_day' },
    { status: 'missing_baseline' },
    { status: 'gap' },
    { status: 'invalid_data' },
    { latest_date: '2026-11-13' },
    { previous_date: null },
    { previous_value: null },
    { source_run_id: null },
    { received_at: null },
    { value: null },
    { change: Number.NaN },
  ]) {
    const html = render(BriefReactionCard, { row: { ...reaction, ...patch } });
    assert.ok(!html.includes('+3.20 bp'), JSON.stringify(patch));
    assert.match(html, /待補|待核對|資料無效/);
    assert.ok(html.includes('目標日 2026-12-03'));
  }
  const closed = render(BriefReactionCard, {
    row: { ...reaction, status: 'non_trading_day', date: '2026-12-05' },
  });
  assert.ok(closed.includes('非交易日'));
  assert.ok(!closed.includes('行情待補'));
  assert.ok(!closed.includes('+3.20 bp'));
  const mismatched = render(BriefReactionCard, {
    row: reaction,
    marketDate: '2026-12-04',
  });
  assert.ok(!mismatched.includes('+3.20 bp'));
  assert.ok(mismatched.includes('目標日 2026-12-04'));
});

test('failed feeds preserve visible cache age, successful retrieval time and limited Global coverage', () => {
  const html = render(BriefSources, { sources: [source] });
  for (const text of [
    '取得失敗',
    '資料過期',
    '2026-12-03 16:00:00',
    '2026-12-03 17:00:00',
    'Source request failed',
    source.url,
    source.feed_url,
    'Reuters 經 Google News 收錄（僅標題）',
    'Bloomberg 與 BBC 使用公開 RSS',
  ])
    assert.ok(html.includes(text), text);
});

test('regional content isolates news and local reports while preserving explicit empty states', () => {
  const html = render(BriefContents, { data, region: 'UK' });
  assert.ok(html.includes('Bank of England announcement'));
  assert.ok(!html.includes('ECB announcement'));
  for (const text of [
    'UK rates daily',
    'https://example.com/report',
    'report-1',
    '2026-11-28',
    '2026-12-04',
  ])
    assert.ok(html.includes(text), text);
  const global = render(BriefContents, { data, region: 'Global' });
  assert.ok(global.includes('ECB announcement'));
  assert.ok(global.includes('Bank of England announcement'));
  const empty = render(BriefContents, { data, region: 'Asia' });
  assert.ok(empty.includes('所選期間尚無符合篩選的 Asia 消息'));
  assert.ok(empty.includes('尚無所選期間的相關券商報告'));
  const warning = render(BriefContents, {
    data: { ...data, warnings: ['快取讀取失敗 <script>'] },
    region: 'UK',
  });
  assert.ok(warning.includes('role="alert"'));
  assert.ok(warning.includes('快取讀取失敗 &lt;script&gt;'));
});

test('unsafe source URL schemes and embedded credentials never become clickable links', () => {
  for (const url of [
    'javascript:alert(1)',
    'data:text/html,unsafe',
    'https://user:pass@example.com/',
    'file:///etc/passwd',
    null,
  ])
    assert.equal(briefUrl(url), null);
  const html = render(BriefNewsCard, {
    item: { ...item, url: 'javascript:alert(1)' },
  });
  assert.ok(!html.includes('href="javascript:'));
  assert.ok(html.includes('連結待補'));
  assert.equal(briefTime(null), '尚無紀錄');
  assert.equal(briefTime('unknown'), 'unknown');
});

const driver = {
  id: 'policy',
  label: '央行與政策路徑',
  evidence: ['Fed'],
  condition: '需比較市場定價',
  rates: '偏緊可能上移',
  bonds: '債價可能下降',
  fx: '需比較相對利差',
};
test('media provenance, title-only conditional analysis and multi-region coverage remain explicit', () => {
  const media = {
    ...item,
    source_name: 'Reuters',
    source_kind: 'media',
    delivery: 'google_news',
    summary: '',
    region: 'Asia',
    regions: ['Asia', 'UK'],
    analysis: {
      method: 'keyword_scenarios',
      basis: '僅標題',
      drivers: [driver],
      note: '未取得市場共識',
    },
  };
  const html = render(BriefNewsCard, { item: media });
  for (const text of [
    '經 Google News',
    '僅標題',
    '未取得市場共識',
    '文字線索：Fed',
    '利率',
    '債券',
    '匯率',
    '行情參考日',
  ])
    assert.ok(html.includes(text), text);
  assert.ok(!html.includes('官方消息原文'));
  const regional = render(BriefContents, {
    data: { ...data, items: [media] },
    region: 'UK',
  });
  assert.ok(regional.includes('Reuters'));
  assert.ok(regional.includes('跨資產影響整理'));
  assert.ok(regional.includes('需比較市場定價'));
});
test('large news lists page independently of the impact summary and expose source/theme filters', () => {
  const many = Array.from({ length: 25 }, (_, i) => ({
    ...item,
    id: `story-${i}`,
    title: `Headline ${i}`,
  }));
  const html = render(BriefContents, {
    data: { ...data, items: many },
    region: 'Global',
  });
  assert.equal((html.match(/<article /g) || []).length, 12);
  for (const text of [
    '第 1 / 3 頁',
    '符合 25 則',
    '新聞來源篩選',
    '影響主題篩選',
    '目前文字不足以整理影響',
  ])
    assert.ok(html.includes(text), text);
  assert.ok(!html.includes('Headline 12'));
});

test('market summaries isolate regions and preserve shared-market news without mutating input', () => {
  const rows = [
    { ...item, id: 'uk-only', title: 'UK inflation slows' },
    { ...item, id: 'eu-only', title: 'ECB holds rates', region: 'EUR' },
    {
      ...item,
      id: 'shared',
      title: 'UK and Japan trade',
      regions: ['UK', 'Asia'],
    },
  ];
  const original = structuredClone(rows);
  assert.equal(summarizeBriefMarket(rows, 'Global').count, 3);
  assert.deepEqual(
    summarizeBriefMarket(rows, 'UK').highlights.map(({ item }) => item.id),
    ['shared', 'uk-only'],
  );
  assert.deepEqual(
    summarizeBriefMarket(rows, 'Asia').highlights.map(({ item }) => item.id),
    ['shared'],
  );
  assert.deepEqual(
    summarizeBriefMarket(rows, 'EUR').highlights.map(({ item }) => item.id),
    ['eu-only'],
  );
  assert.deepEqual(rows, original);
});

test('summaries preserve complete source sentences and never invent title-only content', () => {
  const summary =
    'UK CPI slowed to 2.8% from 3.1%. Services inflation remained elevated. Officials will assess the next release.';
  assert.equal(
    briefSummaryText({ ...item, summary }),
    'UK CPI slowed to 2.8% from 3.1%. Services inflation remained elevated.',
  );
  assert.equal(
    briefSummaryText({
      ...item,
      summary: '消費者物價降至2.8%。服務價格仍高。下次公布待確認。',
    }),
    '消費者物價降至2.8%。服務價格仍高。',
  );
  assert.equal(briefSummaryText({ ...item, summary: item.title }), null);
  assert.equal(briefSummaryText({ ...item, summary: '  ' }), null);
  assert.equal(
    briefSummaryText({ ...item, summary, delivery: 'google_news' }),
    null,
  );
});

test('summary selection prioritizes latest usable summaries, fills with headlines and keeps all matching counts', () => {
  const rows = Array.from({ length: 15 }, (_, i) => ({
    ...item,
    id: `news-${i}`,
    summary: '',
    published_at: `2026-12-03T${String(i).padStart(2, '0')}:00:00Z`,
  }));
  rows[0].summary = 'Earlier source summary.';
  rows[1].summary = 'Latest source summary.';
  const summary = summarizeBriefMarket(rows, 'UK');
  assert.equal(summary.count, 15);
  assert.equal(summary.sourceCount, 1);
  assert.equal(summary.summaryCount, 2);
  assert.equal(summary.latestAt, rows[14].published_at);
  assert.deepEqual(
    summary.highlights.map(({ item }) => item.id),
    ['news-1', 'news-0', 'news-14'],
  );
});

test('summary cards show provenance, cached-source limits, publication warnings and empty markets', () => {
  const html = render(BriefMarketSummaries, {
    items: [
      {
        ...item,
        source_id: 'boe',
        summary: '<script>source text</script>',
        publication_date_warning: '發布日期待核對',
      },
    ],
    sources: [source],
    region: 'Global',
  });
  for (const text of [
    'Global 市場新聞總結',
    'UK 市場新聞總結',
    'EUR 市場新聞總結',
    'Asia 市場新聞總結',
    '來源摘要摘錄',
    '2026-12-04 04:30:00',
    '發布日期待核對',
    '來源更新失敗',
    '所選條件下尚無 EUR 新聞可整理',
  ])
    assert.ok(html.includes(text), text);
  assert.match(html, /&lt;script&gt;source text&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  const titles = render(BriefMarketSummaries, {
    items: [{ ...item, delivery: 'google_news', url: 'javascript:alert(1)' }],
    sources: [],
    region: 'UK',
  });
  for (const text of ['僅標題 1 則', '經 Google News', '來源未提供可用摘要'])
    assert.ok(titles.includes(text), text);
  assert.doesNotMatch(titles, /ECB|href="javascript:|published summary/);
});
