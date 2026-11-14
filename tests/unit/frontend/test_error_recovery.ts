import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  ApiError,
  apiRequest,
  createMutationClient,
  fetchWithTimeout,
  pollCrawlerJob,
  pollRefreshJob,
  request,
  runDailyRefresh,
} from '../../../src/shared/api-client.ts';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });

test('HTTP failures preserve status, JSON reasons and useful non-JSON fallback', async (t) => {
  for (const [response, reason] of [
    [json({ error: '登入已過期' }, 403), /登入已過期.*HTTP 403/],
    [
      json({ errors: ['缺少日期', '無效來源'] }, 422),
      /缺少日期；無效來源.*HTTP 422/,
    ],
    [
      new Response('<html>Bad gateway</html>', { status: 503 }),
      /HTTP 503.*非 JSON/,
    ],
    [new Response('', { status: 500 }), /HTTP 500/],
    [new Response('invalid'), /HTTP 200.*有效 JSON/],
  ] as const) {
    t.mock.method(globalThis, 'fetch', async () => response);
    await assert.rejects(request('/health'), reason);
  }
});

test('network, deadlines and cancellation are distinct and every request is bounded', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => {
    throw new TypeError('Failed to fetch');
  });
  await assert.rejects(
    apiRequest('http://test/api', '/health'),
    (e: ApiError) =>
      e.code === 'network' && e.retryable && e.message.includes('/health'),
  );
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    assert.ok(options.signal);
    return new Promise((_, reject) => {
      options.signal.addEventListener('abort', () =>
        reject(options.signal.reason),
      );
    });
  });
  await Promise.all([
    assert.rejects(
      fetchWithTimeout('http://test', { timeoutMs: 5 }),
      (e: ApiError) => e.code === 'timeout',
    ),
    new Promise((resolve) => setTimeout(resolve, 20)),
  ]);
  const controller = new AbortController();
  const pending = fetchWithTimeout('http://test', {
    signal: controller.signal,
  });
  controller.abort();
  await assert.rejects(
    pending,
    (e: ApiError) => e.code === 'cancelled' && !e.retryable,
  );
});

test('lost write responses and storage errors retry the same operation, successful new saves rotate keys', async (t) => {
  const keys: string[] = [];
  const committed = new Map();
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    const key = options.headers.get('X-Idempotency-Key');
    keys.push(key);
    if (!committed.has(key)) committed.set(key, { id: committed.size + 1 });
    if (keys.length === 1) throw new TypeError('response lost after commit');
    if (keys.length === 2)
      return json(
        { error: '文件儲存失敗', code: 'storage_failed', retryable: true },
        500,
      );
    return json(committed.get(key));
  });
  const save = createMutationClient('http://test/api');
  await assert.rejects(save('/trade-sheets', { title: 'plan' }));
  await assert.rejects(
    save('/trade-sheets', { title: 'plan' }),
    /文件儲存失敗/,
  );
  assert.deepEqual(await save('/trade-sheets', { title: 'plan' }), { id: 1 });
  assert.equal(committed.size, 1);
  await save('/trade-sheets', { title: 'plan' });
  assert.equal(committed.size, 2);
  assert.equal(keys[0], keys[1]);
  assert.equal(keys[1], keys[2]);
  assert.notEqual(keys[2], keys[3]);
});

test('editing an uncertain operation starts a new key', async (t) => {
  const keys = [];
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    keys.push(options.headers.get('X-Idempotency-Key'));
    throw new TypeError('offline');
  });
  const save = createMutationClient('http://test');
  await assert.rejects(save('/positions', { quantity: 1 }));
  await assert.rejects(save('/positions', { quantity: 2 }));
  assert.notEqual(keys[0], keys[1]);
});

