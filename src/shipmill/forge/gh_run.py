"""gh run for `shipmill gh` (spec 012): its output passed on byte for byte and its exit code given back.
gh runs by docs/retry-policy.md (D-174): a read once more after a transient failure, a write once, saying
when it may have gone through (#2490). `forge.writer.Words` runs a session's own words with these"""

import io
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.forge import gh_call
from shipmill.forge.budget import (
    BudgetRecord,
    Clock,
    Priority,
    Waits,
    admit,
    note_admission,
    priority_of,
    run_relayed,
)
from shipmill.forge.call_ledger import host_ledger
from shipmill.forge.call_path import call, wrapped
from shipmill.forge.gh_kind import WRITE_UNSURE, is_read, on_terminal, retried, unsure
from shipmill.forge.gh_text import BodyRead

type GhRunner = Callable[[Sequence[str], Mapping[str, str]], int]
"""argv and env in, gh's exit code out"""
type GhCapture = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str]]
"""argv and env in, exit code and stdout out"""
type GhProbe = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str, str]]
"""argv and env in, exit code, stdout and stderr out: a read whose error may be an expected answer (#2067)"""
type GhFeed = Callable[[Sequence[str], Mapping[str, str], bytes], int]
"""argv, env and gh's stdin in, its exit code out"""
type GhTee = Callable[[Sequence[str], Mapping[str, str], bytes | None], tuple[int, str]]
"""argv, env and gh's stdin in, its exit code and the stdout it printed out"""


def budget_folder(environ: Mapping[str, str], home: Path | None = None) -> Path:
    """The host's budget folder (F-5)"""
    return host_ledger(environ, home or Path.home()).folder.parent


def _code(code: int) -> int:
    """gh's exit code, a signal's death as 128 + its number, as a shell reports it"""
    return code if code >= 0 else 128 - code


def run_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] = on_terminal,
) -> int:
    """Run gh by docs/retry-policy.md (D-174, #2490); its exit code. From a terminal, and for a
    read `retried` leaves out (a `--paginate` read, one of stdin, `run watch`, `pr checks
    --watch`), with the terminal's stdin, stdout, and stderr, as before. A read `retried` takes
    runs through `forge.call`, its output captured and written once it is done, so a read run
    again prints once (`read_gh`). A write runs once, its stderr relayed line by line as it
    comes (`forge.budget.run_relayed`), and one that failed on a transient error ends with
    WRITE_UNSURE (`unsure`)"""
    if terminal():
        return _code(subprocess.run(list(argv), env=dict(env), check=False).returncode)
    if retried(argv):
        return read_gh(argv, env, pause)
    if is_read(argv[1:]):
        return _code(subprocess.run(list(argv), env=dict(env), check=False).returncode)
    ran = run_relayed(argv, env)
    _say_unsure(argv, ran.code, ran.stderr or "")
    return ran.code


def _write(stream: TextIO, text: str) -> None:
    """text on stream, its bytes as gh wrote them where the stream has a buffer"""
    if not text:
        return
    raw = getattr(stream, "buffer", None)
    if raw is None:
        stream.write(text)
        return
    stream.flush()
    raw.write(text.encode("utf-8", errors="surrogateescape"))
    raw.flush()


def inherited(stream: TextIO, fd: int, text: str) -> None:
    """text on file descriptor fd, where a gh that inherited it wrote before `forge.call`
    captured its output (#3276), its bytes as gh wrote them; stream flushed first, so its
    lines stay in order"""
    if not text:
        return
    stream.flush()
    os.write(fd, text.encode("utf-8", errors="surrogateescape"))


