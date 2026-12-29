"""Spec 114: one budget per GitHub limit on a host. A bucket is whose budget a gh call spends,
an App's installation on an owner (`app-<app id>-<owner>`) or the host's gh login (`host`). Each
bucket has a ledger record, `$XDG_STATE_HOME/shipmill/host/github/<bucket>.json`, holding the
`core` and `graphql` budgets `gh api rate_limit` (which spends none of them) last read with the
bucket's own token.

Every gh call shipmill makes or hands out goes through `call`: the session's gh helper and a
tick's `gh` shim run `python -m shipmill.forge.budget run --bucket B --priority P -- GH ARGS`,
and `shipmill gh` calls it in process. A call is refused while a resource it spends is at its
priority's reserve with its reset ahead; it waits out a reset at most WAIT_MAX away and exits
REFUSED_EXIT for a later one. A write holds the bucket's lock while gh runs, a second after the
last, and a call that GitHub's secondary limit refused runs again after SECONDARY_WAITS. The
helper and the shim run gh by docs/retry-policy.md (D-174): a read once more after a transient
failure, a write once, saying when it may have gone through (`run_by_policy`, #2670).

Spec 166 lifted it from `github_budget.py` (F-1 to F-5): the per-bucket record folder is
`BudgetRecord` (F-3, `github_budget.Ledger` before, so it isn't confused with the call ledger), a
call it holds back is a `BudgetHold` (O-9, `github_budget.Refusal` before), its patterns are
`forge.gh_output`'s (F-9). The host's budget folder is `host_budget`'s unless a caller passes its own
(F-5)."""

import argparse
import datetime as dt
import fcntl
import json
import os
import random
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import TextIO

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST as HOST
from shipmill.domain.gate.bucket import Bucket as Bucket
from shipmill.forge import gh_call
from shipmill.forge.call_ledger import (
    CallLedger,
    CallLine,
    CostFrom,
    Result,
    Wait,
    Why,
    caller_of,
    command_words,
    host_ledger,
)
from shipmill.forge.gh_kind import (
    WRITE_UNSURE,
    Kind,
    api_endpoint,
    api_flags,
    is_read,
    kind,
    on_terminal,
    one_request,
    retried,
)
from shipmill.forge.gh_kind import reads_stdin as reads_stdin
from shipmill.forge.gh_output import MERGE, status_named
from shipmill.forge.gh_output import PRIMARY as PRIMARY
from shipmill.forge.gh_output import RATE_LIMITED as RATE_LIMITED
from shipmill.forge.gh_output import SECONDARY as SECONDARY
from shipmill.forge.marked import Marked

StateFolder = Callable[[Mapping[str, str]], Path]  # the host's budget folder for an environment (F-5)

RESOURCES = ("core", "graphql")  # the budgets gh spends
STALE = dt.timedelta(seconds=60)  # a record read longer ago is read again before a call
WAIT_MAX = dt.timedelta(minutes=5)  # a reset at most this far away is waited out inside the call
WRITE_GAP = dt.timedelta(seconds=1)  # a write starts at least this long after the bucket's last
SECONDARY_WAITS = (60, 120)  # seconds a call waits before running again after the secondary limit
REPORT_SECONDARY_WAITS = (60, 120, 240)  # a report read's (S-112-10's numbers, S-155-14)
SESSION_WAIT = dt.timedelta(
    seconds=90
)  # a session call's waits in all, under Claude Code's 2 min Bash timeout (S-155-6)
LIMIT_TRIES = 4  # the most times one call runs gh (S-155-5)
PAST_RESET_SPREAD = (5.0, 15.0)  # seconds a call refused on a reset already past waits (S-155-5)
AMBIGUOUS_WAITS = (5, 15)  # seconds an idempotent write waits before each rerun after an ambiguous failure (S-155-7)
GH_SPENT = "shipmill: GitHub's {resource} limit of {bucket} is spent until {until}"  # S-155-6
NO_TURN = (  # #3842
    "shipmill: other writes held {bucket}'s turn for the {seconds} s this call could wait, so this write was not "
    "sent; run it again"
)
RATE_QUERY = "query { rateLimit { limit remaining used resetAt } }"  # the GraphQL probe (S-155-4)
WRITE_SPREAD = (0.0, 5.0)  # seconds after a reset a waiting write wakes, at random
READ_SPREAD = (5.0, 15.0)  # a waiting read's, so writes waiting go first
TURN_WAIT = dt.timedelta(minutes=5)  # a write waits this long for the bucket's turn, then runs without it
TURN_POLL = 0.25  # seconds between tries for the turn
REFUSED_EXIT = 75  # EX_TEMPFAIL: the bucket is at the call's reserve beyond WAIT_MAX
TIMED_OUT = 124  # a run of gh killed by its timeout, as timeout(1) exits
SHIMS = "budget-bin"  # in a gate's state folder: the tick's gh shim, one folder per bucket
BUDGET_ENV = "SHIPMILL_GH_BUDGET"  # set in gh's environment: a nested call runs gh as given
PRIORITY_ENV = "SHIPMILL_GH_PRIORITY"  # lowers a read's priority, never raises it
RATE_LIMIT = ("api", "rate_limit")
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
            raise ShipmillError(f"{PRIORITY_ENV} must be one of {choices}, got {given!r}") from None
        return max(self, other, key=ORDER.index)


