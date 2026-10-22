"""Check source/database portability in a new Unicode path without the old runtime cache."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from backend.processes import process_group_options, terminate_process_tree
from backend.settings import RUNTIME_DIR, SOURCE_ROOT


def source_fingerprints(root: Path) -> dict[str, str]:
    results = {}
    for folder in root.iterdir():
        if folder.name in {".runtime", ".git", "data", ".DS_Store"}:
            continue
        paths = [folder] if folder.is_file() else folder.rglob("*")
        for path in paths:
            if path.is_file() and path.name != ".DS_Store":
                results[path.relative_to(root).as_posix()] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    return results


def run() -> dict:
    before = source_fingerprints(SOURCE_ROOT)
    checks = []
    temporary_root = RUNTIME_DIR / "tmp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="搬移 測試 # ", dir=temporary_root
    ) as folder:
        relocated = Path(folder) / "Rates Workspace"
        relocated.mkdir()
        for source in SOURCE_ROOT.iterdir():
            if source.name in {".runtime", ".git", "data", ".DS_Store"}:
                continue
            if source.is_dir():
                shutil.copytree(source, relocated / source.name)
            else:
                shutil.copy2(source, relocated / source.name)
        for source in (SOURCE_ROOT / "data").rglob("*.sqlite3"):
            target = relocated / source.relative_to(SOURCE_ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            with (
                closing(sqlite3.connect(source)) as original,
                closing(sqlite3.connect(target)) as snapshot,
            ):
                original.backup(snapshot)
        runtime = relocated / ".runtime"
        runtime.mkdir(exist_ok=True)
        for name in ("python", "node"):
            shutil.copytree(RUNTIME_DIR / name, runtime / name, symlinks=True)
        shutil.copy2(RUNTIME_DIR / "manifest.json", runtime / "manifest.json")
        binary = (
            runtime / "python" / ("python.exe" if os.name == "nt" else "bin/python3")
        )
        environment = dict(os.environ)
        # Deliberately inherit the old root: the entry point must derive its new location.
        environment["RATES_PROJECT_ROOT"] = str(SOURCE_ROOT)
        subprocess.run(
            [str(binary), "-B", "-X", "utf8", str(relocated / "manage.py"), "prepare"],
            cwd=temporary_root,
            env=environment,
            check=True,
            capture_output=True,
        )
        checks.append("new entry point ignores the old project location")
        shutil.copytree(RUNTIME_DIR / "workspace/dist", runtime / "workspace/dist")
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        log_path = runtime / "logs/relocation-api.log"
        with log_path.open("wb") as output:
            process = subprocess.Popen(
                [
                    str(binary),
                    "-B",
                    "-X",
                    "utf8",
                    str(relocated / "manage.py"),
                    "api",
                    "--port",
                    str(port),
                ],
                cwd=temporary_root,
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                **process_group_options(),
            )
            try:
                base = f"http://127.0.0.1:{port}"
                for _ in range(300):
                    if process.poll() is not None:
                        raise RuntimeError(
                            log_path.read_text(encoding="utf-8", errors="replace")
                        )
                    try:
                        with urlopen(base + "/api/health", timeout=1) as response:
                            assert response.status == 200
                        break
                    except (URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    raise TimeoutError("Relocated API did not become ready")
                for route in (
                    "/",
                    "/api/trader-workspace",
                    "/api/reports?mode=library",
                ):
                    with urlopen(base + route, timeout=60) as response:
                        raw = response.read()
                    if route.startswith("/api"):
                        payload = json.loads(raw)
                        if "trader-workspace" in route:
                            assert len(payload["series"]) > 0
                            assert {item["country"] for item in payload["series"]} == {
                                "US",
                                "UK",
                                "EA",
                                "DE",
                                "FR",
                                "IT",
                                "ES",
                            }
                    else:
                        assert b"/assets/" in raw
                    checks.append("relocated route: " + route)
                assert source_fingerprints(relocated) == before
                checks.append("source files unchanged after cold startup and API reads")
            finally:
                terminate_process_tree(process, force=True)
                process.wait(timeout=10)
    assert source_fingerprints(SOURCE_ROOT) == before
    checks.append("original source files unchanged")
    return {
        "passed": True,
        "checks": checks,
        "scope": "Native platform API, database-only recovery and built UI asset paths; no external Bloomberg or broker login",
    }


def main() -> None:
    result = run()
    (RUNTIME_DIR / "logs/project-relocation-results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
