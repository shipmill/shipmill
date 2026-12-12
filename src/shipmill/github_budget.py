"""Spec 114: one budget per GitHub limit on a host. A bucket is whose budget a gh call spends,
an App's installation on an owner (`app-<app id>-<owner>`) or the host's gh login (`host`). Each
bucket has a ledger record, `$XDG_STATE_HOME/shipmill/host/github/<bucket>.json`, holding the
`core` and `graphql` budgets `gh api rate_limit` (which spends none of them) last read with the
bucket's own token.

Every gh call shipmill makes or hands out goes through `call`: the session's gh helper and a
tick's `gh` shim run `python -m shipmill.github_budget run --bucket B --priority P -- GH ARGS`,
and `shipmill gh` calls it in process. A call is refused while a resource it spends is at its
priority's reserve with its reset ahead; it waits out a reset at most WAIT_MAX away and exits
REFUSED_EXIT for a later one. A write holds the bucket's lock while gh runs, a second after the
last, and a call that GitHub's secondary limit refused runs again after SECONDARY_WAITS. The
helper and the shim run gh by docs/retry-policy.md (D-174): a read once more after a transient
failure, a write once, saying when it may have gone through (`run_by_policy`, #2670)"""

import argparse
import datetime as dt
import fcntl
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TextIO

from shipmill import gh_call
from shipmill.claude_pause import pauses_dir
from shipmill.errors import ReleaseError

RESOURCES = ("core", "graphql")  # the budgets gh spends
STALE = dt.timedelta(seconds=60)  # a record read longer ago is read again before a call
WAIT_MAX = dt.timedelta(minutes=5)  # a reset at most this far away is waited out inside the call
WRITE_GAP = dt.timedelta(seconds=1)  # a write starts at least this long after the bucket's last
SECONDARY_WAITS = (60, 120)  # seconds a call waits before running again after the secondary limit
WRITE_SPREAD = (0.0, 5.0)  # seconds after a reset a waiting write wakes, at random
READ_SPREAD = (5.0, 15.0)  # a waiting read's, so writes waiting go first
TURN_WAIT = dt.timedelta(minutes=5)  # a write waits this long for the bucket's turn, then runs without it
TURN_POLL = 0.25  # seconds between tries for the turn
REFUSED_EXIT = 75  # EX_TEMPFAIL: the bucket is at the call's reserve beyond WAIT_MAX
SHIMS = "budget-bin"  # in a gate's state folder: the tick's gh shim, one folder per bucket
BUDGET_ENV = "SHIPMILL_GH_BUDGET"  # set in gh's environment: a nested call runs gh as given
PRIORITY_ENV = "SHIPMILL_GH_PRIORITY"  # lowers a read's priority, never raises it
RATE_LIMIT = ("api", "rate_limit")
PRIMARY = re.compile(r"API rate limit (?:already )?exceeded", re.IGNORECASE)
SECONDARY = re.compile(r"secondary rate limit", re.IGNORECASE)
_BUCKET = re.compile(r"host|app-[1-9][0-9]*-[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?")  # EMU owners carry `_`
_BUDGET_KEYS = frozenset({"remaining", "limit", "reset", "read_at"})


class Priority(StrEnum):
    """Who goes first on a bucket: writes, then a session's reads, a tick's, and reports"""

    WRITE = "write"
    SESSION = "session"
    TICK = "tick"
    REPORT = "report"

    @property
    def reserve(self) -> float:
        """The share of a resource's limit kept back from this priority"""
        return RESERVES[self]

    def lowered(self, environ: Mapping[str, str]) -> Priority:
        """S-114-3: PRIORITY_ENV lowers a read's priority and never raises it; an unknown one is refused"""
        given = environ.get(PRIORITY_ENV, "")
        if not given:
            return self
        try:
            other = Priority(given)
        except ValueError:
            choices = ", ".join(p.value for p in Priority)
            raise ReleaseError(f"{PRIORITY_ENV} must be one of {choices}, got {given!r}") from None
        return max(self, other, key=ORDER.index)


ORDER = (Priority.WRITE, Priority.SESSION, Priority.TICK, Priority.REPORT)
RESERVES = {Priority.WRITE: 0.0, Priority.SESSION: 0.05, Priority.TICK: 0.10, Priority.REPORT: 0.20}


