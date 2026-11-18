export const ENDPOINT = 'http://127.0.0.1:8765/api/crawler/bofa/edge-session';
export const SITES = [
  'https://markets.ml.com/',
  'https://fedsso.ml.com/',
  'https://rsch.baml.com/',
  'https://research1.ml.com/',
];
const DOMAINS = new Set([
  'ml.com',
  'markets.ml.com',
  'fedsso.ml.com',
  'research1.ml.com',
  'baml.com',
  'rsch.baml.com',
]);

export async function transferCookies(getCookies, send = fetch, requestId) {
  const cookies = new Map();
  for (const site of SITES) {
    for (const cookie of await getCookies({ url: site })) {
      if (
        !DOMAINS.has(cookie.domain.replace(/^\./, '').toLowerCase()) ||
        cookie.partitionKey
      )
        continue;
      cookies.set([cookie.domain, cookie.path, cookie.name].join('|'), cookie);
    }
  }
  if (!cookies.size)
    throw new Error('沒有 BofA Cookie，請先在 Edge 登入 BofA。');
  const response = await send(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      cookies: [...cookies.values()],
      ...(requestId ? { request_id: requestId } : {}),
    }),
    signal: AbortSignal.timeout(10000),
  });
  const result = await response.json();
  if (!response.ok)
    throw new Error(
      result.error || '本機未接受 BofA 登入，請確認 Rates Desk 服務。',
    );
  return result;
}
