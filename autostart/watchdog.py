#!/usr/bin/env python3
"""24/7 watchdog for Recykal Social Listening.

Started once at Windows sign-in from the Startup folder (SocialListening.vbs).
Keeps TWO things alive:
  - poller.py    (background loop: polls every source + fires the daily digest)
  - dashboard.py (Flask UI on port 8660)

Both children run with python.exe (never pythonw.exe) and their output redirected
to logs/, so a crash is never silent. Same pattern as the Recykal Atlas watchdog.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST, PORT = "127.0.0.1", 8660
CHECK_SECONDS = 60
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
LOG = LOGS / "watchdog.log"
# pythonw.exe (which runs this watchdog) has no console; use python.exe next to it for children
PY = str(Path(sys.executable).with_name("python.exe"))
FLAGS = (0x00000008 | 0x08000000) if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NO_WINDOW


def _log(msg: str) -> None:
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except Exception:
        pass


def _port_up() -> bool:
    try:
        with socket.create_connection((HOST, PORT), 1.0):
            return True
    except OSError:
        return False


def _launch(script: str, logname: str) -> subprocess.Popen:
    out = open(LOGS / f"{logname}.out.log", "a", encoding="utf-8")
    err = open(LOGS / f"{logname}.err.log", "a", encoding="utf-8")
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.Popen([PY, script], cwd=str(ROOT), stdout=out, stderr=err,
                            stdin=subprocess.DEVNULL, env=env, creationflags=FLAGS)


def main() -> None:
    _log(f"watchdog start (python {PY})")
    poller = None
    dash = None
    dash_fails = 0
    while True:
        try:
            # poller has no port — watch its process handle and relaunch if it exits
            if poller is None or poller.poll() is not None:
                _log("poller not running - launching poller.py")
                poller = _launch("poller.py", "poller")

            # dashboard is a server — health-check its port
            if not _port_up():
                # kill the dashboard we previously started so copies can't pile up
                if dash is not None and dash.poll() is None:
                    try:
                        dash.kill()
                    except Exception:  # noqa: BLE001
                        pass
                dash_fails += 1
                _log(f"port {PORT} down - launching dashboard.py (attempt {dash_fails})")
                dash = _launch("dashboard.py", "dashboard")
                time.sleep(min(120, 10 * dash_fails))  # back off if it keeps dying
            else:
                dash_fails = 0
        except Exception as e:  # noqa: BLE001 — never let the watchdog itself die
            _log(f"watchdog loop error (ignored): {e}")

        time.sleep(CHECK_SECONDS)


if __name__ == "__main__":
    main()