test('refresh polling resumes the same job after transient errors and preserves terminal failures', async (t) => {
  const urls: string[] = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    urls.push(url);
    assert.equal(options.method, 'GET');
    if (urls.length < 3) throw new TypeError('offline');
    return json({
      id: 'same-job',
      status: 'partial',
      message: 'ONS：來源逾時',
    });
  });
  const progress = [];
  const result = await pollRefreshJob('same-job', (job) => progress.push(job), {
    intervalMs: 0,
  });
  assert.equal(result.status, 'partial');
  assert.match(result.message, /ONS/);
  assert.equal(new Set(urls).size, 1);
  assert.equal(progress.length, 1);
});

test('permanent polling failure, timeout and unknown state do not start another job', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => {
    throw new TypeError('offline');
  });
  await assert.rejects(
    pollRefreshJob('retained-job', undefined, { intervalMs: 0 }),
    (e) => e.jobId === 'retained-job' && /再按更新/.test(e.message),
  );
  await assert.rejects(
    pollRefreshJob('retained-job', undefined, { timeoutMs: 0 }),
    /逾時/,
  );
  t.mock.method(globalThis, 'fetch', async () =>
    json({ status: 'unexpected' }),
  );
  await assert.rejects(pollRefreshJob('retained-job'), /未知的工作狀態/);
  t.mock.method(globalThis, 'fetch', async () =>
    json({ error: 'job not found' }, 404),
  );
  await assert.rejects(pollRefreshJob('retained-job'), /HTTP 404/);
});

test('refresh button recovers a saved job without posting another refresh', async (t) => {
  const storage = new Map([
    ['http://127.0.0.1:8765/api:refresh:data', 'saved-job'],
  ]);
  const old = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage');
  Object.defineProperty(globalThis, 'sessionStorage', {
    configurable: true,
    value: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: (key) => storage.delete(key),
    },
  });
  t.after(() => {
    if (old) Object.defineProperty(globalThis, 'sessionStorage', old);
    else delete globalThis.sessionStorage;
  });
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.match(url, /refresh\/saved-job$/);
    assert.equal(options.method, 'GET');
    return json({ id: 'saved-job', status: 'success' });
  });
  assert.equal((await runDailyRefresh()).status, 'success');
  assert.equal(storage.size, 0);
});

test('report refresh waits for an active data job then runs its own sources', async (t) => {
  const calls = [];
  let posts = 0;
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({ url, options });
    if (options.method === 'POST') {
      assert.equal(JSON.parse(options.body).include_brokers, true);
      assert.equal(JSON.parse(options.body).include_data, false);
      if (++posts === 1)
        return json(
          { code: 'refresh_busy', error: '每日刷新執行中', job_id: 'data-job' },
          409,
        );
      return json({ job_id: 'reports-job' }, 202);
    }
    if (url.endsWith('/refresh/data-job'))
      return json({
        id: 'data-job',
        status: 'failed',
        message: '數據來源逾時',
      });
    assert.match(url, /\/refresh\/reports-job$/);
    return json({ id: 'reports-job', status: 'success', message: '券報完成' });
  });
  const progress = [];
  const result = await runDailyRefresh(
    'incremental',
    (job) => progress.push(job),
    'reports',
  );
  assert.equal(result.id, 'reports-job');
  assert.equal(result.status, 'success');
  assert.equal(posts, 2);
  assert.ok(
    progress.some((job) => /等候.*券報.*數據來源逾時/.test(job.message)),
  );
  assert.notEqual(
    calls[0].options.headers.get('X-Idempotency-Key'),
    calls[2].options.headers.get('X-Idempotency-Key'),
  );
});

