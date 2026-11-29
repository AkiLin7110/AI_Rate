"""Rates Desk entry point: run tasks from .runtime/ and package the portable project."""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if PROJECT_ROOT.name == "workspace" and PROJECT_ROOT.parent.name == ".runtime":
    PROJECT_ROOT = PROJECT_ROOT.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
RUNTIME_ROOT = PROJECT_ROOT / ".runtime"
WORKSPACE = RUNTIME_ROOT / "workspace"
DATABASE_DIRECTORY = PROJECT_ROOT / "data"
SOURCE_DIRECTORIES = (
    "src",
    "backend",
    "scripts",
    "tests",
    "public",
    "integrations",
)
SOURCE_FILES = (
    "package.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "tsconfig.json",
    "vite.config.ts",
    "index.html",
    ".oxlintrc.json",
    ".oxfmtrc.json",
    "pyproject.toml",
    "manage.py",
)
PYTHON_SOURCES = ("backend", "integrations", "scripts", "tests", "manage.py")
FORMATTED_SOURCES = ("src", "tests", "vite.config.ts", "package.json", "tsconfig.json")
# Formatters rewrite project sources, so they run in PROJECT_ROOT, not the copy.
SOURCE_TASKS = {"format", "format:python"}


def copy_sources() -> None:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    for folder in SOURCE_DIRECTORIES:
        source = PROJECT_ROOT / folder
        if not source.is_dir():
            continue
        destination = WORKSPACE / folder
        if destination.exists():
            for cached in destination.rglob("*"):
                if (
                    cached.is_file()
                    and not (source / cached.relative_to(destination)).exists()
                ):
                    if (
                        folder != "public"
                        or "maps" not in cached.relative_to(destination).parts
                    ):
                        cached.unlink()
            for cached in sorted(destination.rglob("*"), reverse=True):
                if (
                    cached.is_dir()
                    and not (source / cached.relative_to(destination)).exists()
                    and not any(cached.iterdir())
                ):
                    cached.rmdir()
        for path in source.rglob("*"):
            if folder == "public" and "maps" in path.relative_to(source).parts:
                continue
            if path.is_file() and not any(
                part in {"__pycache__", ".DS_Store"} for part in path.parts
            ):
                target = WORKSPACE / path.relative_to(PROJECT_ROOT)
                if (
                    not target.is_file()
                    or target.stat().st_mtime_ns != path.stat().st_mtime_ns
                ):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
    for filename in (
        *SOURCE_FILES,
        *(p.name for p in PROJECT_ROOT.glob("requirements*.txt")),
        ".env",
    ):
        if (PROJECT_ROOT / filename).is_file():
            shutil.copy2(PROJECT_ROOT / filename, WORKSPACE / filename)
    dependencies = RUNTIME_ROOT / "node_modules"
    link = WORKSPACE / "node_modules"
    if link.is_symlink() and (
        link.resolve() != dependencies.resolve()
        or Path(os.readlink(link)).is_absolute()
    ):
        link.unlink()
    elif (
        getattr(link, "is_junction", lambda: False)()
        and link.resolve() != dependencies.resolve()
    ):
        link.rmdir()
    if dependencies.is_dir() and not link.exists():
        if os.name == "nt":
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(dependencies)],
                check=True,
                capture_output=True,
            )
        else:
            link.symlink_to(Path("..") / "node_modules", target_is_directory=True)


def prepare_runtime() -> dict[str, str]:
    from backend.platform_environment import validate_runtime_manifest

    validate_runtime_manifest(RUNTIME_ROOT)
    copy_sources()
    for folder in ["tmp", "logs", "cache/python", "cache/npm", "browser-profiles"]:
        (RUNTIME_ROOT / folder).mkdir(parents=True, exist_ok=True)
    from backend.storage.document_library import DocumentLibrary

    library = DocumentLibrary(DATABASE_DIRECTORY / "document_library.sqlite3")
    library.restore(WORKSPACE)
    environment = dict(os.environ)
    environment.update(
        {
            "RATES_PROJECT_ROOT": str(PROJECT_ROOT),
            "RATES_WORKSPACE": str(WORKSPACE),
            "RATES_DATABASE_DIRECTORY": str(DATABASE_DIRECTORY),
            "RATES_DATA_DIR": str(WORKSPACE / "data"),
            "RATES_DOCUMENT_DATABASE": str(library.database),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPYCACHEPREFIX": str(RUNTIME_ROOT / "cache/python"),
            "TMPDIR": str(RUNTIME_ROOT / "tmp"),
            "TEMP": str(RUNTIME_ROOT / "tmp"),
            "TMP": str(RUNTIME_ROOT / "tmp"),
            "PLAYWRIGHT_BROWSERS_PATH": str(RUNTIME_ROOT / "browsers"),
            "SE_CACHE_PATH": str(RUNTIME_ROOT / "selenium"),
            "npm_config_cache": str(RUNTIME_ROOT / "cache/npm"),
            "npm_config_userconfig": str(RUNTIME_ROOT / "npmrc"),
            "PIP_CACHE_DIR": str(RUNTIME_ROOT / "cache/pip"),
            "BLACK_CACHE_DIR": str(RUNTIME_ROOT / "cache/black"),
            "XDG_CACHE_HOME": str(RUNTIME_ROOT / "cache"),
        }
    )
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONPATH", None)
    node_directory = RUNTIME_ROOT / "node" / ("" if os.name == "nt" else "bin")
    python_directory = RUNTIME_ROOT / "python" / ("" if os.name == "nt" else "bin")
    environment["PATH"] = os.pathsep.join(
        [str(node_directory), str(python_directory), environment.get("PATH", "")]
    )
    return environment


