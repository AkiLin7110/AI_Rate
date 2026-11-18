// Only browser-autofilled credentials; never read input values or store secrets.
// The request page approves at most one submit in its own newly opened tab.
(() => {
  let waiting = false;
  let submitted = false;
  const until = Date.now() + 65000;
  const timer = setInterval(async () => {
    if (Date.now() > until || submitted) return clearInterval(timer);
    if (waiting) return;
    const password = document.querySelector(
      'input[type="password"]:-webkit-autofill',
    );
    const user = document.querySelector(
      'input:not([type="password"]):-webkit-autofill',
    );
    const button = [
      ...document.querySelectorAll('button, input[type="submit"]'),
    ].find((el) =>
      /^(login button|log\s?in)$/i.test(
        (el.getAttribute('aria-label') || el.textContent || '').trim(),
      ),
    );
    if (
      !password ||
      !user ||
      !button ||
      button.disabled ||
      !button.getClientRects().length
    )
      return;
    waiting = true;
    try {
      const response = await chrome.runtime.sendMessage({
        type: 'bofa-autofill-ready',
      });
      if (response?.submit) {
        submitted = true;
        button.click();
      }
    } catch {
      /* Outside a pending login task, do nothing. */
    } finally {
      waiting = false;
    }
  }, 500);
})();
