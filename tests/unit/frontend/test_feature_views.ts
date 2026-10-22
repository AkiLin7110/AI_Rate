import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { RatesDashboard } from '../../../src/features/dashboard/dashboard-page.tsx';
import { TraderWorkspaceView } from '../../../src/features/workspace/workspace-page.tsx';
import { ReportsView } from '../../../src/features/research/report-library.tsx';
import { navItems } from '../../../src/shared/dashboard-helpers.tsx';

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

test('dashboard preserves all nine navigation destinations', () => {
  const html = render(RatesDashboard);
  assert.equal(navItems.length, 9);
  for (const [, , label] of navItems) assert.ok(html.includes(label), label);
  assert.match(html, /正在載入已核實資料/);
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
  ['positions', '部位'],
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
