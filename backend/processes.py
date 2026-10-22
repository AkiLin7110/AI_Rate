"""Cross-platform ownership and timeout cleanup of crawler process trees."""

import os
import signal
import subprocess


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
