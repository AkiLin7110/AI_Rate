"""Validate the platform identity and relative paths of an approved offline runtime."""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path, PureWindowsPath


def normalized_architecture(value: str) -> str:
    return {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}.get(
        value.lower(), value.lower()
    )


def validate_runtime_manifest(
    directory: Path,
    *,
    operating_system: str | None = None,
    architecture: str | None = None,
) -> dict:
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        raise RuntimeError("Missing approved runtime manifest in .runtime")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    expected_os = operating_system or sys.platform
    expected_arch = normalized_architecture(architecture or platform.machine())
    if (
        data.get("platform") != expected_os
        or normalized_architecture(data.get("architecture", "")) != expected_arch
    ):
        raise RuntimeError(
            "Runtime platform does not match this computer; provide its approved offline dependencies"
        )
    for name in ("browser_executable", "chromedriver"):
        value = data.get(name)
        if (
            not isinstance(value, str)
            or not value
            or Path(value).is_absolute()
            or PureWindowsPath(value).is_absolute()
            or ".." in Path(value).parts
            or "\\" in value
        ):
            raise RuntimeError(f"Runtime manifest requires a project-relative {name}")
        if not (directory / value).resolve().is_relative_to(directory.resolve()):
            raise RuntimeError(f"Runtime manifest {name} escapes .runtime")
    return data
