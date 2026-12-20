"""Other machines over SSH: only `snapshot --json` is ever run, hostnames are validated, there is never a shell string."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]*$")
TIMEOUT = 10


class RemoteError(RuntimeError):
    pass


def ssh_argv(host: str, command: str = "llm-token-monitor") -> list[str]:
    if not HOST.match(host):
        raise RemoteError(f"bad host name {host!r}: only letters, digits and . _ @ - are allowed")
    return ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={TIMEOUT}", "--", host, command, "snapshot", "--json"]


def fetch(host: str, runner: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    argv = ssh_argv(host)
    try:
        proc = runner(argv, capture_output=True, text=True, timeout=TIMEOUT + 2, check=False)
    except subprocess.TimeoutExpired as error:
        raise RemoteError(f"{host}: timed out after {TIMEOUT}s") from error
    except OSError as error:
        raise RemoteError(f"{host}: cannot run ssh ({error})") from error
    if proc.returncode != 0:
        raise RemoteError(f"{host}: ssh exited {proc.returncode}: {(proc.stderr or '').strip()[:200]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        raise RemoteError(f"{host}: the answer was not JSON ({error})") from error
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise RemoteError(f"{host}: unknown snapshot schema")
    data["device"] = data.get("device") or host
    return data


def read_dir(folder: Path) -> list[dict[str, Any]]:
    """snapshot-<device>.json files that something else (Syncthing, a shared drive) keeps in step."""
    out = []
    for f in sorted(folder.glob("snapshot-*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(d, dict) and d.get("schema") == 1:
            out.append(d)
    return out