ORDER = (Priority.WRITE, Priority.SESSION, Priority.TICK, Priority.REPORT)
RESERVES = {Priority.WRITE: 0.0, Priority.SESSION: 0.05, Priority.TICK: 0.10, Priority.REPORT: 0.20}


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
    """S-114-2: a bucket's ledger record, a Budget for each of RESOURCES it knows: both once
    probed, one when an answer's headers seeded it (S-155-11)"""

    bucket: Bucket
    budgets: Mapping[str, Budget]

    def __post_init__(self) -> None:
        if not self.budgets or not set(self.budgets) <= set(RESOURCES):
            raise ValueError(f"a ledger record holds {' or '.join(RESOURCES)}, or both")

    def with_budget(self, resource: str, budget: Budget) -> Record:
        """This record with resource's budget replaced"""
        return Record(self.bucket, {**self.budgets, resource: budget})

    def stale(self, now: dt.datetime) -> bool:
        """Read longer than STALE ago, or read at a time still ahead (a clock set back, or a
        record shipmill didn't write), which no probe would otherwise correct"""
        return any(now - b.read_at > STALE or b.read_at > now for b in self.budgets.values())

    def room(self) -> bool:
        """Every resource has some remaining"""
        return all(b.remaining > 0 for b in self.budgets.values())

    def refusal(self, resources: Sequence[str], priority: Priority, now: dt.datetime) -> BudgetHold | None:
        """S-114-4: the resource of resources at priority's reserve whose reset is latest, None when none is"""
        known = [r for r in resources if r in self.budgets]
        held = [(self.budgets[r].reset, r) for r in known if self.budgets[r].at_reserve(priority, now)]
        if not held:
            return None
        reset, resource = max(held)
        return BudgetHold(self.bucket, resource, priority, reset)

    def record(self) -> dict[str, object]:
        return {
            "bucket": self.bucket.name,
            **{name: self.budgets[name].record() for name in RESOURCES if name in self.budgets},
        }


@dataclass(frozen=True, slots=True)
class BudgetHold:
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


@dataclass(frozen=True, slots=True)
class BudgetRecord:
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
            if not isinstance(data, dict) or "bucket" not in data or not set(data) - {"bucket"} <= set(RESOURCES):
                raise ValueError(f"expected bucket and {' or '.join(RESOURCES)}")
            if data["bucket"] != bucket.name:
                raise ValueError(f"bucket must be {bucket}, got {data['bucket']!r}")
            return Record(bucket, {name: Budget.of(data[name], name) for name in RESOURCES if name in data})
        except (ValueError, json.JSONDecodeError) as exc:
            raise ShipmillError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}") from None

    def save(self, record: Record) -> None:
        """Written to a temporary file of this call's own and moved into place, so concurrent
        writers never leave half a file"""
        path = self.path(record.bucket)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            _put(path, json.dumps(record.record(), indent=2, sort_keys=True) + "\n")
        except OSError as exc:  # a full disk or an unwritable folder must not stop gh, a write least of all
            _unusable(path, exc)

    def refresh(
        self, bucket: Bucket, probe: Probe, now: dt.datetime, graphql: GraphqlProbe | None = None
    ) -> Record | None:
        """S-114-2, S-155-11: the bucket read again and saved: `core` from probe (`gh api
        rate_limit`), `graphql` from GraphQL's own rateLimit, never from REST's `graphql`, which
        lagged GitHub on 2026-12-13; a resource neither read keeps what the record held. None,
        and nothing saved, when neither probe read anything"""
        text = probe()
        rest = None if text is None else reading_of(text, bucket, now)
        found = self.load(bucket)
        if rest is not None:
            found = (
                Record(bucket, {"core": rest.budgets["core"]})
                if found is None
                else found.with_budget("core", rest.budgets["core"])
            )
        probed = None if graphql is None else graphql()
        if probed is not None:
            found = Record(bucket, {"graphql": probed}) if found is None else found.with_budget("graphql", probed)
        if rest is None and probed is None:
            return None
        assert found is not None
        self.save(found)
        return found

    def note(self, bucket: Bucket, headers: Mapping[str, str], now: dt.datetime) -> None:
        """S-155-11: the resource an answer's X-RateLimit-* headers name, saved in the bucket's
        record at no cost; a missing record is seeded by them. Headers short of a resource,
        remaining, limit, and reset, or naming a resource the budget doesn't keep, save nothing"""
        resource = headers.get("x-ratelimit-resource", "").strip()
        values = [headers.get(f"x-ratelimit-{name}", "").strip() for name in ("remaining", "limit", "reset")]
        if resource not in RESOURCES or not all(value.isdigit() for value in values):
            return
        remaining, limit, reset = (int(value) for value in values)
        budget = Budget(remaining, limit, dt.datetime.fromtimestamp(reset, tz=dt.UTC), now)
        found = self.load(bucket)
        self.save(Record(bucket, {resource: budget}) if found is None else found.with_budget(resource, budget))

    def spent(self, bucket: Bucket, resource: str, reset: dt.datetime, now: dt.datetime) -> None:
        """S-155-6: resource recorded spent until reset, so admission refuses the next call on
        the bucket (S-114-5) without running gh"""
        found = self.load(bucket)
        known = None if found is None else found.budgets.get(resource)
        budget = Budget(0, 1 if known is None else known.limit, reset, now)
        self.save(Record(bucket, {resource: budget}) if found is None else found.with_budget(resource, budget))

    @contextmanager
    def write_turn(self, bucket: Bucket, clock: Clock, waits: Waits | None = None) -> Iterator[bool]:
        """S-114-7: the bucket's write lock, an exclusive flock held while the write runs, taken
        at least WRITE_GAP after the last write it records; the lock is the open file's, so a
        killed holder frees it at once. Whether the write may run: always, save in a `shipmill gh`
        call (waits has an `until`), whose write isn't sent when its turn and the gap don't come in
        what is left of its waits, which take in the wait for them (#3842)"""
        ends = None if waits is None or waits.until is None else waits.left
        path = self.lock_path(bucket)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            opened = path.open("a+", encoding="utf-8")
        except OSError as exc:  # the write runs without its turn rather than not at all
            _unusable(path, exc)
            yield True
            return
        with opened as handle:
            asked = clock.now()
            taken = _take_turn(handle, clock, TURN_WAIT if ends is None else dt.timedelta(seconds=ends))
            waited = (clock.now() - asked).total_seconds()
            if ends is not None and waits is not None and (waited >= TURN_POLL or not taken):  # not a free turn's
                waits.waited(waited, Why.TURN)
            if not taken:
                if ends is None:  # a hung holder stalls no write on the host past TURN_WAIT
                    said = f"shipmill: {path} was held past {TURN_WAIT}; this write runs without its turn"
                    print(said, file=sys.stderr)
                yield ends is None
                return
            handle.seek(0)
            last = handle.read().strip()
            if last:
                try:
                    gap = (_moment(last, "the last write") + WRITE_GAP - clock.now()).total_seconds()
                except ValueError as exc:
                    raise ShipmillError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}") from None
                if gap > 0:  # at most WRITE_GAP: a last write recorded ahead of the clock holds no longer
                    gap = min(gap, WRITE_GAP.total_seconds())
                    if ends is None or waits is None:
                        clock.sleep(gap)
                    elif waits.fits(gap):
                        waits.take(gap, Why.TURN)
                    else:
                        yield False
                        return
            try:
                yield True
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


