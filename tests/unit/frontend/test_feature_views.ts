import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { RatesDashboard } from '../../../src/features/dashboard/dashboard-page.tsx';
import { TraderWorkspaceView } from '../../../src/features/workspace/workspace-page.tsx';
import { ReportsView } from '../../../src/features/research/report-library.tsx';
import {
  navItems,
  navSections,
} from '../../../src/shared/dashboard-helpers.tsx';

const render = (component, props = {}) =>
  renderToStaticMarkup(createElement(component, props));
const workspaceProps = {
  view: 'overview',
  data: null,
  loading: false,
  api: 'http://localhost:8765/api',
  onRefresh: async () => {},
  onReload: async () => {},
  reports: [],
};

test('dashboard includes backtesting and preserves existing navigation destinations', () => {
  const html = render(RatesDashboard);
  assert.equal(navItems.length, 18);
  assert.doesNotMatch(html, /Carry &amp; Roll-down/);
  assert.ok(!navItems.some(([key]) => String(key) === 'bond-supply'));
  for (const key of [
    'pricing',
    'surprise',
    'trades',
    'positions',
    'positioning',
    'term-premium',
  ])
    assert.ok(navItems.some(([view]) => view === key));
  assert.ok(navItems.some(([key]) => key === 'funding'));
  assert.ok(navItems.some(([key]) => key === 'market-brief'));
  assert.ok(navItems.some(([key]) => key === 'backtest'));
  assert.ok(navItems.some(([key]) => key === 'daily-anomalies'));
  for (const [, , label] of navItems)
    assert.ok(html.includes(label.replaceAll('&', '&amp;')), label);
  assert.match(html, /正在載入已核實資料/);
});

test('market reports follow the country map and daily trading tools form their own group', () => {
  assert.deepEqual(
    navSections.flatMap(({ title }) => (title === null ? [] : [title])),
    ['Market Info', 'Funding Market', 'Trader Daily'],
  );
  const market = navSections.find(({ title }) => title === 'Market Info');
  assert.deepEqual(
    market?.items.map(([key]) => key),
    [
      'international',
      'market',
      'reports',
      'products',
      'pricing',
      'surprise',
      'positioning',
      'term-premium',
      'daily-anomalies',
      'backtest',
    ],
  );
  const daily = navSections.find(({ title }) => title === 'Trader Daily');
  assert.deepEqual(
    daily?.items.map(([key]) => key),
    ['positions', 'trades', 'review'],
  );
});

test('workspace loading and unavailable states keep status and retry controls', () => {
  assert.match(
    render(TraderWorkspaceView, { ...workspaceProps, loading: true }),
    /<output\b/,
  );
  const unavailable = render(TraderWorkspaceView, workspaceProps);
  assert.match(unavailable, /重新連線/);
  assert.match(unavailable, /本機 API 未能完成資料請求/);
});

for (const [view, label] of [
  ['trades', 'Trade Sheet'],
  ['review', '複盤'],
]) {
  test(`manual ${view} workspace preserves its input form`, () => {
    const html = render(TraderWorkspaceView, { ...workspaceProps, view });
    assert.ok(html.includes(label), label);
    assert.match(html, /<form/);
    assert.match(html, /<button/);
  });
}

test('only planning and performance offer the on-demand carry calculator', () => {
  for (const view of ['trades', 'positions', 'review']) {
    const html = render(TraderWorkspaceView, { ...workspaceProps, view });
    assert.equal(
      html.includes('Carry &amp; Roll-down 試算'),
      view !== 'review',
    );
    assert.doesNotMatch(html, /帶入既有交易/);
  }
});

test('positions opens with a holdings table and collapsed entry controls', () => {
  const html = render(TraderWorkspaceView, {
    ...workspaceProps,
    view: 'positions',
  });
  assert.match(html, /持倉清單/);
  assert.match(html, /成交價格／利率/);
  assert.match(html, /新增部位/);
  assert.doesNotMatch(html, /<form/);
});

test('trade sheet distinguishes planned parameters from actual fills', () => {
  const html = render(TraderWorkspaceView, {
    ...workspaceProps,
    view: 'trades',
  });
  assert.match(html, /策略假說與進出場條件/);
  assert.match(html, /預計交易腿/);
  assert.match(html, /保存交易計畫/);
  assert.doesNotMatch(html, /實際成交價格/);
});

test('research library preserves consensus, research navigation and refresh controls', () => {
  const html = render(ReportsView, {
    reports: [
      {
        id: 'manual-test',
        title: 'Saved desk commentary',
        body: 'Original research body',
        source_name: 'Desk',
        report_date: '2026-10-23',
        published_date: '2026-10-23',
        report_cadence: 'daily',
      },
    ],
    reloadAfter: async () => {},
    onImportThemes: () => {},
  });
  assert.match(html, /報告/);
  assert.match(html, /共識研報範圍/);
  assert.match(html, /<button/);
  assert.match(html, /每日更新研報/);
  assert.match(html, /報告交易主題/);
});

test('sidebar shows the active Bloomberg transport and target or the offline state', async () => {
  const { Sidebar } =
    await import('../../../src/features/dashboard/dashboard-navigation.tsx');
  const props = {
    view: 'overview',
    setView: () => {},
    connected: true,
    collapsed: false,
    onToggleCollapse: () => {},
  };
  assert.match(
    render(Sidebar, {
      ...props,
      connectionTarget: 'Bloomberg · Parallels · Windows 11',
      connectionMessage: 'Bloomberg 已透過 Parallels 連線',
    }),
    /Bloomberg · Parallels · Windows 11/,
  );
  assert.match(
    render(Sidebar, {
      ...props,
      connectionTarget: 'Bloomberg Desktop · 本機 Windows',
    }),
    /Bloomberg Desktop/,
  );
  assert.match(
    render(Sidebar, {
      ...props,
      connectionTarget: 'Bloomberg · SSH · 內網 Windows bbg-windows.example',
    }),
    /Bloomberg · SSH · 內網 Windows bbg-windows\.example/,
  );
  const offline = render(Sidebar, {
    ...props,
    connected: false,
    connectionMessage: '請啟動 Windows 並登入 Bloomberg',
  });
  assert.match(
    render(Sidebar, { ...props, connected: false, connectionChecking: true }),
    /Bloomberg 連線檢查中/,
  );
  assert.match(offline, /請啟動 Windows 並登入 Bloomberg/);
  assert.doesNotMatch(offline, /127\.0\.0\.1:8194/);
});

test('data management uses the same connection snapshot as global reconnect controls', async () => {
  const { WorkspaceDataStatus } =
    await import('../../../src/features/data/workspace-status.tsx');
  const html = render(WorkspaceDataStatus, {
    api: 'http://localhost/api',
    connection: {
      connected: true,
      message: '重連已完成',
      checked_at: '2026-11-08',
    },
  });
  assert.match(html, /已連線（仍須逐筆核實）/);
  assert.match(html, /重連已完成/);
  assert.doesNotMatch(html, /未連線/);
});
