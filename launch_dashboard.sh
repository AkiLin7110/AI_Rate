#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
export LC_ALL=en_US.UTF-8
PYTHON="$PROJECT_DIR/.runtime/python/bin/python3"
if [[ ! -x "$PYTHON" ]]; then
    echo "缺少專案內執行環境，請先建立 .runtime。" >&2
    exit 1
fi
exec "$PYTHON" -B -X utf8 "$PROJECT_DIR/scripts/development/launch_dashboard.py"
