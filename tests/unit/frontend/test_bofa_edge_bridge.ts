import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  transferCookies,
  ENDPOINT,
  SITES,
} from '../../../integrations/brokers/bofa/edge-bridge/bridge.mjs';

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
