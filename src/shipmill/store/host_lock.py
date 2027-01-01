"""The exclusive flock the gates of one host take around a read, a decision and a write of a file they share
(#3871): the pause journal's, the preflights' pauses, the host's and the credentials'"""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def locked(folder: Path, name: str) -> Iterator[None]:
    """The exclusive flock on folder's lock file name, held while the block runs, so two gates never read and
    write one record at once. A flock belongs to the file opened, so one process that takes the same lock again
    waits on itself: a block never takes its own lock twice"""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
