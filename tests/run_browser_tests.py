"""Run every browser suite in a separate process with isolated business databases."""

import os
import subprocess
import sys
from pathlib import Path

from scripts.development.launch_dashboard import ready

MODULES = (
    "tests.e2e.test_dashboard_browser",
    "tests.e2e.test_macro_heatmap_browser",
    "tests.e2e.test_regional_restoration_browser",
    "tests.e2e.test_bofa_reports_browser",
    "tests.e2e.test_citi_reports_browser",
    "tests.e2e.test_citi_edge_bridge_browser",
    "tests.e2e.test_sc_reports_browser",
    "tests.e2e.test_sc_edge_bridge_browser",
    "tests.e2e.test_daily_anomalies_browser",
    "tests.e2e.test_backtesting_browser",
    "tests.e2e.test_product_reactions_browser",
    "tests.e2e.test_desk_browser",
    "tests.e2e.test_desk_indicators_browser",
    "tests.e2e.test_fx_liquidity_browser",
    "tests.e2e.test_funding_dashboard_browser",
    "tests.e2e.test_trading_workflow_browser",
    "tests.e2e.test_position_pnl_browser",
    "tests.e2e.test_folder_pnl_browser",
    "tests.e2e.test_market_brief_browser",
)


def main() -> int:
    if not ready(7110, "/"):
        print(
            "瀏覽器測試需要前端服務 http://127.0.0.1:7110/；請先執行 ./run.sh dev 或 .\\run.ps1 dev。",
            file=sys.stderr,
        )
        return 1
    source = Path(
        os.environ.get("RATES_PROJECT_ROOT", Path(__file__).resolve().parents[1])
    )
    for module in MODULES:
        print(f"Running {module}", flush=True)
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", module], cwd=source
        )
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
