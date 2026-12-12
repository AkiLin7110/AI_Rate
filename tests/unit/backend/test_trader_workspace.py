from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.validation.data_audit import build_data_quality_report
from backend.workspace.workspace_projection import manual_record, period_key, project

EMPTY_UPDATES = dict(
    day="2026-09-28", items=[], last_run=None, counts=dict(new=0, changed=0, synced=0)
)


class WorkspaceProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = build_data_quality_report()

    def latest_verified_cpih(self):
        return max(
            (
                row
                for row in self.audit["observation_inventory"]
                if row["series_id"] == "CPIH_UK" and row["status"] == "verified"
            ),
            key=lambda row: (row["period"], row["release_vintage"]),
        )

    def test_refresh_reads_stable_official_check_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor

        from backend.market.daily_refresh import snapshot
        from backend.validation.data_audit import verified_checks_snapshot

        row = self.latest_verified_cpih()
        expected_key = tuple(
            row[field]
            for field in ("country", "series_id", "period", "release_vintage")
        )
        receipt_key = (row["country"], f"macro:{row['series_id']}:{row['period']}")

        # An audit rebuild and refresh snapshot can overlap across browser tabs.
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(
                workers.map(
                    lambda i: snapshot() if i % 2 else verified_checks_snapshot(),
                    range(12),
                )
            )
        self.assertTrue(all(results))
        self.assertTrue(all(receipt_key in r for r in results[1::2]))
        isolated = verified_checks_snapshot()
        isolated.clear()
        self.assertIn(expected_key, verified_checks_snapshot())

    def test_missing_primary_artifact_cannot_be_verified_or_daily_update(self):
        import backend.validation.data_audit as quality

        row = self.latest_verified_cpih()
        key = tuple(
            row[field]
            for field in ("country", "series_id", "period", "release_vintage")
        )
        proofs = dict(quality.OBSERVATION_PROOF_PATHS)
        proofs.pop(key)
        with (
            patch.object(quality, "OBSERVATION_PROOF_PATHS", proofs),
            patch.object(quality, "_quality_cached", None),
        ):
            report = quality.build_data_quality_report()
            row = next(
                row
                for row in report["observation_inventory"]
                if (
                    row["country"],
                    row["series_id"],
                    row["period"],
                    row["release_vintage"],
                )
                == key
            )
            self.assertEqual(row["status"], "unverified")
            self.assertNotIn(key, quality.verified_checks_snapshot())
            self.assertNotIn(key, quality.current_official_checks_snapshot())

    def test_all_verified_records_have_shared_identity_and_proof(self):
        r = project(self.audit, EMPTY_UPDATES)
        points = [p for s in r["series"] for p in s["history"]]
        self.assertTrue(points)
        self.assertTrue(
            all(p["status"] in {"verified", "official_missing"} for p in points)
        )
        self.assertTrue(
            all(p["source_url"] and p["verified_at"] and p["id"] for p in points)
        )
        self.assertEqual(len(points), len({p["id"] for p in points}))
        self.assertTrue(all(s["category"] in r["categories"] for s in r["series"]))
        (supercore,) = [s for s in r["series"] if s["series_id"] == "US_SUPERCORE_CPI"]
        self.assertEqual(len(supercore["history"]), 12)
        self.assertEqual(supercore["category"], "inflation")
        self.assertEqual(supercore["latest"]["period"], "2026-08")
        for point in supercore["history"]:
            self.assertEqual(point["verification_scope"], "bloomberg_history")
            self.assertIn("CSXHSPCY", point["source_url"])
            self.assertFalse(point["official_series"])
            if point["period"] == "2025-10":
                self.assertIn("未發布 CPI", point["observation_notes"])
                self.assertIn("shutdown", point["reference_url"])
        self.assertTrue(
            any(
                row["series_id"] == "US_INDUSTRIAL_PRODUCTION"
                for row in self.audit["observation_inventory"]
            )
        )
        self.assertFalse(
            any(
                s["country"] == "US" and s["series_id"] == "US_INDUSTRIAL_PRODUCTION"
                for s in r["series"]
            )
        )

    def test_cpih_latest_matches_history(self):
        r = project(self.audit, EMPTY_UPDATES)
        s = next(s for s in r["series"] if s["series_id"] == "CPIH_UK")
        self.assertEqual(s["latest"], s["history"][-1])
        expected = self.latest_verified_cpih()
        self.assertEqual(s["latest"]["value"], expected["value"])
        self.assertEqual(s["latest"]["period"], expected["period"])
        self.assertEqual(s["latest"]["release_vintage"], expected["release_vintage"])

    def test_euro_area_hicp_breadth_is_available_in_active_workspace(self):
        breadth = project(self.audit, EMPTY_UPDATES)["hicp_breadth"]
        self.assertEqual(breadth["reference_period"], "2026-07")
        self.assertEqual(breadth["threshold"], 2.0)
        self.assertEqual(breadth["country_count"], 21)
        self.assertEqual(breadth["above_threshold_count"], 21)
        self.assertEqual(breadth["voting_country_count"], 15)
        countries = {row["country"]: row for row in breadth["countries"]}
        self.assertEqual(countries["ES"]["annual_rate"], 3.9)
        self.assertTrue(countries["DE"]["has_vote"])
        self.assertFalse(countries["NL"]["has_vote"])
        self.assertIn("eurostat", breadth["source_url"].lower())

    def test_bls_cpi_source_has_exact_series_and_snapshot_date(self):
        from backend.workspace.workspace_projection import (
            BLS_CPI_SERIES,
            bls_cpi_source,
        )

        r = project(self.audit, EMPTY_UPDATES)
        for sid, (official_id, scope) in BLS_CPI_SERIES.items():
            s = next(s for s in r["series"] if s["series_id"] == sid)
            latest = s["latest"]
            metadata = latest["official_series"]
            self.assertEqual(latest["status"], "verified")
            self.assertEqual(metadata["series_id"], official_id)
            self.assertEqual(metadata["snapshot_date"], latest["release_vintage"])
            self.assertEqual(latest["verified_at"], metadata["snapshot_date"])
            self.assertEqual(
                metadata["data_url"], "https://data.bls.gov/timeseries/" + official_id
            )
            self.assertEqual(metadata["api_url"], latest["source_url"])
            self.assertIn("未季節調整", metadata["adjustment"])
            self.assertIn("去年同月", metadata["formula"])
            self.assertIn("小數一位", metadata["formula"])
            self.assertEqual(metadata["scope"], scope)
            row = next(
                row
                for row in self.audit["observation_inventory"]
                if row["series_id"] == sid and row["status"] == "verified"
            )
            self.assertIsNone(bls_cpi_source({**row, "status": "official_missing"}))
            self.assertIsNone(bls_cpi_source({**row, "country": "UK"}))
            self.assertIsNone(
                bls_cpi_source({**row, "source_url": "https://example.com/"})
            )

    def test_us_gdp_keeps_verified_quarters_on_one_card_with_original_references(self):
        rows = [
            row
            for row in self.audit["observation_inventory"]
            if row["country"] == "US"
            and row["series_id"] in {"GDP_US_REAL", "US_GDP"}
            and "2025-Q2" <= row["period"] <= "2026-Q2"
            and row["release_vintage"] == "2026-09-30"
        ]
        prior = next(
            row
            for row in rows
            if row["series_id"] == "GDP_US_REAL" and row["period"] == "2026-Q1"
        )
        updates = dict(
            items=[
                dict(
                    country="US",
                    entity_key="macro:GDP_US_REAL:2026-Q1",
                    display=f"{prior['value']:g} {prior['unit']}",
                    source_url=prior["source_url"],
                    change_type="changed",
                )
            ]
        )
        for inventory in (rows, rows[::-1]):
            audit = {**self.audit, "observation_inventory": inventory}
            (card,) = project(audit, updates)["series"]
            self.assertEqual(
                (card["series_id"], card["category"]), ("US_GDP", "growth")
            )
            history = card["history"]
            self.assertEqual(
                [(p["period"], p["value"]) for p in history],
                [
                    ("2025-Q2", 4.0),
                    ("2025-Q3", 3.9),
                    ("2025-Q4", 0.2),
                    ("2026-Q1", 2.5),
                    ("2026-Q2", 2.2),
                ],
            )
            self.assertEqual(card["latest"]["id"], "US:US_GDP:2026-Q2:2026-09-30")
            self.assertEqual(history[-2]["id"], "US:GDP_US_REAL:2026-Q1:2026-09-30")
            self.assertEqual(history[-2]["update"], updates["items"][0])
            for field in ("series_id", "unit", "source_url", "source_artifact"):
                self.assertEqual(history[-2][field], prior[field])

    def test_us_gdp_excludes_incompatible_history_and_preserves_official_gaps(self):
        prior = next(
            row
            for row in self.audit["observation_inventory"]
            if row["series_id"] == "GDP_US_REAL"
            and row["period"] == "2026-Q1"
            and row["release_vintage"] == "2026-09-30"
            and row["status"] == "verified"
        )
        missing = dict(
            prior,
            series_id="US_GDP",
            status="official_missing",
            value=None,
            unit="% q/q, SAAR, real",
            release_vintage="2026-10-01",
        )
        rows = [
            missing,
            prior,
            dict(prior, release_vintage="2026-10-02", status="unverified"),
            dict(prior, period="2025-Q1", unit="% y/y"),
            dict(prior, period="2025"),
        ]
        (card,) = project({**self.audit, "observation_inventory": rows}, EMPTY_UPDATES)[
            "series"
        ]
        self.assertEqual(len(card["history"]), 1)
        self.assertEqual(card["latest"]["status"], "official_missing")
        self.assertIsNone(card["latest"]["value"])

    def test_us_retail_sales_has_three_year_advance_release_history(self):
        r = project(self.audit, EMPTY_UPDATES)
        s = next(s for s in r["series"] if s["series_id"] == "US_RETAIL_SALES")
        self.assertEqual(len(s["history"]), 36)
        self.assertEqual(s["history"][0]["period"], "2023-09")
        self.assertEqual(s["latest"]["period"], "2026-08")
        self.assertEqual(s["latest"]["value"], 1.2)
        self.assertTrue(all(p["status"] == "verified" for p in s["history"]))
        self.assertTrue(
            all(
                p["unit"]
                == "% m/m, current-dollar retail and food services, SA, advance estimate"
                for p in s["history"]
            )
        )
        self.assertTrue(
            all(
                p["source_url"].startswith(
                    ("https://www.census.gov/", "https://www2.census.gov/")
                )
                for p in s["history"]
            )
        )

    def test_official_missing_stays_null(self):
        r = project(self.audit, EMPTY_UPDATES)
        missing = [
            p
            for s in r["series"]
            for p in s["history"]
            if p["status"] == "official_missing"
        ]
        self.assertEqual(len(missing), 2)
        self.assertTrue(
            all(p["value"] is None and p["period"] == "2025-10" for p in missing)
        )

    def test_calculation_preserves_formula_and_cutoff(self):
        r = project(self.audit, EMPTY_UPDATES)
        s = next(
            s for s in r["series"] if s["series_id"] == "MACRO_EA_EMPLOYMENT_HEADLINE"
        )
        self.assertEqual(s["latest"]["calculation"]["cutoff_period"], "2026-07")
        self.assertEqual(s["latest"]["verification_kind"], "calculated")
        self.assertEqual(s["latest"]["value"], 6.4)
        self.assertTrue(all("EA21" in p["unit"] for p in s["history"]))

    def test_newer_unverified_vintage_does_not_replace_verified(self):
        audit = copy.deepcopy(self.audit)
        expected = self.latest_verified_cpih()
        row = copy.deepcopy(expected)
        row.update(status="unverified", release_vintage="2099-01-01", value=999)
        audit["observation_inventory"].append(row)
        s = next(
            s
            for s in project(audit, EMPTY_UPDATES)["series"]
            if s["series_id"] == row["series_id"]
        )
        self.assertEqual(s["latest"]["value"], expected["value"])
        self.assertEqual(s["latest"]["release_vintage"], expected["release_vintage"])

    def test_refresh_badge_uses_exact_country_series_period(self):
        row = self.latest_verified_cpih()
        updates = copy.deepcopy(EMPTY_UPDATES)
        updates["items"] = [
            dict(
                country="UK",
                entity_key=f"macro:CPIH_UK:{row['period']}",
                display=f"{row['value']:g} {row['unit']}",
                source_url=row["source_url"],
                change_type="changed",
                refreshed_at="2026-09-28T01:00:00Z",
            )
        ]
        points = [
            p for s in project(self.audit, updates)["series"] for p in s["history"]
        ]
        highlighted = [p for p in points if p["update"]]
        self.assertEqual(len(highlighted), 1)
        self.assertEqual(highlighted[0]["series_id"], "CPIH_UK")

    def test_changed_receipt_cannot_highlight_different_value(self):
        row = self.latest_verified_cpih()
        updates = copy.deepcopy(EMPTY_UPDATES)
        updates["items"] = [
            dict(
                country="UK",
                entity_key=f"macro:CPIH_UK:{row['period']}",
                display="999 % y/y",
                source_url=row["source_url"],
                change_type="changed",
            )
        ]
        self.assertFalse(
            any(
                p["update"]
                for s in project(self.audit, updates)["series"]
                for p in s["history"]
            )
        )

    def test_speech_scope_not_expanded(self):
        r = project(self.audit, EMPTY_UPDATES)
        self.assertEqual(
            len(r["communications"]), self.audit["summary"]["verified_communications"]
        )
        self.assertTrue(
            all(
                "stance" not in p
                and "original_claim" not in p
                and p["verification_scope"]
                for p in r["communications"]
            )
        )
        self.assertEqual(r["quotes"], [])

    def test_international_records_are_reviewed_and_sourced(self):
        data = project(self.audit, EMPTY_UPDATES)["international_events"]
        self.assertEqual(data["verified_at"], "2026-10-10")
        self.assertEqual(len(data["themes"]), 7)
        self.assertEqual(len(data["calendar"]), 4)
        self.assertEqual(len(data["reserves"]), 7)
        self.assertEqual(len(data["interventions"]), 7)
        records = [
            *data["themes"],
            *data["calendar"],
            *data["reserves"],
            *data["interventions"],
            *data["iran"]["facts"],
            data["climate"],
        ]
        self.assertTrue(all(row["verified_at"] for row in records))
        for row in records:
            urls = [row.get("source_url", "")] + [
                source["url"] for source in row.get("sources", [])
            ]
            self.assertTrue(any(url.startswith("https://") for url in urls), row)
        self.assertNotIn(
            "international", project(self.audit, EMPTY_UPDATES)["unavailable"]
        )

    def test_official_identity_does_not_expose_unverified_signal(self):
        r = project(self.audit, EMPTY_UPDATES)
        self.assertEqual(
            len(r["officials"]), self.audit["summary"]["verified_official_identities"]
        )
        self.assertTrue(
            all(
                set(p) == {"country", "speaker", "role", "source_url", "verified_at"}
                and p["source_url"]
                and p["verified_at"]
                for p in r["officials"]
            )
        )

    def test_central_bank_frameworks_have_official_proof_and_explicit_exclusions(self):
        data = project(self.audit, EMPTY_UPDATES)["central_bank_frameworks"]
        self.assertEqual(data["verified_at"], "2026-10-03")
        self.assertEqual(set(data["banks"]), {"US", "UK", "EA"})
        self.assertEqual(set(data["national_overlays"]), {"DE", "FR", "IT", "ES"})
        for code, bank in data["banks"].items():
            self.assertTrue(bank["mandate"]["source_url"].startswith("https://"), code)
            self.assertTrue(
                bank["governance"]["source_url"].startswith("https://"), code
            )
            self.assertTrue(bank["operations"]["tools"], code)
            self.assertTrue(bank["balance_sheet"]["milestones"], code)
            self.assertTrue(
                all(
                    source["url"].startswith("https://")
                    for source in [
                        *bank["operations"]["sources"],
                        *bank["balance_sheet"]["sources"],
                    ]
                )
            )
        self.assertEqual(
            {row["title"] for row in data["excluded_claims"]},
            {"鷹鴿立場光譜", "預測性反應函數與市場影響", "未附原文的官員轉折點"},
        )

    def test_central_bank_desk_analysis_restores_spectrum_reaction_and_scenarios(self):
        data = project(self.audit, EMPTY_UPDATES)["central_bank_analysis"]
        self.assertEqual(set(data["banks"]), {"US", "UK", "EA"})
        self.assertIn("並非央行官方標籤", data["classification_note"])
        self.assertIn("條件式情境", data["logic"]["guardrail"])
        for code, bank in data["banks"].items():
            self.assertTrue(bank["officials"], code)
            self.assertAlmostEqual(
                sum(bank["reaction_function"]["weights"].values()), 100, places=6
            )
            self.assertIn(
                bank["reaction_function"]["dominant_driver"],
                bank["reaction_function"]["weights"],
            )
            self.assertGreaterEqual(bank["stance_score"], -1)
            self.assertLessEqual(bank["stance_score"], 1)
            self.assertEqual(
                {row["id"] for row in bank["market_scenarios"]},
                {"hawkish", "dovish", "supply"},
            )
            self.assertTrue(
                all(
                    row["source_url"].startswith("https://")
                    for row in bank["officials"]
                )
            )
            self.assertTrue(
                bank["reaction_function"]["source_url"].startswith("https://")
            )

    def test_regional_industry_content_is_reviewed_and_scoped(self):
        projection = project(self.audit, EMPTY_UPDATES)
        data = projection["regional_industry"]
        self.assertEqual(data["verified_at"], "2026-10-06")
        self.assertEqual(
            set(data["markets"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        self.assertNotIn("regional", projection["unavailable"])
        self.assertEqual(len(data["legacy_inventory"]), 7)
        self.assertEqual(
            {row["status"] for row in data["legacy_inventory"]},
            {"restored", "source_only", "excluded"},
        )
        for code, market in data["markets"].items():
            self.assertLessEqual(
                abs(sum(row["value"] for row in market["equity"]["sectors"]) - 100), 0.05
            )
            if code == "FR":
                self.assertEqual(market["equity"]["period"], "2026-11-30")
                self.assertEqual(len(market["equity"]["sectors"]), 11)
            self.assertTrue(market["equity"]["source_url"].startswith("https://"), code)
            self.assertTrue(market["labor"]["source_url"].startswith("https://"), code)
            self.assertTrue(market["labor"]["observations"], code)
            self.assertTrue(
                all(
                    source["url"].startswith("https://")
                    for source in market["regional"]["sources"]
                ),
                code,
            )
        self.assertEqual(
            {row["title"] for row in data["excluded_claims"]},
            {
                "地方政治控制",
                "公司營收／GDP proxy",
                "相對生產力 = GDP share / population share",
                "本機簡化地圖形狀",
            },
        )
        snapshot = projection["regional_structure"]
        self.assertEqual(
            set(snapshot["markets"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        self.assertEqual(snapshot["as_of"], "2026-08-30")
        for code, market in snapshot["markets"].items():
            self.assertTrue(market.get("demographics", {}).get("regions"), code)

    def test_regional_labor_uses_whole_economy_not_business_economy(self):
        data = project(self.audit, EMPTY_UPDATES)["regional_industry"]
        # Eurostat 2026-09-16, first table: NACE B–S, Q2 2026 TOTAL/WAGES/OTHER.
        expected = {
            "DE": (3.0, 2.9, 3.3),
            "FR": (2.1, 2.1, 2.2),
            "IT": (2.2, 2.1, 2.5),
            "ES": (4.3, 4.3, 4.4),
        }
        for code, (total, wages, other) in expected.items():
            self.assertEqual(
                data["markets"][code]["labor"]["headline"],
                f"全經濟年增 {total:.1f}%；薪資與工資 +{wages:.1f}%、非薪資成本 +{other:.1f}%",
            )

    def test_regional_validation_rejects_unproven_weights_and_provenance(self):
        from backend.validation.official_industry_facts import (
            validate_regional_industry,
            verified_regional_industry,
        )

        baseline = verified_regional_industry()

        def corrupt(code, section, field, value):
            data = copy.deepcopy(baseline)
            data["markets"][code][section][field] = value
            return data

        unverified = corrupt("FR", "equity", "sectors", [{"label": "Unverified", "value": 100}])
        unverified["markets"]["FR"]["equity"]["status"] = "unverified"
        bad = [
            unverified,
            corrupt(
                "US", "equity", "sectors", [{"label": "Bad", "value": float("nan")}]
            ),
            corrupt("US", "equity", "sectors", [{"label": "Bad", "value": 101}]),
            corrupt("US", "equity", "sectors", [{"label": "Bad", "value": 50}]),
            corrupt("US", "labor", "source_url", "https://www.bls.gov.example.org/"),
            corrupt("US", "labor", "source_url", "https://secret@www.bls.gov/"),
        ]
        for data in bad:
            with self.assertRaises(ValueError):
                validate_regional_industry(data)

    def test_fiscal_inventory_and_facts_have_explicit_review_boundaries(self):
        projected = project(self.audit, EMPTY_UPDATES)
        data = projected["fiscal_review"]
        self.assertEqual(data["verified_at"], "2026-10-06")
        self.assertEqual(len(data["legacy_inventory"]), 15)
        self.assertNotIn(
            "殖利率曲線與 OIS", {r["title"] for r in data["legacy_inventory"]}
        )
        self.assertNotIn("pending", {r["status"] for r in data["legacy_inventory"]})
        self.assertEqual(
            set(projected["tax_system"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        self.assertEqual(
            set(projected["fiscal_playbook"]),
            {"US", "UK", "EA", "DE", "FR", "IT", "ES"},
        )
        self.assertEqual(len(data["corrections"]), 5)
        self.assertEqual(
            set(data["markets"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        self.assertNotIn("verified", {r["status"] for r in data["legacy_inventory"]})
        self.assertEqual(sum(len(m["metrics"]) for m in data["markets"].values()), 31)
        for code, market in data["markets"].items():
            self.assertTrue(market["pending"], code)
            self.assertEqual(
                {r["section"] for r in market["facts"]}, {"tax", "funding", "budget"}
            )
            self.assertTrue(
                all(
                    r["scope"] and r["period"] and r["vintage"]
                    for r in market["metrics"]
                )
            )
            self.assertTrue(
                all(
                    r["source_url"].startswith("https://")
                    for r in market["metrics"] + market["facts"]
                )
            )

    def test_fiscal_period_and_sector_definitions_are_not_combined(self):
        from backend.validation.official_fiscal_facts import verified_fiscal

        markets = verified_fiscal()["markets"]
        ea = {r["id"]: r for r in markets["EA"]["metrics"]}
        self.assertIn("EA20", ea["balance"]["scope"])
        self.assertIn("EA21", ea["debt"]["scope"])
        self.assertEqual(ea["balance"]["period"], "2025")
        self.assertEqual(ea["debt"]["period"], "2026 Q1")
        self.assertEqual(ea["debt"]["value"], 14243.539)
        uk = {r["id"]: r for r in markets["UK"]["metrics"]}
        self.assertEqual(uk["debt"]["value"], 2985.5)
        self.assertEqual(uk["debt_gdp"]["value"], 93.8)
        self.assertEqual(uk["interest"]["period"], "2026-08")
        self.assertIn("不是年度", uk["interest"]["scope"])
        self.assertTrue(all(r["period"] == "FY2025" for r in markets["US"]["metrics"]))
        expected = {
            "DE": (-2.7, 64.4),
            "FR": (-5.1, 117.6),
            "IT": (-3.1, 138.9),
            "ES": (-2.4, 101.6),
        }
        for code, (balance, debt) in expected.items():
            rows = {r["id"]: r for r in markets[code]["metrics"]}
            self.assertEqual(rows["balance"]["value"], balance)
            self.assertEqual(rows["debt_gdp"]["value"], debt)
            self.assertIn("不是稅收", rows["revenue"]["scope"])

    def test_fiscal_source_only_and_tax_corrections_are_preserved(self):
        from backend.validation.official_fiscal_facts import verified_fiscal

        data = verified_fiscal()
        italy = data["markets"]["IT"]["facts"]
        self.assertTrue(
            all(
                r["status"] == "source_only"
                for r in italy
                if r["section"] in {"budget", "funding"}
            )
        )
        self.assertIn(
            "不是 2026 稅法全面核實",
            next(r for r in italy if "12.5%" in r["title"])["period"],
        )
        corrections = {r["title"]: r for r in data["corrections"]}
        self.assertIn(
            "loan relationships", corrections["英債免 CGT 不等於法人收益免稅"]["detail"]
        )
        self.assertIn(
            "不能當作", corrections["歐盟母子公司指令不是主權債免扣繳依據"]["detail"]
        )
        self.assertIn("常設機構", corrections["西班牙非居民公債稅務條件"]["detail"])

    def test_fiscal_validation_rejects_false_completion_forecasts_and_bad_sources(self):
        from backend.validation.official_fiscal_facts import (
            validate_fiscal,
            verified_fiscal,
        )

        baseline = verified_fiscal()
        for field, value in [
            ("value", float("nan")),
            ("value", True),
            ("kind", "forecast"),
            ("scope", ""),
            ("vintage", ""),
            ("source_url", "https://www.cbo.gov.example.com/"),
        ]:
            data = copy.deepcopy(baseline)
            data["markets"]["US"]["metrics"][0][field] = value
            with self.assertRaises(ValueError):
                validate_fiscal(data)
        data = copy.deepcopy(baseline)
        data["legacy_inventory"][0]["status"] = "verified"
        with self.assertRaises(ValueError):
            validate_fiscal(data)
        data = copy.deepcopy(baseline)
        data["markets"]["IT"]["facts"][0]["status"] = "complete"
        with self.assertRaises(ValueError):
            validate_fiscal(data)
        data = copy.deepcopy(baseline)
        data["markets"]["UK"]["metrics"].append(data["markets"]["UK"]["metrics"][0])
        with self.assertRaises(ValueError):
            validate_fiscal(data)

    def test_legacy_computed_fields_not_in_manual_projection(self):
        row = dict(
            id="x",
            ticker="manual",
            market_price=99,
            fx_to_twd=32,
            dv01=100,
            auto_analysis={"forecast": 3},
            snapshot={"totals": {"pnl": 99}},
        )
        self.assertNotIn("market_price", manual_record("positions", row))
        self.assertNotIn("auto_analysis", manual_record("trades", row))
        self.assertNotIn("snapshot", manual_record("reviews", row))

    def test_period_sort(self):
        self.assertLess(period_key("2026 Q2"), period_key("2026-08"))
        self.assertLess(period_key("2025"), period_key("2026 YTD"))

    def test_country_ledger_has_official_history_for_every_account(self):
        r = project(self.audit, EMPTY_UPDATES)
        ledger = r["country_ledger"]
        self.assertEqual(
            set(ledger["countries"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        for country, data in ledger["countries"].items():
            self.assertEqual(
                {s["account"] for s in data["series"]},
                {"real", "government", "financing", "private", "external"},
            )
            for item in data["series"]:
                self.assertTrue(
                    item["source_url"].startswith(
                        (
                            "https://ec.europa.eu/",
                            "https://fred.stlouisfed.org/",
                            "https://www.ons.gov.uk/",
                        )
                    )
                )
                self.assertTrue(item["history"], (country, item["id"]))
                periods = [row["period"] for row in item["history"]]
                self.assertEqual(periods, sorted(periods))

    def test_country_ledger_scorecard_uses_all_five_accounts(self):
        ledger = project(self.audit, EMPTY_UPDATES)["country_ledger"]
        self.assertEqual(
            set(ledger["scorecards"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        for country, card in ledger["scorecards"].items():
            self.assertGreaterEqual(card["score"], 0, country)
            self.assertLessEqual(card["score"], 100, country)
            self.assertEqual(card["coverage_pct"], 100, country)
            self.assertEqual(
                {row["key"] for row in card["dimensions"]},
                {"real", "government", "financing", "private", "external"},
            )
            self.assertEqual(sum(row["weight"] for row in card["dimensions"]), 100)
            self.assertTrue(all(row["evidence"] for row in card["dimensions"]))

    def test_ledger_amounts_are_direct_official_observations_for_all_accounts(self):
        data = project(self.audit, EMPTY_UPDATES)["country_ledger"]
        self.assertEqual(
            sum(
                "absolute" in s for m in data["countries"].values() for s in m["series"]
            ),
            50,
        )
        for country, market in data["countries"].items():
            for item in market["series"]:
                if "absolute" not in item:
                    self.assertEqual(item["unit"], "USD bn")
                    continue
                absolute = item["absolute"]
                self.assertEqual(
                    absolute["unit"],
                    {"US": "USD bn", "UK": "GBP bn"}.get(country, "EUR bn"),
                )
                self.assertTrue(absolute["provenance"]["artifact"])
                self.assertEqual(len(absolute["provenance"]["sha256"]), 64)
                self.assertIn(
                    item["history"][-1]["period"],
                    {r["period"] for r in absolute["history"]},
                    (country, item["id"]),
                )
                if item["account"] == "real":
                    self.assertEqual(absolute["relation"], "context")
                    self.assertIn("名目 GDP", absolute["label"])

        def amount(country, identifier):
            item = next(
                r for r in data["countries"][country]["series"] if r["id"] == identifier
            )
            return next(
                r["value"] for r in item["absolute"]["history"] if r["period"] == "2025"
            )

        self.assertEqual(amount("US", "FYFSGDA188S"), -1774.684)
        self.assertEqual(amount("US", "FYOIGDA188S"), 970.065)
        self.assertEqual(amount("UK", "A3PT"), 162.714)
        self.assertEqual(amount("UK", "A3PW"), 3106.423)
        self.assertEqual(amount("UK", "DGD8"), 46.945)
        self.assertEqual(amount("EA", "current_account_gdp"), 261.3725)
        self.assertEqual(amount("DE", "government_debt_gdp"), 2838.2389)

    def test_ledger_unit_conversion_matches_saved_original_not_rounded_ratio(self):
        from backend.market.country_accounts import (
            country_ledger_history,
            validate_country_ledger,
        )

        baseline = country_ledger_history()
        for field, value in [
            ("unit", "EUR bn"),
            ("relation", "forecast"),
            ("source_url", "https://fred.stlouisfed.org.example.org/"),
        ]:
            data = copy.deepcopy(baseline)
            data["countries"]["US"]["series"][1]["absolute"][field] = value
            with self.assertRaises(ValueError):
                validate_country_ledger(data)
        data = copy.deepcopy(baseline)
        data["countries"]["US"]["series"][1]["absolute"]["history"][-1]["value"] += 1
        with self.assertRaises(ValueError):
            validate_country_ledger(data)
        data = copy.deepcopy(baseline)
        data["countries"]["UK"]["series"][2].pop("absolute")
        with self.assertRaises(ValueError):
            validate_country_ledger(data)

    def test_reference_maps_cover_seven_markets_without_political_proxies(self):
        data = project(self.audit, EMPTY_UPDATES)["regional_industry"]
        expected = {
            "US": 51,
            "UK": 12,
            "EA": 21,
            "DE": 16,
            "FR": 13,
            "IT": 20,
            "ES": 19,
        }
        for country, count in expected.items():
            record = data["markets"][country]["map"]
            self.assertEqual(record["unit_count"], count)
            self.assertEqual(record["asset"], f"/maps/reference-{country.lower()}.json")
            self.assertNotIn(
                "regions", record
            )  # Geometry is lazy-loaded, not seven maps in every API reply.
            self.assertTrue(
                record["vintage"] and record["attribution"] and record["license_url"]
            )
        self.assertIn("英格蘭 9 區", data["markets"]["UK"]["map"]["classification"])
        self.assertIn(
            "Office for National Statistics",
            data["markets"]["UK"]["map"]["attribution"],
        )
        self.assertIn("不含海外", data["markets"]["FR"]["map"]["classification"])
        self.assertIn("非 21 個 NUTS2", data["markets"]["IT"]["map"]["classification"])

    def test_reference_map_validation_rejects_wrong_scope_and_tampering(self):
        from backend.market.region_maps import validate_reference_maps
        from backend.storage.sqlite_store import ROOT

        baseline = json.loads((ROOT / "config/reference_region_maps.json").read_text())
        for field, value in [
            ("asset", "/maps/us-admin.svg"),
            ("asset_sha256", "bad"),
            ("regions", []),
            ("attribution", ""),
        ]:
            data = copy.deepcopy(baseline)
            data["markets"]["US"][field] = value
            with self.assertRaises(ValueError):
                validate_reference_maps(data)
        data = copy.deepcopy(baseline)
        data["markets"]["US"]["regions"][0]["governing_party"] = "proxy"
        with self.assertRaises(ValueError):
            validate_reference_maps(data)


class ManualApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import backend.api.http_server as app
        import backend.storage.sqlite_store as database

        cls.app = app
        cls.reference = next(
            f'{r["country"]}:{r["series_id"]}:{r["period"]}:{r["release_vintage"]}'
            for r in build_data_quality_report()["observation_inventory"]
            if r["status"] == "verified"
        )
        cls.tmp = tempfile.TemporaryDirectory(prefix="rates-workspace-api-")
        cls.folder = Path(cls.tmp.name)
        cls.patches = []
        cls.db = cls.folder / "rates_workspace.sqlite3"
        with (
            sqlite3.connect(f"file:{database.SHARED_DB}?mode=ro", uri=True) as src,
            sqlite3.connect(cls.db) as dst,
        ):
            src.backup(dst)
        for module in (app, database):
            p = patch.object(module, "SHARED_DB", cls.db)
            p.start()
            cls.patches.append(p)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.ApiHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        for p in reversed(cls.patches):
            p.stop()
        cls.tmp.cleanup()

    def call(self, path, payload=None, method="POST"):
        body = json.dumps(payload).encode() if payload is not None else None
        req = Request(
            self.base + path,
            data=body,
            method=method if body is not None else "GET",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            return response.code, json.load(response)

    def test_report_heatmap_and_trading_themes_are_readable(self):
        status, heatmap = self.call("/api/reports/heatmap?timeframe=all")
        self.assertEqual(status, 200)
        self.assertEqual(heatmap["summary"]["timeframe"], "all")
        self.assertIn("macro_themes", heatmap)
        self.assertFalse(heatmap["source_verified"])
        status, themes = self.call("/api/trading-themes")
        self.assertEqual(status, 200)
        self.assertIsInstance(themes["items"], list)
        self.assertFalse(themes["source_verified"])

    def test_position_save_edit_close_and_csv(self):
        status, r = self.call(
            "/api/positions",
            dict(
                external_position_id="workspace-test",
                book="test",
                country="UK",
                ticker="test gilt",
                asset_class="bond",
                entry_price=99,
                quantity=100,
            ),
        )
        self.assertEqual(status, 201)
        self.assertNotIn("fx_to_twd", r)
        self.assertNotIn("market_price", r)
        self.assertEqual(
            self.call("/api/positions/" + r["id"], {"quantity": 200}, "PATCH")[0], 200
        )
        self.assertEqual(
            self.call("/api/positions/" + r["id"], {"status": "closed"}, "PATCH")[0],
            200,
        )
        rows = self.call("/api/positions?status=all")[1]["items"]
        saved = next(r for r in rows if r["external_position_id"] == "workspace-test")
        self.assertEqual(saved["quantity"], 200)
        self.assertEqual(saved["status"], "closed")
        self.assertNotIn("fx_to_twd", saved)
        csv = "external_position_id,book,country,currency,ticker,asset_class,entry_price,quantity\nworkspace-csv,test,US,USD,test,bond,99,100\n"
        self.assertFalse(
            self.call("/api/positions/import", dict(csv_text=csv))[1]["errors"]
        )
        self.assertTrue(
            self.call("/api/positions/import", dict(csv_text=csv, commit=True))[1][
                "committed"
            ]
        )

    def test_closed_rate_save_reload_and_reimport_preserve_execution(self):
        status, saved = self.call(
            "/api/positions",
            dict(
                external_position_id="closed-rate-test",
                book="Test",
                country="US",
                currency="USD",
                ticker="Test rate",
                asset_class="bond",
                status="closed",
                direction=-1,
                entry_price="4.1",
                exit_rate="4.2",
                quantity=2,
                notional=100,
                bbg_model="yield_dv01",
                bbg_ticker="TEST Curncy",
                bbg_field="PX_LAST",
                bbg_effective_from="2026-01-01",
                bbg_dv01=1000,
            ),
        )
        self.assertEqual(status, 201)
        self.assertEqual(saved["rate_pnl_estimate"]["gross_pnl"], 10000)
        position_id = saved["id"]
        status, saved = self.call(
            "/api/positions/" + position_id,
            {"entry_price": "4.15", "exit_rate": "4.25"},
            "PATCH",
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["entry_price"], 4.15)
        self.assertEqual(saved["exit_rate"], 4.25)
        csv = "external_position_id,book,country,currency,ticker,asset_class,entry_price\nclosed-rate-test,Test,US,USD,Test rate,bond,\n"
        status, imported = self.call(
            "/api/positions/import", dict(csv_text=csv, commit=True)
        )
        self.assertEqual(status, 201)
        self.assertTrue(imported["committed"])
        saved = next(
            r
            for r in self.call("/api/positions?status=all")[1]["items"]
            if r["id"] == position_id
        )
        for field, expected in dict(
            entry_price=4.15,
            exit_rate=4.25,
            quantity=2,
            notional=100,
            direction=-1,
            status="closed",
        ).items():
            self.assertEqual(saved[field], expected)
        self.assertEqual(saved["rate_pnl_estimate"]["gross_pnl"], 10000)
        self.assertFalse(saved["valuation_available"])
        self.assertEqual(
            self.call("/api/positions/" + position_id, {"exit_rate": "nan"}, "PATCH")[
                0
            ],
            422,
        )
        status, saved = self.call(
            "/api/positions/" + position_id, {"entry_price": 0, "exit_rate": 0}, "PATCH"
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["rate_pnl_estimate"]["gross_pnl"], 0)
        status, saved = self.call(
            "/api/positions/" + position_id, {"exit_rate": ""}, "PATCH"
        )
        self.assertEqual(status, 200)
        self.assertIsNone(saved["exit_rate"])
        self.assertIsNone(saved["rate_pnl_estimate"])
        with self.app.connect(self.db) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM position_pnl_entries WHERE position_id=?",
                    (position_id,),
                ).fetchone()[0],
                0,
            )

    def test_multi_leg_conversion_is_atomic_and_repeatable(self):
        leg = dict(
            country="US",
            currency="USD",
            ticker="test",
            asset_class="bond",
            entry_price=99,
            notional=1000,
            tenor="5Y",
        )
        status, r = self.call(
            "/api/trade-sheets",
            dict(title="test legs", manual_legs=[leg, {**leg, "ticker": ""}]),
        )
        self.assertEqual(status, 201)
        before = self.call("/api/positions?status=all")[1]["items"]
        self.assertEqual(
            self.call(f'/api/trade-sheets/{r["id"]}/positions', {})[0], 422
        )
        after = self.call("/api/positions?status=all")[1]["items"]
        self.assertEqual(len(before), len(after))
        self.assertFalse(
            self.call(f"/api/position-groups?source=manual&trade_sheet_id={r['id']}")[
                1
            ]["items"]
        )
        self.call(
            "/api/trade-sheets",
            dict(
                id=r["id"],
                title="edited legs",
                country="UK",
                tenor="10Y",
                manual_legs=[leg, {**leg, "direction": -1}],
            ),
        )
        updated = self.call("/api/trade-sheets/" + r["id"])[1]
        self.assertEqual(updated["country"], "UK")
        self.assertEqual(updated["tenor"], "10Y")
        self.assertEqual(
            self.call(f'/api/trade-sheets/{r["id"]}/positions', {})[0], 201
        )
        self.assertEqual(
            self.call(f'/api/trade-sheets/{r["id"]}/positions', {})[0], 201
        )
        positions = self.call("/api/positions?status=all")[1]["items"]
        self.assertEqual(
            len([p for p in positions if p["linked_trade_sheet_id"] == r["id"]]), 2
        )
        linked = [p for p in positions if p["linked_trade_sheet_id"] == r["id"]]
        self.assertTrue(linked[0]["group_id"])
        self.assertEqual(linked[0]["group_id"], linked[1]["group_id"])

    def test_confirmed_execution_preserves_plan_and_links_actual_positions(self):
        planned = dict(
            country="US",
            currency="USD",
            asset_class="bond",
            ticker="Execution test",
            tenor="5Y",
            direction=-1,
            entry_price=99,
            notional=1000,
        )
        _, trade = self.call(
            "/api/trade-sheets", dict(title="Execution plan", manual_legs=[planned])
        )
        fill = dict(
            entry_price=98.5,
            quantity=0,
            notional=2000,
            book="Actual",
            trade_date="2026-11-05",
            ticker="must not override",
        )
        path = f'/api/trade-sheets/{trade["id"]}/positions'
        status, result = self.call(path, dict(execution_legs=[fill]))
        self.assertEqual(status, 201, result)
        position = result["items"][0]
        self.assertEqual(position["entry_price"], 98.5)
        self.assertEqual(position["notional"], 2000)
        self.assertEqual(position["ticker"], planned["ticker"])
        self.assertEqual(position["direction"], -1)
        self.assertEqual(position["book"], "Actual")
        self.assertEqual(position["trade_date"], "2026-11-05")
        self.assertEqual(position["linked_trade_sheet_id"], trade["id"])
        saved = self.call("/api/trade-sheets/" + trade["id"])[1]
        self.assertEqual(saved["manual_legs"], [planned])
        self.assertEqual(saved["status"], trade["status"])
        self.call("/api/positions/" + position["id"], dict(status="closed"), "PATCH")
        self.assertEqual(self.call(path, dict(execution_legs=[fill]))[0], 409)
        self.assertEqual(self.call(path, {})[0], 409)
        unchanged = next(
            row
            for row in self.call("/api/positions?status=all")[1]["items"]
            if row["id"] == position["id"]
        )
        self.assertEqual(unchanged["status"], "closed")

    def test_confirmed_execution_serializes_tabs_and_rejects_changed_plan(self):
        from concurrent.futures import ThreadPoolExecutor

        planned = dict(
            country="US",
            asset_class="bond",
            ticker="Concurrent test",
            tenor="5Y",
            notional=1000,
        )
        _, trade = self.call(
            "/api/trade-sheets", dict(title="Concurrent plan", manual_legs=[planned])
        )
        path = f'/api/trade-sheets/{trade["id"]}/positions'
        fill = dict(
            entry_price=98, notional=1000, book="Actual", trade_date="2026-11-05"
        )
        self.assertEqual(
            self.call(
                path,
                dict(
                    execution_legs=[fill],
                    expected_plan_legs=[{**planned, "ticker": "Stale product"}],
                ),
            )[0],
            409,
        )

        def confirm(price):
            return self.call(
                path,
                dict(
                    execution_legs=[{**fill, "entry_price": price}],
                    expected_plan_legs=[planned],
                ),
            )

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(confirm, (97, 96)))
        self.assertEqual(sorted(status for status, _ in results), [201, 409])
        saved = next(
            payload["items"][0] for status, payload in results if status == 201
        )
        positions = self.call("/api/positions?status=all")[1]["items"]
        actual = [
            row for row in positions if row["linked_trade_sheet_id"] == trade["id"]
        ]
        self.assertEqual(len(actual), 1)
        self.assertEqual(actual[0]["entry_price"], saved["entry_price"])

    def test_confirmed_execution_validation_is_atomic(self):
        planned = dict(
            country="US",
            currency="USD",
            asset_class="irs",
            ticker="Validation test",
            tenor="5Y",
            notional=1000,
        )
        _, trade = self.call(
            "/api/trade-sheets",
            dict(title="Validation plan", manual_legs=[planned, planned]),
        )
        path = f'/api/trade-sheets/{trade["id"]}/positions'
        fill = dict(
            entry_price=-0.5,
            quantity=0,
            notional=1000,
            book="Actual",
            trade_date="2026-11-05",
        )
        invalid = [
            {**fill, "entry_price": ""},
            {**fill, "entry_price": "NaN"},
            {**fill, "quantity": -1},
            {**fill, "notional": 0},
            {**fill, "notional": "inf"},
            {**fill, "trade_date": "2026-02-30"},
            {**fill, "trade_date": "20261105"},
            {**fill, "book": "  "},
            {},
        ]
        for second in invalid:
            with self.subTest(second=second):
                status, result = self.call(path, dict(execution_legs=[fill, second]))
                self.assertEqual(status, 422, result)
        for shape in (None, [], {}, [fill], [fill, None]):
            with self.subTest(shape=shape):
                self.assertEqual(self.call(path, dict(execution_legs=shape))[0], 422)
        rows = self.call("/api/positions?status=all")[1]["items"]
        self.assertFalse(
            any(row["linked_trade_sheet_id"] == trade["id"] for row in rows)
        )
        status, result = self.call(
            path, dict(execution_legs=[fill, {**fill, "entry_price": 0}])
        )
        self.assertEqual(status, 201, result)
        self.assertEqual([row["entry_price"] for row in result["items"]], [-0.5, 0])

    def test_checkins_preserve_review_text(self):
        self.assertEqual(
            self.call(
                "/api/daily-reviews",
                dict(
                    review_date="2030-01-01",
                    judgment="manual diary",
                    reference_ids=[self.reference],
                ),
            )[0],
            201,
        )
        self.call(
            "/api/daily-reviews",
            dict(review_date="2030-01-01", check_action="morning"),
        )
        self.call(
            "/api/daily-reviews",
            dict(review_date="2030-01-01", check_action="evening"),
        )
        row = next(
            r
            for r in self.call("/api/daily-reviews")[1]["items"]
            if r["review_date"] == "2030-01-01"
        )
        self.assertEqual(row["judgment"], "manual diary")
        self.assertEqual(row["reference_ids"], [self.reference])
        self.assertTrue(row["morning_checkin_at"] and row["evening_checkout_at"])
        self.assertNotIn("snapshot", row)

    def test_invalid_official_reference_rejected(self):
        self.assertEqual(
            self.call(
                "/api/trade-sheets",
                dict(title="invalid citation", reference_ids=["fake-reference"]),
            )[0],
            422,
        )

    def test_inference_write_rejected(self):
        self.assertEqual(
            self.call(
                "/api/trade-sheets", dict(title="fake", auto_analysis={"forecast": 99})
            )[0],
            409,
        )

    def test_nonfinite_position_rejected(self):
        self.assertEqual(
            self.call("/api/positions", dict(book="test", entry_price="NaN"))[0], 422
        )


if __name__ == "__main__":
    unittest.main()
