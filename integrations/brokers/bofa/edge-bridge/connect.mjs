import { connectEdge, connectionRequest } from './auto-connect.mjs';

const status = document.getElementById('status');
try {
  const request = connectionRequest(location.hash);
  // Remove the one-use request from the address bar before any work starts.
  history.replaceState(null, '', location.pathname);
  const result = await connectEdge({
    request,
    getCookies: (filter) => chrome.cookies.getAll(filter),
    tabs: chrome.tabs,
    messages: chrome.runtime.onMessage,
    status: (message) => {
      status.textContent = message;
    },
  });
  status.textContent = `已自動同步 ${result.count} 個 BofA Cookie；Rates Desk 正在驗證登入並接續更新。`;
} catch (error) {
  status.textContent =
    error instanceof TypeError
      ? '無法連線本機 Rates Desk，請確認服務已啟動後重新執行更新。'
      : error.message;
}