@dataclass(frozen=True, slots=True)
class Bucket:
    """S-114-1: `host`, or `app-<app id>-<owner>` with the owner in lower case"""

    name: str

    def __post_init__(self) -> None:
        if not _BUCKET.fullmatch(self.name):
            raise ReleaseError(f"a GitHub budget's bucket is host or app-<app id>-<owner>, got {self.name!r}")

    def __str__(self) -> str:
        return self.name

    @classmethod
    def app(cls, app_id: int, owner: str) -> Bucket:
        return cls(f"app-{app_id}-{owner.lower()}")

    @classmethod
    def of_gate(cls, app_id: int | None, repo: str) -> Bucket:
        """A gate's bucket: its App's on its repo's owner, else the host's login"""
        return HOST if app_id is None else cls.app(app_id, repo.partition("/")[0])


HOST = Bucket("host")


def _moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be an ISO 8601 time")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")
    return found


def _count(value: object, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{what} must be a whole number, 0 or more")
    return value


@dataclass(frozen=True, slots=True)
class Budget:
    """One resource of a bucket as `gh api rate_limit` showed it at read_at"""

    remaining: int
    limit: int
    reset: dt.datetime
    read_at: dt.datetime

    def at_reserve(self, priority: Priority, now: dt.datetime) -> bool:
        """S-114-4: at or below priority's reserve of the limit, its reset still ahead"""
        return self.reset > now and self.remaining <= priority.reserve * self.limit

    def record(self) -> dict[str, object]:
        return {
            "remaining": self.remaining,
            "limit": self.limit,
            "reset": self.reset.isoformat(),
            "read_at": self.read_at.isoformat(),
        }

    @classmethod
    def of(cls, value: object, what: str) -> Budget:
        if not isinstance(value, dict) or set(value) != _BUDGET_KEYS:
            raise ValueError(f"{what}: expected remaining, limit, reset, and read_at")
        return cls(
            _count(value["remaining"], f"{what}.remaining"),
            _count(value["limit"], f"{what}.limit"),
            _moment(value["reset"], f"{what}.reset"),
            _moment(value["read_at"], f"{what}.read_at"),
        )


@dataclass(frozen=True, slots=True)
class Record:
    """S-114-2: a bucket's ledger record, a Budget for each of RESOURCES"""

    bucket: Bucket
    budgets: Mapping[str, Budget]

    def __post_init__(self) -> None:
        if set(self.budgets) != set(RESOURCES):
            raise ValueError(f"a ledger record holds {' and '.join(RESOURCES)}")

    def stale(self, now: dt.datetime) -> bool:
        """Read longer than STALE ago, or read at a time still ahead (a clock set back, or a
        record shipmill didn't write), which no probe would otherwise correct"""
        return any(now - b.read_at > STALE or b.read_at > now for b in self.budgets.values())

    def room(self) -> bool:
        """Every resource has some remaining"""
        return all(b.remaining > 0 for b in self.budgets.values())

    def spent_until(self, now: dt.datetime) -> dt.datetime | None:
        """The latest reset of a resource with none remaining and its reset ahead; None when none is spent"""
        return max((b.reset for b in self.budgets.values() if b.remaining <= 0 and b.reset > now), default=None)

    def refusal(self, resources: Sequence[str], priority: Priority, now: dt.datetime) -> Refusal | None:
        """S-114-4: the resource of resources at priority's reserve whose reset is latest, None when none is"""
        held = [(self.budgets[r].reset, r) for r in resources if self.budgets[r].at_reserve(priority, now)]
        if not held:
            return None
        reset, resource = max(held)
        return Refusal(self.bucket, resource, priority, reset)

    def record(self) -> dict[str, object]:
        return {"bucket": self.bucket.name, **{name: self.budgets[name].record() for name in RESOURCES}}


@dataclass(frozen=True, slots=True)
class Refusal:
    """A call held back: the bucket, the resource at the priority's reserve, and when it resets"""

    bucket: Bucket
    resource: str
    priority: Priority
    reset: dt.datetime

    def line(self) -> str:
        return (
            f"shipmill: GitHub's {self.resource} budget of {self.bucket} is at its {self.priority} reserve "
            f"until {self.reset.isoformat(timespec='seconds')}"
        )


def reading_of(text: str, bucket: Bucket, now: dt.datetime) -> Record | None:
    """`gh api rate_limit`'s JSON as a Record read now; None when it isn't that shape"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    resources = data.get("resources") if isinstance(data, dict) else None
    if not isinstance(resources, dict):
        return None
    budgets = {}
    for name in RESOURCES:
        found = resources.get(name)
        if not isinstance(found, dict):
            return None
        values = [found.get("remaining"), found.get("limit"), found.get("reset")]
        if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values):
            return None
        remaining, limit, reset = (int(v) for v in values if isinstance(v, int))
        budgets[name] = Budget(remaining, limit, dt.datetime.fromtimestamp(reset, tz=dt.UTC), now)
    return Record(bucket, budgets)


def ledger_dir(environ: Mapping[str, str], home: Path) -> Path:
    """`$XDG_STATE_HOME/shipmill/host/github`, beside spec 095's host pauses"""
    return pauses_dir(environ, home).parent / "host" / "github"


@dataclass(frozen=True, slots=True)
class Ledger:
    """S-114-2: the host's ledger folder, one record and one write lock per bucket"""

    folder: Path

    def path(self, bucket: Bucket) -> Path:
        return self.folder / f"{bucket}.json"

    def lock_path(self, bucket: Bucket) -> Path:
        return self.folder / f"{bucket}.lock"

    def load(self, bucket: Bucket) -> Record | None:
        """The bucket's record, None without one; a file shipmill doesn't write is refused"""
        path = self.path(bucket)
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:  # an unreadable ledger holds no call back
            _unusable(path, exc)
            return None
        try:
            data = json.loads(text)
            if not isinstance(data, dict) or set(data) != {"bucket", *RESOURCES}:
                raise ValueError(f"expected bucket, {', '.join(RESOURCES)}")
            if data["bucket"] != bucket.name:
                raise ValueError(f"bucket must be {bucket}, got {data['bucket']!r}")
            return Record(bucket, {name: Budget.of(data[name], name) for name in RESOURCES})
        except (ValueError, json.JSONDecodeError) as exc:
            raise ReleaseError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}") from None

    def save(self, record: Record) -> None:
        """Written to a temporary file of this call's own and moved into place, so concurrent
        writers never leave half a file"""
        path = self.path(record.bucket)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            _put(path, json.dumps(record.record(), indent=2, sort_keys=True) + "\n")
        except OSError as exc:  # a full disk or an unwritable folder must not stop gh, a write least of all
            _unusable(path, exc)

    def refresh(self, bucket: Bucket, probe: Probe, now: dt.datetime) -> Record | None:
        """S-114-2: the bucket read with probe and saved; None, and nothing saved, when the probe
        fails or prints no rate"""
        text = probe()
        found = None if text is None else reading_of(text, bucket, now)
        if found is not None:
            self.save(found)
        return found

    @contextmanager
    def write_turn(self, bucket: Bucket, clock: Clock) -> Iterator[None]:
        """S-114-7: the bucket's write lock, an exclusive flock held while the write runs, taken
        at least WRITE_GAP after the last write it records; the lock is the open file's, so a
        killed holder frees it at once"""
        path = self.lock_path(bucket)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            opened = path.open("a+", encoding="utf-8")
        except OSError as exc:  # the write runs without its turn rather than not at all
            _unusable(path, exc)
            yield
            return
        with opened as handle:
            if not _take_turn(handle, clock):  # a hung holder stalls no write on the host past TURN_WAIT
                print(f"shipmill: {path} was held past {TURN_WAIT}; this write runs without its turn", file=sys.stderr)
                yield
                return
            handle.seek(0)
            last = handle.read().strip()
            if last:
                try:
                    gap = (_moment(last, "the last write") + WRITE_GAP - clock.now()).total_seconds()
                except ValueError as exc:
                    raise ReleaseError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}") from None
                if gap > 0:  # at most WRITE_GAP: a last write recorded ahead of the clock holds no longer
                    clock.sleep(min(gap, WRITE_GAP.total_seconds()))
            try:
                yield
            finally:
                try:
                    handle.seek(0)
                    handle.truncate()
                    handle.write(clock.now().isoformat())
                    handle.flush()
                except OSError as exc:  # the write already ran; only its time goes unrecorded
                    _unusable(path, exc)