def _spawn(argv: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    """gh run once as gh_call.py's spawn runs it (a single-page gh api read with --include, its
    status and headers taken off the body), no stdin, its output kept byte for byte: what isn't
    UTF-8 is held as surrogates and written back as it came. `shipmill gh`'s own reads, which
    its admission on the bucket covers (`admitted`)"""
    done = subprocess.run(
        gh_call.included(argv), env=dict(env), stdin=subprocess.DEVNULL, capture_output=True, check=False
    )
    out = done.stdout.decode("utf-8", errors="surrogateescape")
    err = done.stderr.decode("utf-8", errors="surrogateescape")
    if not gh_call.includes(argv):
        return subprocess.CompletedProcess(argv, done.returncode, out, err)
    status, headers, body = gh_call.split_response(out)
    return cast(subprocess.CompletedProcess[str], gh_call.Response(argv, done.returncode, body, err, status, headers))


def read_gh(argv: Sequence[str], env: Mapping[str, str], pause: Callable[[float], None] = time.sleep) -> int:
    """A read run through `forge.call` by our own runner: once more after GH_PAUSE on a transient failure, after
    GitHub's wait up to GH_LIMIT_WAIT on a rate limit, never after the budget shim waited
    (S-011-23), neither past the end env sets for the call's waits (#3842); the last run's stdout and stderr
    written once it is done"""
    done = call(argv, env=env, execute=lambda words: _spawn(words, env), pause=pause, folder=budget_folder)
    _write(sys.stdout, done.stdout)
    _write(sys.stderr, done.stderr)
    return _code(done.returncode)


def run_routed(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] = on_terminal,
) -> int:
    """`run_gh` for a read that goes through `forge.call` (S-166-28): a component's `shipmill gh
    --product` read (`forge.gh_product`). A read `retried` takes runs with no
    runner of its own, so through the budget on the read token's bucket and into the
    call ledger, its output written once it is done; from a terminal, and a read `retried`
    leaves out, it runs as `run_gh` runs it (spec 155's exceptions)"""
    if terminal() or not retried(argv):
        return run_gh(argv, env, pause=pause, terminal=terminal)
    done = call(argv, env=env, pause=pause, folder=budget_folder)
    _write(sys.stdout, done.stdout)
    _write(sys.stderr, done.stderr)
    return _code(done.returncode)


def _through(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> subprocess.CompletedProcess[str]:
    """gh run through `forge.call` (S-166-28), fed stdin's bytes as they came:
    `forge.call` encodes the text back with surrogateescape"""
    fed = None if stdin is None else stdin.decode("utf-8", errors="surrogateescape")
    return call(argv, env=env, stdin=fed, pause=pause, folder=budget_folder)


_SPEAKER = "shipmill gh: "  # WRITE_UNSURE's opening; the session's gh helper says it as `shipmill: `


def _say_unsure(argv: Sequence[str], code: int, stderr: str) -> None:
    """WRITE_UNSURE on stderr when the write `unsure` reads may have gone through, unless gh's
    stderr already ends a line with it for this command: the session's gh helper, which a gate
    session's `shipmill gh` runs as its gh, says it itself since #2670, so a write says it once
    (#2681)"""
    if not unsure(argv, code, stderr):
        return
    words = [word for word in argv[1:3] if not word.startswith("-")]
    line = WRITE_UNSURE.format(command=" ".join(["gh", *words]))
    said = line.removeprefix(_SPEAKER)
    if any(given.endswith(said) for given in stderr.splitlines()):
        return
    print(line, file=sys.stderr)


def body_reader(stdin: TextIO) -> BodyRead:
    """The text a body flag's path names: stdin for `-`, else the file's; a file that can't be
    read exits 2, so a body is never written empty for a typo"""

    def read(flag: str, path: str) -> str:
        if path == "-":
            return stdin.read()
        try:
            return Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            why = exc.strerror if isinstance(exc, OSError) else str(exc)
            raise ShipmillError(f"gh's {flag} {path} can't be read: {why}") from None

    return read


def capture_gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
    """Run gh through `forge.call` (S-166-28) with no stdin, its stdout captured as text and its
    stderr written to the terminal's once it is done; a signal's death is 128 + its number, as
    `run_gh` reports it"""
    done = _through(argv, env)
    inherited(sys.stderr, 2, done.stderr)
    return _code(done.returncode), done.stdout


def probe_gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
    """Run gh as `capture_gh` does, its stderr captured too, for the caller to tell an expected
    answer (#2067) from an error it passes on"""
    done = _through(argv, env)
    return _code(done.returncode), done.stdout, done.stderr


def stdin_bytes(stdin: TextIO) -> bytes:
    """stdin's bytes as they came, for gh to get unchanged: a stream over bytes (the terminal's)
    read from its buffer, so no decoder sees them; a text-only stream (a test's) as UTF-8"""
    if isinstance(stdin, io.TextIOWrapper):
        raw: bytes = stdin.buffer.read()
        return raw
    return stdin.read().encode("utf-8")


def feed_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes,
    *,
    terminal: Callable[[], bool] = on_terminal,
    pause: Callable[[float], None] = time.sleep,
) -> int:
    """Run gh with stdin fed the bytes shipmill read from its own stdin for the leak check (spec
    081), so gh reads the very bytes that were checked. From a terminal it runs once with the
    terminal's stdout and stderr (spec 155's exception: its output can't be captured); else
    through `forge.call` (S-166-28), which runs it by its kind, its stdout and then its stderr
    written once it is done, and one that may have gone through ends with WRITE_UNSURE (#2490)"""
    if terminal():
        return _code(subprocess.run(list(argv), env=dict(env), input=stdin, check=False).returncode)
    done = _through(argv, env, stdin, pause)
    inherited(sys.stdout, 1, done.stdout)
    _write(sys.stderr, done.stderr)
    code = _code(done.returncode)
    _say_unsure(argv, code, done.stderr)
    return code


