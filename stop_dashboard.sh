#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
# lsof must preserve Chinese paths when checking which project owns a process.
export LC_ALL=en_US.UTF-8
LSOF="$(command -v lsof || true)"
if [[ ! -x "$LSOF" ]]; then
    echo "找不到 macOS 的 lsof，無法確認服務程序。" >&2
    exit 1
fi

list_listeners() {
    "$LSOF" -nP -t -a -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true
}

owns_process() {
    local pid="$1" cwd executable_paths
    cwd="$("$LSOF" -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' || true)"
    [[ "$cwd" == "$PROJECT_DIR" || "$cwd" == "$PROJECT_DIR/.runtime/workspace" ]] || return 1
    executable_paths="$("$LSOF" -a -p "$pid" -d txt -Fn 2>/dev/null || true)"
    case "$executable_paths" in
        *"n$PROJECT_DIR/.runtime/node/"*|*"n$PROJECT_DIR/.runtime/python/"*) return 0 ;;
        *) return 1 ;;
    esac
}

stop_service() {
    local label="$1" port="$2" pids pid attempt refused=0
    pids="$(list_listeners "$port")"
    if [[ -z "$pids" ]]; then
        echo "${label}（${port}）未執行。"
        return 0
    fi

    for pid in $pids; do
        if ! owns_process "$pid"; then
            # A process may have exited while lsof was inspecting it.
            if kill -0 "$pid" 2>/dev/null; then
                echo "${label}（${port}）：PID $pid 無法確認屬於本專案，未停止。" >&2
                refused=1
            fi
            continue
        fi
        echo "正在停止 ${label}（${port}，PID ${pid}）…"
        if ! kill -TERM "$pid" 2>/dev/null && kill -0 "$pid" 2>/dev/null; then
            echo "無法停止 PID $pid，請確認程序權限。" >&2
            refused=1
        fi
    done
    [[ "$refused" -eq 0 ]] || return 1

    # Allow the servers to release their listening sockets before returning.
    for ((attempt = 0; attempt < 10; attempt++)); do
        if [[ -z "$(list_listeners "$port")" ]]; then
            echo "${label}（${port}）已停止。"
            return 0
        fi
        sleep 1
    done
    if [[ -z "$(list_listeners "$port")" ]]; then
        echo "${label}（${port}）已停止。"
        return 0
    fi
    echo "${label}（${port}）等待 10 秒後仍未停止，請查看 .runtime/logs/ 與程序狀態。" >&2
    return 1
}

status=0
stop_service "前端" 7110 || status=1
stop_service "API" 8765 || status=1
if [[ "$status" -eq 0 ]]; then
    echo "工作台已關閉。重新啟動：./launch_dashboard.sh"
fi
exit "$status"
