"""Check that executables, Python packages and dependency links stay in this project."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from backend.platform_environment import validate_runtime_manifest

WORKSPACE = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("RATES_PROJECT_ROOT", WORKSPACE))
RUNTIME = ROOT / ".runtime"
NODE_EXECUTABLE = RUNTIME / "node" / ("node.exe" if os.name == "nt" else "bin/node")
REQUIRED_MODULES = (
    "requests",
    "certifi",
    "lxml",
    "pypdf",
    "pptx",
    "playwright",
    "selenium",
    "reportlab",
    "black",
    "ruff",
)


def _node_package_directory(name: str, parent: Path) -> Path | None:
    for directory in (parent, *parent.parents):
        manifest = directory / "node_modules" / name / "package.json"
        if manifest.is_file():
            return manifest.parent.resolve()
    return None


def inspect_node_packages() -> tuple[int, list[str]]:
    """Walk every declared Node dependency and require it to resolve inside ROOT."""
    manifest = json.loads((WORKSPACE / "package.json").read_text(encoding="utf-8"))
    failures = []
    pending = []
    for name in {**manifest["dependencies"], **manifest["devDependencies"]}:
        directory = _node_package_directory(name, WORKSPACE)
        if directory:
            pending.append(directory)
        else:
            failures.append(f"Missing root package: {name}")
    visited = set()
    while pending:
        directory = pending.pop()
        if directory in visited:
            continue
        visited.add(directory)
        if not directory.is_relative_to(ROOT):
            failures.append(f"External Node package: {directory}")
            continue
        package = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        required = package.get("dependencies") or {}
        optional = package.get("optionalDependencies") or {}
        for name in {**required, **optional, **(package.get("peerDependencies") or {})}:
            dependency = _node_package_directory(name, directory)
            if dependency:
                pending.append(dependency)
            elif name in required and name not in optional:
                failures.append(f"Missing dependency: {package.get('name')} -> {name}")
    return len(visited), failures


def inspect_environment(native: bool = False, bloomberg: bool = False) -> dict:
    failures = []
    paths = {
        "python": str(Path(sys.executable).resolve()),
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
    }
    for label, value in paths.items():
        if not Path(value).resolve().is_relative_to(ROOT):
            failures.append(f"External {label}: {value}")
    for value in sys.path:
        if not Path(value or os.getcwd()).resolve().is_relative_to(ROOT):
            failures.append(f"External Python search path: {value}")
    if not sys.flags.isolated:
        failures.append("Python is not running in isolated path mode")

    modules = {}
    required_modules = (
        *REQUIRED_MODULES,
        *(("tzdata",) if sys.platform == "win32" else ()),
        *(("blpapi", "xbbg") if bloomberg and sys.platform == "win32" else ()),
    )
    for name in required_modules:
        spec = importlib.util.find_spec(name)
        if not spec or not spec.origin:
            failures.append(f"Missing Python package: {name}")
            continue
        origin = Path(spec.origin).resolve()
        modules[name] = (
            str(origin.relative_to(ROOT))
            if origin.is_relative_to(ROOT)
            else str(origin)
        )
        if not origin.is_relative_to(ROOT):
            failures.append(f"External package {name}: {origin}")

    manifest = json.loads((RUNTIME / "manifest.json").read_text())
    try:
        validate_runtime_manifest(RUNTIME)
    except RuntimeError as error:
        failures.append(str(error))
    bloomberg_status = None
    if bloomberg:
        from backend.market.bloomberg_client import connection_status

        bloomberg_status = connection_status(force=True)
        if not bloomberg_status["connected"] or not all(
            bloomberg_status["packages"].values()
        ):
            failures.append(
                "Bloomberg requires a connected Windows Terminal (locally or through Parallels) and its API libraries"
            )
    executables = [
        NODE_EXECUTABLE,
        Path(sys.executable),
        RUNTIME / manifest["browser_executable"],
        RUNTIME / manifest["chromedriver"],
    ]
    for executable in executables:
        if not executable.is_file() or not executable.resolve().is_relative_to(ROOT):
            failures.append(f"Missing or external executable: {executable}")

    link_count = 0
    for folder in [RUNTIME / "node_modules", RUNTIME]:
        if folder.is_symlink():
            failures.append(f"Environment root is a symlink: {folder}")
        for directory, subdirectories, files in os.walk(folder, followlinks=False):
            if Path(directory) == RUNTIME:
                # Retired copies are kept for recovery only and are never executed.
                subdirectories[:] = [
                    name for name in subdirectories if name != "backups"
                ]
            for name in subdirectories + files:
                path = Path(directory) / name
                if path.is_symlink():
                    link_count += 1
                    if not path.exists() or not path.resolve().is_relative_to(ROOT):
                        failures.append(f"Broken or external dependency link: {path}")

    native_count = 0
    if native and sys.platform == "darwin":
        candidates = set(executables)
        for folder in [RUNTIME / "python", RUNTIME / "node_modules"]:
            for pattern in ["*.so", "*.node", "*.dylib"]:
                candidates.update(folder.rglob(pattern))
        for binary in sorted(candidates):
            result = subprocess.run(
                [shutil.which("otool") or "otool", "-l", str(binary)],
                capture_output=True,
                text=True,
            )
            if result.returncode:
                failures.append(f"Cannot inspect native dependency: {binary}")
                continue
            native_count += 1
            # A binary's own LC_ID_DYLIB may name its original build machine.
            # Only load commands describe libraries actually required at runtime.
            for block in result.stdout.split("Load command ")[1:]:
                if not re.search(
                    r"\bcmd LC_(?:LOAD_DYLIB|LOAD_WEAK_DYLIB|REEXPORT_DYLIB|LAZY_LOAD_DYLIB)\b",
                    block,
                ):
                    continue
                match = re.search(r"\bname (.+?) \(offset \d+\)", block)
                if not match:
                    continue
                dependency = match.group(1)
                if (
                    dependency.startswith("/")
                    and not dependency.startswith(("/usr/lib/", "/System/Library/"))
                    and not Path(dependency).is_relative_to(ROOT)
                ):
                    failures.append(
                        f"External native library: {binary.name} -> {dependency}"
                    )

    node_package_count, node_failures = inspect_node_packages()
    failures.extend(node_failures)

    return {
        "bloomberg_status": bloomberg_status,
        "passed": not failures,
        "python": sys.version.split()[0],
        "python_paths_are_local": not any("Python search" in item for item in failures),
        "modules": modules,
        "installed_python_packages": {
            d.metadata["Name"]: d.version for d in importlib.metadata.distributions()
        },
        "checked_links": link_count,
        "checked_native_binaries": native_count,
        "node_packages": node_package_count,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--bloomberg", action="store_true")
    args = parser.parse_args()
    result = inspect_environment(args.native, args.bloomberg)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