def _take_turn(handle: TextIO, clock: Clock, within: dt.timedelta) -> bool:
    """The exclusive flock on handle, tried until within passes; whether it was taken"""
    deadline = clock.now() + within
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            left = (deadline - clock.now()).total_seconds()
            if left <= 0:
                return False
            clock.sleep(min(TURN_POLL, left))


Probe = Callable[[], str | None]  # `gh api rate_limit`'s stdout with the call's environment, None when it failed
GraphqlProbe = Callable[[], Budget | None]  # GraphQL's own rateLimit, None when it read nothing (S-155-4)


@dataclass(frozen=True, slots=True)
class Ran:
    """One run of gh: its exit code, and what the runner saw of it: its stderr, its stdout when
    it kept it, and GitHub's status and headers when the run carried --include"""

    code: int
    stderr: str | None = None
    stdout: str | None = None
    status: int | None = None
    headers: Mapping[str, str] = field(default_factory=dict)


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
    if args and args[0] == "api":
        return ("graphql",) if api_endpoint(args[1:]) == "graphql" else ("core",)
    return RESOURCES


def priority_of(args: Sequence[str], read: Priority, environ: Mapping[str, str]) -> Priority:
    """S-114-3: write for a write, by `shipmill gh`'s read list; else the read's priority as
    PRIORITY_ENV lowers it"""
    return read.lowered(environ) if is_read(args) else Priority.WRITE


class Failure(StrEnum):
    """S-155, Failures: how a run of gh failed"""

    PRIMARY = "primary"  # GitHub's hourly limit refused it
    SECONDARY = "secondary"  # GitHub's per-minute limit refused it
    AMBIGUOUS = "ambiguous"  # a timeout, a cut connection, a 5xx: it may have gone through
    OTHER = "other"  # refused auth, a client 4xx, a disk: runs once


def failure_of(ran: Ran) -> Failure:
    """S-155: a failed run's failure, from its stderr, its status and headers, and a GraphQL
    answer's error type"""
    script = gh_call
    stderr = ran.stderr or ""
    limited = ran.status in script.GH_LIMIT_STATUS
    if SECONDARY.search(stderr) or (limited and "retry-after" in ran.headers):
        return Failure.SECONDARY
    spent = limited and ran.headers.get("x-ratelimit-remaining", "").strip() == "0"
    if PRIMARY.search(stderr) or spent or RATE_LIMITED.search(ran.stdout or ""):
        return Failure.PRIMARY
    if ran.status is not None and 500 <= ran.status < 600:
        return Failure.AMBIGUOUS
    if script.GH_CLIENT_ERROR.search(stderr) or (ran.status is not None and 400 <= ran.status < 500):
        return Failure.OTHER
    return Failure.AMBIGUOUS if script.GH_TRANSIENT.search(stderr) else Failure.OTHER


@dataclass(slots=True)
class Waits:
    """A call's waits, in order; a session call's in all at most `cap` seconds (S-155-6), and
    one inside a `shipmill gh` call's none past `until`, the end that call set for all of its
    gh calls together (#3842)"""

    clock: Clock
    cap: float | None
    taken: list[Wait] = field(default_factory=list)
    until: dt.datetime | None = None

    @classmethod
    def of(cls, read: Priority, environ: Mapping[str, str], clock: Clock) -> Waits:
        """The waits of a call whose priority before the write override is read, as environ lowers it"""
        if read.lowered(environ) is not Priority.SESSION:
            return cls(clock, None)
        return cls(clock, SESSION_WAIT.total_seconds(), until=gh_call.wait_until(environ))

    @property
    def left(self) -> float | None:
        if self.cap is None:
            return None
        left = self.cap - sum(w.seconds for w in self.taken)
        if self.until is not None:
            left = min(left, (self.until - self.clock.now()).total_seconds())
        return max(left, 0.0)

    def fits(self, seconds: float) -> bool:
        left = self.left
        return left is None or seconds <= left

    def take(self, seconds: float, why: Why) -> None:
        self.clock.sleep(seconds)
        self.taken.append(Wait(seconds, why))

    def waited(self, seconds: float, why: Why) -> None:
        """A wait already over, none when it took no time"""
        if seconds > 0:
            self.taken.append(Wait(seconds, why))


@dataclass(frozen=True, slots=True)
class Outcome:
    """A call's last run, how many runs it took, and how it ended"""

    ran: Ran
    runs: int
    result: Result
    base: Budget | None = None  # the graphql budget the last run spent from, None when it moved (`_base`)


