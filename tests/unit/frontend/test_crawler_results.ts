import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { CrawlerResults } from '../../../src/features/research/crawler-results.tsx';
import {
  pollCrawlerJob,
  type CrawlerResult,
} from '../../../src/shared/api-client.ts';

test('each broker failure keeps its stage, reason and recovery controls', () => {
  const result: CrawlerResult = {
    status: 'partial',
    state: 'completed',
    broker_id: 'all',
    results: [
      {
        status: 'needs_login',
        broker_id: 'barclays',
        coverage_complete: false,
        message: '登入已失效',
        issues: [
          {
            broker_id: 'barclays',
            stage: 'login',
            code: 'auth_required',
            message: '需要登入',
            action: '完成登入後重試',
          },
        ],
      },
      {
        status: 'success',
        broker_id: 'ms',
        coverage_complete: true,
        added: 2,
        message: '更新完成',
      },
    ],
  };
  const html = renderToStaticMarkup(
    createElement(CrawlerResults, { result, onAction: () => {} }),
  );
  for (const text of [
    'Barclays',
    'Morgan Stanley',
    '涵蓋尚未完整',
    '涵蓋檢查完成',
    '登入券商',
    '重試更新',
    'auth_required',
  ])
    assert.ok(html.includes(text), text);
});

test('incomplete coverage collapses to one summary line', () => {
  const html = renderToStaticMarkup(
    createElement(CrawlerResults, {
      result: {
        status: 'partial',
        state: 'completed',
        broker_id: 'all',
        results: [
          {
            status: 'partial',
            broker_id: 'barclays',
            coverage_complete: false,
            message: '下載逾時；已保存完成下載的報告',
            window: {
              start: '2026-09-23T00:00:00',
              end: '2026-10-23T00:00:00',
            },
            counts: { discovered: 835, failed: 2 },
            issues: [
              {
                broker_id: 'barclays',
                stage: 'download',
                code: 'timeout',
                message: '下載逾時',
              },
            ],
          },
          {
            status: 'success',
            broker_id: 'ms',
            coverage_complete: true,
            message: '更新完成',
          },
        ],
      },
      onAction: () => {},
    }),
  );
  assert.equal(html.match(/<details/g)?.length, 1);
  const summary = html.match(/<summary[^>]*>(.*?)<\/summary>/)?.[1] || '';
  for (const text of [
    'Barclays',
    '涵蓋尚未完整',
    '下載逾時；已保存完成下載的報告',
    '失敗 2',
  ])
    assert.ok(summary.includes(text), text);
  assert.doesNotMatch(summary, /本次回查/);
  assert.match(html, /本次回查/);
  assert.doesNotMatch(html, /查看明細/);
  assert.match(html, /<article[^>]*>.*Morgan Stanley/);
});

test('zero new reports differs from an incomplete inspection', () => {
  const render = (result: CrawlerResult) =>
    renderToStaticMarkup(
      createElement(CrawlerResults, { result, onAction: () => {} }),
    );
  assert.match(
    render({
      status: 'no_results',
      broker_id: 'hsbc',
      coverage_complete: true,
    }),
    /沒有新報告/,
  );
  assert.match(
    render({ status: 'error', broker_id: 'hsbc', coverage_complete: false }),
    /涵蓋尚未完整/,
  );
});

test('running progress shows the active broker without recovery buttons', () => {
  const html = renderToStaticMarkup(
    createElement(CrawlerResults, {
      result: {
        status: 'running',
        state: 'running',
        broker_id: 'all',
        active_broker: 'nomura',
        stage: 'download',
      },
      busy: true,
      onAction: () => {},
    }),
  );
  assert.match(html, /Nomura/);
  assert.match(html, /下載/);
  assert.doesNotMatch(html, /登入券商|重試更新/);
});

test('persisted completed result can be displayed without launching another job', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => {
    throw new Error('must not start another request');
  });
  const result = await pollCrawlerJob({
    status: 'interrupted',
    state: 'completed',
    broker_id: 'barclays',
    coverage_complete: false,
  });
  assert.equal(result.status, 'interrupted');
  assert.equal(fetch.mock.callCount(), 0);
});
