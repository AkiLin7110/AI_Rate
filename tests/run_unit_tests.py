"""Run all Python regression tests using isolated copies of the databases."""

import unittest

from tests.support.database_sandbox import PROJECT_ROOT, ensure_test_database


def main() -> int:
    ensure_test_database()
    suite = unittest.defaultTestLoader.discover(
        str(PROJECT_ROOT / "tests" / "unit" / "backend"),
        top_level_dir=str(PROJECT_ROOT),
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