def call_ran(
    ledger: BudgetRecord,
    bucket: Bucket,
    read: Priority,
    argv: Sequence[str],
    environ: Mapping[str, str],
    run: GhRun,
    probe: Probe,
    clock: Clock | None = None,
    *,
    graphql: GraphqlProbe | None = None,
    caller: str | None = None,
    calls: CallLedger | None = None,
    mark: Marked | None = None,
) -> Ran:
    """Spec 114, spec 155: argv (gh and its args) run through bucket's budget, its last run. With
    BUDGET_ENV already set, gh runs as given, once, and writes no ledger line: the enclosing
    call counts it (S-114-3). Before it runs, a stale record is read again; a call at its
    priority's reserve waits out a reset within its bound, else exits REFUSED_EXIT and gh never
    runs (S-114-5). `_attempts` then runs it by its kind (S-155), and a call that failed on a
    limit reads the bucket again. One line goes to the call ledger, whatever the end (S-155-10). A call whose
    priority before the write override is `session` waits SESSION_WAIT in all; probe runs `gh
    api rate_limit` and graphql GraphQL's rateLimit, both with BUDGET_ENV set. mark is argv as a
    marked write (`forge.marked`, S-155-8): argv is its argv, run reads it back by its call pair;
    a marked write given none is a once write"""
    if environ.get(BUDGET_ENV):
        return run(argv, environ)
    clock = clock or Clock()
    started = clock.now()
    priority = priority_of(argv[1:], read, environ)
    waits = Waits.of(read, environ, clock)
    said: list[str] = []
    refused = admit(ledger, bucket, priority, argv[1:], probe, clock, waits=waits, graphql=graphql, said=said)
    if refused is not None:  # its line is printed, and kept in the Ran for a caller that reads its stderr
        outcome = Outcome(Ran(refused, "".join(f"{line}\n" for line in said)), 0, Result.REFUSED)
    else:
        env = {**environ, BUDGET_ENV: bucket.name}
        outcome = _attempts(ledger, bucket, priority, argv, env, run, clock, waits, graphql, probe, mark)
        limited = failure_of(outcome.ran) in (Failure.PRIMARY, Failure.SECONDARY)
        if outcome.ran.code != 0 and outcome.result is not Result.SPENT and limited:
            ledger.refresh(bucket, probe, clock.now(), graphql)
        if outcome.result is Result.UNSURE:
            outcome = replace(outcome, ran=_said(outcome.ran, unsure_line(argv)))
    who = caller or caller_of(environ, sys.argv)
    line = _line(started, clock.now(), bucket, priority, argv, who, outcome, tuple(waits.taken), _kind(argv, mark))
    (calls or CallLedger(ledger.folder / "calls")).append(_costed(line, outcome.ran, outcome.base))
    return outcome.ran


def admit(
    ledger: BudgetRecord,
    bucket: Bucket,
    priority: Priority,
    args: Sequence[str],
    probe: Probe,
    clock: Clock,
    *,
    waits: Waits | None = None,
    graphql: GraphqlProbe | None = None,
    said: list[str] | None = None,
    wait: bool = True,
) -> int | None:
    """S-114-4, S-114-5: None once a call of priority with gh's args may run on bucket, a stale
    record read again first, a reset within the call's bound waited out (WAIT_MAX, or what is
    left of a session call's SESSION_WAIT); REFUSED_EXIT, its line printed, when the reserve
    holds past it, and kept in said when given. A missing record is not read: the call's answer
    seeds it (S-155-11). wait False leaves a reset within the bound to the budget call that runs
    behind this one, which waits it out and puts the wait in its ledger line (#3842)"""
    waits = waits or Waits(clock, None)
    resources = spends(args)
    found = ledger.load(bucket)
    if found is not None and found.stale(clock.now()):
        found = ledger.refresh(bucket, probe, clock.now(), graphql) or found
    while found is not None:
        refused = found.refusal(resources, priority, clock.now())
        if refused is None:
            break
        until_reset = (refused.reset - clock.now()).total_seconds()
        left = waits.left
        bound = WAIT_MAX.total_seconds() if left is None else min(WAIT_MAX.total_seconds(), left)
        if until_reset > bound:
            print(refused.line(), file=sys.stderr)
            if said is not None:
                said.append(refused.line())
            return REFUSED_EXIT
        if not wait:
            return None
        low, high = WRITE_SPREAD if priority is Priority.WRITE else READ_SPREAD
        spread = clock.spread(low, high)
        ahead = max(until_reset, 0.0)
        seconds = ahead + (spread if left is None else min(spread, max(left - ahead, 0.0)))
        waits.take(seconds, Why.RESERVE)
        now = clock.now()
        fresh = ledger.refresh(bucket, probe, now, graphql)
        found = fresh if fresh is not None else (None if refused.reset <= now else found)
    return None


