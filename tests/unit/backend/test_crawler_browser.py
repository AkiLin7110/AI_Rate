"""Real DOM regression tests for the observed portal card shapes (no logins)."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest

from playwright.sync_api import sync_playwright

from backend.crawlers.portal_worker import date_from_text
from backend.crawlers.recurring_reports import collect_cards
from backend.runtime import browser_launch_options


class PortalCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(**browser_launch_options(), headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.page = self.browser.new_page()

    def tearDown(self):
        self.page.close()

    def test_ms_relative_links_and_suggestions(self):
        self.page.set_content(
            """<base href="https://ny.matrix.ms.com/">
          <a href="">European Economics Weekly</a>
          <div class="card"><h3><a class="search-report-title" href="/eqr/article/webapp/123?ch=rp">A Fed in Motion</a></h3></div>"""
        )
        rows = collect_cards(self.page, "ms")
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            rows[0]["href"], "https://ny.matrix.ms.com/eqr/article/webapp/123?ch=rp"
        )

    def test_nomura_dates_do_not_bleed_between_cards(self):
        self.page.set_content(
            """<base href="https://www.nomuranow.com/">
          <section><a href="/research/japi/publication/banner">Survey</a></section>
          <div class="card"><a href="/research/japi/publication/1">US Daily Commentary</a><time>21 September 2026</time></div>
          <div class="card"><a href="/research/japi/publication/2">US Daily Commentary</a><time>22 September 2026</time></div>"""
        )
        rows = collect_cards(self.page, "nomura")
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            [date_from_text(r["context"]) for r in rows], ["2026-09-21", "2026-09-22"]
        )

    def test_hsbc_uses_report_row_not_navigation(self):
        self.page.set_content(
            """<base href="https://www.research.hsbc.com/">
          <a href="/R/navigation">Not a report</a>
          <table><tr><td>21-Sep-26</td><td><a href="/R/10/abc">Global Credit Weekly</a></td></tr></table>"""
        )
        rows = collect_cards(self.page, "hsbc")
        self.assertEqual(len(rows), 1)
        self.assertEqual(date_from_text(rows[0]["context"]), "2026-09-21")


if __name__ == "__main__":
    unittest.main()
