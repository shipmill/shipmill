"""A machine-wide slot for a heavy command, such as a repo's full test suite: a lock file every repo and worktree
of the user shares, so parallel agents' suites queue rather than starve each other of CPU.

On POSIX the command inherits the lock, so the slot frees once both this process and the command have exited:
killing the wrapper alone leaves the slot taken until the suite it started ends, and a killed run never leaves it
taken for longer. A process the command leaves running with the lock's descriptor inherited holds the slot too. On
Windows the lock goes with this process.

The folder, the files' names and the lock itself are what every release takes, so one waits for another: change
none of them"""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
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


def default_dir(environ: Mapping[str, str] = os.environ) -> Path:
    """`$XDG_CACHE_HOME/shipmill/suite-locks`, else `~/.cache/shipmill/suite-locks`"""
    cache = environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "shipmill" / "suite-locks"


def acquire(directory: Path, slots: int, say: Callable[[str], None]) -> IO[str]:
    """The open handle of the first free slot, waiting until one frees up; say takes the one line that names who
    holds them"""
    directory.mkdir(parents=True, exist_ok=True)
    waiting = False
    while True:
        holders = []
        for slot in range(slots):
            handle = open(directory / f"slot-{slot}.lock", "a+", encoding="utf-8")  # noqa: SIM115 - held until exit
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
            say(f"suite_lock: waiting for a free slot of {slots} in {directory}, held by {held}")
            waiting = True
        time.sleep(POLL_SECONDS)


def exit_code(returned: int) -> int:
    """The command's exit code, one a signal killed as a shell gives it, 128 and the signal's number"""
    return returned if returned >= 0 else 128 - returned


def locked(command: Sequence[str], directory: Path, slots: int, say: Callable[[str], None]) -> int:
    """The command run once a slot is free, its output its own; its exit code"""
    handle = acquire(directory, slots, say)
    try:
        return exit_code(run(list(command), handle))
    finally:
        release(handle)