def _attempts(
    ledger: BudgetRecord,
    bucket: Bucket,
    priority: Priority,
    argv: Sequence[str],
    env: Mapping[str, str],
    run: GhRun,
    clock: Clock,
    waits: Waits,
    graphql: GraphqlProbe | None,
    probe: Probe,
    mark: Marked | None = None,
) -> Outcome:
    """S-155, What runs again: gh run at most LIMIT_TRIES times by its kind. A refusal by either
    limit was not performed, so a read, an idempotent write, and a one-request write wait and run
    again; a primary refusal waits for the reset its answer carries (or the probes read), 5 to 15
    s when that is past, and exits REFUSED_EXIT with GH_SPENT, the reset saved, when it is beyond
    the bound; a secondary one waits SECONDARY_WAITS (a report's REPORT_SECONDARY_WAITS). An
    ambiguous failure runs a read once more after GH_PAUSE and an idempotent write after each of
    AMBIGUOUS_WAITS; a marked write (mark) is read back after GH_PAUSE, or after a limit's wait,
    and ends `landed` when its call pair is there, `unsure` when the read fails, and runs once
    more when it isn't (S-155-8); any other write ends `unsure`. A call that read its stdin never
    runs twice, save a marked write, whose stdin is held and fed again. A write whose turn doesn't
    come in time isn't sent (`BudgetRecord.write_turn`, #3842): REFUSED_EXIT with NO_TURN, or
    `unsure` when an earlier run may have gone through"""
    args = argv[1:]
    found = _kind(argv, mark)
    again_on_limit = found in (Kind.READ, Kind.IDEMPOTENT, Kind.MARKED) or one_request(args)
    fed = not reads_stdin(args) or found is Kind.MARKED
    started = clock.now()
    runs = secondary = ambiguous = 0
    ran: Ran | None = None
    while True:
        if priority is Priority.WRITE:
            with ledger.write_turn(bucket, clock, waits) as may_run:
                if not may_run:
                    return _unsent(ran, runs, bucket, waits, maybe=ambiguous > 0)
                before = ledger.load(bucket)
                ran = run(argv, env)
        else:
            before = ledger.load(bucket)
            ran = run(argv, env)
        runs += 1
        base = _base(before, ledger.load(bucket))
        ledger.note(bucket, ran.headers, clock.now())
        if ran.code == 0:
            return Outcome(ran, runs, Result.OK, base)
        if runs > 1 and found is Kind.IDEMPOTENT and _already_done(args, ran, run, env, argv[0]):
            return Outcome(Ran(0, ran.stderr, ran.stdout, ran.status, ran.headers), runs, Result.OK)
        failed = failure_of(ran)
        # a streamed read's output already went out as it came: a transient failure doesn't run it
        # twice (#2490); GitHub's limit refusals do, as S-114-6 runs them
        streamed = ran.stdout is None and found is Kind.READ and failed is Failure.AMBIGUOUS
        if failed is Failure.OTHER or streamed:  # a GraphQL answer with errors spent its points too
            return Outcome(ran, runs, Result.FAILED, base)
        if failed in (Failure.PRIMARY, Failure.SECONDARY) and not again_on_limit:
            return Outcome(ran, runs, Result.UNSURE)
        if not fed or runs >= LIMIT_TRIES:  # runs no more; a write that failed ambiguously may have gone through
            unsure = found.write and failed is Failure.AMBIGUOUS
            return Outcome(ran, runs, Result.UNSURE if unsure else Result.FAILED)
        if failed is Failure.PRIMARY:
            step = _primary_wait(ledger, bucket, priority, ran, spends(args), clock, waits, graphql, probe)
            if isinstance(step, Ran):
                return Outcome(step, runs, Result.SPENT)
            if step is None:
                return Outcome(ran, runs, Result.FAILED)
            seconds, why = step
        elif failed is Failure.SECONDARY:
            table = REPORT_SECONDARY_WAITS if priority is Priority.REPORT else SECONDARY_WAITS
            if secondary >= len(table) or not waits.fits(table[secondary]):
                return Outcome(ran, runs, Result.FAILED)
            seconds, why = float(table[secondary]), Why.SECONDARY
            secondary += 1
            line = f"shipmill: GitHub's secondary limit refused gh on {bucket}; running it again in {int(seconds)} s"
            print(line, file=sys.stderr)
        elif found is Kind.READ:
            if ambiguous >= 1 or not waits.fits(float(gh_call.GH_PAUSE)):
                return Outcome(_rerun_named(ran), runs, Result.FAILED)
            seconds, why = float(gh_call.GH_PAUSE), Why.TRANSIENT
            ambiguous += 1
        elif found is Kind.IDEMPOTENT:
            if ambiguous >= len(AMBIGUOUS_WAITS) or not waits.fits(AMBIGUOUS_WAITS[ambiguous]):
                return Outcome(ran, runs, Result.UNSURE)
            seconds, why = float(AMBIGUOUS_WAITS[ambiguous]), Why.AMBIGUOUS
            ambiguous += 1
        elif found is Kind.MARKED:  # its read back waits GH_PAUSE, as GitHub's lists trail a write
            if ambiguous >= 1 or not waits.fits(float(gh_call.GH_PAUSE)):
                return Outcome(ran, runs, Result.UNSURE)
            seconds, why = float(gh_call.GH_PAUSE), Why.AMBIGUOUS
            ambiguous += 1
        else:
            return Outcome(ran, runs, Result.UNSURE)
        waits.take(seconds, why)
        if mark is not None and found is Kind.MARKED:
            back = _read_back(mark, run, env, argv[0], started)
            if back is None:  # the read back failed: the write may have landed
                return Outcome(ran, runs, Result.UNSURE)
            if back:
                return Outcome(Ran(0, "", back, None, {}), runs, Result.LANDED)


def _unsent(ran: Ran | None, runs: int, bucket: Bucket, waits: Waits, *, maybe: bool) -> Outcome:
    """#3842: the end of a write whose turn didn't come in time; ran is its last run, None before the
    first. maybe is whether an earlier run failed so that it may have gone through: that stays
    `unsure`, since "not sent" would be false of it"""
    if ran is not None and maybe:
        return Outcome(ran, runs, Result.UNSURE)
    held = sum(wait.seconds for wait in waits.taken if wait.why is Why.TURN)
    said = _said(ran or Ran(REFUSED_EXIT), NO_TURN.format(bucket=bucket, seconds=round(held)))
    return Outcome(replace(said, code=REFUSED_EXIT), runs, Result.REFUSED)


