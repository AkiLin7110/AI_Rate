from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.official_data import eurostat_hicp as importer


class HicpImportTests(unittest.TestCase):
    def response(self, category, label):
        class Response:
            url = importer.BASE
            content = b"official fixture"

            def raise_for_status(self):
                pass

            def json(self):
                times = {f"2025-{month:02d}": month - 8 for month in range(8, 13)}
                times.update({f"2026-{month:02d}": month + 4 for month in range(1, 9)})
                return {
                    "source": "ESTAT",
                    "updated": "2026-09-17",
                    "id": ["freq", "unit", "coicop18", "geo", "time"],
                    "size": [1, 1, 1, 1, 13],
                    "dimension": {
                        **{
                            key: {
                                "category": {
                                    "index": {value: 0},
                                    "label": {value: label},
                                }
                            }
                            for key, value in [
                                ("freq", "M"),
                                ("unit", "RCH_A"),
                                ("coicop18", category),
                                ("geo", "EA"),
                            ]
                        },
                        "time": {"category": {"index": times}},
                    },
                    "value": {str(index): 3.2 for index in range(13)},
                }

        return Response()

    def test_bad_config_does_not_write_evidence_or_database(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            config.write_text(json.dumps({"markets": []}))
            evidence = Path(directory) / "evidence.json"
            responses = [
                self.response(code, label) for code, label in importer.SERIES.values()
            ]
            with (
                patch.object(importer.requests, "get", side_effect=responses),
                patch.object(importer, "MACRO_DETAIL_PATH", config),
                patch.object(importer, "DESTINATION", evidence),
                patch.object(importer, "retain_response"),
                patch.object(importer, "connect") as database,
            ):
                with self.assertRaisesRegex(ValueError, "Expected 3 configured"):
                    importer.capture()
                database.assert_not_called()
                self.assertFalse(evidence.exists())
                self.assertEqual(json.loads(config.read_text()), {"markets": []})

    def test_wrong_official_definition_is_rejected(self):
        response = self.response("TOTAL", "Incorrect classification")
        with (
            patch.object(importer.requests, "get", return_value=response),
            patch.object(importer, "retain_response"),
            patch.object(importer, "connect") as database,
        ):
            with self.assertRaisesRegex(ValueError, "definition changed"):
                importer.capture()
            database.assert_not_called()
