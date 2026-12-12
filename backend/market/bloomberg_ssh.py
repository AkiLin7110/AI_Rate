"""Run a Bloomberg worker over SSH using a locally configured Windows target."""

import base64
import gzip
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from backend.settings import RUNTIME_DIR

_RUNNER = base64.b64encode(
    (
        "$stream=[IO.MemoryStream]::new("
        "[Convert]::FromBase64String([Console]::In.ReadToEnd()));"
        "$gzip=[IO.Compression.GZipStream]::new("
        "$stream,[IO.Compression.CompressionMode]::Decompress);"
        "$reader=[IO.StreamReader]::new($gzip);"
        "$source=$reader.ReadToEnd();$reader.Dispose();"
        "& ([ScriptBlock]::Create($source))"
    ).encode("utf-16-le")
).decode("ascii")


def configured() -> bool:
    return (RUNTIME_DIR / "bloomberg-ssh.json").is_file()


def configuration() -> dict:
    path = RUNTIME_DIR / "bloomberg-ssh.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("請確認本機 .runtime/bloomberg-ssh.json 設定") from exc
    if not isinstance(config, dict):
        raise ValueError("Bloomberg SSH 設定必須是 JSON 物件")
    host = config.get("host")
    user = config.get("user")
    port = config.get("port", 22)
    identity = config.get("identity_file")
    if not isinstance(host, str) or not re.fullmatch(r"[\w][\w.:-]*", host, re.ASCII):
        raise ValueError("請設定有效的 Bloomberg SSH 主機名稱或 IP")
    if not isinstance(user, str) or not user.strip() or any(ord(c) < 32 for c in user):
        raise ValueError("請設定有效的 Bloomberg SSH 帳號")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("請設定有效的 Bloomberg SSH 連接埠")
    if identity is not None and (not isinstance(identity, str) or not identity.strip()):
        raise ValueError("請設定有效的 Bloomberg SSH 金鑰路徑")
    return dict(ssh_host=host, ssh_user=user, ssh_port=port, identity_file=identity)


def run(script: str, config: dict, timeout: int) -> subprocess.CompletedProcess:
    ssh = shutil.which("ssh")
    if not ssh:
        raise RuntimeError("找不到 SSH，無法連線至內網 Windows")
    command = [
        ssh,
        "-F",
        os.devnull,
        "-S",
        "none",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=5",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "PreferredAuthentications=publickey",
        "-p",
        str(config["ssh_port"]),
        "-l",
        config["ssh_user"],
    ]
    if config["identity_file"]:
        command.extend(["-i", str(Path(config["identity_file"]).expanduser())])
    command.extend(
        [
            config["ssh_host"],
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            _RUNNER,
        ]
    )
    result = subprocess.run(
        command,
        input=base64.b64encode(gzip.compress(script.encode("utf-8"))),
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode == 255:
        error = result.stderr.decode("utf-8", errors="replace").lower()
        if "host key" in error or "host identification" in error:
            raise RuntimeError("內網 Windows 的 SSH 主機金鑰驗證失敗")
        if "permission denied" in error:
            raise RuntimeError("內網 Windows 的 SSH 金鑰登入失敗")
        raise RuntimeError(
            f"無法透過 SSH 連線至 {config['ssh_host']}:{config['ssh_port']}"
        )
    return result