def _kind(argv: Sequence[str], mark: Marked | None) -> Kind:
    """argv's kind, a marked write given no mark a once write (S-155-8)"""
    found = kind(argv[1:])
    return Kind.ONCE if found is Kind.MARKED and mark is None else found


def _read_back(mark: Marked, run: GhRun, env: Mapping[str, str], gh: str, started: dt.datetime) -> str | None:
    """S-155-8: what gh would have printed for a marked write its read back finds landed, "" when
    the read back finds no pair of its id, None when the read back fails"""
    read = run([gh, *mark.read_back(started)], env)
    if read.code != 0 or read.stdout is None:
        return None
    try:
        return mark.landed(read.stdout) or ""
    except ValueError:
        return None


def _rerun_named(ran: Ran) -> Ran:
    """A read that failed again after its rerun, its stderr on one line ending GH_RERUN"""
    script = gh_call
    stderr = f"{' '.join((ran.stderr or '').split())}; {script.GH_RERUN}"
    return Ran(ran.code, stderr, ran.stdout, ran.status, ran.headers)


def _refused(
    ran: Ran, resources: Sequence[str], bucket: Bucket, now: dt.datetime, graphql: GraphqlProbe | None, probe: Probe
) -> tuple[str, dt.datetime] | None:
    """S-155-4: the resource a primary refusal spent and its reset, from the answer's own headers
    (Retry-After, or X-RateLimit-Reset once X-RateLimit-Remaining is 0, for its
    X-RateLimit-Resource), else from the probes: GraphQL's rateLimit for graphql, `gh api
    rate_limit`'s core for core, graphql asked first for a call that may spend either (gh's lists
    and views read through it). A probe that shows room reads as a reset already past; None when
    nothing says"""
    script = gh_call
    headers = ran.headers
    stamp = now.timestamp()
    named = headers.get("x-ratelimit-resource", "").strip()
    resource = named if named in RESOURCES else (resources[0] if len(resources) == 1 else "graphql")
    if "retry-after" in headers:
        return resource, now + dt.timedelta(seconds=script.seconds_until(headers["retry-after"], stamp, "retry-after"))
    if headers.get("x-ratelimit-remaining", "").strip() == "0" and "x-ratelimit-reset" in headers:
        seconds = script.seconds_until(headers["x-ratelimit-reset"], stamp, "x-ratelimit-reset")
        return resource, now + dt.timedelta(seconds=seconds)
    read: dict[str, Budget | None] = {}
    for name in resources:
        if name == "graphql":
            read[name] = None if graphql is None else graphql()
        else:
            text = probe()
            record = None if text is None else reading_of(text, bucket, now)
            read[name] = None if record is None else record.budgets["core"]
        found = read[name]
        if found is not None and found.remaining <= 0:
            return name, found.reset
    if any(found is not None for found in read.values()):
        return resource, now  # room shows: GitHub's counters disagree for some seconds
    return None


def _primary_wait(
    ledger: BudgetRecord,
    bucket: Bucket,
    priority: Priority,
    ran: Ran,
    resources: Sequence[str],
    clock: Clock,
    waits: Waits,
    graphql: GraphqlProbe | None,
    probe: Probe,
) -> tuple[float, Why] | Ran | None:
    """S-155-4 to S-155-6: the wait before a primary refusal's rerun, and why; a Ran ending
    GH_SPENT, the reset saved in the record, when the reset is beyond the call's bound; None when
    no reset can be read or the wait doesn't fit what is left of a session call's"""
    now = clock.now()
    refused = _refused(ran, resources, bucket, now, graphql, probe)
    if refused is None:
        return None
    resource, reset = refused
    if reset <= now:
        seconds = clock.spread(*PAST_RESET_SPREAD)
        return (seconds, Why.PAST_RESET) if waits.fits(seconds) else None
    wait = (reset - now).total_seconds()
    left = waits.left
    if wait > WAIT_MAX.total_seconds() or (left is not None and wait > left):
        ledger.spent(bucket, resource, reset, now)
        line = GH_SPENT.format(resource=resource, bucket=bucket, until=reset.isoformat(timespec="seconds"))
        said = _said(ran, line)
        return Ran(REFUSED_EXIT, said.stderr, said.stdout, said.status, said.headers)
    low, high = WRITE_SPREAD if priority is Priority.WRITE else READ_SPREAD
    spread = clock.spread(low, high)
    return wait + (spread if left is None else min(spread, left - wait)), Why.PRIMARY


def _already_done(args: Sequence[str], ran: Ran, run: GhRun, env: Mapping[str, str], gh: str) -> bool:
    """S-155-7: whether an idempotent write's rerun failed only because its first run went
    through: a DELETE answered 404, or a PUT of a pull request's merge answered 405 or 422 for a
    pull request read merged at the head its `sha` field pinned"""
    if list(args[:1]) != ["api"]:
        return False
    method, fields, _ = api_flags(args[1:])
    verb = (method or "").upper()
    status = ran.status if ran.status is not None else status_named(ran.stderr or "")
    if verb == "DELETE":
        return status == 404
    merge = MERGE.fullmatch(api_endpoint(args[1:]))
    if verb != "PUT" or merge is None or status not in (405, 422):
        return False
    pinned = [value.partition("=")[2] for value in fields if value.partition("=")[0] == "sha"]
    if not pinned:
        return False
    read = run([gh, "api", f"repos/{merge.group(1)}/pulls/{merge.group(2)}"], env)
    if read.code != 0 or not read.stdout:
        return False
    try:
        pull = json.loads(read.stdout)
    except json.JSONDecodeError:
        return False
    head = pull.get("head") if isinstance(pull, dict) else None
    return bool(pull.get("merged")) and isinstance(head, dict) and head.get("sha") == pinned[-1]


