export const ENDPOINT = 'http://127.0.0.1:8765/api/crawler/sc/edge-session';
export const SITES = ['https://research.sc.com/'];
const DOMAINS = new Set(['sc.com', 'research.sc.com']);
export async function transferCookies(getCookies, send = fetch) {
  const cookies = new Map();
  for (const site of SITES) {
    for (const cookie of await getCookies({ url: site })) {
      if (
        !DOMAINS.has(cookie.domain.replace(/^\./, '').toLowerCase()) ||
        cookie.partitionKey ||
        (cookie.domain.toLowerCase() === 'sc.com' && cookie.hostOnly)
      )
        continue;
      cookies.set([cookie.domain, cookie.path, cookie.name].join('|'), cookie);
    }
  }
  if (!cookies.size)
    throw new Error('沒有 渣打 Cookie，請先在 Edge 登入 Standard Chartered。');
  const response = await send(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cookies: [...cookies.values()] }),
    signal: AbortSignal.timeout(10000),
  });
  const result = await response.json();
  if (!response.ok)
    throw new Error(
      result.error || '本機未接受 渣打 登入，請確認 Rates Desk 服務。',
    );
  return result;
}
