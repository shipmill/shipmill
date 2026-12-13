#!/usr/bin/env python3
"""Run a command, such as a repo's full test suite, once a machine-wide slot is free.

Parallel agents that each run a full suite at once starve each other of CPU: on one
machine, ten suites of five minutes each took ten minutes and hit the agents' tool
timeout. Wrapping the full suite in this script queues them, so each runs at full speed.

    suite_lock.py [--slots N] [--dir DIR] -- <command> [args...]

Exits with the command's exit code, or 2 on bad usage. A slot is a lock file under DIR
(default `$XDG_CACHE_HOME/shipmill/suite-locks`, else `~/.cache/shipmill/suite-locks`),
shared by every repo and worktree of the user. On POSIX the command inherits the lock, so
the slot frees once both this wrapper and the command have exited: killing the wrapper
alone leaves the slot taken until the suite it started ends, and a killed run never leaves
it taken for longer. A process the command leaves running with the lock's descriptor
inherited holds the slot too. On Windows the lock goes with this wrapper's process.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "suite-lock"), __name__ == "__main__")  # spec 148

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import IO

if sys.platform == "win32":
    import msvcrt

    # msvcrt.locking locks one byte at the current position; every process locks byte 0,
    # since in "a+" mode the position starts at the end of a file the holder rewrites
    def try_lock(handle: IO[str]) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def holder_of(handle: IO[str]) -> str:
        handle.seek(0)
        try:
            return handle.read().strip()
        except PermissionError:  # the holder's lock on byte 0 denies other processes a read
            return ""

    def release(handle: IO[str]) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        handle.close()

    def run(command: list[str], handle: IO[str]) -> int:
        return subprocess.run(command, check=False).returncode

else:
    import fcntl

    def try_lock(handle: IO[str]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def holder_of(handle: IO[str]) -> str:
        handle.seek(0)
        return handle.read().strip()

    def release(handle: IO[str]) -> None:
        # Close, never LOCK_UN: an unlock would free the slot while the command still runs
        handle.close()

    def run(command: list[str], handle: IO[str]) -> int:
        # The command inherits the locked descriptor, so the flock lasts until it exits too,
        # even when this wrapper is killed first
        return subprocess.run(command, check=False, pass_fds=(handle.fileno(),)).returncode


POLL_SECONDS = 1.0


def default_dir() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "shipmill" / "suite-locks"


def acquire(directory: Path, slots: int) -> IO[str]:
    """The open handle of the first free slot, waiting until one frees up"""
    directory.mkdir(parents=True, exist_ok=True)
    waiting = False
    while True:
        holders = []
        for slot in range(slots):
            handle = open(directory / f"slot-{slot}.lock", "a+")  # noqa: SIM115 - held until exit
            if try_lock(handle):
                handle.seek(0)
                handle.truncate()
                handle.write(f"pid {os.getpid()} in {os.getcwd()}\n")
                handle.flush()
                return handle
            holders.append(holder_of(handle) or "another process")
            handle.close()
        if not waiting:
            held = "; ".join(holders)
            print(f"suite_lock: waiting for a free slot of {slots} in {directory}, held by {held}", file=sys.stderr)
            waiting = True
        time.sleep(POLL_SECONDS)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--slots", type=int, default=1, help="how many commands may run at once (default 1)")
    parser.add_argument("--dir", type=Path, default=None, help="the folder of lock files")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="the command, after --")
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give the command after --")
    if args.slots < 1:
        parser.error("--slots must be at least 1")
    handle = acquire(args.dir or default_dir(), args.slots)
    try:
        return run(command, handle)
    finally:
        release(handle)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
