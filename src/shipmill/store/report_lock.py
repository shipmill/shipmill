"""The host's report lock (spec 112): one weekly report runs at a time on a host, so two of them never
spend a GitHub bucket together. It is the open file's lock, so it frees when its process exits, killed
or not; the file's contents only name the holder"""

import datetime as dt
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.measured import timestamp

WAIT = 600.0
"""The seconds a report waits for the lock before it is refused"""

POLL = 1.0

UNNAMED = "a holder that hasn't named itself yet"
"""The holder of a file that is empty or cut short: it has the lock but hasn't written its line yet
(or, on Windows, its lock keeps the line from being read)"""

if sys.platform == "win32":
    import msvcrt

    # msvcrt.locking locks one byte at the current position; every process locks byte 0
    def try_lock(handle: IO[str]) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

else:
    import fcntl

    def try_lock(handle: IO[str]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def path_of(environ: Mapping[str, str] = os.environ) -> Path:
    """$XDG_CACHE_HOME/shipmill/locks/report.lock, else ~/.cache's, beside the suite lock"""
    cache = environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "shipmill" / "locks" / "report.lock"


def holder(handle: IO[str], now: dt.datetime) -> str:
    """`<repo> (pid <pid>) for <minutes> min` from the holder's line, or what the file lacks"""
    handle.seek(0)
    try:
        held = json.loads(handle.read())
    except PermissionError, ValueError:  # on Windows the holder's lock denies other processes a read
        return UNNAMED
    if not isinstance(held, dict) or not {"repo", "pid", "since"} <= held.keys():
        return UNNAMED
    minutes = (now - timestamp(str(held["since"]))) // dt.timedelta(minutes=1)
    return f"{held['repo']} (pid {held['pid']}) for {minutes} min"


@contextmanager
def held(
    repo: str,
    path: Path,
    wait: float = WAIT,
    poll: float = POLL,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = _say,
) -> Iterator[None]:
    """The host's report lock while the block runs: another holder is waited for up to `wait`
    seconds, said once on stderr, then named in the refusal"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:  # closing frees it, never an unlock before
        deadline = clock() + wait
        waiting = False
        while not try_lock(handle):
            if clock() >= deadline:
                raise ShipmillError(f"another report holds this host's lock: {holder(handle, _now())}")
            if not waiting:
                say(f"waiting for this host's report lock ({path}), held by {holder(handle, _now())}")
                waiting = True
            sleep(poll)
        handle.seek(0)
        handle.truncate()
        named = {"repo": repo, "pid": os.getpid(), "since": _now().replace(microsecond=0).isoformat()}
        handle.write(json.dumps(named) + "\n")
        handle.flush()
        yield