def _put(path: Path, text: str, mode: int = 0o600) -> None:
    """text moved into path, at mode, from a temporary file beside it that only this call
    writes, so threads of one process never rename each other's file away (#2235); the
    temporary file is removed when the move fails"""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        temp.chmod(mode)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _unusable(path: Path, exc: OSError) -> None:
    """One stderr line for a ledger file that can't be read or written; gh runs anyway"""
    print(
        f"shipmill: the GitHub ledger's {path} can't be used ({exc.strerror or exc}); gh runs without it",
        file=sys.stderr,
    )


def _take_turn(handle: TextIO, clock: Clock) -> bool:
    """The exclusive flock on handle, tried until TURN_WAIT passes; whether it was taken"""
    deadline = clock.now() + TURN_WAIT
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if clock.now() >= deadline:
                return False
            clock.sleep(TURN_POLL)


Probe = Callable[[], str | None]  # `gh api rate_limit`'s stdout with the call's environment, None when it failed


@dataclass(frozen=True, slots=True)
class Ran:
    """gh's exit code, and its stderr when the runner saw it"""

    code: int
    stderr: str | None = None


GhRun = Callable[[Sequence[str], Mapping[str, str]], Ran]


@dataclass(frozen=True, slots=True)
class Clock:
    """The time, a sleep, and the random spread a waiting call wakes with"""

    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    sleep: Callable[[float], None] = time.sleep
    spread: Callable[[float, float], float] = random.uniform