def tee_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes | None,
    *,
    terminal: Callable[[], bool] = on_terminal,
    pause: Callable[[float], None] = time.sleep,
) -> tuple[int, str]:
    """Run a write gh as `feed_gh` runs it (fed stdin's bytes when given), through `forge.call`
    (S-166-28), its stdout captured and then written to shipmill's own, so the URL a create
    prints can be read (S-158-37); its exit code and stdout. From a terminal gh runs once with
    the terminal's streams, as it prompts there, and prints nothing shipmill reads"""
    if terminal():
        done = subprocess.run(list(argv), env=dict(env), input=stdin, check=False)
        return _code(done.returncode), ""
    ran = _through(argv, env, stdin, pause)
    _write(sys.stdout, ran.stdout)
    _write(sys.stderr, ran.stderr)
    code = _code(ran.returncode)
    _say_unsure(argv, code, ran.stderr)
    return code, ran.stdout


@dataclass(frozen=True, slots=True)
class Runs:
    """How `shipmill gh` runs gh: the session's words (`run`; `feed` with the stdin the leak check read;
    `tee` for a create, whose printed URL names the item), its own reads (`capture`; `probe` where a 404 is
    an expected answer), and a component's read of another repo (`routed`). A test passes its own"""

    run: GhRunner = run_gh
    feed: GhFeed = feed_gh
    tee: GhTee = tee_gh
    capture: GhCapture = capture_gh
    probe: GhProbe = probe_gh
    routed: GhRunner = run_routed


def admitted(
    argv: Sequence[str],
    env: Mapping[str, str],
    folder: Path,
    bucket: Bucket,
    waits: Waits | None = None,
    *,
    wait: bool = True,
) -> int | None:
    """None once the bucket admits the call at a session's priority, else the exit code that refuses it
    (S-114-3). It goes by the host's record as it stands, reads no rate, and takes no write turn: in a
    session its gh is the session's gh helper, which does both, and the gates' ticks keep the record read.
    wait False leaves a near reset to the budget call behind this one"""
    priority = priority_of(argv[1:], Priority.SESSION, env)
    waits = waits or Waits.of(Priority.SESSION, env, Clock())
    return admit(BudgetRecord(folder), bucket, priority, argv[1:], lambda: None, waits.clock, waits=waits, wait=wait)


def run_admitted(
    argv: Sequence[str],
    env: Mapping[str, str],
    folder: Path,
    bucket: Bucket,
    clock: Clock,
    run: Callable[[], tuple[int, str]],
    *,
    captured: bool,
    terminal: Callable[[], bool] = on_terminal,
) -> tuple[int, str]:
    """run's exit code and output once the bucket admits argv, else the refusal's code. A budget call runs
    behind this one when gh is the session's gh helper, or when run captures gh's output through `forge.call`
    (captured, off a terminal): it waits out a near reset, and its ledger line holds the wait. With none
    behind it the wait is taken here, and it or a refusal gets a line of its own; a call that waited for
    nothing gets none, as before (#3842)"""
    started = clock.now()
    waits = Waits.of(Priority.SESSION, env, clock)
    behind = wrapped(Path(argv[0])) or (captured and not terminal())
    refused = admitted(argv, env, folder, bucket, waits, wait=not behind)
    code, out = run() if refused is None else (refused, "")
    if refused is not None or waits.taken:
        priority = priority_of(argv[1:], Priority.SESSION, env)
        ledger = BudgetRecord(folder)
        note_admission(ledger, bucket, priority, argv, env, started, waits, code, refused=refused is not None)
    return code, out
