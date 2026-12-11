"""Synthesis uses cited public news, real generation states and content-keyed caches."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import json
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.market import market_brief_digest as digest
from tests.unit.backend.test_error_recovery import handler


def fixture():
    rows = []
    for identity, region, title in [
        ("uk-prices", "UK", "UK inflation eases to 2.8% from 3.1%"),
        ("uk-policy", "UK", "Bank of England holds rates at 4.0%"),
        ("eu-policy", "EUR", "ECB policy outlook"),
    ]:
        rows.append(
            dict(
                id=identity,
                region=region,
                regions=[region],
                title=title,
                summary="Services prices remain sticky; officials are cautious.",
                source_id="test",
                source_name="Test News",
                url="https://example.com/" + identity,
                published_at="2026-12-11T02:00:00Z",
                analysis={"drivers": [{"id": "policy"}]},
            )
        )
    return dict(
        as_of="2026-12-11",
        days=1,
        items=rows,
        sources=[dict(id="test", stale=False, status="ok")],
    )


def generated(material):
    return {
        "markets": [
            dict(
                region=market["region"],
                points=(
                    [
                        dict(
                            text="英國與歐洲消息顯示政策仍待觀察，價格黏性與央行謹慎態度需要合併解讀。",
                            source_ids=market["source_ids"][:2],
                        )
                    ]
                    if market["count"]
                    else []
                ),
            )
            for market in material["markets"]
        ]
    }


class MarketBriefDigestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = fixture()
        self.payload = dict(as_of="2026-12-11", days=1, region="Global")
        for target, name, value in [
            (digest, "CACHE", Path(folder.name) / "digests.json"),
            (digest, "_jobs", {}),
            (digest, "_active", None),
            (digest.market_brief, "snapshot", lambda *args: copy.deepcopy(self.data)),
            (digest, "codex_executable", lambda: "/test/codex"),
        ]:
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepared(self, **changes):
        return digest.prepare({**self.payload, **changes})

    def await_result(self, identity):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = digest.digest_status(identity)
            if result["status"] != "running":
                return result
            time.sleep(0.01)
        self.fail("digest worker did not finish")

    def test_scope_filters_sampling_and_content_key(self):
        key, material = self.prepared(region="UK")
        self.assertEqual([m["region"] for m in material["markets"]], ["UK"])
        self.assertEqual(len(material["documents"]), 2)
        self.assertEqual(self.prepared(region="UK")[0], key)
        self.data["items"][0]["summary"] += " Updated source."
        self.assertNotEqual(self.prepared(region="UK")[0], key)
        _, empty = self.prepared(publisher="not-present")
        self.assertTrue(all(not m["count"] for m in empty["markets"]))
        _, empty = self.prepared(theme="not-present")
        self.assertFalse(empty["documents"])
        self.data["items"].extend(
            [{**self.data["items"][0], "id": "copy-" + str(i)} for i in range(25)]
        )
        _, limited = self.prepared(region="UK")
        self.assertEqual(limited["markets"][0]["count"], 27)
        self.assertEqual(limited["markets"][0]["reviewed_count"], 20)

    def test_title_only_and_source_limits_remain_in_prompt_material(self):
        self.data["items"][0].update(
            delivery="google_news", publication_date_warning="日期待核對"
        )
        self.data["sources"][0].update(stale=True, status="error")
        _, material = self.prepared(region="UK")
        row = next(r for r in material["documents"] if r["id"] == "uk-prices")
        self.assertEqual(row["summary"], "")
        self.assertEqual(row["basis"], "title_only")
        self.assertTrue(row["stale"] and row["source_failed"])
        self.assertEqual(row["publication_date_warning"], "日期待核對")
        self.assertIn("不可信", digest.INSTRUCTIONS)
        self.assertIn("整合多篇", digest.INSTRUCTIONS)

    def test_validation_requires_traditional_chinese_scoped_citations_and_supported_numbers(
        self,
    ):
        _, material = self.prepared(region="UK")
        valid = generated(material)
        self.assertEqual(len(digest.validate_result(valid, material)[0]["points"]), 1)
        cases = [
            dict(text="This is an English extract with unsupported conclusions."),
            dict(text="经济增长为这个国家带来新的货币政策机会。"),
            dict(source_ids=["eu-policy"]),
            dict(source_ids=[]),
            dict(text="英國通膨已下降至9.9%，顯示政策目前需要大幅調整。"),
        ]
        for changes in cases:
            result = copy.deepcopy(valid)
            result["markets"][0]["points"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                digest.validate_result(result, material)
        result = copy.deepcopy(valid)
        result["markets"][0]["points"][0][
            "text"
        ] = "英國通膨由3.1%降至2.8%，央行利率維持4.0%，價格黏性仍有待後續消息確認。"
        digest.validate_result(result, material)
        with self.assertRaises(ValueError):
            digest.validate_result({"markets": []}, material)

    def test_copied_chinese_titles_are_rejected(self):
        self.data["items"][0]["title"] = "英國央行維持利率不變並持續關注薪資壓力"
        _, material = self.prepared(region="UK")
        result = generated(material)
        result["markets"][0]["points"][0].update(
            text=self.data["items"][0]["title"], source_ids=["uk-prices"]
        )
        with self.assertRaisesRegex(ValueError, "重列標題"):
            digest.validate_result(result, material)

    def test_amount_conversion_preserves_value_across_english_and_chinese_units(self):
        self.assertEqual(
            digest._numbers("$90.76 billion and $500 million"),
            digest._numbers("907.6億與5億"),
        )
        self.assertEqual(
            digest._numbers("4.00% and 3,000"), digest._numbers("4.0%與3000")
        )
        self.assertNotEqual(digest._numbers("$500 million"), digest._numbers("50億"))
        self.assertEqual(
            digest._numbers("0.25 percentage points"), digest._numbers("25基點")
        )
        self.assertNotEqual(digest._numbers("25 basis points"), digest._numbers("25%"))
        self.assertEqual(
            digest._numbers("December and March"), digest._numbers("12月與3月")
        )

    def test_running_requests_share_one_generation_and_ready_cache_survives_memory_reset(
        self,
    ):
        entered, release = threading.Event(), threading.Event()

        def model(material):
            entered.set()
            release.wait(2)
            return generated(material)

        with patch.object(digest, "run_codex", side_effect=model) as model_call:
            first = digest.request_digest(self.payload)
            self.assertTrue(entered.wait(1))
            same = digest.request_digest(self.payload)
            self.assertEqual(same["id"], first["id"])
            self.assertEqual(
                digest.request_digest({**self.payload, "region": "UK"})["status"],
                "waiting",
            )
            self.assertEqual(model_call.call_count, 1)
            release.set()
            ready = self.await_result(first["id"])
            self.assertEqual(ready["status"], "ready")
            digest._jobs.clear()
            cached = digest.request_digest(self.payload)
            self.assertEqual(cached["generated_at"], ready["generated_at"])
            self.assertEqual(model_call.call_count, 1)

    def test_empty_requests_never_call_codex_and_errors_require_explicit_retry(self):
        with patch.object(
            digest, "run_codex", side_effect=RuntimeError("測試額度不足")
        ) as model:
            empty = digest.request_digest({**self.payload, "publisher": "absent"})
            self.assertEqual(empty["status"], "ready")
            model.assert_not_called()
            first = digest.request_digest(self.payload)
            failed = self.await_result(first["id"])
            self.assertEqual(failed["status"], "error")
            self.assertEqual(digest.request_digest(self.payload)["status"], "error")
            self.assertEqual(model.call_count, 1)
        with patch.object(digest, "run_codex", side_effect=generated):
            retry = digest.request_digest({**self.payload, "force": True})
            self.assertEqual(self.await_result(retry["id"])["status"], "ready")

    def test_invalid_request_and_missing_jobs(self):
        for values in [dict(region="US"), dict(publisher=[]), dict(force="yes")]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.prepared(**values)
        for identity in ["invalid", "a" * 64]:
            with self.assertRaises(ValueError):
                digest.digest_status(identity)

    def test_live_model_disabled_in_automated_tests(self):
        with (
            patch.object(digest.subprocess, "Popen") as process,
            self.assertRaisesRegex(RuntimeError, "測試期間"),
        ):
            digest.run_codex({})
        process.assert_not_called()

    def test_codex_invocation_is_ephemeral_read_only_and_receives_news_only_on_stdin(
        self,
    ):
        _, material = self.prepared(region="UK")
        process = Mock(returncode=0)
        process.__enter__ = Mock(return_value=process)
        process.__exit__ = Mock(return_value=False)

        def launch(command, **kwargs):
            output = Path(command[command.index("--output-last-message") + 1])
            process.communicate.side_effect = lambda *args, **kw: output.write_text(
                json.dumps(generated(material)), encoding="utf-8"
            )
            return process

        with (
            patch.dict("os.environ", {"RATES_TESTING": "0"}),
            patch.object(digest.subprocess, "Popen", side_effect=launch) as popen,
        ):
            result = digest.run_codex(material)
        command = popen.call_args.args[0]
        self.assertIn("--ephemeral", command)
        self.assertIn("--ignore-user-config", command)
        self.assertIn("read-only", command)
        self.assertIn("shell_tool", command)
        self.assertIn('web_search="disabled"', command)
        self.assertNotIn("uk-prices", " ".join(command))
        self.assertIn("uk-prices", process.communicate.call_args.args[0])
        digest.validate_result(result, material)

    def test_timeout_terminates_owned_process_tree(self):
        process = Mock(returncode=0)
        process.__enter__ = Mock(return_value=process)
        process.__exit__ = Mock(return_value=False)
        process.communicate.side_effect = [
            subprocess.TimeoutExpired("codex", 180),
            None,
        ]
        with (
            patch.dict("os.environ", {"RATES_TESTING": "0"}),
            patch.object(digest.subprocess, "Popen", return_value=process),
            patch.object(digest, "terminate_process_tree") as terminate,
        ):
            with self.assertRaisesRegex(RuntimeError, "逾時"):
                digest.run_codex({})
        terminate.assert_called_once_with(process, force=True)

    def test_http_jobs_do_not_persist_workspace_documents(self):
        request = handler("/api/market-brief/summaries", self.payload)
        with (
            patch.object(
                digest,
                "request_digest",
                return_value=dict(status="running", id="a" * 64),
            ),
            patch("backend.api.http_server.persist_runtime_documents") as persist,
        ):
            request.do_POST()
            self.assertEqual(request.response_status, 202)
            persist.assert_not_called()
        request = handler("/api/market-brief/summaries/" + "a" * 64)
        request.command = "GET"
        with (
            patch.object(digest, "digest_status", return_value=dict(status="ready")),
            patch("backend.api.http_server.persist_runtime_documents") as persist,
        ):
            request.do_GET()
            self.assertEqual(request.response_status, 200)
            persist.assert_not_called()


if __name__ == "__main__":
    unittest.main()