def spends(args: Sequence[str]) -> tuple[str, ...]:
    """The resources a gh call spends: graphql for `gh api graphql`, core for another `gh api`
    endpoint, both for any other command, which may use either"""
    from shipmill.app_gh import api_endpoint  # here: app_gh's imports reach the gate, which imports this module

    if args and args[0] == "api":
        return ("graphql",) if api_endpoint(args[1:]) == "graphql" else ("core",)
    return RESOURCES


def priority_of(args: Sequence[str], read: Priority, environ: Mapping[str, str]) -> Priority:
    """S-114-3: write for a write, by `shipmill gh`'s read list; else the read's priority as
    PRIORITY_ENV lowers it"""
    from shipmill.app_gh import is_read  # here: app_gh's imports reach the gate, which imports this module

    return read.lowered(environ) if is_read(args) else Priority.WRITE


def call(
    ledger: Ledger,
    bucket: Bucket,
    read: Priority,
    argv: Sequence[str],
    environ: Mapping[str, str],
    run: GhRun,
    probe: Probe,
    clock: Clock | None = None,
) -> int:
    """Spec 114: argv (gh and its args) run through bucket's budget, its exit code. With
    BUDGET_ENV already set, gh runs as given (S-114-3). Before it runs, the bucket's record is
    read again when missing or stale; a call at its priority's reserve waits out a reset at most
    WAIT_MAX away, then reads the bucket again, else exits REFUSED_EXIT with the refusal's line
    and gh never runs (S-114-5). A write holds the bucket's write turn (S-114-7). A secondary
    limit's refusal runs again after each of SECONDARY_WAITS; a failed call reads the bucket
    again, so a primary limit's reset is recorded (S-114-6). probe runs gh api rate_limit with
    the call's environment, BUDGET_ENV set"""
    if environ.get(BUDGET_ENV):
        return run(argv, environ).code
    clock = clock or Clock()
    priority = priority_of(argv[1:], read, environ)
    refused = admit(ledger, bucket, priority, argv[1:], probe, clock)
    if refused is not None:
        return refused
    env = {**environ, BUDGET_ENV: bucket.name}
    ran = _attempts(ledger, bucket, priority, argv, env, run, clock)
    if ran.code != 0:
        ledger.refresh(bucket, probe, clock.now())
    return ran.code


