"""Verify/install retained evidence for the dated regional supplement.

The evidence directory contains files named by the bundled JSON manifest. It may
contain original downloads and explicitly labelled manual web-review notes.
This command never downloads a replacement for an already reviewed version.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from backend.settings import ROOT
from backend.validation.regional_review import DATA_FILE, validate_regional_review


def install(source: Path | None = None):
    data = validate_regional_review(json.loads(DATA_FILE.read_text(encoding="utf-8")))
    target = ROOT / "data/official_sources/regional-review-2026-12-12"
    source = source or target
    # Check every file before changing the installed evidence set.
    for record in data["evidence"]:
        path = source / record["file"]
        if (
            not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]
        ):
            raise ValueError(
                f"Missing or inconsistent retained evidence: {record['file']}"
            )
    if source.resolve() != target.resolve():
        target.mkdir(parents=True, exist_ok=True)
        for record in data["evidence"]:
            shutil.copy2(source / record["file"], target / record["file"])
    return len(data["evidence"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", nargs="?", type=Path, help="Omit to check the installed set"
    )
    args = parser.parse_args()
    print(f"Verified {install(args.source)} retained regional evidence files")


if __name__ == "__main__":
    main()
