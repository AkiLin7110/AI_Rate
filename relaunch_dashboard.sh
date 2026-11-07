#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd -P)"

echo "正在重新啟動工作台…"
"$PROJECT_DIR/stop_dashboard.sh"
exec "$PROJECT_DIR/launch_dashboard.sh"