def admit(
    ledger: Ledger, bucket: Bucket, priority: Priority, args: Sequence[str], probe: Probe, clock: Clock
) -> int | None:
    """S-114-4, S-114-5: None once a call of priority with gh's args may run on bucket, the
    record read again first when missing or stale, a reset at most WAIT_MAX away waited out;
    REFUSED_EXIT, its line printed, when the reserve holds past it"""
    resources = spends(args)
    found = ledger.load(bucket)
    if found is None or found.stale(clock.now()):
        found = ledger.refresh(bucket, probe, clock.now()) or found
    while found is not None:
        refused = found.refusal(resources, priority, clock.now())
        if refused is None:
            break
        wait = refused.reset - clock.now()
        if wait > WAIT_MAX:
            print(refused.line(), file=sys.stderr)
            return REFUSED_EXIT
        low, high = WRITE_SPREAD if priority is Priority.WRITE else READ_SPREAD
        clock.sleep(max(wait.total_seconds(), 0.0) + clock.spread(low, high))
        now = clock.now()
        fresh = ledger.refresh(bucket, probe, now)
        found = fresh if fresh is not None else (None if refused.reset <= now else found)
    return None


def _attempts(
    ledger: Ledger,
    bucket: Bucket,
    priority: Priority,
    argv: Sequence[str],
    env: Mapping[str, str],
    run: GhRun,
    clock: Clock,
) -> Ran:
    for wait in (*SECONDARY_WAITS, None):
        if priority is Priority.WRITE:
            with ledger.write_turn(bucket, clock):
                ran = run(argv, env)
        else:
            ran = run(argv, env)
        if ran.code == 0 or wait is None or ran.stderr is None or not SECONDARY.search(ran.stderr):
            return ran
        if not retryable(argv[1:], priority):
            return ran
        print(
            f"shipmill: GitHub's secondary limit refused gh on {bucket}; running it again in {wait} s", file=sys.stderr
        )
        clock.sleep(wait)
    raise AssertionError("unreachable: the last attempt returns")


def retryable(args: Sequence[str], priority: Priority) -> bool:
    """S-114-6: whether gh's args may run again after GitHub's secondary limit refused them: a
    read, or a write of one request (`gh api` without --paginate), and neither when gh read its
    stdin, which went to the first attempt. Another write may be several requests (`issue close
    --comment`, `pr merge --delete-branch`), and running it again would repeat the ones that went
    through"""
    if reads_stdin(args):
        return False
    if priority is not Priority.WRITE:
        return True
    return bool(args) and args[0] == "api" and "--paginate" not in args


def reads_stdin(args: Sequence[str]) -> bool:
    """Whether gh's args read its stdin: a `-` value (`--body-file -`, `--input -`, `-F -`) or a
    field's `@-`"""
    return any(arg == "-" or arg.endswith("@-") or arg.endswith("=-") for arg in args)


def run_relayed(argv: Sequence[str], env: Mapping[str, str]) -> Ran:
    """gh run with the terminal's stdin and stdout, its stderr relayed line by line as it comes
    and kept, so a limit's wording can be read; a signal's death is 128 + its number"""
    with subprocess.Popen(list(argv), env=dict(env), stderr=subprocess.PIPE) as proc:
        assert proc.stderr is not None
        kept = []
        for line in iter(proc.stderr.readline, b""):
            sys.stderr.buffer.write(line)
            sys.stderr.buffer.flush()
            kept.append(line)
        code = proc.wait()
    return Ran(code if code >= 0 else 128 - code, b"".join(kept).decode("utf-8", errors="replace"))


def run_by_policy(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] | None = None,
) -> Ran:
    """gh run by docs/retry-policy.md (D-174, #2670), as `shipmill gh` runs it (#2490): the
    session's gh helper's and a tick's shim's runner. A read `app_gh.retried` takes runs through
    gh_call.run with its output captured, once more after GH_PAUSE on a transient failure, and
    its last run's stdout and stderr written once it is done; it runs without --include, so the
    budget's secondary-limit waits stay the only rate-limit waits (S-011-23). Any other command
    runs as `run_relayed` runs it, from a terminal (`app_gh.on_terminal`) a read too, and a
    write that failed on a transient error ends its stderr saying it may have gone through, in
    `app_gh.WRITE_UNSURE`'s words"""
    from shipmill.app_gh import on_terminal, retried  # here: app_gh imports this module

    if not (terminal or on_terminal)() and retried(argv):
        done = gh_call.run(argv, execute=lambda words: _captured(words, env), pause=pause)
        _emit(sys.stdout, done.stdout)
        _emit(sys.stderr, done.stderr)
        code = done.returncode
        return Ran(code if code >= 0 else 128 - code, done.stderr)
    ran = run_relayed(argv, env)
    _say_unsure(argv, ran)
    return ran


