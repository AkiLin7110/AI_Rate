"""Portable document storage with a disposable, conflict-checked runtime cache."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from functools import wraps
from pathlib import Path, PurePosixPath

_lock = threading.RLock()
DIRECTORIES = (
    "config",
    "data/official_sources",
    "data/reference-source",
    "data/uploads/reports",
    "public/maps",
)
INDEX_NAME = ".document-index.json"


def is_document_path(logical_path: str) -> bool:
    path = PurePosixPath(logical_path)
    if (
        path.is_absolute()
        or ".." in path.parts
        or "\\" in logical_path
        or ":" in logical_path
    ):
        return False
    return (
        any(logical_path.startswith(folder + "/") for folder in DIRECTORIES)
        or (
            logical_path.startswith("data/audits/")
            and path.suffix in {".json", ".csv", ".xlsx"}
        )
        or logical_path == "data/barclays_reports.json"
    )


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _index(root: Path) -> dict[str, str]:
    path = root / INDEX_NAME
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _save_index(root: Path, values: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / (INDEX_NAME + ".tmp")
    temporary.write_text(json.dumps(values, sort_keys=True), encoding="utf-8")
    temporary.replace(root / INDEX_NAME)


def _target(root: Path, logical: str) -> Path:
    path = root / logical
    if (
        not is_document_path(logical)
        or path.is_symlink()
        or not path.resolve().is_relative_to(root.resolve())
    ):
        raise ValueError(f"Document path escapes the runtime workspace: {logical}")
    return path


class DocumentLibrary:
    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS documents (
                logical_path TEXT PRIMARY KEY, content BLOB NOT NULL,
                sha256 TEXT NOT NULL, size INTEGER NOT NULL, modified_ns INTEGER NOT NULL
            )""")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.database, timeout=60)
        try:
            connection.execute("PRAGMA busy_timeout=60000")
            # Serialize cache restore and capture across API, workers and CLI processes.
            connection.execute("BEGIN IMMEDIATE")
            with connection:
                yield connection
        finally:
            connection.close()

    def import_directory(
        self,
        root: Path,
        *,
        only_missing: bool = False,
        synchronize_deletions: bool = False,
    ) -> int:
        count = 0
        with _lock, self.connect() as connection:
            candidates = []
            for folder in (*DIRECTORIES, "data/audits"):
                directory = root / folder
                if directory.exists():
                    candidates.extend(
                        p
                        for p in directory.rglob("*")
                        if p.is_file() and not p.is_symlink()
                    )
            if (root / "data/barclays_reports.json").is_file():
                candidates.append(root / "data/barclays_reports.json")
            previous = _index(root)
            existing = {
                row[0]: row[1:]
                for row in connection.execute(
                    "SELECT logical_path,sha256,size,modified_ns FROM documents"
                )
            }
            present = set()
            for path in candidates:
                logical = path.relative_to(root).as_posix()
                if not is_document_path(logical):
                    continue
                _target(root, logical)
                present.add(logical)
                stat = path.stat()
                stored = existing.get(logical)
                if stored and only_missing:
                    continue
                if (
                    stored
                    and previous.get(logical) == stored[0]
                    and stored[1:] == (stat.st_size, stat.st_mtime_ns)
                ):
                    previous[logical] = stored[0]
                    continue
                content = path.read_bytes()
                if path.stat().st_mtime_ns != stat.st_mtime_ns:
                    raise RuntimeError(f"Document changed while being saved: {logical}")
                digest = hashlib.sha256(content).hexdigest()
                if (
                    stored
                    and previous.get(logical, stored[0]) != stored[0]
                    and digest != stored[0]
                ):
                    raise RuntimeError(
                        f"Database and runtime document both changed: {logical}"
                    )
                connection.execute(
                    "INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)",
                    (
                        logical,
                        content,
                        digest,
                        len(content),
                        stat.st_mtime_ns,
                    ),
                )
                previous[logical] = digest
                count += 1
            if synchronize_deletions and not only_missing:
                for logical in set(previous) - present:
                    if _target(root, logical).exists():
                        continue
                    stored = existing.get(logical)
                    if stored and stored[0] != previous[logical]:
                        raise RuntimeError(
                            f"Database changed before document deletion: {logical}"
                        )
                    connection.execute(
                        "DELETE FROM documents WHERE logical_path=?", (logical,)
                    )
                    previous.pop(logical)
            # Migration reads immutable source files and must not create a source cache index.
            if not only_missing:
                _save_index(root, previous)
        return count

    def restore(self, root: Path) -> int:
        count = 0
        with _lock, self.connect() as connection:
            previous = _index(root)
            records = connection.execute(
                "SELECT logical_path,sha256,size,modified_ns FROM documents"
            ).fetchall()
            current = {row[0] for row in records}
            for logical, digest, size, modified in records:
                target = _target(root, logical)
                if target.is_file():
                    stat = target.stat()
                    if (
                        previous.get(logical) == digest
                        and stat.st_size == size
                        and stat.st_mtime_ns == modified
                    ):
                        previous[logical] = digest
                        continue
                    cached = _digest(target)
                    old = previous.get(logical)
                    if old == digest and cached != digest:
                        # A concurrent crawler has unsaved changes. Never restore over them.
                        continue
                    if old and old != digest and cached not in {old, digest}:
                        raise RuntimeError(
                            f"Database and runtime document both changed: {logical}"
                        )
                content = connection.execute(
                    "SELECT content FROM documents WHERE logical_path=?", (logical,)
                ).fetchone()[0]
                if hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError(f"Document checksum mismatch: {logical}")
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(target.name + ".restore")
                temporary.write_bytes(content)
                temporary.replace(target)
                os.utime(target, ns=(modified, modified))
                previous[logical] = digest
                count += 1
            for logical in set(previous) - current:
                target = _target(root, logical)
                if target.is_file():
                    if _digest(target) != previous[logical]:
                        raise RuntimeError(
                            f"Deleted database document has local changes: {logical}"
                        )
                    target.unlink()
                previous.pop(logical)
            _save_index(root, previous)
        return count


def persist_runtime_documents() -> None:
    """Save durable files before acknowledging a write or finishing a background job."""
    workspace = os.environ.get("RATES_WORKSPACE")
    database = os.environ.get("RATES_DOCUMENT_DATABASE")
    if workspace and database and os.environ.get("RATES_TESTING") != "1":
        DocumentLibrary(Path(database)).import_directory(
            Path(workspace), synchronize_deletions=True
        )


def persist_documents_after(function):
    @wraps(function)
    def persisted(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        finally:
            persist_runtime_documents()

    return persisted
