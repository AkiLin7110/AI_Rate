from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest

from backend.research.theme_analysis import (
    _is_prose,
    _recommendation_score,
    _report_sentences,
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
        body = "[Page 1]\nSpot 6m 1y 2y 3y\n3m 1.30 (-1) 1.72 (-4) 1.98 (-6) 2.20 (-9)\n"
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


if __name__ == "__main__":
    unittest.main()
