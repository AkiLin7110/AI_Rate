import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  crawlerMessage,
  reportFrequency,
  signed,
  textValue,
} from '../../../src/shared/dashboard-helpers.tsx';
import {
  awaitCrawlerResult,
  apiRequest,
  getApiBase,
  request,
  runDailyRefresh,
} from '../../../src/shared/api-client.ts';

test('manual saves keep explicit methods and unique idempotency keys', async (t) => {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ id: 'saved' }));
  });
  assert.deepEqual(
    await apiRequest(
      'http://localhost/api',
      '/positions',
      { quantity: 10 },
      'PATCH',
    ),
    { id: 'saved' },
  );
  await apiRequest('http://localhost/api', '/positions', { quantity: 20 });
  assert.equal(calls[0].options.method, 'PATCH');
  assert.deepEqual(JSON.parse(calls[0].options.body), { quantity: 10 });
  assert.notEqual(
    calls[0].options.headers.get('X-Idempotency-Key'),
    calls[1].options.headers.get('X-Idempotency-Key'),
  );
});

test('manual reads use GET and surface server validation errors', async (t) => {
  const fetch = t.mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(
        JSON.stringify({ errors: ['missing date', 'invalid reference'] }),
        { status: 400 },
      ),
  );
  await assert.rejects(
    apiRequest('http://localhost/api', '/daily-reviews'),
    /missing date；invalid reference/,
  );
  assert.equal(fetch.mock.calls[0].arguments[1].method, 'GET');
  assert.ok(fetch.mock.calls[0].arguments[1].signal);
});

test('API location follows configuration, LAN host and local fallback', (t) => {
  assert.equal(
    getApiBase('https://example.test/api'),
    'https://example.test/api',
  );
  const previousWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  t.after(() => {
    if (previousWindow)
      Object.defineProperty(globalThis, 'window', previousWindow);
    else delete globalThis.window;
  });
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    writable: true,
    value: { location: { protocol: 'http:', hostname: '10.5.20.5' } },
  });
  assert.equal(getApiBase(), 'http://10.5.20.5:8765/api');
  globalThis.window = undefined;
  assert.equal(getApiBase(), 'http://127.0.0.1:8765/api');
});

test('manual records send JSON and preserve API validation messages', async (t) => {
  const fetch = t.mock.method(
    globalThis,
    'fetch',
    async () => new Response(JSON.stringify({ id: 'saved' })),
  );
  assert.deepEqual(await request('/reports', { method: 'POST', body: '{}' }), {
    id: 'saved',
  });
  assert.equal(
    fetch.mock.calls[0].arguments[1].headers.get('Content-Type'),
    'application/json',
  );
  fetch.mock.mockImplementation(
    async () =>
      new Response(
        JSON.stringify({ errors: ['missing title', 'invalid PDF'] }),
        { status: 400 },
      ),
  );
  await assert.rejects(request('/reports'), /missing title；invalid PDF/);
});

for (const scope of ['data', 'reports']) {
  test(`refresh ${scope} selects the correct sources and reports terminal progress`, async (t) => {
    const calls = [];
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      calls.push({ url, options });
      return new Response(
        JSON.stringify(
          calls.length === 1
            ? { job_id: 'test-refresh' }
            : { status: 'success', message: 'finished' },
        ),
      );
    });
    const progress = [];
    const result = await runDailyRefresh(
      'incremental',
      (job) => progress.push(job),
      scope,
    );
    assert.deepEqual(JSON.parse(calls[0].options.body), {
      mode: 'incremental',
      confirm: true,
      retry_failed: true,
      include_data: scope === 'data',
      include_macro: scope === 'data',
      include_brokers: scope === 'reports',
    });
    assert.match(calls[1].url, /\/refresh\/test-refresh$/);
    assert.equal(result.status, 'success');
    assert.equal(progress[0].message, 'finished');
  });
}

test('crawler errors remain visible and completed jobs deliver progress', async () => {
  await assert.rejects(
    awaitCrawlerResult(
      new Response(JSON.stringify({ error: 'login needed' }), { status: 403 }),
    ),
    /login needed/,
  );
  const progress = [];
  const result = await awaitCrawlerResult(
    new Response(JSON.stringify({ status: 'success', added: 2 })),
    (job) => progress.push(job),
  );
  assert.equal(result.added, 2);
  assert.equal(progress.length, 1);
  assert.match(crawlerMessage(result), /完成.*新增 2 篇/);
});

test('report cadence and numeric formatting keep their displayed meaning', () => {
  assert.equal(reportFrequency({ report_cadence: 'weekly' }), '週報');
  assert.equal(reportFrequency({ cadence: 'daily' }), '日報');
  assert.equal(reportFrequency({}), '研究報告');
  assert.equal(textValue({ unsafe: true }, 'fallback'), 'fallback');
  assert.equal(textValue(0), '0');
  assert.equal(signed(2.15, 2), '+2.15');
  assert.equal(signed(-2, 0), '-2');
});