def _captured(argv: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    """gh run once, no stdin, its output kept byte for byte: what isn't UTF-8 is held as
    surrogates and written back as it came"""
    done = subprocess.run(argv, env=dict(env), stdin=subprocess.DEVNULL, capture_output=True, check=False)
    out = done.stdout.decode("utf-8", errors="surrogateescape")
    err = done.stderr.decode("utf-8", errors="surrogateescape")
    return subprocess.CompletedProcess(argv, done.returncode, out, err)


def _emit(stream: TextIO, text: str) -> None:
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


def _say_unsure(argv: Sequence[str], ran: Ran) -> None:
    """`app_gh.WRITE_UNSURE` on stderr, said by shipmill rather than `shipmill gh`, when the
    write ran failed on a transient error, after which it may have gone through"""
    from shipmill.app_gh import WRITE_UNSURE, unsure  # here: app_gh imports this module

    if ran.stderr is None or not unsure(argv, ran.code, ran.stderr):
        return
    words = [word for word in argv[1:3] if not word.startswith("-")]
    line = WRITE_UNSURE.format(command=" ".join(["gh", *words])).removeprefix("shipmill gh: ")
    print(f"shipmill: {line}", file=sys.stderr)


def gh_probe(gh: str, env: Mapping[str, str]) -> Probe:
    """`gh api rate_limit` with env and BUDGET_ENV set, so a gh shim runs it as given; None when
    gh is missing, doesn't answer in 60 s, or exits non-zero"""

    def probe() -> str | None:
        try:
            proc = subprocess.run(
                [gh, *RATE_LIMIT],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                env={**env, BUDGET_ENV: env.get(BUDGET_ENV) or "probe"},
                check=False,
            )
        except FileNotFoundError, subprocess.TimeoutExpired:
            return None
        return proc.stdout if proc.returncode == 0 else None

    return probe


def shim_text(python: Path, gh: Path, bucket: Bucket, priority: Priority) -> str:
    """S-114-3: a `gh` that runs the real gh through bucket's budget at priority"""
    command = shlex.join(
        [str(python), "-m", "shipmill.github_budget", "run", "--bucket", bucket.name, "--priority", priority.value]
    )
    return (
        "#!/bin/sh\n# Written by shipmill (spec 114): gh through the host's GitHub budget\n"
        f'exec {command} -- {shlex.quote(str(gh))} "$@"\n'
    )


def write_shim(folder: Path, python: Path, gh: Path, bucket: Bucket, priority: Priority) -> Path:
    """The shim written as folder/gh, mode 0700; folder returned, to go first on PATH"""
    folder.mkdir(parents=True, exist_ok=True)
    _put(folder / "gh", shim_text(python, gh, bucket, priority), 0o700)
    return folder


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] | None = None,
) -> int:
    """`python -m shipmill.github_budget run --bucket B --priority P -- GH ARGS`: gh run by the
    retry policy (`run_by_policy`), save inside another call, whose runner already does (S-114-3)"""
    parser = argparse.ArgumentParser(prog="python -m shipmill.github_budget", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", allow_abbrev=False, help="run gh through a bucket's budget")
    run.add_argument("--bucket", required=True, type=Bucket)
    run.add_argument("--priority", required=True, type=Priority, choices=[p for p in ORDER if p is not Priority.WRITE])
    run.add_argument("gh", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    gh = list(args.gh[1:] if args.gh[:1] == ["--"] else args.gh)
    if not gh:
        parser.error("name gh and its arguments after --")
    env = os.environ if environ is None else environ
    try:
        ledger = Ledger(ledger_dir(env, Path.home()))

        def ruled(words: Sequence[str], given: Mapping[str, str]) -> Ran:
            return run_by_policy(words, given, pause=pause, terminal=terminal)

        runner: GhRun = run_relayed if env.get(BUDGET_ENV) else ruled
        return call(ledger, args.bucket, args.priority, gh, env, runner, gh_probe(gh[0], env))
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
