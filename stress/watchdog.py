#!/usr/bin/env python3
"""Garde : relance le runner s'il meurt. Pas d'appel réseau hors le runner enfant."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAR = ROOT / "var"
RUNNER = ROOT / "stress" / "runner.py"
PYTHON = ROOT / ".venv" / "bin" / "python3"
PID_FILE = VAR / "stress.pid"
WD_PID = VAR / "watchdog.pid"
WD_LOG = VAR / "watchdog.log"
HEARTBEAT = VAR / "stress.heartbeat"
STALE_SEC = 180


def _log(msg: str) -> None:
    VAR.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}\n"
    with WD_LOG.open("a", encoding="utf-8") as fh:
        fh.write(line)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_pid() -> int | None:
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if _pid_alive(pid) else None


def _stale() -> bool:
    if not HEARTBEAT.exists():
        return False
    age = time.time() - HEARTBEAT.stat().st_mtime
    return age > STALE_SEC


def _start() -> int:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["DATA_SOURCE"] = "yahoo"
    env.pop("LLM_PARSER_URL", None)
    env.pop("LLM_PARSER_TOKEN", None)
    env.pop("METAAPI_TOKEN", None)
    log = open(VAR / "stress.log", "a", encoding="utf-8")
    proc = subprocess.Popen(
        [str(PYTHON), "-u", str(RUNNER)],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    PID_FILE.write_text(str(proc.pid))
    _log(f"runner lancé pid={proc.pid}")
    return proc.pid


def main() -> None:
    VAR.mkdir(parents=True, exist_ok=True)
    WD_PID.write_text(str(os.getpid()))
    _log(f"watchdog pid={os.getpid()}")
    if _read_pid() is None:
        _start()
    while True:
        time.sleep(30)
        pid = _read_pid()
        if pid is None:
            _log("runner absent, relance")
            _start()
            continue
        if _stale():
            _log(f"heartbeat trop vieux, kill {pid} puis relance")
            try:
                os.kill(pid, 15)
                time.sleep(3)
                if _pid_alive(pid):
                    os.kill(pid, 9)
            except OSError:
                pass
            _start()


if __name__ == "__main__":
    main()