test('refresh preserves unrelated conflicts and never starts while blocker polling fails', async (t) => {
  for (const body of [
    { error: '識別碼衝突' },
    { code: 'refresh_busy', error: '工作正在啟動', job_id: null },
  ]) {
    const fetch = t.mock.method(globalThis, 'fetch', async () =>
      json(body, 409),
    );
    await assert.rejects(
      runDailyRefresh('incremental', undefined, 'reports'),
      /HTTP 409/,
    );
    assert.equal(fetch.mock.calls.length, 1);
    fetch.mock.restore();
  }
  let posts = 0;
  t.mock.method(globalThis, 'fetch', async (_url, options) => {
    if (options.method === 'POST') {
      posts++;
      return json(
        { code: 'refresh_busy', error: 'busy', job_id: 'blocked-data-job' },
        409,
      );
    }
    return json({ error: '工作不存在' }, 404);
  });
  await assert.rejects(
    runDailyRefresh('incremental', undefined, 'reports'),
    (error) =>
      error.jobId === 'blocked-data-job' && /HTTP 404/.test(error.message),
  );
  assert.equal(posts, 1);
});

test('refresh queue has a deadline instead of retrying busy jobs indefinitely', async (t) => {
  let reads = 0;
  t.mock.method(Date, 'now', () => (reads++ === 0 ? 0 : 2 * 60 * 60 * 1000));
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    json(
      {
        code: 'refresh_busy',
        error: 'busy',
        job_id: 'long-data-job',
      },
      409,
    ),
  );
  await assert.rejects(
    runDailyRefresh('incremental', undefined, 'reports'),
    (error) =>
      error.jobId === 'long-data-job' && /等候其他更新逾時/.test(error.message),
  );
  assert.equal(fetch.mock.calls.length, 1);
});

test('missing refresh job identity stops without repeatedly creating jobs', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    json({ status: 'queued' }, 202),
  );
  await assert.rejects(
    runDailyRefresh('incremental', undefined, 'reports'),
    (error: ApiError) => error.code === 'invalid_response',
  );
  assert.equal(fetch.mock.calls.length, 1);
});

test('crawler polling retains job identity, retries transient failures and exposes HTTP reasons', async (t) => {
  let count = 0;
  t.mock.method(globalThis, 'fetch', async () => {
    if (++count === 1) throw new TypeError('offline');
    return json({ job_id: 'crawler-1', state: 'finished', status: 'success' });
  });
  assert.equal(
    (
      await pollCrawlerJob(
        { job_id: 'crawler-1', state: 'running', status: 'running' },
        undefined,
        { intervalMs: 0 },
      )
    ).status,
    'success',
  );
  t.mock.method(globalThis, 'fetch', async () =>
    json({ error: '工作已不存在' }, 404),
  );
  await assert.rejects(
    pollCrawlerJob(
      { job_id: 'crawler-1', state: 'running', status: 'running' },
      undefined,
      { intervalMs: 0 },
    ),
    /工作已不存在.*HTTP 404/,
  );
});

test('body timeouts and disconnects preserve transport causes after headers arrive', async (t) => {
  for (const [failure, code] of [
    [new DOMException('body timeout', 'TimeoutError'), 'timeout'],
    [new TypeError('connection reset mid-body'), 'network'],
  ] as const) {
    const response = json({});
    response.json = async () => {
      throw failure;
    };
    t.mock.method(globalThis, 'fetch', async () => response);
    await assert.rejects(
      request('/refresh/job'),
      (e: ApiError) => e.code === code && e.retryable,
    );
  }
  const controller = new AbortController();
  const response = json({});
  response.json = async () => {
    controller.abort();
    throw new DOMException('aborted', 'AbortError');
  };
  t.mock.method(globalThis, 'fetch', async () => response);
  await assert.rejects(
    request('/health', { signal: controller.signal }),
    (e: ApiError) => e.code === 'cancelled',
  );
});

test('malformed success after a committed save retains the key for retry', async (t) => {
  const keys = [];
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    keys.push(options.headers.get('X-Idempotency-Key'));
    return keys.length === 1
      ? new Response('{truncated', { status: 201 })
      : json({ id: 'one' });
  });
  const save = createMutationClient('http://test');
  await assert.rejects(save('/reports', { title: 'same' }), /有效 JSON/);
  assert.deepEqual(await save('/reports', { title: 'same' }), { id: 'one' });
  assert.equal(keys[0], keys[1]);
});
