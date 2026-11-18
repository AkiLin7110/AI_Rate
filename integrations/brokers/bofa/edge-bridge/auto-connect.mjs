import { ENDPOINT, transferCookies } from './bridge.mjs';

export const HOME = 'https://markets.ml.com/researchlibrary/global-fx-strategy';

export function connectionRequest(hash) {
  const params = new URLSearchParams(hash.replace(/^#/, ''));
  const id = params.get('request');
  const mode = params.get('mode');
  if (
    !/^[a-f0-9]{48}$/.test(id || '') ||
    !['snapshot', 'refresh'].includes(mode)
  )
    throw new Error('自動登入請求不正確，請從 Rates Desk 重新執行。');
  return { id, mode };
}

export async function connectEdge({
  request,
  getCookies,
  tabs,
  messages,
  send = fetch,
  status = () => {},
  sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  now = Date.now,
}) {
  let opened;
  let submitted = false;
  let authorizedUntil = 0;
  let listening = false;
  const approval = (message, sender, reply) => {
    if (
      message?.type === 'bofa-autofill-ready' &&
      sender.tab?.id === opened?.id &&
      sender.url?.split(/[?#]/)[0] === 'https://markets.ml.com/v2/login_page' &&
      !submitted &&
      now() < authorizedUntil
    ) {
      submitted = true;
      reply({ submit: true });
    }
    return false;
  };
  try {
    if (request.mode === 'refresh') {
      const permission = await send(ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: request.id, action: 'ready' }),
        signal: AbortSignal.timeout(10000),
      });
      if (!permission.ok || (await permission.json()).status !== 'ready')
        throw new Error('自動登入請求已失效，請從 Rates Desk 重新執行。');
      authorizedUntil = now() + 65000;
      messages?.addListener(approval);
      listening = Boolean(messages);
      status(
        '正在透過 Edge 恢復 BofA SSO；若網站要求驗證，請在開啟的 BofA 分頁完成。',
      );
      opened = await tabs.create({ url: HOME, active: true });
      const until = now() + 65000;
      let stable = 0;
      while (now() < until) {
        await sleep(1000);
        const tab = await tabs.get(opened.id);
        // Host permissions only expose BofA URLs. Do not inspect forms, passwords,
        // page contents, or any other existing tabs. The crawler verifies auth.
        if (tab.status === 'complete' && tab.url?.split(/[?#]/)[0] === HOME) {
          if (++stable >= 2) break;
        } else stable = 0;
      }
      if (stable < 2)
        throw new Error(
          'BofA 尚未完成登入或 MFA。請完成 Edge 驗證後再按更新。',
        );
    }
    status('正在自動同步 BofA 登入狀態…');
    const result = await transferCookies(getCookies, send, request.id);
    if (opened) await tabs.remove(opened.id).catch(() => {});
    return result;
  } finally {
    if (listening) messages.removeListener(approval);
  }
}
