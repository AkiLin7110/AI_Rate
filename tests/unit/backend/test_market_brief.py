"""Official publication dates and daily market context must remain distinct."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from backend.market import market_brief as brief
from tests.unit.backend.test_error_recovery import handler

NOW = datetime(2026, 12, 4, 2, tzinfo=timezone.utc)


def feed(title="Policy statement", link=None, pub="Thu, 03 Dec 2026 22:00:00 GMT"):
    link = link or "https://www.federalreserve.gov/newsevents/statement.htm"
    return (
        f"<rss><channel><item><title>{title}</title><link>{link}</link>"
        f"<pubDate>{pub}</pubDate><description>&lt;p&gt;Official summary&lt;/p&gt;"
        "&lt;script&gt;bad()&lt;/script&gt;</description></item></channel></rss>"
    ).encode()


def point(day, value):
    return dict(
        observation_date=day,
        value=value,
        source="bloomberg",
        source_run_id=f"receipt-{day}",
        received_at=day + "T22:00:00Z",
    )


class MarketBriefTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cache = patch.object(brief, "CACHE", Path(self.folder.name) / "brief.json")
        self.cache.start()
        self.addCleanup(self.cache.stop)
        clock = patch.object(brief, "now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        state = patch.object(brief, "_refresh", {"running": False, "message": "idle"})
        state.start()
        self.addCleanup(state.stop)
        self.source = brief.SOURCES[0]

    def rows(self):
        return brief.parse_feed(feed(), self.source, NOW)

    def save(self, **extra):
        brief.write_cache(dict(version=1, items=self.rows(), sources={}, **extra))

    def test_utc_taipei_and_local_market_dates_are_not_conflated(self):
        row = self.rows()[0]
        self.assertEqual(row["published_date"], "2026-12-04")
        self.assertEqual(row["market_date"], "2026-12-03")
        self.assertEqual(row["published_at"], "2026-12-03T22:00:00+00:00")
        self.assertEqual(row["market_timezone"], "America/New_York")
        self.assertEqual(row["summary"], "Official summary")
        self.assertIn("GMT", row["published_at_raw"])

    def test_unsafe_foreign_undated_and_future_articles_are_rejected(self):
        for link, pub in [
            ("javascript:alert(1)", "Thu, 03 Dec 2026 22:00:00 GMT"),
            ("https://evil.example/news", "Thu, 03 Dec 2026 22:00:00 GMT"),
            (
                "https://www.federalreserve.gov@evil.example/news",
                "Thu, 03 Dec 2026 22:00:00 GMT",
            ),
            (None, "Thu, 03 Dec 2026 22:00:00"),
            (None, "invalid date"),
            (None, "Sat, 05 Dec 2026 22:00:00 GMT"),
        ]:
            with self.subTest(link=link, pub=pub), self.assertRaises(ValueError):
                brief.parse_feed(feed(link=link, pub=pub), self.source, NOW)
        self.assertIsNone(brief.safe_url("https://[invalid"))

    def test_xml_entities_html_responses_and_oversize_fail_closed(self):
        for content in [
            b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss><channel/></rss>',
            b"<html>permission denied</html>",
            b"x" * (brief.MAX_BYTES + 1),
        ]:
            with self.subTest(content=content[:30]), self.assertRaises(ValueError):
                brief.parse_feed(content, self.source, NOW)

    def test_same_article_has_one_identity_across_official_feeds(self):
        first = self.rows()[0]
        second = brief.parse_feed(feed(), brief.SOURCES[1], NOW)[0]
        self.assertEqual(first["id"], second["id"])
        self.assertNotEqual(first["source_id"], second["source_id"])

    def test_advance_rss_date_is_not_mistaken_for_the_document_day_reaction(self):
        rows = brief.parse_feed(
            feed(
                link="https://www.federalreserve.gov/newsevents/testimony/bowman20261201a.htm",
                pub="Mon, 30 Nov 2026 05:00:00 GMT",
            ),
            self.source,
            NOW,
        )
        brief.write_cache(dict(version=1, items=rows, sources={}))
        histories = {
            "PRODUCT_US_GOVT_10Y": [point("2026-11-27", 4), point("2026-11-30", 4.01)]
        }
        with (
            patch.object(
                brief.products, "load_product_histories", return_value=histories
            ),
            patch.object(brief, "local_reports", return_value=[]),
        ):
            row = brief.snapshot("2026-12-04", 7)["items"][0]
        self.assertIn("2026-12-01", row["publication_date_warning"])
        self.assertEqual(row["market_date"], "2026-11-30")
        for reaction in row["reactions"]:
            self.assertEqual(reaction["status"], "publication_date_mismatch")
            self.assertIsNone(reaction["change"])

    def test_rates_are_bp_and_fx_equity_are_percentage_changes_with_receipts(self):
        histories = {
            "PRODUCT_US_GOVT_10Y": [point("2026-12-02", 4), point("2026-12-03", 4.05)],
            "PRODUCT_US_EQUITY": [point("2026-12-02", 100), point("2026-12-03", 102)],
            "PRODUCT_DXY": [point("2026-12-02", 100), point("2026-12-03", 99)],
        }
        rows = brief.market_context("Global", "2026-12-03", histories)
        for row, expected, unit in zip(rows, (5, 2, -1), ("bp", "%", "%")):
            self.assertEqual(row["status"], "available")
            self.assertAlmostEqual(row["change"], expected)
            self.assertEqual(row["unit"], unit)
            self.assertEqual(row["source_run_id"], "receipt-2026-12-03")
            self.assertEqual(row["previous_source_run_id"], "receipt-2026-12-02")
        self.assertEqual(rows[0]["ticker"], "USGG10YR Index")

    def test_stale_future_sparse_and_invalid_observations_do_not_create_reactions(self):
        series = "PRODUCT_US_GOVT_10Y"
        for points, expected in [
            ([point("2026-11-13", 4)], "missing_day"),
            ([point("2026-12-03", 4)], "missing_baseline"),
            ([point("2026-12-01", 4), point("2026-12-03", 4.05)], "gap"),
            ([point("2026-12-04", 4)], "missing_day"),
            (
                [point("2026-12-02", 4), point("2026-12-03", float("nan"))],
                "missing_day",
            ),
        ]:
            with self.subTest(expected=expected):
                row = brief.market_context("Global", "2026-12-03", {series: points})[0]
                self.assertEqual(row["status"], expected)
                self.assertIsNone(row["change"])
                if expected == "missing_day":
                    self.assertIsNone(row["value"])
        rows = brief.market_context(
            "Global",
            "2026-12-07",
            {series: [point("2026-12-04", 4), point("2026-12-07", 4.01)]},
        )
        self.assertEqual(rows[0]["status"], "available")

    def test_snapshot_uses_publication_day_filters_not_fetch_day_and_reads_only(self):
        self.save()
        with (
            patch.object(brief.products, "load_product_histories", return_value={}),
            patch.object(brief, "local_reports", return_value=[]),
            patch.object(brief, "fetch_feed") as fetch,
        ):
            result = brief.snapshot("2026-12-04", "1")
            self.assertEqual(len(result["items"]), 1)
            self.assertEqual(result["items"][0]["reactions"][0]["date"], "2026-12-03")
            self.assertEqual(brief.snapshot("2026-12-03", 1)["items"], [])
            fetch.assert_not_called()
        for day, span in [
            ("2026-12-05", 1),
            ("bad", 7),
            ("2026-12-04", True),
            (None, 30),
        ]:
            with self.subTest(day=day, span=span), self.assertRaises(ValueError):
                brief.snapshot(day, span)

    def test_partial_refresh_retains_old_sources_and_original_first_seen(self):
        self.save()
        first_seen = self.rows()[0]["first_seen_at"]
        newer = copy.deepcopy(self.rows())
        newer[0]["first_seen_at"] = "2026-12-04T03:00:00+00:00"
        newer[0]["title"] = "Updated title"
        cache = brief.read_cache()
        cache["sources"]["boe-news"] = dict(last_success="2026-12-03T00:00:00+00:00")
        brief.write_cache(cache)

        def fetch(source):
            if source["id"] == "fed-news":
                return newer, "test-sha"
            raise RuntimeError("official source temporarily unavailable")

        with patch.object(brief, "fetch_feed", side_effect=fetch):
            brief._run_refresh()
        saved = brief.read_cache()
        self.assertEqual(saved["items"][0]["first_seen_at"], first_seen)
        self.assertEqual(saved["items"][0]["title"], "Updated title")
        self.assertEqual(
            saved["sources"]["boe-news"]["last_success"], "2026-12-03T00:00:00+00:00"
        )
        self.assertIn("unavailable", saved["sources"]["boe-news"]["error"])
        self.assertFalse(brief._refresh["running"])
        self.assertIn(f"{len(brief.SOURCES) - 1} 個失敗", brief._refresh["message"])

    def test_refresh_is_single_flight_and_respects_cache_cooldown(self):
        with patch.object(brief.threading, "Thread") as thread:
            self.assertTrue(brief.request_refresh()["running"])
            self.assertTrue(brief.request_refresh(True)["running"])
            thread.assert_called_once()
        brief._refresh = {"running": False, "message": "idle"}
        self.save(refreshed_at=(NOW - timedelta(minutes=2)).isoformat())
        cache = brief.read_cache()
        cache["sources"] = {
            source["id"]: {"attempted_at": NOW.isoformat()} for source in brief.SOURCES
        }
        brief.write_cache(cache)
        with patch.object(brief.threading, "Thread") as thread:
            refreshed = brief.request_refresh()
            self.assertFalse(refreshed["running"])
            self.assertEqual(refreshed, brief._refresh)
            thread.assert_not_called()
        with self.assertRaises(ValueError):
            brief.request_refresh("true")

    def test_live_download_disabled_in_tests_and_stream_size_is_bounded(self):
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            brief.fetch_feed(self.source)
        response = Mock(status_code=200)
        response.iter_content.return_value = [b"x" * (brief.MAX_BYTES + 1)]
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        with (
            patch.dict("os.environ", {"RATES_TESTING": "0"}),
            patch.object(brief.requests, "get", return_value=response) as get,
            self.assertRaisesRegex(ValueError, "大小"),
        ):
            brief.fetch_feed(self.source)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("verify", get.call_args.kwargs)

    def test_http_read_refresh_and_invalid_parameters_do_not_persist_documents(self):
        value = handler("/api/market-brief?as_of=2026-12-04&days=1")
        with (
            patch.object(brief, "snapshot", return_value={"items": []}) as snapshot,
            patch("backend.api.http_server.persist_runtime_documents") as persist,
        ):
            value.do_GET()
            snapshot.assert_called_once_with("2026-12-04", "1")
            self.assertEqual(value.response_status, 200)
            persist.assert_not_called()
        value = handler("/api/market-brief/refresh", {"force": True})
        with patch.object(brief, "request_refresh", return_value={"running": True}):
            value.do_POST()
        self.assertEqual(value.response_status, 202)
        invalid = handler("/api/market-brief?as_of=bad")
        invalid.do_GET()
        self.assertEqual(invalid.response_status, 422)

    def test_corrupt_cache_is_visible_and_can_be_replaced_atomically(self):
        brief.CACHE.write_text("not json")
        with patch.object(brief, "local_reports", return_value=[]):
            result = brief.snapshot()
        self.assertEqual(result["items"], [])
        self.assertTrue(result["warnings"])
        self.save()
        self.assertEqual(json.loads(brief.CACHE.read_text())["version"], 1)
        self.assertEqual(len(list(brief.CACHE.parent.iterdir())), 1)

    def test_cache_schema_and_local_dates_cannot_be_silently_relabelled(self):
        for change in ({"items": None}, {"sources": []}):
            self.save()
            cache = brief.read_cache()
            cache.update(change)
            brief.CACHE.write_text(json.dumps(cache))
            with self.subTest(change=change), self.assertRaises(ValueError):
                brief.read_cache()
        self.save()
        cache = brief.read_cache()
        cache["items"][0]["market_date"] = "2026-12-04"
        brief.CACHE.write_text(json.dumps(cache))
        with self.assertRaises(ValueError):
            brief.read_cache()

    def test_weekend_is_explicitly_not_an_unfilled_trading_session(self):
        row = brief.market_context("UK", "2026-12-05", {})[0]
        self.assertEqual(row["status"], "non_trading_day")
        self.assertIsNone(row["change"])

    def test_saved_research_keeps_published_date_and_does_not_allow_unsafe_links(self):
        database = Path(self.folder.name) / "reports.sqlite3"
        with brief.connect(database) as conn:
            conn.execute(
                "CREATE TABLE reports (id,title,tags,source_name,source_url,published_date,report_date)"
            )
            conn.executemany(
                "INSERT INTO reports VALUES (?,?,?,?,?,?,?)",
                [
                    (
                        "uk",
                        "UK gilt review",
                        "",
                        "Dealer",
                        "https://example.com/uk",
                        "2026-12-03",
                        "2026-12-04",
                    ),
                    (
                        "eur",
                        "ECB policy",
                        "",
                        "Dealer",
                        "javascript:bad()",
                        "2026-12-03",
                        "2026-12-03",
                    ),
                    (
                        "old",
                        "Global old report",
                        "",
                        "Dealer",
                        "https://example.com/old",
                        "2026-11-13",
                        "2026-12-03",
                    ),
                ],
            )
        with patch.object(brief, "SHARED_DB", database):
            rows = brief.local_reports("2026-12-03", "2026-12-03")
        self.assertEqual({row["id"] for row in rows}, {"uk", "eur"})
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(by_id["uk"]["regions"], ["UK"])
        self.assertIsNone(by_id["eur"]["url"])


if __name__ == "__main__":
    unittest.main()
