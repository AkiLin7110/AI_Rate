#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$PROJECT_DIR/.runtime/python/bin/python3" -B -X utf8 "$PROJECT_DIR/manage.py" "$@"
