from __future__ import annotations

import os
import subprocess

from nonoclaw.core.state import RuntimeState


def _timeout(value: float | None) -> float:
    default = float(os.getenv("NONO_BASH_DEFAULT_TIMEOUT_SECONDS", "120"))
    maximum = float(os.getenv("NONO_BASH_MAX_TIMEOUT_SECONDS", "600"))
    timeout = default if value is None else float(value)
    if timeout <= 0:
        raise ValueError("timeout_seconds must be positive")
    return min(timeout, maximum)


def _text(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def run_bash(
    state: RuntimeState,
    command: str,
    timeout_seconds: float | None = None,
) -> dict:
    if not command.strip():
        return {"ok": False, "error": "empty command"}
    try:
        completed = subprocess.run(
            command,
            cwd=state.workspace,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_timeout(timeout_seconds),
            check=False,
        )
        return {
            "ok": completed.returncode == 0,
            "command": command,
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "command": command,
            "exit_code": None,
            "stdout": _text(exc.stdout),
            "stderr": _text(exc.stderr),
            "timed_out": True,
            "error": "command timed out",
        }
    except (OSError, ValueError) as exc:
        return {"ok": False, "command": command, "error": str(exc), "timed_out": False}
