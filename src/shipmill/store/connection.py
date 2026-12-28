"""The item cache's SQLite connection (S-171-45): every failure of SQLite, on opening the file, on a
statement or on fetching a row, is a `ShipmillError` naming the file, so no caller of the cache
meets a `sqlite3` error."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError

_LOCKED = (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
_DAMAGED = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


class CacheLocked(ShipmillError):
    """Another process held the cache for longer than a statement waits"""


@contextmanager
def reported(path: Path) -> Iterator[None]:
    """SQLite's error on the cache at path, as shipmill's"""
    try:
        yield
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", 0) & 0xFF  # the primary code of an extended one
        if code in _LOCKED:
            raise CacheLocked(f"the item cache {path} is locked by another process: {error}") from error
        if code in _DAMAGED:
            raise ShipmillError(
                f"the item cache {path} is damaged: {error}; delete it, it is read again from GitHub"
            ) from error
        raise ShipmillError(f"the item cache {path} failed: {error}") from error


class _Cursor(sqlite3.Cursor):
    connection: Connection

    def execute(self, *args: Any) -> _Cursor:
        with reported(self.connection.path):
            super().execute(*args)
        return self

    def executemany(self, *args: Any) -> _Cursor:
        with reported(self.connection.path):
            super().executemany(*args)
        return self

    def fetchone(self) -> Any:
        with reported(self.connection.path):
            return super().fetchone()

    def fetchall(self) -> list[Any]:
        with reported(self.connection.path):
            return super().fetchall()

    def __next__(self) -> Any:
        with reported(self.connection.path):
            return super().__next__()


class Connection(sqlite3.Connection):
    """A connection whose statements run on a cursor that reports SQLite's errors"""

    path: Path

    def execute(self, *args: Any) -> _Cursor:
        return self.cursor(_Cursor).execute(*args)

    def executemany(self, *args: Any) -> _Cursor:
        return self.cursor(_Cursor).executemany(*args)


def connected(path: Path, *, timeout: float = 5.0, read_only: bool = False, traceless: bool = False) -> Connection:
    """The cache's file opened, each statement its own transaction unless one is begun. A read-only open of a WAL
    file still makes its `-wal` and `-shm` beside it: with traceless, a file no process has open, so with no
    `-wal`, is opened as immutable and nothing is made"""
    immutable = traceless and not path.with_name(f"{path.name}-wal").exists()
    target = f"{path.as_uri()}?mode=ro{'&immutable=1' if immutable else ''}" if read_only else str(path)
    with reported(path):
        db = sqlite3.connect(target, timeout=timeout, isolation_level=None, uri=read_only, factory=Connection)
    db.path = path
    db.row_factory = sqlite3.Row
    return db
