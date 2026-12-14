"""One thread's stdout and stderr taken while the process's other threads keep writing to its own.

A skill script's main called in process (spec 148) prints its output as its process did, so its
caller takes that output by swapping sys.stdout and sys.stderr. contextlib.redirect_stdout swaps
them for every thread: a read running beside it on a pool (watch_state.py's report, S-148-7) would
lose its lines into the call's. captured() routes by thread instead: while any thread captures,
sys.stdout and sys.stderr are routers that write a capturing thread's text to its buffers and
every other thread's to the streams they replaced, which come back once the last capture ends.
A thread the call itself starts writes to the process's streams, as it isn't the capturing one.
"""

import contextlib
import io
import sys
import threading
from collections.abc import Iterator
from typing import TextIO, cast

_LOCAL = threading.local()
_LOCK = threading.Lock()


class _Router(io.TextIOBase):
    """A stream writing a capturing thread's text to its buffer and any other's to real"""

    def __init__(self, slot: str, real: TextIO) -> None:
        super().__init__()
        self.slot = slot
        self.real = real

    def target(self) -> TextIO:
        found: TextIO | None = getattr(_LOCAL, self.slot, None)
        return self.real if found is None else found

    def write(self, text: str) -> int:
        return self.target().write(text)

    def flush(self) -> None:
        self.target().flush()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return self.target().isatty()


class _Installed:
    """The routers in place, the streams they replaced, and how many threads capture"""

    users = 0
    out: _Router | None = None
    err: _Router | None = None


def _install() -> None:
    with _LOCK:
        if _Installed.users == 0:
            _Installed.out = _Router("out", sys.stdout)
            _Installed.err = _Router("err", sys.stderr)
            sys.stdout = cast(TextIO, _Installed.out)
            sys.stderr = cast(TextIO, _Installed.err)
        _Installed.users += 1


def _uninstall() -> None:
    with _LOCK:
        _Installed.users -= 1
        if _Installed.users == 0 and _Installed.out is not None and _Installed.err is not None:
            if sys.stdout is cast(TextIO, _Installed.out):
                sys.stdout = _Installed.out.real
            if sys.stderr is cast(TextIO, _Installed.err):
                sys.stderr = _Installed.err.real
            _Installed.out = _Installed.err = None


@contextlib.contextmanager
def captured() -> Iterator[tuple[io.StringIO, io.StringIO]]:
    """This thread's stdout and stderr, each into a buffer, until the block ends; a thread already
    capturing is refused, as its text would go to two places"""
    if getattr(_LOCAL, "out", None) is not None:
        raise RuntimeError("this thread already captures its output")
    out, err = io.StringIO(), io.StringIO()
    _install()
    _LOCAL.out, _LOCAL.err = out, err
    try:
        yield out, err
    finally:
        _LOCAL.out = _LOCAL.err = None
        _uninstall()


def exited(code: object) -> int:
    """SystemExit's code as the interpreter exits with it: None 0, an int itself, anything else
    written to stderr with exit 1"""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1
