"""Cross-platform ownership and timeout cleanup of crawler process trees."""

import os
import signal
import subprocess
import sys
import threading


def process_group_options() -> dict:
    if os.name == "nt":
        return {
            "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        }
    return {"start_new_session": True}


def terminate_process_tree(process, *, force: bool = False) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        command = ["taskkill", "/PID", str(process.pid), "/T"]
        if force:
            command.append("/F")
        result = subprocess.run(command, capture_output=True, check=False)
        if result.returncode and process.poll() is None:
            process.kill() if force else process.terminate()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        except ProcessLookupError:
            pass


def exit_when_parent_closes_stdin() -> None:
    """End this process tree once the parent's stdin pipe reaches EOF.

    Workers run in their own process group so timeouts can stop browsers, which
    also lets them outlive an API restart. An orphan keeps the broker's browser
    profile locked, so the next crawl of that broker fails at launch. The pipe
    closes however the parent ends, including a forced kill.
    """

    def watch() -> None:
        # Read the raw descriptor: a thread blocked in sys.stdin holds its
        # buffer lock and makes a normal interpreter shutdown abort.
        try:
            while os.read(sys.stdin.fileno(), 65536):
                pass
        except (AttributeError, OSError, ValueError):
            pass
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(os.getpid()), "/T", "/F"],
                capture_output=True,
                check=False,
            )
        else:
            # The Playwright driver closes its browser on SIGTERM.
            os.killpg(os.getpgrp(), signal.SIGTERM)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
