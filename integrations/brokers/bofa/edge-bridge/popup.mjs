import { transferCookies } from './bridge.mjs';

const button = document.getElementById('save');
const status = document.getElementById('status');
button.addEventListener('click', async () => {
  button.disabled = true;
  status.textContent = '正在保存 BofA 登入…';
  try {
    const result = await transferCookies((filter) =>
      chrome.cookies.getAll(filter),
    );
    status.textContent = `已保存 ${result.count} 個 BofA Cookie。請回 Rates Desk 更新 BofA 研報。`;
  } catch (error) {
    status.textContent =
      error instanceof TypeError
        ? '無法連線本機 Rates Desk，請確認 127.0.0.1:8765 服務已啟動。'
        : error.message;
  } finally {
    button.disabled = false;
  }
});
