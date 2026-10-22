from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from datetime import date

from backend.research.consensus_analysis import build_consensus


def report(identity, broker, text, published="2026-10-02", tags="US"):
    return dict(
        id=identity,
        title=identity,
        source_name=broker,
        source_url="https://example.com/" + identity,
        published_date=published,
        tags=tags,
        pages=[{"page": 1, "text": text}],
    )


class ConsensusTests(unittest.TestCase):
    def analyze(self, reports):
        return build_consensus(reports, 7, date(2026, 10, 11))

    def row(self, result, identity):
        return next(row for row in result["rows"] if row["id"] == identity)

    def test_many_reports_from_one_house_do_not_become_consensus(self):
        reports = [
            report(
                str(index),
                "Morgan Stanley",
                "US inflation is cooling gradually, with lower price pressures expected next quarter.",
            )
            for index in range(10)
        ]
        row = self.row(self.analyze(reports), "US-inflation")
        self.assertEqual(row["broker_count"], 1)
        self.assertEqual(row["report_count"], 10)
        self.assertEqual(row["status"], "共識證據不足")

    def test_majority_and_opposition_preserve_source_passages(self):
        reports = [
            report(
                "one",
                "Morgan Stanley",
                "US inflation is cooling gradually, with lower price pressures expected next quarter.",
            ),
            report(
                "two",
                "J.P. Morgan",
                "US inflation is cooling gradually, with lower price pressures expected next quarter.",
            ),
            report(
                "three",
                "Nomura",
                "US inflation remains sticky, with persistent price pressures throughout the economy.",
            ),
        ]
        row = self.row(self.analyze(reports), "US-inflation")
        self.assertEqual(row["status"], "偏一致")
        self.assertEqual(row["opposing_brokers"], ["Nomura"])
        self.assertTrue(
            all(
                item["source_url"] and item["page"] == 1 and item["quote"]
                for item in row["evidence"]
            )
        )

    def test_latest_house_vote_replaces_prior_direction(self):
        reports = [
            report(
                "old",
                "Nomura",
                "US inflation remains sticky, with persistent price pressures throughout the economy.",
                "2026-09-30",
            ),
            report(
                "new",
                "Nomura",
                "US inflation is cooling gradually, with lower price pressures expected next quarter.",
            ),
        ]
        row = self.row(self.analyze(reports), "US-inflation")
        self.assertEqual(row["supporting_brokers"], ["Nomura"])
        self.assertEqual(row["opposing_brokers"], [])
        self.assertEqual({item["report_id"] for item in row["evidence"]}, {"new"})

    def test_countries_and_unrelated_clause_directions_are_not_combined(self):
        reports = [
            report(
                "one",
                "Morgan Stanley",
                "US growth is resilient while inflation is cooling gradually across the country.",
            ),
            report(
                "two",
                "Nomura",
                "Euro area inflation remains sticky, with persistent price pressures throughout the economy.",
                tags="EA",
            ),
        ]
        result = self.analyze(reports)
        self.assertEqual(self.row(result, "US-growth")["direction"], "成長韌性／加速")
        self.assertEqual(self.row(result, "US-inflation")["direction"], "通膨回落")
        self.assertEqual(
            self.row(result, "EA-inflation")["direction"], "通膨黏性／上行"
        )

    def test_market_move_is_not_a_trade_recommendation(self):
        text = "US Treasury supply increased significantly. Treasuries bear-steepened as yields rose across the curve."
        row = self.row(self.analyze([report("one", "J.P. Morgan", text)]), "US-supply")
        self.assertEqual(row["strategies"], [])

    def test_long_bond_performance_is_not_a_trade_recommendation(self):
        text = "US Treasury supply increased significantly. Long US Treasury bonds outperformed this week as yields declined."
        row = self.row(self.analyze([report("one", "J.P. Morgan", text)]), "US-supply")
        self.assertEqual(row["strategies"], [])

    def test_maintained_position_is_a_strategy(self):
        text = "US inflation is cooling gradually, with lower price pressures expected next quarter. We remain long 10Y UST in our portfolio with a clearly defined risk limit."
        row = self.row(
            self.analyze([report("one", "J.P. Morgan", text)]), "US-inflation"
        )
        self.assertEqual(row["strategies"][0]["id"], "long_duration")

    def test_explicit_strategy_in_same_report_retains_relationship(self):
        text = "US inflation is cooling gradually, with lower price pressures expected next quarter. We recommend long 10Y UST positions in the US market with a clearly defined risk limit."
        row = self.row(
            self.analyze([report("one", "J.P. Morgan", text)]), "US-inflation"
        )
        self.assertEqual(row["strategies"][0]["id"], "long_duration")
        self.assertIn("同篇研報", row["strategies"][0]["evidence"][0]["relationship"])

    def test_empty_future_unknown_broker_and_stale_scope(self):
        self.assertEqual(self.analyze([])["rows"], [])
        self.assertEqual(
            self.analyze(
                [
                    report(
                        "future",
                        "Nomura",
                        "US inflation is cooling gradually, with lower price pressures expected next quarter.",
                        "2026-10-12",
                    )
                ]
            )["rows"],
            [],
        )
        result = self.analyze(
            [
                report(
                    "one",
                    "Nomura",
                    "US inflation is cooling gradually, with lower price pressures expected next quarter.",
                )
            ]
        )
        self.assertEqual(result["stale_days"], 9)
        self.assertEqual(result["newest_report_date"], "2026-10-02")
        self.assertEqual(
            self.analyze(
                [
                    report(
                        "manual",
                        "Test Desk",
                        "US inflation is cooling gradually, with lower price pressures expected next quarter.",
                    )
                ]
            )["rows"],
            [],
        )


if __name__ == "__main__":
    unittest.main()