def _line(
    started: dt.datetime,
    ended: dt.datetime,
    bucket: Bucket,
    priority: Priority,
    argv: Sequence[str],
    caller: str,
    outcome: Outcome,
    waits: tuple[Wait, ...],
    found: Kind | None = None,
) -> CallLine:
    """S-155-10: the call's ledger line, its cost filled in by `_costed`; found is the kind the
    call ran as, argv's own when not given"""
    args = argv[1:]
    resources = spends(args)
    ran = outcome.ran
    reset = ran.headers.get("x-ratelimit-reset", "").strip()
    remaining = ran.headers.get("x-ratelimit-remaining", "").strip()
    return CallLine(
        at=started,
        ms=max(int((ended - started).total_seconds() * 1000), 0),
        bucket=bucket.name,
        priority=priority.value,
        resource=resources[0] if len(resources) == 1 else "both",
        kind=(found or kind(args)).value,
        command=command_words(args),
        caller=caller,
        result=outcome.result,
        exit=ran.code,
        runs=outcome.runs,
        remaining=int(remaining) if remaining.isdigit() else None,
        reset=dt.datetime.fromtimestamp(int(reset), tz=dt.UTC) if reset.isdigit() else None,
        waits=waits,
    )


def _base(before: Record | None, after: Record | None) -> Budget | None:
    """#3347: the graphql budget recorded just before a run of gh, None when another call recorded
    a newer one by the time gh answered: the drop would then hold points that call is charged too"""
    known = None if before is None else before.budgets.get("graphql")
    return known if after is not None and after.budgets.get("graphql") == known else None


def _costed(line: CallLine, ran: Ran, known: Budget | None) -> CallLine:
    """S-155-10: a GraphQL call's points, from its answer's rateLimit.cost, else the drop in
    X-RateLimit-Remaining from known, the budget it spent from (`_base`), in the same window, and
    none without one: no cost is better than another call's (#3347); a REST call's one request
    when it made one page"""
    if line.resource == "core":
        single = line.command.startswith("gh api") and line.result is Result.OK
        return replace(line, cost=1 if single else None)
    cost = _rate_cost(ran.stdout)
    if cost is not None:
        return replace(line, cost=cost, cost_from=CostFrom.RATE_LIMIT)
    if (
        known is not None
        and line.remaining is not None
        and line.reset == known.reset
        and known.remaining >= line.remaining
    ):
        return replace(line, cost=known.remaining - line.remaining, cost_from=CostFrom.REMAINING)
    return line


def _rate_cost(stdout: str | None) -> int | None:
    """A GraphQL answer's `data.rateLimit.cost`, None when it holds none"""
    if not stdout or '"rateLimit"' not in stdout:
        return None
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    rate = (
        data.get("data", {}).get("rateLimit") if isinstance(data, dict) and isinstance(data.get("data"), dict) else None
    )
    cost = rate.get("cost") if isinstance(rate, dict) else None
    return cost if isinstance(cost, int) and not isinstance(cost, bool) and cost >= 0 else None


def note_admission(
    ledger: BudgetRecord,
    bucket: Bucket,
    priority: Priority,
    argv: Sequence[str],
    environ: Mapping[str, str],
    started: dt.datetime,
    waits: Waits,
    code: int,
    *,
    refused: bool,
) -> None:
    """#3842: the ledger line of a call `shipmill gh` admitted itself, with no budget call behind it to
    write one: its waits, and code, the refusal's or gh's own"""
    result = Result.REFUSED if refused else Result.OK if code == 0 else Result.FAILED
    outcome = Outcome(Ran(code), 0 if refused else 1, result)
    who = caller_of(environ, sys.argv)
    line = _line(started, waits.clock.now(), bucket, priority, argv, who, outcome, tuple(waits.taken))
    CallLedger(ledger.folder / "calls").append(line)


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
    terminal: Callable[[], bool] | None = None,
) -> Ran:
    """One run of gh for the session's gh helper and a tick's shim (#2670, spec 155): a read
    `gh_kind.retried` takes runs captured, with --include on a single-page `gh api` call so its
    answer's status and headers reach `_attempts`, which owns every rerun and wait (S-155-14);
    `main` writes the last run's output once the call is done. Any other command runs as
    `run_relayed` runs it, from a terminal (`gh_kind.on_terminal`) a read too"""
    if not (terminal or on_terminal)() and retried(argv):
        return spawn(argv, env, stdin=None)
    return run_relayed(argv, env)


def includes(argv: Sequence[str]) -> bool:
    """S-155-4: whether a run of gh carries --include: a single-page `gh api` call, GraphQL
    queries and mutations included, never --paginate or a flag that already shapes what gh prints"""
    script = gh_call
    words = list(argv)
    if len(words) < 3 or not script.is_gh(words[0]) or words[1] != "api":
        return False
    return not any(word == flag or word.startswith(f"{flag}=") for word in words for flag in script.GH_NO_INCLUDE)


