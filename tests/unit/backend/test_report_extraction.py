from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.research.theme_analysis import (
    EXTRACTOR_VERSION,
    _is_prose,
    _recommendation_score,
    _report_sentences,
    backfill_pending_reports,
    extract_report_summaries,
    extract_themes_from_report,
    pending_reports,
    sync_all_existing_reports,
)

# 依實際 J.P. Morgan 日報的 PDF 文字層格式：硬換行、bullet、聯絡資訊與頁碼標記。
RATES_DAILY = """[Page 1]
Global Markets Strategy
22 October 2026
Jay Barry AC
(1-212) 834-4951
john.f.barry@jpmorgan.com
• Treasury yields declined 15-21bp in the largest one-day decline in yields since
March 2023, beginning overnight amid further risk aversion in the EGB
market. France's widening had little catalyst, but our colleagues in Europe
think some combination of improvements is required to break this
cycle
• Thus, continue to recommend holding 10s/30s steepeners, which will benefit
from a decline in front-end yields, while also offering some relative value
[Page 2]
The OAT/Bund spread widened another 15bp, moving to levels seen only briefly in the fall of 2011 amid the worst of the European peripheral crisis.
Key risks to our view include a sharp rebound in oil prices and stronger payrolls.
"""
RECOMMENDATION = (
    "Thus, continue to recommend holding 10s/30s steepeners, which will benefit "
    "from a decline in front-end yields, while also offering some relative value"
)

# 只有行情描述與經濟觀點、沒有任何交易建議的晨報。
MACRO_MORNING = """[Page 1]
Highlights
• US equity markets managed small gains as bond yields eased from multi-
decade highs, despite higher oil prices and firm US data keeping inflation
concerns elevated.
• US initial claims were 197k in the week to 26 September, below consensus.
• We maintain our base case of a December hike and a 2% terminal rate in the US.
• Credit spreads kept widening across the curve as the bear flattening extended for a third session.
"""


def prose(body):
    return [s for s in _report_sentences(body) if _is_prose(s["text"])]


class SentenceSegmentationTest(unittest.TestCase):
    def test_wrapped_lines_rejoin_into_one_sentence_with_page(self):
        sentences = prose(RATES_DAILY)
        recommendation = next(s for s in sentences if s["text"].startswith("Thus"))
        self.assertEqual(recommendation["text"], RECOMMENDATION)
        self.assertEqual(recommendation["page"], 1)
        self.assertEqual(sentences[-1]["page"], 2)

    def test_hyphenated_line_break_is_joined(self):
        self.assertIn("multi-decade highs", prose(MACRO_MORNING)[0]["text"])

    def test_headers_and_contact_lines_are_not_prose(self):
        texts = " ".join(s["text"] for s in prose(RATES_DAILY))
        self.assertNotIn("jpmorgan.com", texts)
        self.assertNotIn("Global Markets Strategy", texts)

    def test_table_rows_are_not_prose(self):
        body = (
            "[Page 1]\nSpot 6m 1y 2y 3y\n3m 1.30 (-1) 1.72 (-4) 1.98 (-6) 2.20 (-9)\n"
        )
        self.assertEqual(prose(body), [])


