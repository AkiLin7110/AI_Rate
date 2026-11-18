"""Citi feed contracts with synthetic official protocol and original pages."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.crawlers import citi_reports as citi
from backend.crawlers.citi_originals import validate_snapshot
from backend.crawlers.sync_state import CrawlFailure


def response(
    data,
    path="/marketbuzz-publication-service/publication/init",
    config=None,
    status=200,
):
    return SimpleNamespace(
        url="https://www.citivelocity.com" + path,
        status=status,
        json=lambda: data,
        request=SimpleNamespace(
            post_data_json={"config": config or {"portletId": "target"}}
        ),
    )


def row(stamp="2026-11-17T20:00:00+00:00"):
    return dict(
        title="Synthetic Citi Rates Commentary",
        href="https://www.citivelocity.com/cv2/smartlink/commentary/API1",
        source_section="global_desk_strategy",
        listed_at=stamp,
        metadata=dict(
            id="API1",
            doc_url="https://www.citivelocity.com/cv-content-web/common/id/API1.html",
            article_url="",
            attachments=[],
            published_at=stamp,
        ),
    )


class CitiFeedTests(unittest.TestCase):
    def test_capture_whitelists_metadata_and_accepts_observed_scroll_protocol(self):
        capture = citi.FeedCapture()
        record = dict(
            id="API1",
            headline="Synthetic Citi Rates Commentary",
            timeInMilliseconds=1794945600000,
            trackingToken="private",
            docUrl="https://www.citivelocity.com/cv-content-web/common/id/API1.html",
        )
        capture.response(
            response(
                dict(portletId="target", docs=[record], hasMoreResults=True),
                config={"config": {"portletId": "target"}},
            )
        )
        capture.response(
            response(
                dict(docs=[], hasMoreResults=False),
                path="/marketbuzz-publication-service/publication/v2/docsRc",
                config={"portletId": "target", "params": {"sortBy": "Date"}},
            )
        )
        self.assertIsNone(capture.error)
        packet = capture.rates["target"]
        self.assertTrue(packet["ordered"])
        self.assertFalse(packet["more"])
        self.assertEqual(packet["generation"], 2)
        self.assertNotIn("private", json.dumps(packet))

    def test_other_portlet_access_error_is_scoped(self):
        capture = citi.FeedCapture()
        capture.response(
            response(
                dict(portletId="unrequested", docs=[], isEntitled=False),
                config={"portletId": "unrequested"},
            )
        )
        self.assertIsNone(capture.error)
        self.assertEqual(capture.rates_errors["unrequested"].code, "access_denied")

    def test_password_form_and_brand_prefixed_access_page_are_rejected(self):
        for body in [
            '<title>Citi Velocity</title><form><input type="password"></form>',
            "<h1>Citi Markets</h1><p>Access restricted. Sign in to view this report.</p>",
        ]:
            context = Mock()
            context.request.get.return_value = SimpleNamespace(
                status=200, body=lambda: body.encode()
            )
            with self.assertRaises(CrawlFailure) as error:
                citi.fetch_original(context, row())
            self.assertEqual(error.exception.code, "auth_required")

    def test_web_original_requires_real_title_evidence(self):
        context = Mock()
        body = (
            "<h1>Citi Markets</h1><p>Other synthetic commentary.</p>"
            + "<p>Useful market analysis.</p>" * 20
        )
        context.request.get.return_value = SimpleNamespace(
            status=200, body=lambda: body.encode()
        )
        payload = citi.fetch_original(context, row())
        with self.assertRaises(ValueError):
            validate_snapshot(
                payload,
                dict(
                    source_url=row()["href"],
                    source_section="global_desk_strategy",
                    title=row()["title"],
                ),
            )

    def test_commentary_follows_official_embedded_document_without_losing_title(self):
        article = row()
        outer = (
            "<title>"
            + article["title"]
            + '</title><iframe src="https://www.citivelocity.com/cv-content-web/storage/id/synthetic.html"></iframe>'
        ).encode()
        inner = (
            "<h1>Citi Markets</h1><p>" + "Full synthetic original. " * 20 + "</p>"
        ).encode()
        context = Mock()
        context.request.get.side_effect = [
            SimpleNamespace(status=200, body=lambda: outer),
            SimpleNamespace(status=200, body=lambda: inner),
        ]
        payload = citi.fetch_original(context, article)
        validate_snapshot(
            payload,
            dict(
                title=article["title"],
                source_url=article["href"],
                source_section=article["source_section"],
            ),
        )
        self.assertIn("Full synthetic original.", payload["text"])
        self.assertEqual(context.request.get.call_count, 2)

    def test_unrecognized_embedded_document_host_is_not_followed(self):
        context = Mock()
        context.request.get.return_value = SimpleNamespace(
            status=200,
            body=lambda: b'<iframe src="https://other.test/private.html"></iframe>',
        )
        with self.assertRaises(CrawlFailure):
            citi.fetch_original(context, row())
        self.assertEqual(context.request.get.call_count, 1)

    def test_supplemental_attachment_does_not_replace_primary_commentary(self):
        article = row()
        article["metadata"]["attachments"] = ["https://ir.citi.com/chart-pack.pdf"]
        body = (
            "<title>"
            + article["title"]
            + "</title><h1>Citi Markets</h1><p>"
            + "Complete primary commentary. " * 10
            + "</p>"
        ).encode()
        context = Mock()
        context.request.get.return_value = SimpleNamespace(
            status=200, body=lambda: body
        )
        with patch.object(citi, "request_pdf") as pdf:
            payload = citi.fetch_original(context, article)
            pdf.assert_not_called()
        self.assertIn("Complete primary commentary.", payload["text"])

    def test_official_full_report_pdf_precedes_web_snapshot(self):
        context = Mock()
        body = '<h1>Citi Markets</h1><a href="https://content.citivelocity.com/contentmodelui/aknetpublic/cm/synthetic.pdf">Please click here for the full report.</a>'
        context.request.get.return_value = SimpleNamespace(
            status=200, body=lambda: body.encode()
        )
        with patch.object(citi, "request_pdf", return_value=b"%PDF-synthetic") as fetch:
            self.assertEqual(citi.fetch_original(context, row()), b"%PDF-synthetic")
            self.assertEqual(fetch.call_count, 1)

    def test_empty_terminal_scroll_and_taipei_boundary_do_not_drop_next_page(self):
        page = Mock()
        frame = Mock()
        packets = [dict(more=True, ordered=True, generation=1)]
        rows = [row()]
        run = SimpleNamespace(
            args=SimpleNamespace(target_date="2026-11-18"),
            window={"start_date": "2026-11-01"},
            checkpoint=Mock(),
        )
        waits = 0

        def wait(page, capture, getter, *args):
            nonlocal waits
            waits += 1
            if waits == 2:
                packets[0].update(more=False, generation=2)
            return getter()

        with (
            patch.object(
                citi, "_rates_snapshot", return_value=(frame, {}, packets, rows)
            ),
            patch.object(citi, "_wait", side_effect=wait),
            patch.object(citi, "process_rows"),
        ):
            citi.scan_rates(run, None, page, citi.FeedCapture(), "rates_weekly")
        self.assertEqual(waits, 3)
        frame.locator.return_value.first.evaluate.assert_called_once()
        self.assertTrue(run.window["source_coverage"]["rates_weekly"]["complete"])

    def test_fx_filtered_feed_boundary_excludes_unrelated_short_batches(self):
        rows = [row("2026-10-01T00:00:00+00:00")]
        for target, expected in [(False, False), (True, True)]:
            cap = citi.FeedCapture()
            cap.wire_batches = [dict(target=target, end=True, count=1, limit=30)]
            cap.wire = {"x": {}}
            run = SimpleNamespace(
                args=SimpleNamespace(target_date=""),
                window={"start_date": "2026-11-01"},
                checkpoint=Mock(),
            )
            with (
                patch.object(citi, "_wait", return_value=rows),
                patch.object(citi, "_wire_snapshot", return_value=rows),
                patch.object(citi, "process_rows"),
            ):
                if expected:
                    citi.scan_fx(run, None, Mock(), cap)
                else:
                    with self.assertRaises(CrawlFailure):
                        citi.scan_fx(run, None, Mock(), cap)
            self.assertEqual(
                run.window["source_coverage"]["fx_wire_quants"]["complete"], expected
            )

    def test_fx_requested_feed_window_boundary_and_order_are_required(self):
        for stamps, expected in [
            (["2026-10-01T00:00:00+00:00"], True),
            (["2026-11-17T00:00:00+00:00"], False),
            (["2026-10-01T00:00:00+00:00", "2026-10-02T00:00:00+00:00"], False),
        ]:
            rows = [row(s) for s in stamps]
            cap = citi.FeedCapture()
            cap.wire_batches = [dict(target=True, end=False, count=30, limit=30)]
            cap.wire = {"x": {}}
            run = SimpleNamespace(
                args=SimpleNamespace(target_date=""),
                window={"start_date": "2026-11-01"},
                checkpoint=Mock(),
            )
            with (
                patch.object(citi, "_wait", return_value=rows),
                patch.object(citi, "_wire_snapshot", return_value=rows),
                patch.object(citi, "process_rows"),
            ):
                if expected:
                    citi.scan_fx(run, None, Mock(), cap)
                else:
                    with self.assertRaises(CrawlFailure):
                        citi.scan_fx(run, None, Mock(), cap)
            self.assertEqual(
                run.window["source_coverage"]["fx_wire_quants"]["complete"], expected
            )

    def test_citifx_branded_cover_header_date_is_not_a_prose_date(self):
        import io

        from reportlab.pdfgen.canvas import Canvas

        from backend.crawlers.portal_worker import pdf_publication_date

        def pdf(lines):
            stream = io.BytesIO()
            canvas = Canvas(stream)
            for n, line in enumerate(lines):
                canvas.drawString(20, 740 - 20 * n, line)
            canvas.save()
            return stream.getvalue()

        self.assertEqual(
            pdf_publication_date(
                pdf(
                    [
                        "CitiFX Quant",
                        "Market Commentary | CitiFX Flow & Positioning    16 November 2026",
                    ]
                )
            ),
            "2026-11-16",
        )
        self.assertEqual(
            pdf_publication_date(
                pdf(["CitiFX Quant", "Market outlook reviewed on 16 November 2026"])
            ),
            "",
        )

    def test_official_missing_research_pdf_uses_authenticated_rendition(self):
        article = row()
        article["metadata"].update(
            type="research", doc_url="https://ir.citi.com/synthetic.pdf"
        )
        snapshot = {"text": "complete original"}
        with (
            patch.object(
                citi, "request_pdf", side_effect=CrawlFailure("network_error", 404)
            ),
            patch.object(citi, "rendered_research", return_value=snapshot) as rendered,
        ):
            self.assertEqual(citi.fetch_original(Mock(), article), snapshot)
            rendered.assert_called_once()

    def test_research_summary_is_not_returned_before_body_and_disclosures_load(self):
        context = Mock()
        page = context.new_page.return_value
        page.url = "https://www.citivelocity.com/cv2/smartlink/research/123"
        frame = Mock()
        frame.url = (
            "https://www.citivelocity.com/rendition/eppublic/documentService/synthetic"
        )
        frame.evaluate.side_effect = [False, True]
        title = Mock()
        title.first.inner_text.return_value = "Synthetic Citi"
        headline = Mock()
        headline.count.return_value = 1
        headline.first.inner_text.return_value = "Rates Commentary"
        frame.locator.side_effect = lambda name: (
            title if name == ".CIRTitle" else headline
        )
        full = (
            "<h1>Synthetic Citi Rates Commentary</h1><p>Citi Markets</p>"
            + "<p>Complete original body.</p>" * 20
        )
        primary = Mock()
        primary.inner_html.return_value = full
        selectors = frame.locator.side_effect
        frame.locator.side_effect = lambda name: (
            primary if name == "#innerContentPane" else selectors(name)
        )
        page.frames = [frame]
        with patch.object(citi, "_auth_check"):
            payload = citi.rendered_research(context, row())
        frame.content.assert_not_called()
        primary.inner_html.assert_called_once()
        page.wait_for_timeout.assert_called_once()
        self.assertIn("Complete original body.", payload["text"])
        page.close.assert_called_once()

    def test_research_rendition_checks_its_actual_heading_and_closes_page(self):
        context = Mock()
        page = context.new_page.return_value
        page.url = "https://www.citivelocity.com/cv2/smartlink/research/123"
        frame = Mock()
        frame.url = (
            "https://www.citivelocity.com/rendition/eppublic/documentService/synthetic"
        )
        frame.evaluate.return_value = True
        title = Mock()
        title.first.inner_text.return_value = "Wrong publication"
        headline = Mock()
        headline.count.return_value = 1
        headline.first.inner_text.return_value = "Unrelated headline"
        frame.locator.side_effect = lambda name: (
            title if name == ".CIRTitle" else headline
        )
        page.frames = [frame]
        with patch.object(citi, "_auth_check"):
            with self.assertRaises(CrawlFailure) as error:
                citi.rendered_research(context, row())
        self.assertEqual(error.exception.code, "pdf_invalid")
        page.close.assert_called_once()

    def test_target_section_propagates_its_own_access_failure(self):
        capture = citi.FeedCapture()
        capture.rates_errors["target"] = CrawlFailure("access_denied")
        frame = SimpleNamespace(
            url="https://www.citivelocity.com/CompositePageService/page/MarketBuzz/Rates_Overview_New_Beta"
        )
        with patch.object(
            citi,
            "bounded_json",
            return_value={"rates_weekly": dict(portlets=["target"], rows=[])},
        ):
            with self.assertRaises(CrawlFailure):
                citi._rates_snapshot(
                    SimpleNamespace(frames=[frame]), capture, "rates_weekly"
                )


if __name__ == "__main__":
    unittest.main()
