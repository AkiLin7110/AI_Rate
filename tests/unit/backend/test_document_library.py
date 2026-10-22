"""Durable files survive runtime deletion and never overwrite concurrent changes."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import shutil
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from backend.storage.document_library import DocumentLibrary, is_document_path


class DocumentLibraryTests(unittest.TestCase):
    def test_waiting_capture_cannot_delete_a_report_saved_by_another_capture(self):
        self.write(self.runtime)
        self.library.import_directory(self.runtime)
        original_connect = self.library.connect

        @contextmanager
        def capture_after_another_writer():
            self.write(self.runtime, "data/uploads/reports/new.pdf", b"new report")
            other_writer = DocumentLibrary(self.database)
            other_writer.import_directory(self.runtime)
            with original_connect() as connection:
                yield connection

        with patch.object(self.library, "connect", capture_after_another_writer):
            self.library.import_directory(self.runtime, synchronize_deletions=True)
        fresh = self.root / "fresh-runtime"
        self.library.restore(fresh)
        self.assertEqual(
            (fresh / "data/uploads/reports/new.pdf").read_bytes(), b"new report"
        )

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / "portable.sqlite3"
        self.library = DocumentLibrary(self.database)
        self.runtime = self.root / "runtime"

    def write(
        self,
        root,
        logical="data/uploads/reports/research.pdf",
        content=b"original PDF bytes",
    ):
        path = root / logical
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_copying_only_database_restores_exact_documents(self):
        source = self.root / "source"
        self.write(source)
        self.write(source, "config/market.json", b'{"vintage":2026}')
        self.library.import_directory(source, only_missing=True)
        self.assertFalse((source / ".document-index.json").exists())
        second_db = self.root / "other-computer.sqlite3"
        shutil.copy2(self.database, second_db)
        self.assertEqual(DocumentLibrary(second_db).restore(self.runtime), 2)
        self.assertEqual(
            (self.runtime / "data/uploads/reports/research.pdf").read_bytes(),
            b"original PDF bytes",
        )
        self.assertEqual(
            (self.runtime / "config/market.json").read_bytes(), b'{"vintage":2026}'
        )
        shutil.rmtree(self.runtime)
        self.assertEqual(DocumentLibrary(second_db).restore(self.runtime), 2)

    def test_prepare_preserves_pending_background_changes(self):
        source = self.root / "source"
        self.write(source)
        self.library.import_directory(source, only_missing=True)
        self.library.restore(self.runtime)
        path = self.write(self.runtime, content=b"new report still being processed")
        self.library.restore(self.runtime)
        self.assertEqual(path.read_bytes(), b"new report still being processed")
        self.library.import_directory(self.runtime, synchronize_deletions=True)
        shutil.rmtree(self.runtime)
        self.library.restore(self.runtime)
        self.assertEqual(path.read_bytes(), b"new report still being processed")

    def test_remote_database_change_replaces_unchanged_cache(self):
        source = self.root / "source"
        self.write(source)
        self.library.import_directory(source, only_missing=True)
        self.library.restore(self.runtime)
        self.write(source, content=b"company update")
        self.library.import_directory(source)
        self.library.restore(self.runtime)
        self.assertEqual(
            (self.runtime / "data/uploads/reports/research.pdf").read_bytes(),
            b"company update",
        )

    def test_conflicting_remote_and_local_changes_are_not_silently_lost(self):
        source = self.root / "source"
        self.write(source)
        self.library.import_directory(source, only_missing=True)
        self.library.restore(self.runtime)
        self.write(source, content=b"company update")
        self.library.import_directory(source)
        path = self.write(self.runtime, content=b"local update")
        with self.assertRaisesRegex(RuntimeError, "both changed"):
            self.library.restore(self.runtime)
        self.assertEqual(path.read_bytes(), b"local update")

    def test_deleted_runtime_file_stays_deleted_on_other_computer(self):
        self.write(self.runtime)
        self.library.import_directory(self.runtime)
        (self.runtime / "data/uploads/reports/research.pdf").unlink()
        self.library.import_directory(self.runtime, synchronize_deletions=True)
        self.assertEqual(self.library.restore(self.root / "fresh-runtime"), 0)

    def test_migration_cannot_replace_a_newer_company_document(self):
        self.write(self.runtime, content=b"company update")
        self.library.import_directory(self.runtime)
        source = self.root / "old-source"
        self.write(source, content=b"old source")
        self.library.import_directory(source, only_missing=True)
        fresh = self.root / "fresh-runtime"
        self.library.restore(fresh)
        self.assertEqual(
            (fresh / "data/uploads/reports/research.pdf").read_bytes(),
            b"company update",
        )

    def test_path_validation_and_corruption_rejected(self):
        for path in (
            "../config/secret",
            "/config/file",
            "config/../../escape",
            "config\\escape",
            "src/generated.py",
            "data/uploads/reports/../../escape",
        ):
            self.assertFalse(is_document_path(path), path)
        self.write(self.runtime)
        self.library.import_directory(self.runtime)
        with sqlite3.connect(self.database) as connection:
            connection.execute("UPDATE documents SET content=?", (b"corrupt",))
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.library.restore(self.root / "fresh-runtime")

    def test_database_update_with_same_size_and_timestamp_refreshes_cache(self):
        import hashlib
        import os

        self.write(self.runtime, content=b"old bytes")
        self.library.import_directory(self.runtime)
        path = self.runtime / "data/uploads/reports/research.pdf"
        timestamp = path.stat().st_mtime_ns
        with sqlite3.connect(self.database) as connection:
            connection.execute(
                "UPDATE documents SET content=?,sha256=?",
                (b"new bytes", hashlib.sha256(b"new bytes").hexdigest()),
            )
        os.utime(path, ns=(timestamp, timestamp))
        self.library.restore(self.runtime)
        self.assertEqual(path.read_bytes(), b"new bytes")