def spawn(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    stdin: bytes | None,
    cwd: Path | None = None,
    timeout: float | None = None,
) -> Ran:
    """gh run once, its output kept byte for byte (what isn't UTF-8 held as surrogates and
    written back as it came), with --include where `includes` says, its status and headers taken
    off stdout; stdin fed when given, else none. A run killed by its timeout reads as GitHub's
    timeout, an ambiguous failure (S-155)"""
    words = list(argv)
    ran = _included(words) if includes(words) else words
    try:
        done = subprocess.run(
            ran,
            env=dict(env),
            cwd=cwd,
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return Ran(TIMED_OUT, f"gh timed out after {timeout} s\n", "")
    out = done.stdout.decode("utf-8", errors="surrogateescape")
    err = done.stderr.decode("utf-8", errors="surrogateescape")
    code = done.returncode if done.returncode >= 0 else 128 - done.returncode
    if ran is words:
        return Ran(code, err, out)
    status, headers, body = gh_call.split_response(out)
    return Ran(code, err, body, status, headers)


def _included(words: list[str]) -> list[str]:
    """words with --include: after `api` on a single-page REST read, as gh_call.py has run it
    since S-011-21; last on a GraphQL call or a write, so the words before it stay as they were"""
    if gh_call.includes(words):
        return [words[0], "api", "--include", *words[2:]]
    return [*words, "--include"]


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


def _said(ran: Ran, line: str) -> Ran:
    """line said for ran: on stderr now when the run streamed its own (`run_relayed`, stdout
    None), else at the end of the stderr the caller writes or reads"""
    if ran.stdout is None:
        print(line, file=sys.stderr)
        return ran
    stderr = f"{(ran.stderr or '').rstrip()}\n{line}\n".lstrip()
    return Ran(ran.code, stderr, ran.stdout, ran.status, ran.headers)


def unsure_line(argv: Sequence[str]) -> str:
    """`gh_kind.WRITE_UNSURE` for argv, said by shipmill"""
    words = [word for word in argv[1:3] if not word.startswith("-")]
    return "shipmill: " + WRITE_UNSURE.format(command=" ".join(["gh", *words])).removeprefix("shipmill gh: ")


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


def graphql_probe(gh: str, env: Mapping[str, str], clock: Clock | None = None) -> GraphqlProbe:
    """S-155-4: GraphQL's own rateLimit, asked with `gh api graphql --include` and BUDGET_ENV
    set. A spent installation answers it RATE_LIMITED with no data, so its reset is read from that
    answer's X-RateLimit-Reset (with X-RateLimit-Resource graphql), and from `resetAt` when it
    answers; None when gh is missing, doesn't answer in 60 s, or says neither"""
    clock = clock or Clock()

    def probe() -> Budget | None:
        try:
            proc = subprocess.run(
                [gh, "api", "graphql", "--include", "-f", f"query={RATE_QUERY}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                env={**env, BUDGET_ENV: env.get(BUDGET_ENV) or "probe"},
                check=False,
            )
        except FileNotFoundError, subprocess.TimeoutExpired:
            return None
        try:
            _, headers, body = gh_call.split_response(proc.stdout)
        except ValueError:
            return None
        return rate_budget(body, headers, clock.now())

    return probe


def rate_budget(body: str, headers: Mapping[str, str], now: dt.datetime) -> Budget | None:
    """The graphql Budget a rateLimit answer gives: its data when it answered, else its headers
    when GitHub refused it on the limit; None when it holds neither"""
    try:
        data = json.loads(body) if body.strip() else None
    except json.JSONDecodeError:
        data = None
    rate = (
        data.get("data", {}).get("rateLimit") if isinstance(data, dict) and isinstance(data.get("data"), dict) else None
    )
    if isinstance(rate, dict):
        values = [rate.get("remaining"), rate.get("limit")]
        reset = rate.get("resetAt")
        if all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values) and isinstance(reset, str):
            remaining, limit = (int(v) for v in values if isinstance(v, int))
            return Budget(remaining, limit, dt.datetime.fromisoformat(reset.replace("Z", "+00:00")), now)
    if headers.get("x-ratelimit-resource", "").strip() != "graphql":
        return None
    named = [headers.get(f"x-ratelimit-{name}", "").strip() for name in ("remaining", "limit", "reset")]
    if not all(value.isdigit() for value in named):
        return None
    left, most, stamp = (int(value) for value in named)
    return Budget(left, most, dt.datetime.fromtimestamp(stamp, tz=dt.UTC), now)


def shim_text(python: Path, gh: Path, bucket: Bucket, priority: Priority) -> str:
    """S-114-3: a `gh` that runs the real gh through bucket's budget at priority"""
    command = shlex.join(
        [str(python), "-m", "shipmill.forge.budget", "run", "--bucket", bucket.name, "--priority", priority.value]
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


def host_budget(environ: Mapping[str, str]) -> Path:
    """The host's budget folder, the one its call ledger is in"""
    return host_ledger(environ, Path.home()).folder.parent


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] | None = None,
    folder: StateFolder = host_budget,
) -> int:
    """`python -m shipmill.forge.budget run --bucket B --priority P -- GH ARGS`: gh run through
    the budget by spec 155's policy (`call_ran`, one run at a time by `run_by_policy`), save
    inside another call, which counts it (S-114-3). folder is the host's budget folder for the
    call's environment (F-5)"""
    parser = argparse.ArgumentParser(prog="python -m shipmill.forge.budget", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", allow_abbrev=False, help="run gh through a bucket's budget")
    run.add_argument("--bucket", required=True, type=Bucket)
    run.add_argument("--priority", required=True, type=Priority, choices=ORDER)  # write: D-238's renewal reads
    run.add_argument("gh", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    gh = list(args.gh[1:] if args.gh[:1] == ["--"] else args.gh)
    if not gh:
        parser.error("name gh and its arguments after --")
    env = os.environ if environ is None else environ
    try:
        ledger = BudgetRecord(folder(env))

        def ruled(words: Sequence[str], given: Mapping[str, str]) -> Ran:
            return run_by_policy(words, given, terminal=terminal)

        runner: GhRun = run_relayed if env.get(BUDGET_ENV) else ruled
        clock = Clock(sleep=pause)
        ran = call_ran(
            ledger,
            args.bucket,
            args.priority,
            gh,
            env,
            runner,
            gh_probe(gh[0], env),
            clock,
            graphql=graphql_probe(gh[0], env, clock),
        )
        if ran.stdout is not None:  # a captured run: its output written once the call is done
            _emit(sys.stdout, ran.stdout)
            _emit(sys.stderr, ran.stderr or "")
        return ran.code
    except ShipmillError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
