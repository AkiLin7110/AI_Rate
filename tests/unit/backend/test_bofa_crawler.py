"""Offline BofA contract/DOM regressions; all accounts and PDFs are synthetic."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend.crawlers import bofa_reports as bofa
from backend.crawlers import crawler_jobs as jobs
from backend.crawlers import home_reports as home
from backend.crawlers.bofa_series import SERIES, report_identity, series_name
from backend.crawlers.home_reports import HomeRun, source_identity
from backend.crawlers.portal_worker import is_relevant_report, persistent, prepare_item
from backend.crawlers.sync_state import CrawlFailure, safe_url
from backend.runtime import browser_launch_options


def pdf_content(name="Liquid Insight", subtitle="Synthetic funding update"):
    output = io.BytesIO()
    canvas = Canvas(output)
    canvas.setTitle(name)
    canvas.drawString(30, 760, "BofA Global Research")
    canvas.drawString(30, 740, name)
    canvas.drawString(30, 720, subtitle)
    canvas.drawString(30, 700, "16 November 2026")
    canvas.save()
    return output.getvalue()


class BofaContractTests(unittest.TestCase):
    def test_only_requested_series_are_eligible_and_classified(self):
        for title, ac in [
            ("LIQUID  Insight: Funding", "fx_swap"),
            ("Global FX weekly – Dollar", "forex"),
        ]:
            self.assertTrue(is_relevant_report("bofa", title))
            item = prepare_item(
                "bofa", dict(title=title, asset_class="bond", cadence="daily")
            )
            self.assertEqual(item["asset_class"], ac)
            self.assertEqual(item["cadence"], "weekly" if ac == "forex" else "")
        for title in [
            "Global Rates Weekly",
            "Conference Call: Liquid Insight",
            "Liquid Insightful",
            "FX Watch",
            "Global FX Weekly podcast",
        ]:
            self.assertFalse(is_relevant_report("bofa", title), title)
        self.assertTrue(is_relevant_report("hsbc", "Global Rates Weekly"))
        self.assertEqual(
            prepare_item("bofa", dict(title="Liquid Insight: Precious metals"))[
                "asset_class"
            ],
            "fx_swap",
        )
        self.assertFalse(
            is_relevant_report("bofa", "Liquid Insight: Funding", "equities")
        )
        with self.assertRaises(ValueError):
            prepare_item("bofa", dict(title="FX Watch"))

    def test_report_identity_keeps_q_and_redacts_personal_access_parameters(self):
        urls = [
            f"https://rsch.baml.com/{path}?q=synthetic-id&e=reader%40example.test&h=private&cmd=PDF#section"
            for path in ["report", "r"]
        ]
        for url in urls:
            self.assertEqual(report_identity(url), "synthetic-id")
            self.assertEqual(source_identity("bofa", url), "synthetic-id")
            self.assertEqual(
                safe_url(url), "https://rsch.baml.com/report?q=synthetic-id"
            )
        self.assertNotEqual(
            source_identity("bofa", urls[0]),
            source_identity("bofa", urls[0].replace("synthetic-id", "other-id")),
        )
        self.assertNotIn("q=", safe_url("https://unrelated.test/?q=secret&e=private"))
        self.assertEqual(
            report_identity("https://rsch.baml.com.evil.test/report?q=x"), ""
        )

    def test_original_pdf_is_classified_and_duplicate_ingest_is_idempotent(self):
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            for name, ac in SERIES.items():
                item = fixture.artifact("bofa")
                Path(item["path"]).write_bytes(pdf_content(name))
                item.update(
                    title=name + ": Synthetic funding update",
                    published_date="2026-11-16",
                    asset_class="bond",
                    source_url="https://rsch.baml.com/report?q=synthetic-id&e=reader%40example.test&h=private",
                )
                first = jobs.import_artifacts("bofa", [item], preserve_existing=True)
                second = jobs.import_artifacts("bofa", [item], preserve_existing=True)
                self.assertEqual(first[1], [])
                self.assertEqual((first[2], second[2], second[3]), (1, 0, 0))
                self.assertEqual(first[0][0]["asset_class"], ac)
                self.assertEqual(first[0][0]["source_name"], "BofA")
                self.assertNotIn("private", first[0][0]["source_url"])
            with sqlite3.connect(fixture.db) as conn:
                self.assertEqual(
                    conn.execute("select count(*) from reports").fetchone()[0], 2
                )
            item["title"] = "Liquid Insight: Synthetic funding update"
            self.assertTrue(jobs.import_artifacts("bofa", [item])[1])
            item["title"] = "Conference Call: Liquid Insight"
            self.assertTrue(jobs.import_artifacts("bofa", [item])[1])
            Path(item["path"]).write_bytes(b"<html>Sign in</html>")
            self.assertTrue(jobs.import_artifacts("bofa", [item])[1])
        finally:
            fixture.tearDown()


class BofaDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(**browser_launch_options(), headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "downloads").mkdir()

    def run_state(self):
        run = HomeRun(
            "bofa",
            self.root,
            SimpleNamespace(
                target_date="", keyword="", result=str(self.root / "result.json")
            ),
        )
        run.window.update(start_date="2026-11-01", end_date="2026-11-17")
        return run

    def test_series_archive_follows_real_controls_and_never_downloads_conference_calls(
        self,
    ):
        def row(series, title, day):
            return f"<tr><td><a>{series}<span> Report title {series} with report sub title {title} opens in a new window</span></a></td><td>{day}-Nov-2026 12:00:00 AM</td></tr>"

        def portal(route):
            query = parse_qs(urlsplit(route.request.url).query)
            number = int(query.get("page", ["0"])[0])
            if not number:
                content = (
                    "<table>"
                    + row("Liquid Insight", "Synthetic funding update", 16)
                    + "</table><a href=\"javascript:submitMorePage('0','Liquid%2520Insight')\">read more reports</a><script>function submitMorePage(){location.href=\"?page=1\"}</script>"
                )
            else:
                content = (
                    f"<div>PAGE {number}/2</div><table>"
                    + row(
                        "Liquid Insight",
                        (
                            "Synthetic funding update"
                            if number == 1
                            else "Older funding update"
                        ),
                        16 if number == 1 else 15,
                    )
                    + row("Conference Call", "Liquid Insight reminder", 16)
                    + "</table>"
                )
                if number == 1:
                    content += '<a aria-label="go to Next page" href="?page=2">Next</a>'
            route.fulfill(body=content, content_type="text/html")

        self.page.route("https://markets.ml.com/**", portal)
        run = self.run_state()
        seen = []

        def fetch(run, context, page, row):
            seen.append(row["title"])
            row["href"] = f"https://rsch.baml.com/report?q=synthetic-{len(seen)}"
            return pdf_content(subtitle=row["title"].split(": ", 1)[1])

        with (
            patch.object(bofa, "fetch_pdf", side_effect=fetch),
            patch.object(jobs, "validate_artifact"),
        ):
            bofa.scan_series(run, self.context, self.page, "Liquid Insight")
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(series_name(title) == "Liquid Insight" for title in seen))
        self.assertEqual(len(run.items), 2)
        self.assertTrue(all(item["asset_class"] == "fx_swap" for item in run.items))
        self.assertTrue(
            any(
                doc["reason"] == "outside_requested_series"
                for doc in run.documents.values()
            )
        )
        # Recreate a coordinator continuation using the actual saved record
        # format and verified files. Signed q URLs only appear after download.
        saved = {"scope_key": run.scope, "result_json": json.dumps(run.result())}
        resumed = self.run_state()
        with patch.object(home, "read_state", return_value=saved):
            resumed.restore_progress()
        self.assertTrue(resumed.window["continuation"])
        with patch.object(
            bofa,
            "fetch_pdf",
            side_effect=AssertionError(
                "verified frozen-scan PDF must not download again"
            ),
        ):
            bofa.scan_series(resumed, self.context, self.page, "Liquid Insight")
        self.assertEqual(resumed.counts["duplicates"], 2)
        self.assertEqual(resumed.counts["downloaded"], 0)
        self.assertFalse(
            any(d["disposition"] == "pending" for d in resumed.documents.values())
        )
        duplicates = [
            d for d in resumed.documents.values() if d["disposition"] == "duplicate"
        ]
        self.assertEqual(len(duplicates), 2)
        self.assertTrue(
            all(
                d["url"].startswith("https://rsch.baml.com/report?q=")
                for d in duplicates
            )
        )

    def test_missing_pagination_and_auth_failures_never_claim_full_coverage(self):
        self.page.set_content("<div>30 Documents Showing 1-25</div>")
        self.assertFalse(bofa.snapshot(self.page)["empty"])
        for content, code in [
            ('<input type="password">', "auth_required"),
            (
                '<a aria-label="Report title Liquid Insight with report sub title Funding opens in a new window">Funding</a>',
                "coverage_incomplete",
            ),
        ]:

            def serve(route):
                route.fulfill(body=content, content_type="text/html")

            self.page.route("https://markets.ml.com/**", serve)
            run = self.run_state()
            with self.assertRaises(CrawlFailure) as raised:
                bofa.scan_series(run, self.context, self.page, "Liquid Insight")
            self.assertEqual(raised.exception.code, code)
            self.assertFalse(run.result()["coverage_complete"])
            self.page.unroute("https://markets.ml.com/**")

    def test_original_pdf_control_is_used_instead_of_html_or_an_unrelated_attachment(
        self,
    ):
        html = '<h1>Research report</h1><a href="https://rsch.baml.com/r?q=synthetic-pdf&e=reader%40example.test&h=private">PDF</a>'
        self.context.route(
            "https://rsch.baml.com/**",
            lambda route: route.fulfill(body=html, content_type="text/html"),
        )
        self.page.set_content(
            '<a data-bofa-report="0" href="https://rsch.baml.com/report?q=synthetic-article" target="_blank">Liquid Insight: Synthetic funding update</a>'
        )
        run = self.run_state()
        row = dict(title="Liquid Insight: Synthetic funding update", element="0")
        pdf = pdf_content()
        calls = []

        def request(context, url):
            calls.append(url)
            return pdf if "cmd=PDF" in url else None

        with patch.object(bofa, "request_pdf", side_effect=request):
            self.assertEqual(bofa.fetch_pdf(run, self.context, self.page, row), pdf)
        self.assertIn("q=synthetic-pdf", calls[-1])
        self.assertEqual(len(self.context.pages), 1)

    def test_saved_session_survives_browser_restart(self):
        (self.root / "state").mkdir()
        with persistent(self.pw, self.root, False) as context:
            context.add_cookies(
                [
                    dict(
                        name="synthetic-session",
                        value="fixture",
                        domain="markets.ml.com",
                        path="/",
                        httpOnly=True,
                        secure=True,
                    )
                ]
            )
        with persistent(self.pw, self.root, False) as context:
            cookies = context.cookies("https://markets.ml.com/")
            self.assertTrue(
                any(
                    c["name"] == "synthetic-session" and c["expires"] == -1
                    for c in cookies
                )
            )
        self.assertEqual(
            (self.root / "state/browser-state.json").stat().st_mode & 0o777, 0o600
        )


if __name__ == "__main__":
    unittest.main()
