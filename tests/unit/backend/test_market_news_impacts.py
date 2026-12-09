"""Public-media provenance, reference calendars and bounded conditional analysis."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.market import market_brief as brief
from backend.market.market_news_impacts import analyze_news
from tests.unit.backend.test_market_brief import NOW, feed, point


def source(key):
    return next(row for row in brief.SOURCES if row["id"] == key)


def media_feed(
    key="reuters-news",
    title="Japan inflation and UK interest rates",
    publisher="https://www.reuters.com",
):
    url = (
        "https://news.google.com/rss/articles/example?oc=5"
        if key == "reuters-news"
        else "https://www.bloomberg.com/news/articles/example"
    )
    content = feed(title=title, link=url)
    return content.replace(
        b"</item>", f'<source url="{publisher}">Reuters</source></item>'.encode()
    )


class GlobalNewsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for target, name, value in (
            (brief, "CACHE", Path(folder.name) / "news.json"),
            (brief, "now", lambda: NOW),
            (brief, "_refresh", {"running": False, "message": "idle"}),
            (brief.products, "load_product_histories", lambda **kwargs: {}),
            (brief, "local_reports", lambda *args: []),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_reuters_publisher_must_match_and_aggregated_description_is_not_summary(
        self,
    ):
        row = brief.parse_feed(media_feed(), source("reuters-news"), NOW)[0]
        self.assertEqual(row["summary"], "")
        self.assertEqual(row["delivery"], "google_news")
        self.assertEqual(row["source_kind"], "media")
        self.assertEqual(row["regions"], ["Asia", "UK"])
        self.assertEqual(row["market_timezone"], "Asia/Tokyo")
        self.assertEqual(row["market_date"], "2026-12-04")
        for publisher in (
            "https://www.reuters.com.evil.example",
            "http://www.reuters.com",
            "https://www.bbc.com",
        ):
            with self.subTest(publisher=publisher), self.assertRaises(ValueError):
                brief.parse_feed(
                    media_feed(publisher=publisher), source("reuters-news"), NOW
                )
        invalid = media_feed().replace(b"/rss/articles/", b"/untrusted/")
        with self.assertRaises(ValueError):
            brief.parse_feed(invalid, source("reuters-news"), NOW)

    def test_direct_media_keeps_summary_deduplicates_and_rejects_foreign_links(self):
        content = media_feed("bloomberg-markets", "ECB policy and Japan jobs")
        a = brief.parse_feed(content, source("bloomberg-markets"), NOW)[0]
        b = brief.parse_feed(content, source("bloomberg-economics"), NOW)[0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["summary"], "Official summary")
        self.assertEqual(a["regions"], ["EUR", "Asia"])
        self.assertEqual(a["market_timezone"], "Europe/Berlin")
        with self.assertRaises(ValueError):
            brief.parse_feed(
                feed(link="https://evil.example/a"), source("bloomberg-markets"), NOW
            )
        for host in ("www.bbc.co.uk", "www.bbc.com"):
            self.assertTrue(
                brief.parse_feed(
                    feed(link=f"https://{host}/news/a"), source("bbc-business"), NOW
                )
            )

    def test_world_news_requires_a_market_channel_without_rejecting_valid_empty_results(
        self,
    ):
        empty = brief.parse_feed(
            feed(title="Local art exhibition opens", link="https://www.bbc.com/news/a"),
            source("bbc-world"),
            NOW,
        )
        self.assertEqual(empty, [])
        risk = brief.parse_feed(
            feed(title="War and oil prices", link="https://www.bbc.com/news/a"),
            source("bbc-world"),
            NOW,
        )
        self.assertEqual(len(risk), 1)
        with self.assertRaises(ValueError):
            brief.parse_feed(
                feed(title="War and oil", link="https://evil.example/a"),
                source("bbc-world"),
                NOW,
            )

    def test_media_cache_calendar_is_validated_and_snapshot_computes_analysis_without_fetching(
        self,
    ):
        rows = brief.parse_feed(media_feed(), source("reuters-news"), NOW)
        cache = dict(version=1, sources={}, items=rows)
        brief.write_cache(cache)
        with patch.object(brief, "fetch_feed") as fetch:
            result = brief.snapshot("2026-12-04", 1)
            fetch.assert_not_called()
        self.assertEqual(result["items"][0]["analysis"]["basis"], "僅標題")
        self.assertEqual(result["items"][0]["reactions"][0]["ticker"], "USDJPY Curncy")
        self.assertIsNone(result["items"][0]["reactions"][0]["change"])
        for field, value in (
            ("region", "Global"),
            ("market_date", "2026-12-03"),
            ("market_timezone", "America/New_York"),
        ):
            broken = copy.deepcopy(cache)
            broken["items"][0][field] = value
            brief.write_cache(broken)
            with self.subTest(field=field), self.assertRaises(ValueError):
                brief.read_cache()

    def test_new_source_registry_bypasses_cooldown_once_and_failed_media_retains_cache(
        self,
    ):
        rows = brief.parse_feed(media_feed(), source("reuters-news"), NOW)
        brief.write_cache(
            dict(version=1, items=rows, sources={}, refreshed_at=NOW.isoformat())
        )
        with patch.object(brief.threading, "Thread") as thread:
            self.assertTrue(brief.request_refresh()["running"])
            thread.assert_called_once()
        with patch.object(brief, "fetch_feed", side_effect=RuntimeError("Unavailable")):
            brief._run_refresh()
        self.assertEqual(brief.read_cache()["items"], rows)
        self.assertEqual(brief.snapshot()["sources"][5]["delivery"], "google_news")

    def test_asian_context_has_only_existing_receipt_backed_fx_series(self):
        reactions = brief.market_context(
            "Asia",
            "2026-12-03",
            {"PRODUCT_USDJPY": [point("2026-12-02", 150), point("2026-12-03", 153)]},
        )
        self.assertEqual(len(reactions), 1)
        self.assertEqual(reactions[0]["unit"], "%")
        self.assertAlmostEqual(reactions[0]["change"], 2)

    def test_analysis_preserves_mixed_channels_and_never_infers_the_surprise(self):
        for headline in (
            "Fed cuts rates as inflation slows and jobs weaken",
            "Fed hikes rates as inflation rises",
        ):
            result = analyze_news(headline)
            self.assertEqual(result["basis"], "僅標題")
            self.assertIn("未取得市場共識", result["note"])
            self.assertIn("policy", [driver["id"] for driver in result["drivers"]])
            for driver in result["drivers"]:
                self.assertTrue(
                    all(driver[key] for key in ("rates", "bonds", "fx", "condition"))
                )
                self.assertTrue(
                    all(
                        token.lower() in headline.lower()
                        for token in driver["evidence"]
                    )
                )
        self.assertEqual(analyze_news("Company appoints new director")["drivers"], [])
        all_topics = analyze_news(
            "Inflation Fed growth war fiscal liquidity currency intervention"
        )
        self.assertEqual(len(all_topics["drivers"]), 4)
        self.assertEqual(
            analyze_news("Announcement", "CPI inflation")["basis"], "標題與 RSS 摘要"
        )


if __name__ == "__main__":
    unittest.main()
