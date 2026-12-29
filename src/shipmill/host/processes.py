"""The processes of this machine, as `ps` tells them"""

import os
import subprocess

from shipmill.domain.gate.launch import UTC


def start_time(pid: int) -> str | None:
    """The process's start time, `ps -p <pid> -o lstart=` (macOS and Linux), in the C locale and in
    UTC, which it ends with, so every tick reads it the same wherever the machine is (#3837); None
    when no process has that pid"""
    env = {**os.environ, "LC_ALL": "C", "TZ": "UTC"}
    proc = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, check=False, env=env)
    started = proc.stdout.strip()
    if proc.returncode != 0 or not started:
        return None
    return started + UTC
