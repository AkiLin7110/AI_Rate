import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import {
  transferCookies,
  ENDPOINT,
  SITES,
} from '../../../integrations/brokers/bofa/edge-bridge/bridge.mjs';
import {
  connectEdge,
  connectionRequest,
  HOME,
} from '../../../integrations/brokers/bofa/edge-bridge/auto-connect.mjs';

test('Edge bridge reads only BofA sites, deduplicates cookies and sends only to the local endpoint', async () => {
  const sites: string[] = [];
  const session = {
    name: 'session',
    value: 'synthetic-secret',
    domain: '.ml.com',
    path: '/',
  };
  let saved: Record<string, unknown> | undefined;
  const response = await transferCookies(
    async ({ url }: { url: string }) => {
      sites.push(url);
      return [
        session,
        { ...session, domain: 'unrelated.test' },
        {
          ...session,
          name: 'partitioned',
          partitionKey: { topLevelSite: 'https://unrelated.test' },
        },
      ];
    },
    async (url: string, options: { body: string }) => {
      assert.equal(url, ENDPOINT);
      saved = JSON.parse(options.body);
      return { ok: true, json: async () => ({ count: 1 }) };
    },
  );
  assert.deepEqual(sites, SITES);
  assert.deepEqual(saved, { cookies: [session] });
  assert.deepEqual(response, { count: 1 });
});

test('automatic bridge validates a request and syncs without a button or tab access', async () => {
  const request = connectionRequest(
    '#request=' + 'a'.repeat(48) + '&mode=snapshot',
  );
  for (const hash of [
    '',
    '#request=x&mode=snapshot',
    '#request=' + 'a'.repeat(48) + '&mode=arbitrary',
  ])
    assert.throws(() => connectionRequest(hash));
  let payload;
  await connectEdge({
    request,
    getCookies: async () => [
      { name: 'session', value: 'synthetic', domain: '.ml.com', path: '/' },
    ],
    tabs: {},
    send: async (url, options) => {
      assert.equal(url, ENDPOINT);
      payload = JSON.parse(options.body);
      return { ok: true, json: async () => ({ count: 1 }) };
    },
  });
  assert.equal(payload.request_id, request.id);
});

test('SSO renewal waits for its own BofA tab, never reads forms, and leaves MFA open on timeout', async () => {
  let clock = 0,
    reads = 0,
    removed = 0,
    sent = 0;
  let listener,
    approvals = 0;
  const message = { type: 'bofa-autofill-ready' };
  const options = {
    request: { id: 'b'.repeat(48), mode: 'refresh' },
    getCookies: async () => [
      { name: 'session', value: 'synthetic', domain: '.ml.com', path: '/' },
    ],
    tabs: {
      create: async (input) => {
        assert.equal(input.url, HOME);
        return { id: 77 };
      },
      get: async (id) => {
        assert.equal(id, 77);
        if (!reads) {
          const reply = () => {
            approvals++;
          };
          listener(
            message,
            { tab: { id: 76 }, url: 'https://markets.ml.com/v2/login_page' },
            reply,
          );
          listener(
            message,
            { tab: { id: 77 }, url: 'https://unrelated.test/' },
            reply,
          );
          assert.equal(approvals, 0);
          const sender = {
            tab: { id: 77 },
            url: 'https://markets.ml.com/v2/login_page?synthetic=true',
          };
          listener(message, sender, reply);
          listener(message, sender, reply);
          assert.equal(approvals, 1);
        }
        return {
          status: 'complete',
          url: ++reads === 1 ? 'https://fedsso.ml.com/login' : HOME,
        };
      },
      remove: async (id) => {
        assert.equal(id, 77);
        removed++;
      },
    },
    messages: {
      addListener: (callback) => {
        listener = callback;
      },
      removeListener: (callback) => {
        assert.equal(callback, listener);
      },
    },
    now: () => clock,
    sleep: async (ms) => {
      clock += ms;
    },
    send: async (_url, input) => {
      if (JSON.parse(input.body).action === 'ready')
        return { ok: true, json: async () => ({ status: 'ready' }) };
      sent++;
      return { ok: true, json: async () => ({ count: 1 }) };
    },
  };
  await connectEdge(options);
  assert.equal(reads, 3);
  assert.equal(removed, 1);
  assert.equal(sent, 1);
  clock = 0;
  options.tabs.get = async () => ({
    status: 'complete',
    url: 'https://fedsso.ml.com/login',
  });
  await assert.rejects(connectEdge(options), /MFA/);
  assert.equal(sent, 1);
  assert.equal(removed, 1);
  const create = async () => {
    throw new Error('invalid requests must never open a tab');
  };
  await assert.rejects(
    connectEdge({
      ...options,
      tabs: { ...options.tabs, create },
      send: async () => ({ ok: false }),
    }),
    /請求已失效/,
  );
});

test('Edge bridge refuses an empty session and reports local rejection without printing cookies', async () => {
  let sent = false;
  await assert.rejects(
    transferCookies(
      async () => [],
      async () => {
        sent = true;
      },
    ),
    /沒有 BofA Cookie/,
  );
  assert.equal(sent, false);
  await assert.rejects(
    transferCookies(
      async () => [
        {
          name: 'session',
          value: 'synthetic-secret',
          domain: '.ml.com',
          path: '/',
        },
      ],
      async () => ({ ok: false, json: async () => ({ error: '更新執行中' }) }),
    ),
    /更新執行中/,
  );
});

test('autofill script never reads credential values and submits only once with approval', async () => {
  let tick,
    clicks = 0,
    allowed = false,
    filled = true;
  const protectedInput = Object.defineProperty({}, 'value', {
    get() {
      throw new Error('must never read credentials');
    },
  });
  const button = {
    disabled: false,
    textContent: 'Log In',
    getAttribute: () => null,
    getClientRects: () => [{}],
    click: () => {
      clicks++;
    },
  };
  runInNewContext(
    readFileSync(
      new URL(
        '../../../integrations/brokers/bofa/edge-bridge/autofill.js',
        import.meta.url,
      ),
      'utf8',
    ),
    {
      Date: { now: () => 0 },
      setInterval: (handler) => {
        tick = handler;
        return 1;
      },
      clearInterval: () => {},
      document: {
        querySelector: () => (filled ? protectedInput : null),
        querySelectorAll: () => [button],
      },
      chrome: {
        runtime: {
          sendMessage: async (message) => {
            assert.deepEqual({ ...message }, { type: 'bofa-autofill-ready' });
            return { submit: allowed };
          },
        },
      },
    },
  );
  await tick();
  assert.equal(clicks, 0);
  allowed = true;
  filled = false;
  await tick();
  assert.equal(clicks, 0);
  filled = true;
  await tick();
  await tick();
  assert.equal(clicks, 1);
});