PYTHON_TASKS = {
    "api": ["-m", "backend.api.http_server"],
    "python": [],
    "test:backend": ["-m", "tests.run_unit_tests"],
    "test:e2e": ["-m", "tests.run_browser_tests"],
    "test:relocation": ["-m", "scripts.verification.check_project_relocation"],
    "env:check": ["-m", "scripts.development.check_environment"],
    "research:extract": ["-m", "backend.research.theme_analysis"],
    "data:aud-flow": ["-m", "backend.market.aud_issuance_flow"],
    "data:kangaroo-cal": ["-m", "backend.market.aud_kangaroo_calendar"],
    "data:fx-monitor": ["-m", "backend.market.fx_liquidity_monitor"],
    "research:fx-swap": ["-m", "scripts.research.run_fx_swap_study"],
    "research:fx-verify": ["-m", "scripts.research.verify_fx_swap"],
    "research:fx-backtest": ["-m", "scripts.research.backtest_fx_swap"],
    "lint:python": ["-m", "ruff", "check", *PYTHON_SOURCES],
    "format:python": ["-m", "black", *PYTHON_SOURCES],
}
TASK_GROUPS = {
    "test": ["test:frontend", "test:backend"],
    "verify": [
        "lint",
        "lint:python",
        "typecheck",
        "test:frontend",
        "test:backend",
        "build",
        "format:check",
    ],
}
SCRIPT_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx"}
# Databases are added as snapshots; the rest is computer-specific or credentials.
UNPACKAGED_ROOT_ENTRIES = {".runtime", ".git", "data", ".env"}
UNPACKAGED_NAMES = {".DS_Store", "__pycache__"}


def task_command(task: str, arguments: list[str]) -> list[str]:
    if task in PYTHON_TASKS:
        python = RUNTIME_ROOT / (
            "python/python.exe" if os.name == "nt" else "python/bin/python3"
        )
        return [str(python), "-B", "-X", "utf8", *PYTHON_TASKS[task], *arguments]
    node = RUNTIME_ROOT / ("node/node.exe" if os.name == "nt" else "node/bin/node")
    npm = RUNTIME_ROOT / (
        "node/node_modules/npm/bin/npm-cli.js"
        if os.name == "nt"
        else "node/lib/node_modules/npm/bin/npm-cli.js"
    )
    if task in {"format", "format:check"}:
        oxfmt = RUNTIME_ROOT / "node_modules/oxfmt/bin/oxfmt"
        mode = "--write" if task == "format" else "--check"
        return [str(node), str(oxfmt), *FORMATTED_SOURCES, mode, *arguments]
    if task == "install":
        # pnpm-workspace.yaml keeps the store and node_modules inside .runtime.
        return [*(str(node), str(npm), "exec", "--yes", "--"), "pnpm@10", "install"]
    return [str(node), str(npm), "run", task, "--", *arguments]


def package_project() -> Path:
    """Zip sources and consistent database snapshots for transfer to another computer."""
    files = []
    for entry in sorted(PROJECT_ROOT.iterdir()):
        if entry.name in UNPACKAGED_ROOT_ENTRIES:
            continue
        for path in sorted([entry, *entry.rglob("*")] if entry.is_dir() else [entry]):
            relative = path.relative_to(PROJECT_ROOT)
            if not path.is_file() or UNPACKAGED_NAMES & set(relative.parts):
                continue
            if path.suffix.lower() in SCRIPT_SUFFIXES:
                raise RuntimeError(f"JavaScript files cannot be packaged: {relative}")
            files.append(relative)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = RUNTIME_ROOT / "packages" / f"{PROJECT_ROOT.name}-{stamp}.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    snapshots = RUNTIME_ROOT / "tmp" / f"package-{stamp}"
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for relative in files:
                bundle.write(
                    PROJECT_ROOT / relative, (PROJECT_ROOT.name / relative).as_posix()
                )
            # Online backups include committed WAL pages; closing folds -wal/-shm back.
            for database in sorted(DATABASE_DIRECTORY.rglob("*.sqlite3")):
                relative = database.relative_to(PROJECT_ROOT)
                snapshot = snapshots / relative
                snapshot.parent.mkdir(parents=True, exist_ok=True)
                with (
                    closing(sqlite3.connect(database)) as source,
                    closing(sqlite3.connect(snapshot)) as copy,
                ):
                    source.backup(copy)
                    if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise RuntimeError(f"Database snapshot failed: {relative}")
                bundle.write(snapshot, (PROJECT_ROOT.name / relative).as_posix())
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(snapshots, ignore_errors=True)
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="dev")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "package":
        print(f"Package created: {package_project().relative_to(PROJECT_ROOT)}")
        return 0
    environment = prepare_runtime()
    if args.command == "prepare":
        print("Runtime workspace prepared.")
        return 0
    try:
        for task in TASK_GROUPS.get(args.command, [args.command]):
            status = subprocess.call(
                task_command(task, args.arguments),
                cwd=PROJECT_ROOT if task in SOURCE_TASKS else WORKSPACE,
                env=environment,
            )
            if status:
                return status
        return 0
    except KeyboardInterrupt:
        return 130
    finally:
        if args.command in {"python", "api"}:
            from backend.storage.document_library import DocumentLibrary

            DocumentLibrary(
                DATABASE_DIRECTORY / "document_library.sqlite3"
            ).import_directory(WORKSPACE, synchronize_deletions=True)


if __name__ == "__main__":
    raise SystemExit(main())
