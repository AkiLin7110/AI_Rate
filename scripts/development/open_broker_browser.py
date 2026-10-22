"""Open a broker login window with the project's own browser and local profile."""

import argparse
import subprocess

from backend.runtime import browser_launch_options
from backend.settings import DATA_DIR

PORTALS = {"jpm": "https://markets.jpmorgan.com/jpmm/#homepage"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("broker", choices=PORTALS)
    args = parser.parse_args()
    profile = DATA_DIR / "crawlers" / args.broker / "profile"
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(
        [
            browser_launch_options()["executable_path"],
            f"--user-data-dir={profile}",
            "--start-maximized",
            PORTALS[args.broker],
        ]
    )


if __name__ == "__main__":
    main()
