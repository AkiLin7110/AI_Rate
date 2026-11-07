"""Render the dashboard offline before the launcher opens the user's browser."""

from __future__ import annotations

import sys
import time
from pathlib import Path


def check_page(url: str, timeout: float) -> None:
    from playwright.sync_api import Error, sync_playwright

    from backend.runtime import browser_launch_options

    deadline = time.monotonic() + timeout

    def remaining_ms(limit: float = 5000) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("等待工作台介面與樣式逾時。")
        return min(limit, remaining * 1000)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            **browser_launch_options(),
            headless=True,
            timeout=remaining_ms(timeout * 1000),
        )
        try:
            page = browser.new_page()
            # Never wait for data, contact Bloomberg or touch a signed-in profile.
            page.route("**/api/**", lambda route: route.abort())
            while True:
                try:
                    page.goto(
                        url, wait_until="domcontentloaded", timeout=remaining_ms()
                    )
                    page.locator("#root main.rates-workspace").wait_for(
                        state="visible", timeout=remaining_ms()
                    )
                    page.get_by_role(
                        "button", name="重新連線 Bloomberg", exact=True
                    ).wait_for(state="visible", timeout=remaining_ms())
                    page.wait_for_function(
                        """() => {
                            const main = document.querySelector('#root main.rates-workspace');
                            return main && parseFloat(getComputedStyle(main).minHeight) >= innerHeight;
                        }""",
                        timeout=remaining_ms(),
                    )
                    return
                except Error as exc:
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"工作台畫面尚未就緒：{exc}") from exc
                    # A cold Vite dependency optimization may invalidate the first load.
                    time.sleep(min(0.2, max(0, deadline - time.monotonic())))
        finally:
            browser.close()


def main() -> int:
    try:
        check_page(sys.argv[1], float(sys.argv[2]))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Direct launch also works with Windows' isolated Python path configuration.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    raise SystemExit(main())