class RecommendationRuleTest(unittest.TestCase):
    def test_author_recommendations_are_detected(self):
        for text in [
            "We recommend taking profit in 2Yx3Y zero-coupon inflation swap narrowers.",
            RECOMMENDATION,
            "Favour short-dated (<2y) HY bonds with strong fundamentals to capture yield.",
            "Take profit on Long Dec-26 MPC vs Dec-26 ECB for a profit of 13bp.",
            "We remain short Treasuries cross market versus bunds.",
        ]:
            with self.subTest(text=text):
                self.assertGreaterEqual(_recommendation_score(text), 3)

    def test_market_description_and_views_are_not_recommendations(self):
        for text in [
            "France's widening had little catalyst, but our colleagues think otherwise.",
            "Credit spreads kept widening across the curve as the bear flattening extended.",
            "We maintain our base case of a December hike and a 2% terminal rate.",
            "The minutes showed the MPC would continue to prefer to keep options open.",
            "Additionally, the administration demanded higher defense spending from Europe.",
            "Such trading interests may be contrary to the recommendations in this report.",
            "These figures are volatile, and we prefer to look at them on a 3m rolling basis.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(_recommendation_score(text), 0)


class ReportSummaryTest(unittest.TestCase):
    def summary(self, body, title="US Treasury Market Daily"):
        rep = dict(id="r1", title=title, body=body, source_name="J.P. Morgan Research")
        return extract_report_summaries(rep)

    def test_recommendation_and_quote_are_verbatim_with_real_page(self):
        result = self.summary(RATES_DAILY)
        zero = result["zero_inference"]
        self.assertEqual(zero["strategy_recommendations"], RECOMMENDATION)
        self.assertEqual(zero["quote_evidence"], f'Quote: "{RECOMMENDATION}" (Page 1)')
        self.assertTrue(zero["core_conclusion"].startswith("Treasury yields declined"))
        self.assertEqual(zero["extractor_version"], EXTRACTOR_VERSION)
        self.assertEqual(result["zh_outcome"], f"• 交易策略：{RECOMMENDATION}")

    def test_report_without_recommendation_never_gets_one(self):
        result = self.summary(MACRO_MORNING)
        zero = result["zero_inference"]
        self.assertEqual(zero["strategy_recommendations"], "")
        self.assertEqual(result["outcome"], "")
        self.assertEqual(result["zh_outcome"], "")
        self.assertNotIn("建議", json.dumps(zero, ensure_ascii=False))
        self.assertIn("base case", zero["core_conclusion"])
        self.assertIn("(Page 1)", zero["quote_evidence"])

    def test_summary_sentences_all_come_from_the_report(self):
        zero = self.summary(MACRO_MORNING)["zero_inference"]
        flat = " ".join(
            " ".join(MACRO_MORNING.split()).replace("multi- ", "multi-").split()
        )
        for text in [zero["core_conclusion"], *zero["key_arguments_and_data"]]:
            with self.subTest(text=text):
                self.assertIn(text, flat)

    def test_table_only_report_has_empty_summary_not_title(self):
        body = (
            "[Page 1]\nSpot 6m 1y 2y 3y\n3m 1.30 (-1) 1.72 (-4) 1.98 (-6) 2.20 (-9)\n"
        )
        zero = self.summary(body, title="Yen RV Analytics")["zero_inference"]
        self.assertEqual(zero["core_conclusion"], "")
        self.assertEqual(zero["key_arguments_and_data"], [])
        self.assertEqual(zero["quote_evidence"], "")


class TradingThemeTest(unittest.TestCase):
    def themes(self, body, title="US Treasury Market Daily"):
        rep = dict(id="r1", title=title, body=body, source_name="J.P. Morgan Research")
        return extract_themes_from_report(rep)

    def test_theme_comes_from_recommendation_sentence(self):
        (theme,) = self.themes(RATES_DAILY)
        self.assertEqual(theme["id"], "r1-theme-1")
        self.assertEqual(theme["recommended_expression"], RECOMMENDATION)
        self.assertTrue(theme["driver"].startswith("Treasury yields declined"))
        self.assertEqual(theme["original_page"], "Page 1")
        self.assertTrue(theme["risk_catalyst"].startswith("Key risks to our view"))
        for field in ["driver_zh", "research_recommendation", "horizon"]:
            self.assertEqual(theme[field], "")

    def test_title_alone_never_creates_themes(self):
        self.assertEqual(self.themes(MACRO_MORNING), [])

    def test_equity_rating_is_not_a_rates_theme(self):
        body = (
            "[Page 1]\nWe maintain our Buy rating and TP of INR400, based on a "
            "target EV/EBITDA of 8x for the stock.\n"
        )
        rep = dict(id="r2", title="Quick Note - Nuvoco Vistas", body=body)
        self.assertTrue(extract_report_summaries(rep)["outcome"])
        self.assertEqual(extract_themes_from_report(rep), [])


class ExtractionSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "永豐研報.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE reports (id TEXT PRIMARY KEY, title TEXT, body TEXT, "
                "source_name TEXT, report_type TEXT, tags TEXT, report_tier TEXT, "
                "asset_class TEXT, key_points TEXT DEFAULT '', inference TEXT DEFAULT '', "
                "outcome TEXT DEFAULT '', zh_key_points TEXT DEFAULT '', "
                "zh_inference TEXT DEFAULT '', zh_outcome TEXT DEFAULT '', "
                "zero_inference_json TEXT DEFAULT '{}', "
                "trading_themes_json TEXT DEFAULT '[]', updated_at TEXT)"
            )
            conn.execute(
                "CREATE TABLE trading_themes (id TEXT PRIMARY KEY, report_id TEXT, "
                "country TEXT, title TEXT, driver TEXT, driver_zh TEXT, "
                "recommended_expression TEXT, research_recommendation TEXT, "
                "horizon TEXT, risk_catalyst TEXT, source TEXT, asset_class TEXT, "
                "original_section TEXT, original_page TEXT, original_paragraph TEXT, "
                "created_at TEXT, updated_at TEXT)"
            )

    def tearDown(self):
        self.temp.cleanup()

    def insert(self, rep_id, body=RATES_DAILY, **fields):
        row = dict(id=rep_id, title="US Treasury Market Daily", body=body, **fields)
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                f"INSERT INTO reports ({','.join(row)}) VALUES "
                f"({','.join('?' for _ in row)})",
                list(row.values()),
            )

    def query(self, sql, *args):
        with sqlite3.connect(self.db) as conn:
            return conn.execute(sql, args).fetchall()

    def test_reextraction_replaces_hardcoded_themes_and_fabricated_summary(self):
        fabricated = "• 交易策略：研報為總體宏觀經濟與政策追蹤；建議維持天期中性配置。"
        self.insert(
            "r1",
            zero_inference_json='{"core_conclusion": "old"}',
            zh_outcome=fabricated,
        )
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO trading_themes (id, report_id, title) VALUES "
                "('r1-us-10y-auction-concession', 'r1', '美債 10Y 標售折價承接')"
            )
        sync_all_existing_reports(db_path=self.db, report_ids=["r1"])
        self.assertEqual(self.query("SELECT id FROM trading_themes"), [("r1-theme-1",)])
        self.assertEqual(
            self.query("SELECT zh_outcome FROM reports")[0][0],
            f"• 交易策略：{RECOMMENDATION}",
        )

    def test_manual_summary_of_unextracted_report_is_kept(self):
        self.insert("r1", zh_outcome="人工策略摘要")
        sync_all_existing_reports(db_path=self.db, report_ids=["r1"])
        zh_outcome, zero = self.query(
            "SELECT zh_outcome, zero_inference_json FROM reports"
        )[0]
        self.assertEqual(zh_outcome, "人工策略摘要")
        self.assertEqual(json.loads(zero)["extractor_version"], EXTRACTOR_VERSION)

    def test_refresh_derived_analysis_can_preserve_every_existing_summary(self):
        notes = dict(
            key_points="Manual notes",
            inference="Manual view",
            outcome="Manual trade",
            zh_key_points="人工重點",
            zh_inference="人工觀點",
            zh_outcome="人工策略",
        )
        self.insert(
            "citi-original", zero_inference_json='{"extractor_version":1}', **notes
        )
        result = sync_all_existing_reports(
            db_path=self.db, report_ids=["citi-original"], preserve_summaries=True
        )
        self.assertEqual(result["reports_enriched"], 1)
        saved = self.query(
            "SELECT " + ",".join(notes) + ",zero_inference_json FROM reports"
        )[0]
        self.assertEqual(saved[:-1], tuple(notes.values()))
        self.assertEqual(json.loads(saved[-1])["extractor_version"], EXTRACTOR_VERSION)
        self.assertTrue(self.query("SELECT id FROM trading_themes"))

    def test_backfill_only_processes_missing_or_outdated_reports(self):
        current = json.dumps({"extractor_version": EXTRACTOR_VERSION})
        self.insert("current", zero_inference_json=current)
        self.insert("missing")
        self.insert("outdated", zero_inference_json='{"core_conclusion": "old"}')
        self.assertEqual(
            sorted(r["id"] for r in pending_reports(self.db)), ["missing", "outdated"]
        )
        self.assertEqual(backfill_pending_reports(self.db)["reports_enriched"], 2)
        self.assertEqual(pending_reports(self.db), [])
        self.assertEqual(backfill_pending_reports(self.db)["reports_enriched"], 0)


if __name__ == "__main__":
    unittest.main()
