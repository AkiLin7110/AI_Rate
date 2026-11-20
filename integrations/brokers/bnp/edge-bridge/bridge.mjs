export const ENDPOINT = 'http://127.0.0.1:8765/api/crawler/bnp/edge-session';
export const SITES = ['https://markets360.bnpparibas.com/', 'https://ssologin.bnpparibas.com/'];
const DOMAINS = new Set(['bnpparibas.com', 'markets360.bnpparibas.com', 'ssologin.bnpparibas.com']);
export async function transferCookies(getCookies, send = fetch) {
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
    throw new Error('沒有 BNP Cookie，請先在 Edge 登入 BNP Markets360。');
  const response = await send(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cookies: [...cookies.values()] }),
    signal: AbortSignal.timeout(10000),
  });
  const result = await response.json();
  if (!response.ok)
    throw new Error(
      result.error || '本機未接受 BNP 登入，請確認 Rates Desk 服務。',
    );
  return result;
}
