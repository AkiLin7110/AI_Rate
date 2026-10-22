"""Keep broker profiles, downloads and logs in the disposable runtime workspace."""

from backend.settings import DATA_DIR


def broker_runtime_paths(broker: str) -> dict[str, str]:
    root = DATA_DIR / "crawlers" / broker
    return {
        "download_dir": str(root / "downloads"),
        "log_dir": str(root / "logs"),
        "state_dir": str(root / "state"),
        "history_file": str(root / "state/history.json"),
        "user_data_dir": str(root / "profile"),
    }
