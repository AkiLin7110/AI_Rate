"""Contracts observed on Standard Chartered's authenticated native search."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.crawlers.sc_reports import (
    document_row,
    fetch_original,
    query_for,
    scan_feed,
    search_packet,
)
from backend.crawlers.sc_sources import BASE_URL
from backend.crawlers.sync_state import CrawlFailure


def record(identity=1, codes=None, kind="FX_ALT", stamp="2026-11-20T09:06:03.000Z"):
    return dict(
        entityType="report",
        continuationMarker=[identity, "opaque-synthetic-marker", 1],
        payload=dict(
            reportId=identity,
            title="Synthetic rates publication",
            publishedDateTime=stamp,
            languageCode="ENG",
            assetClassCodes=codes or ["FX", "RATES", "ECONOMICS"],
            publicationType=dict(code=kind, name="Synthetic publication type"),
            abstract={"html": "Do not retain private abstract"},
            authors=["Do not retain personal metadata"],
        ),
    )


def response(records, total):
    return SimpleNamespace(
        status=200,
        json=lambda: dict(hits=total, count=len(records), results=records),
    )


class SCReportsTests(unittest.TestCase):
    def make_run(self):
        return SimpleNamespace(
            window=dict(
                start="2026-10-21T00:00:00+00:00", end="2026-11-21T00:00:00+00:00"
            ),
            args=SimpleNamespace(target_date=""),
            checkpoint=Mock(),
            complete=False,
        )

    def test_whitelist_and_cross_listing_from_official_payload(self):
        row = document_row(record(), "fx")
        self.assertEqual(row["article_id"], "sc:1")
        self.assertEqual(row["asset_class"], "multi_asset")
        self.assertEqual(
            [v["label"] for v in row["source_asset_classes"]], ["FX", "Rate"]
        )
        self.assertEqual(
            document_row(record(codes=["RATES"]), "rates")["asset_class"], "bond"
        )
        self.assertEqual(document_row(record(codes=["FX"]), "fx")["asset_class"], "fx")
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("opaque-synthetic-marker", json.dumps(row))
        late = document_row(record(stamp="2026-11-20T23:59:00Z"), "fx")
        self.assertEqual(late["publication_date"], "2026-11-20")
        for kind in ["INVITE", "PODCAST", "VIDEO_VIEW"]:
            self.assertEqual(
                document_row(record(kind=kind), "fx")["excluded_kind"],
                "media_companion",
            )
        for bad in [
            record(0),
            record(codes=["RATES"]),
            record(kind="TOP_WKLY_RDS"),
            record(stamp="2026-11-20"),
        ]:
            with self.assertRaises(CrawlFailure):
                document_row(bad, "fx")

    def test_frozen_dates_and_native_membership_filter(self):
        run = self.make_run()
        query = query_for(run, "rates")
        self.assertIn("payload.assetClassCodes:(RATES)", query["filterExpression"])
        self.assertIn("ENG OR TRAD_CHN", query["filterExpression"])
        self.assertIn(
            "NOT payload.publicationType.code:TOP_WKLY_RDS", query["filterExpression"]
        )
        self.assertIn(
            "[2026-10-21T00:00:00.000Z TO 2026-11-21T00:00:00.000Z]",
            query["filterExpression"],
        )
        run.args.target_date = "2026-11-20"
        self.assertIn(
            "[2026-11-19T00:00:00.000Z TO", query_for(run, "fx")["filterExpression"]
        )

    def test_two_feeds_continue_with_last_result_marker_and_same_frozen_query(self):
        ctx = SimpleNamespace(request=Mock())
        ctx.request.post.side_effect = [
            response([record(2)], 2),
            response([record(1)], 2),
            response([], 0),
        ]
        run = self.make_run()
        with patch("backend.crawlers.sc_reports.process_rows") as process:
            scan_feed(run, ctx)
        self.assertTrue(run.complete)
        self.assertEqual(
            run.window["source_coverage"]["fx"], dict(rows=2, total=2, complete=True)
        )
        call = ctx.request.post.call_args_list[1]
        self.assertTrue(call.args[0].endswith("continueSearch"))
        self.assertEqual(
            call.kwargs["data"]["continuationMarker"], record(2)["continuationMarker"]
        )
        self.assertEqual(
            call.kwargs["data"]["searchRequest"],
            ctx.request.post.call_args_list[0].kwargs["data"],
        )
        self.assertNotIn("opaque-synthetic-marker", json.dumps(run.window))
        self.assertEqual(sum(len(c.args[1]["rows"]) for c in process.call_args_list), 2)

    def test_empty_repeated_unsorted_or_changing_feed_cannot_claim_completion(self):
        for pages in [
            [response([record()], 2), response([], 2)],
            [response([record()], 2), response([record()], 2)],
            [response([record()], 2), response([record(2)], 3)],
            [
                response(
                    [
                        record(stamp="2026-11-20T09:00:00Z"),
                        record(2, stamp="2026-11-20T10:00:00Z"),
                    ],
                    2,
                )
            ],
            [response([record(stamp="2026-10-20T09:00:00Z")], 1)],
            [response([record(stamp="2026-11-22T09:00:00Z")], 1)],
            [response([dict(record(), continuationMarker=[])], 2)],
        ]:
            run = self.make_run()
            ctx = SimpleNamespace(request=Mock())
            ctx.request.post.side_effect = pages
            with (
                patch("backend.crawlers.sc_reports.process_rows"),
                self.assertRaises(CrawlFailure) as exc,
            ):
                scan_feed(run, ctx)
            self.assertEqual(exc.exception.code, "coverage_incomplete")
            self.assertFalse(run.complete)

    def test_auth_redirect_malformed_counts_and_forbidden_fail_clearly(self):
        query = query_for(self.make_run(), "fx")
        for code in ["SEC-COMM-A-ONL-302", "SEC-COMM-S-ONL-306"]:
            ctx = SimpleNamespace(request=Mock())
            ctx.request.post.return_value = SimpleNamespace(
                status=200,
                json=lambda: {
                    "payloadResponse": {"errorResponse": [{"errorCode": code}]}
                },
            )
            with self.assertRaises(CrawlFailure) as exc:
                search_packet(ctx, query)
            self.assertEqual(exc.exception.code, "auth_required")
        for packet, code in [
            (
                SimpleNamespace(
                    status=200,
                    json=lambda: {
                        "payloadResponse": {
                            "errorResponse": [{"errorCode": "SEC-COMM-A-ONL-302"}]
                        }
                    },
                ),
                "auth_required",
            ),
            (SimpleNamespace(status=200, url=BASE_URL + "/static/"), "auth_required"),
            (response([], True), "response_changed"),
            (response([], -1), "response_changed"),
            (
                SimpleNamespace(
                    status=200, json=lambda: dict(hits=1, results=[], count=1)
                ),
                "response_changed",
            ),
            (SimpleNamespace(status=403), "access_denied"),
        ]:
            ctx = SimpleNamespace(request=Mock())
            ctx.request.post.return_value = packet
            with self.assertRaises(CrawlFailure) as exc:
                search_packet(ctx, query)
            self.assertEqual(exc.exception.code, code)

    def test_original_requires_pdf_not_login_or_error_and_retries_transient_failure(
        self,
    ):
        ctx = SimpleNamespace(request=Mock())
        url = BASE_URL + "/protected/rp/api/data/render/1"
        for actual, content, code in [
            (BASE_URL + "/static/", b"<html>Boot page</html>", "auth_required"),
            (url, b'<input type="password">', "auth_required"),
            (url, b"<h1>Not PDF</h1>", "pdf_missing"),
        ]:
            ctx.request.get.return_value = SimpleNamespace(
                status=200, url=actual, body=lambda: content
            )
            with self.assertRaises(CrawlFailure) as exc:
                fetch_original(ctx, document_row(record(), "fx"))
            self.assertEqual(exc.exception.code, code)
        ctx.request.get.side_effect = [
            TimeoutError("slow original"),
            SimpleNamespace(status=200, url=url, body=lambda: b"%PDF-original"),
        ]
        self.assertEqual(
            fetch_original(ctx, document_row(record(), "fx")), b"%PDF-original"
        )

    def test_authenticator_and_crawler_use_saved_session_without_portal_ui(self):
        from contextlib import nullcontext

        from backend.crawlers.sc_reports import login_sc, run_sc

        ctx = SimpleNamespace(request=Mock())
        ctx.request.post.return_value = response([], 0)
        run = self.make_run()
        run.root = "synthetic-profile"
        run.restore_progress = Mock()
        with (
            patch(
                "playwright.sync_api.sync_playwright", return_value=nullcontext(Mock())
            ),
            patch(
                "backend.crawlers.portal_worker.persistent",
                side_effect=lambda *a, **k: nullcontext(ctx),
            ),
            patch("backend.crawlers.sc_reports.edge_launch_options", return_value={}),
        ):
            run_sc(run)
            self.assertTrue(run.complete)
            self.assertEqual(login_sc(run.root)["status"], "success")
        self.assertEqual(ctx.request.post.call_count, 4)


if __name__ == "__main__":
    unittest.main()
