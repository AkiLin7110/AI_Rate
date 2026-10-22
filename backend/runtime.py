"""Project-owned executables; never fall back to another installed environment."""

from __future__ import annotations

import json
import os
from pathlib import Path

from backend.settings import RUNTIME_DIR, SOURCE_ROOT

PYTHON_EXECUTABLE = (
    RUNTIME_DIR / "python" / ("python.exe" if os.name == "nt" else "bin/python3")
)
NODE_EXECUTABLE = RUNTIME_DIR / "node" / ("node.exe" if os.name == "nt" else "bin/node")


def project_executable(path: Path) -> Path:
    """Reject missing executables and links that escape this project."""
    resolved = path.resolve()
    if not resolved.is_relative_to(SOURCE_ROOT) or not resolved.is_file():
        raise RuntimeError(f"Project-local executable is unavailable: {path}")
    return resolved


def configure_runtime() -> None:
    """Keep browser binaries, their driver cache and certificate lookup local."""
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(RUNTIME_DIR / "browsers")
    os.environ["PLAYWRIGHT_NODEJS_PATH"] = str(NODE_EXECUTABLE)
    os.environ["NODE_OPTIONS"] = "--no-global-search-paths"
    os.environ["SE_CACHE_PATH"] = str(RUNTIME_DIR / "selenium")
    os.environ["SE_AVOID_STATS"] = "true"
    os.environ["SE_OFFLINE"] = "true"
    # Selenium gives this inherited override priority over an explicit Service path.
    os.environ.pop("SE_CHROMEDRIVER", None)
    import certifi

    os.environ["SSL_CERT_FILE"] = certifi.where()


def _manifest_executable(key: str) -> Path:
    manifest = RUNTIME_DIR / "manifest.json"
    if not manifest.is_file():
        raise RuntimeError(
            "Project runtime manifest is missing; prepare the local environment first"
        )
    value = json.loads(manifest.read_text(encoding="utf-8")).get(key)
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"Project runtime is missing {key}")
    return project_executable(RUNTIME_DIR / value)


def browser_launch_options() -> dict[str, str]:
    configure_runtime()
    return {"executable_path": str(_manifest_executable("browser_executable"))}


def selenium_browser(options):
    """Use the bundled browser and matching driver, without Selenium Manager fallback."""
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service

    configure_runtime()
    options.binary_location = str(_manifest_executable("browser_executable"))
    service = Service(executable_path=str(_manifest_executable("chromedriver")))
    return webdriver.Chrome(service=service, options=options)


configure_runtime()
