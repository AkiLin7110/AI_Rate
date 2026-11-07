"""Start this project's services and open the browser only after verified readiness."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

SERVICES = (("API", 8765, "api", "/api/ready"), ("前端", 7110, "dev", "/"))
DASHBOARD_URL = "http://localhost:7110/"


def listener_owned(project: Path, port: int) -> bool | None:
    """None means no listener; refuse reuse when ownership cannot be verified."""
    if sys.platform == "win32":
        script = (
            "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
            f"$ids=@(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique);"
            "$paths=@($ids | ForEach-Object { (Get-Process -Id $_ -ErrorAction SilentlyContinue).Path });"
            "ConvertTo-Json -Compress @{count=$ids.Count;paths=$paths}"
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=5,
            check=True,
        )
        data = json.loads(result.stdout.decode("utf-8-sig"))
        if not data["count"]:
            return None
        prefix = str(project / ".runtime").lower() + os.sep
        return len(data["paths"]) == data["count"] and all(
            path and path.lower().startswith(prefix) for path in data["paths"]
        )
    executable = shutil.which("lsof")
    if not executable:
        raise RuntimeError("找不到 lsof，無法確認連接埠的服務是否屬於本專案。")
    result = subprocess.run(
        [executable, "-nP", "-t", "-a", f"-iTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True,
        timeout=5,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"無法檢查連接埠 {port} 的服務。")
    pids = result.stdout.decode().split()
    if not pids:
        return None
    for pid in pids:
        cwd = subprocess.run(
            [executable, "-a", "-p", pid, "-d", "cwd", "-Fn"],
            capture_output=True,
            timeout=5,
        ).stdout.decode("utf-8", errors="replace")
        binary = subprocess.run(
            [executable, "-a", "-p", pid, "-d", "txt", "-Fn"],
            capture_output=True,
            timeout=5,
        ).stdout.decode("utf-8", errors="replace")
        if not any(
            line == f"n{folder}"
            for line in cwd.splitlines()
            for folder in (project, project / ".runtime/workspace")
        ):
            return False
        if not any(
            line.startswith(f"n{project}/.runtime/{kind}/")
            for line in binary.splitlines()
            for kind in ("python", "node")
        ):
            return False
    return True


def ready(port: int, path: str) -> bool:
    try:
        with build_opener(ProxyHandler({})).open(
            f"http://127.0.0.1:{port}{path}", timeout=0.75
        ) as response:
            body = response.read(1024 * 1024).decode("utf-8")
            if response.status != 200:
                return False
            if path == "/api/ready":
                data = json.loads(body)
                return (
                    isinstance(data, dict)
                    and data.get("service") == "rates-desk"
                    and data.get("status") == "ok"
                )
            return "<title>Rates Desk" in body and "/src/main.tsx" in body
    except (OSError, URLError, ValueError, UnicodeError):
        return False


def wait_for_page(project: Path, python: Path, deadline: float) -> None:
    """Bound the isolated render probe by the remaining startup time."""
    remaining = deadline - time.monotonic()
    log = project / ".runtime/logs/page.log"
    if remaining <= 0:
        raise RuntimeError("工作台畫面尚未就緒：已超過啟動等待時間。")
    temporary = project / ".runtime/tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment.update({name: str(temporary) for name in ("TMPDIR", "TEMP", "TMP")})
    with log.open("wb") as output:
        try:
            result = subprocess.run(
                [
                    str(python),
                    "-B",
                    "-X",
                    "utf8",
                    str(project / "scripts/development/check_dashboard_page.py"),
                    DASHBOARD_URL,
                    str(remaining),
                ],
                cwd=project,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=remaining,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                startup_error("工作台畫面", 7110, log, "畫面檢查逾時")
            ) from exc
    if result.returncode:
        raise RuntimeError(startup_error("工作台畫面", 7110, log, "畫面尚未就緒"))


def start_dashboard(project: Path, timeout: float = 45) -> None:
    project = project.resolve()
    runtime = project / ".runtime"
    python = runtime / (
        "python/python.exe" if sys.platform == "win32" else "python/bin/python3"
    )
    node = runtime / ("node/node.exe" if sys.platform == "win32" else "node/bin/node")
    if not python.is_file() or not node.is_file():
        raise RuntimeError(
            "缺少專案內執行環境，請先依 docs/environment/local-environment.md 準備 .runtime。"
        )
    logs = runtime / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    children = {}
    deadline = time.monotonic() + timeout
    ownership = {port: listener_owned(project, port) for _, port, _, _ in SERVICES}
    for label, port, _, _ in SERVICES:
        if ownership[port] is False:
            raise RuntimeError(
                f"{label}連接埠 {port} 已被無法確認屬於本專案的程序占用，請先釋放連接埠。"
            )
    for label, port, task, _ in SERVICES:
        if ownership[port] is None:
            log = logs / f"{task}.log"
            with log.open("wb") as output:
                platform_options = (
                    {
                        "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP
                        | subprocess.DETACHED_PROCESS
                    }
                    if sys.platform == "win32"
                    else {"start_new_session": True}
                )
                children[port] = subprocess.Popen(
                    [str(python), "-B", "-X", "utf8", str(project / "manage.py"), task],
                    cwd=project,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    **platform_options,
                )
    pending = list(SERVICES)
    while pending and time.monotonic() < deadline:
        for service in pending[:]:
            label, port, task, path = service
            process = children.get(port)
            if process is not None and process.poll() is not None:
                raise RuntimeError(
                    startup_error(
                        label,
                        port,
                        logs / f"{task}.log",
                        f"程序提早結束（退出碼 {process.returncode}）",
                    )
                )
            if ready(port, path):
                pending.remove(service)
        if pending:
            time.sleep(0.2)
    if pending:
        label, port, task, _ = pending[0]
        raise RuntimeError(
            startup_error(
                label, port, logs / f"{task}.log", f"等待 {timeout:g} 秒仍未就緒"
            )
        )
    print("正在確認工作台畫面與樣式可顯示（不等待行情連線）…", flush=True)
    wait_for_page(project, python, deadline)
    print(
        "Dashboard: http://localhost:7110/\nAPI: http://127.0.0.1:8765/api/health",
        flush=True,
    )
    print(
        f"啟動紀錄：{logs}\n關閉工作台：stop_dashboard.sh／stop_dashboard.ps1",
        flush=True,
    )
    webbrowser.open(DASHBOARD_URL)


def startup_error(label: str, port: int, log: Path, reason: str) -> str:
    detail = (
        "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-20:])
        if log.is_file()
        else "尚無啟動紀錄。"
    )
    return f"{label}啟動失敗（連接埠 {port}）：{reason}\n啟動紀錄：{log}\n{detail}"


def main() -> int:
    try:
        start_dashboard(Path(__file__).resolve().parents[2])
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
