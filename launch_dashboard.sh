#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"
if [[ ! -x "$PROJECT_DIR/.runtime/node/bin/node" || ! -x "$PROJECT_DIR/.runtime/python/bin/python3" ]]; then
    echo "缺少專案內執行環境，請先建立 .runtime。" >&2
    exit 1
fi
command -v lsof >/dev/null || { echo "Required system utility: lsof" >&2; exit 1; }
mkdir -p .runtime/logs
if ! lsof -iTCP:8765 -sTCP:LISTEN >/dev/null 2>&1; then
    nohup "$PROJECT_DIR/run.sh" api > .runtime/logs/api.log 2>&1 &
fi
if ! lsof -iTCP:7110 -sTCP:LISTEN >/dev/null 2>&1; then
    nohup "$PROJECT_DIR/run.sh" dev > .runtime/logs/frontend.log 2>&1 &
fi
echo "Dashboard: http://localhost:7110/"
echo "API: http://127.0.0.1:8765/api/health"
echo "啟動紀錄：.runtime/logs/api.log、.runtime/logs/frontend.log"
echo "關閉工作台：./stop_dashboard.sh"
open "http://localhost:7110/"
