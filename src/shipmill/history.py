"""Spec 113: a gate's history. Each real tick appends its record to `ticks.jsonl` in the gate's
state folder, tick.json's record plus its end, the session it launched, and its findings as
fields; each session the gate launched has its end appended to `sessions.jsonl` once no
session runs, read from its log's last `result` event. Both keep RETENTION of records, and a
session log not written for RETENTION is deleted, save the ones gate.json or handed.json name
(D-122). `shipmill history` reads the two journals, one line per tick.

#2484: a tick's line also says why its change check ran (its precheck's why), whether it swept,
the seconds of each phase that ran (PhaseClock), and its prune and catch-up; a LAUNCH tick's
line keeps when each session it started began (starts), so a session's seconds are its own run,
and a session's line says how it ended as the gate reads it (end) and its result's is_error.
Lines written before #2484, without these, read as before.

Spec 136: a LAUNCH tick's line also keeps waits, when each subject it handed (or each item it
handed without subjects) became ready, which read gave that time, and the whole seconds from
then to its session's start. A line without waits reads as one with none. `shipmill history
--waits` reports them per gate, with the sessions running at once over the same window, and
`--until` ends the window of every form.

Spec 138: a session's line also keeps summary, the first line of its last result's text, and
touched, the numbers of the gate repo's items its `shipmill gh` writes named; a line without
both reads as both null. `shipmill history` ends a session with its summary and the touched
numbers its LAUNCH didn't hand, and a LAUNCH tick that started several sessions prints one line
per session, each with its own end. `shipmill history --follow` prints the history, then each
tick and session end appended to the journals, each once, until SIGINT or SIGTERM; history and
--waits print every time in UTC, and only the chart keeps the host's local zone."""

import datetime as dt
import enum
import json
import os
import re
import signal
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from types import FrameType

from shipmill.errors import ReleaseError
from shipmill.findings import ISSUES, Finding
from shipmill.github_budget import HOST, Bucket
from shipmill.item_list import Listed
from shipmill.walk import End, Pull
from shipmill.worktrees import Unpushed

TICKS = "ticks.jsonl"  # one line per real tick (S-113-1)
SESSIONS_JOURNAL = "sessions.jsonl"  # one line per ended session (S-113-3)
PAUSES = "pauses.jsonl"  # the host's pauses, a start and a lift line each, in the host folder (S-115-9)
PAUSE_KEYS = ("at", "event", "cause", "bucket", "reason")
PAUSE_EVENTS = ("start", "lift")
# spec 095's, then a preflight's (#2492, D-167), then a session end's (#2493)
PAUSE_CAUSES = ("github_limit", "disk", "hooks_failed", "claude_auth", "github_auth", "network", "claude_refused")
BUCKETED = ("github_limit", "github_auth", "network")  # the causes whose pause names its bucket
APP_BUCKET = re.compile(r"app-[1-9]\d*-(.+)")  # an App bucket's owner (S-114-1)
RETENTION = dt.timedelta(days=30)  # how long the journals keep a record and a session log stays (S-113-5)
TICK_REQUIRED = ("at", "ended", "action", "reason")
SESSION_KEYS = ("session", "item", "launched", "ended", "seconds", "subtype", "cost_usd")
SESSION_LATER = ("end", "is_error")  # #2484: both on a line written since, neither on one before
SESSION_DID = ("summary", "touched")  # spec 138: both on a line written since, neither on one before
UNPUSHED = "unpushed"  # S-157-4: on a limit end's line alone
SUMMARY_CUT = 200  # the characters a summary keeps, its last `…` when cut (S-138-2)
SUMMARY_MARKER = re.compile(r"(?:#+|[>*-]) ")  # one leading markdown marker, dropped
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
STOPPED = "stopped"  # #2484: a session a STALLED tick stopped, whatever its log says
STALLED = "STALLED"  # the decision of a tick that stopped its session as stalled (spec 048)
SESSION_ENDS = frozenset({*(e.value for e in End), STOPPED})
STARTS = "starts"  # #2484: a LAUNCH tick's line, when each session it started began
PHASES = (  # #2484: a tick's phases, in the order a tick runs them
    "token",
    "precheck",
    "change_check",
    *(f"tier{n}" for n in range(1, 8)),
    "sweep",
    "preflights",
    "verify",
    "claims",
    "session_start",
    "prune",
    "catch_up",
)
WAITS = "waits"  # spec 136: a LAUNCH tick's line, when each subject it handed became ready
WAIT_KEYS = frozenset({"session", "subject", "ready", "from", "seconds"})
STATES = "states"  # S-129-1: a tier 6 walk's line, the open issues each triage state held
NUMBER = re.compile(r"#([1-9]\d*)")
ONLY_NUMBERS = re.compile(r"#[1-9]\d*(?: #[1-9]\d*)*")  # a detail that is only `#N` tokens, as PRS_OPEN's (#1972)
SINCE_SPAN = re.compile(r"([1-9]\d*)([hd])")


def noted(work: Iterable[Finding]) -> list[dict[str, object]]:
    """A tick's findings as the journal keeps them: each row's kind (its state, and for an
    ISSUES row its triage state) and the numbers it names: its subject's, an ISSUES row's
    detail's, whose triage states list numbers (`NEW #12 #14`), and another row's detail's when
    it is only `#N` tokens, as PRS_OPEN's is (#1972). Never the detail's text, which anyone who
    edits an issue controls"""
    return [{"kind": f.kind, "numbers": numbers(f)} for f in work]


def numbers(row: Finding) -> list[int]:
    listed = row.state == ISSUES or ONLY_NUMBERS.fullmatch(row.detail) is not None
    named = f"{row.subject} {row.detail}" if listed else row.subject
    return [int(n) for n in NUMBER.findall(named)]


@dataclass(frozen=True, slots=True)
class Phases:
    """#2484: the seconds of each phase a tick ran, in PHASES order; a phase that didn't run is
    left out"""

    seconds: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        names = [name for name, _ in self.seconds]
        if any(name not in PHASES for name in names) or len(set(names)) != len(names):
            raise ValueError(f"phases must name each of {', '.join(PHASES)} at most once")
        if any(isinstance(s, bool) or not isinstance(s, int | float) or s < 0 for _, s in self.seconds):
            raise ValueError("a phase's seconds must be a number, 0 or more")

    def record(self) -> dict[str, float]:
        return {name: round(seconds, 2) for name, seconds in self.seconds}

    @classmethod
    def of(cls, value: object) -> Phases:
        """tick.json's phases, as record writes it"""
        if not isinstance(value, dict):
            raise ValueError("phases must be an object of seconds by phase")
        return cls(tuple((str(name), seconds) for name, seconds in value.items()))


class PhaseClock:
    """#2484: times a tick's phases on timer, a monotonic clock in seconds (time.monotonic, or
    a test's), adding up a phase that runs more than once"""

    def __init__(self, timer: Callable[[], float] = time.monotonic) -> None:
        self._timer = timer
        self._seconds: dict[str, float] = {}

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        if name not in PHASES:
            raise ValueError(f"no phase {name!r}")
        start = self._timer()
        try:
            yield
        finally:
            self._seconds[name] = self._seconds.get(name, 0.0) + max(0.0, self._timer() - start)

    def drop(self, name: str) -> None:
        """A phase timed only to find it had nothing to do, such as a prune not due, didn't run"""
        self._seconds.pop(name, None)

    def phases(self) -> Phases:
        return Phases(tuple((name, self._seconds[name]) for name in PHASES if name in self._seconds))


def launched_numbers(record: Mapping[str, object]) -> list[int]:
    """The numbers a tick's journalled findings name, each once in their order; none for a line
    without findings. A findings field of another shape fails, so a line is never guessed"""
    findings = record.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    found: list[int] = []
    for f in findings:
        listed = f.get("numbers") if isinstance(f, dict) else None
        if not isinstance(listed, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in listed):
            raise ValueError("each finding must hold a list of whole numbers")
        found.extend(n for n in listed if n not in found)
    return found


def append(path: Path, record: Mapping[str, object]) -> None:
    """One JSON object on its own line, appended: a reader never sees a rewritten file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")


def moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be an ISO time")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")
    return found


def _lines(path: Path, complete: bool = False) -> Iterator[tuple[int, dict[str, object]]]:
    """Each line's object, numbered from 1; a line that isn't a JSON object fails, naming it. With
    complete, as --follow reads a journal a tick may be appending to, a last line with no newline
    yet is left for the next read (S-138-7)"""
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if complete and not line.endswith("\n"):
                return
            if not line.strip():
                continue
            try:
                found = json.loads(line)
            except json.JSONDecodeError as exc:
                raise _malformed(path, number, str(exc)) from None
            if not isinstance(found, dict):
                raise _malformed(path, number, "not a JSON object")
            yield number, found


def _malformed(path: Path, number: int, why: str) -> ReleaseError:
    return ReleaseError(f"{path} line {number} is malformed ({why}); delete it to start over", f"rm {path}")


@dataclass(frozen=True, slots=True)
class Launched:
    """One session a LAUNCH tick started: its id, the item it was handed, and the tick's start;
    start, when the session's own process began, None on a line written before #2484"""

    session: str
    item: str | None
    at: dt.datetime
    start: dt.datetime | None = None


class WaitFrom(enum.StrEnum):
    """Spec 136: which of the tick's reads gave a subject's ready time: its updatedAt, its closed
    blockers' newest closedAt, the last write of the log of the session its replaced hand went
    to, the time that hand fell due by the clock, or, with none of them, when the gate first saw
    the move its change check read"""

    UPDATED = "updated"
    BLOCKER = "blocker"
    SESSION_END = "session_end"
    DUE = "due"
    SEEN = "seen"


def _aware(at: dt.datetime, what: str) -> None:
    if at.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")


@dataclass(frozen=True, slots=True)
class Ready:
    """Spec 136: when a subject a session was handed became ready (subject None: an item handed
    without subjects), and which read gave that time"""

    session: str
    subject: int | None
    at: dt.datetime
    source: WaitFrom

    def __post_init__(self) -> None:
        if not self.session:
            raise ValueError("a ready time names its session")
        if self.subject is not None and (isinstance(self.subject, bool) or self.subject < 1):
            raise ValueError(f"a subject is an issue or pull request number, got {self.subject!r}")
        _aware(self.at, "a ready time")

    def wait(self, start: dt.datetime) -> Wait:
        """S-136-6: the wait to start, the session's start, in whole seconds; a ready time after
        it reads as the start, so no wait is negative"""
        _aware(start, "a session's start")
        ready = min(self.at, start)
        return Wait(self.session, self.subject, ready, self.source, (start - ready) // dt.timedelta(seconds=1))


@dataclass(frozen=True, slots=True)
class Wait:
    """Spec 136: one object of a LAUNCH tick's waits: the session, the subject (None: an item
    without subjects), when it became ready, which read gave that, and the whole seconds from
    then to the session's start"""

    session: str
    subject: int | None
    ready: dt.datetime
    source: WaitFrom
    seconds: int

    def __post_init__(self) -> None:
        Ready(self.session, self.subject, self.ready, self.source)  # the same checks
        if isinstance(self.seconds, bool) or not isinstance(self.seconds, int) or self.seconds < 0:
            raise ValueError(f"a wait's seconds must be a whole number, 0 or more, got {self.seconds!r}")

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "subject": self.subject,
            "ready": self.ready.isoformat(),
            "from": self.source.value,
            "seconds": self.seconds,
        }


def latest(session: str, subject: int | None, found: Sequence[tuple[WaitFrom, dt.datetime | None]]) -> Ready | None:
    """The latest of the times found, with the read that gave it, the first named on a tie;
    None when no read gave one"""
    given = [(at, source) for source, at in found if at is not None]
    if not given:
        return None
    at, source = max(given, key=lambda g: g[0])  # max keeps the first of equal times
    return Ready(session, subject, at, source)


def subject_ready(
    session: str,
    number: int,
    pull: Pull | None,
    listed: Listed | None,
    log_end: dt.datetime | None,
    due: dt.datetime | None,
    seen: dt.datetime,
) -> Ready:
    """S-136-2 to S-136-5: a subject's ready time from the tick's reads. A pull request the change
    check read (pull) is ready at the latest of its updatedAt, log_end (the last write of the log
    of the session its replaced hand went to, None without one), and due (when that hand fell
    due by the clock, None when it didn't); an issue the list read gave (listed) at the latest of
    its updatedAt, its closed blockers' newest closedAt, log_end, and due. A subject neither read
    gives a time for is ready at seen, precheck.json's pending as the tick found it, or its at"""
    blocker: dt.datetime | None = None
    if pull is not None:
        updated = pull.updated
    elif listed is not None:
        updated = listed.updated
        blocker = max((b.closed_at for b in listed.blockers if b.closed and b.closed_at is not None), default=None)
    else:
        return Ready(session, number, seen, WaitFrom.SEEN)
    found = latest(
        session,
        number,
        (
            (WaitFrom.UPDATED, updated),
            (WaitFrom.BLOCKER, blocker),
            (WaitFrom.SESSION_END, log_end),
            (WaitFrom.DUE, due),
        ),
    )
    if found is None:  # an updatedAt is always read: never here
        raise ValueError(f"#{number} has no ready time")
    return found


def _waits(data: Mapping[str, object], started: Iterable[str]) -> tuple[Wait, ...]:
    """S-136-7: a line's waits, strictly: a list of objects holding exactly session, subject,
    ready, from, and seconds, each of a session the line started; none without the key"""
    if WAITS not in data:
        return ()
    listed = data[WAITS]
    if not isinstance(listed, list):
        raise ValueError("waits must be a list")
    sessions = set(started)
    found = []
    for entry in listed:
        if not isinstance(entry, dict) or set(entry) != WAIT_KEYS:
            raise ValueError(f"each wait must hold exactly {', '.join(sorted(WAIT_KEYS))}")
        session, subject, source, seconds = entry["session"], entry["subject"], entry["from"], entry["seconds"]
        if not isinstance(session, str) or session not in sessions:
            raise ValueError(f"a wait names session {session!r}, which the line didn't start")
        if subject is not None and (isinstance(subject, bool) or not isinstance(subject, int)):
            raise ValueError("a wait's subject must be a number or null")
        if not isinstance(source, str) or source not in {w.value for w in WaitFrom}:
            raise ValueError(f"a wait's from must be one of {', '.join(WaitFrom)}, got {source!r}")
        found.append(Wait(session, subject, moment(entry["ready"], "a wait's ready"), WaitFrom(source), seconds))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class TickLine:
    """One line of ticks.jsonl as history reads it. launches is the line's launches key (S-116-18),
    each session a LAUNCH tick started above max_sessions 1 with its item, in launch order; None
    for a line without it, written at max_sessions 1 or before the key was (#2340)"""

    at: dt.datetime
    ended: dt.datetime
    action: str
    reason: str
    session: str | None
    item: str | None
    record: Mapping[str, object]
    numbers: tuple[int, ...] = ()  # what its findings name, each once (#1972)
    launches: tuple[Launched, ...] | None = None
    starts: Mapping[str, dt.datetime] | None = None  # #2484: when each session it started began
    why: tuple[str, ...] = ()  # #2484: why its change check ran; (): it ran none, or the line predates the key
    waits: tuple[Wait, ...] = ()  # spec 136: a LAUNCH tick's waits; (): none, or the line predates the key
    states: Mapping[str, int] | None = None  # S-129-1: None: its walk read no tier 6, or the line predates the key

    def started(self) -> tuple[Launched, ...]:
        """Every session the tick launched, each once: its session first, then those its launches
        names besides, each with its own start when the line keeps one; none for a tick that
        launched none"""
        first = () if self.session is None else (Launched(self.session, self.item, self.at),)
        rest = tuple(o for o in self.launches or () if o.session != self.session)
        begun = self.starts or {}
        return tuple(Launched(o.session, o.item, o.at, begun.get(o.session)) for o in first + rest)


def _why(data: Mapping[str, object]) -> tuple[str, ...]:
    """#2484: why a line's change check ran, its precheck's why; none on a tick that ran none,
    ran no pre-check, or was written before the key"""
    pre = data.get("precheck")
    why = pre.get("why", []) if isinstance(pre, dict) else []
    if not isinstance(why, list) or not all(isinstance(w, str) and w for w in why):
        raise ValueError("precheck.why must be a list of reasons")
    return tuple(why)


LAUNCHES = "launches"  # a LAUNCH tick's line above max_sessions 1 (S-116-18)
LAUNCH_KEYS = frozenset({"session", "item"})


def _launches(data: Mapping[str, object], at: dt.datetime) -> tuple[Launched, ...] | None:
    """A line's launches key, strictly: a list of objects holding exactly a non-empty session,
    each named once, and its item, a string or null; None without the key"""
    if LAUNCHES not in data:
        return None
    listed = data[LAUNCHES]
    if not isinstance(listed, list):
        raise ValueError("launches must be a list")
    found: list[Launched] = []
    for entry in listed:
        if not isinstance(entry, dict) or set(entry) != LAUNCH_KEYS:
            raise ValueError("each launch must hold exactly session and item")
        session, item = entry["session"], entry["item"]
        if not isinstance(session, str) or not session:
            raise ValueError("a launch's session must be a non-empty string")
        if item is not None and not isinstance(item, str):
            raise ValueError("a launch's item must be a string or null")
        if any(o.session == session for o in found):
            raise ValueError(f"launches names session {session} twice")
        found.append(Launched(session, item, at))
    return tuple(found)


def _starts(data: Mapping[str, object]) -> dict[str, dt.datetime] | None:
    """A line's starts key, strictly: an object of ISO times by session; None without the key"""
    if STARTS not in data:
        return None
    found = data[STARTS]
    if not isinstance(found, dict) or not all(isinstance(k, str) and k for k in found):
        raise ValueError("starts must be an object of times by session")
    return {k: moment(v, f"starts.{k}") for k, v in found.items()}


def _states(data: Mapping[str, object]) -> dict[str, int] | None:
    """S-129-1: a line's states key, strictly: an object of positive whole counts by state
    name; None without the key, on a line whose walk read no tier 6 or written before it"""
    if STATES not in data:
        return None
    found = data[STATES]
    if not isinstance(found, dict) or not all(isinstance(k, str) and k for k in found):
        raise ValueError("states must be an object of counts by triage state")
    if not all(type(v) is int and v > 0 for v in found.values()):
        raise ValueError("each state's count must be a positive whole number")
    return dict(found)


def load_ticks(path: Path, complete: bool = False) -> list[TickLine]:
    """ticks.jsonl, in the order the ticks wrote it; with complete, its whole lines alone (_lines)"""
    found = []
    for number, data in _lines(path, complete):
        try:
            missing = [k for k in TICK_REQUIRED if k not in data]
            if missing:
                raise ValueError(f"no {missing[0]}")
            session, item = data.get("session"), data.get("item")
            if session is not None and not isinstance(session, str):
                raise ValueError("session must be a string or null")
            if item is not None and not isinstance(item, str):
                raise ValueError("item must be a string or null")
            action, reason = data["action"], data["reason"]
            if not isinstance(action, str) or not isinstance(reason, str):
                raise ValueError("action and reason must be strings")
            at = moment(data["at"], "at")
            line = TickLine(
                at,
                moment(data["ended"], "ended"),
                action,
                reason,
                session,
                item,
                data,
                tuple(launched_numbers(data)),
                _launches(data, at),
                _starts(data),
                _why(data),
            )
            line = replace(line, waits=_waits(data, (o.session for o in line.started())), states=_states(data))
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.append(line)
    return found


@dataclass(frozen=True, slots=True)
class SessionEnd:
    """One line of sessions.jsonl (S-113-3): a session the gate launched, the item it was
    handed, when it was launched and when it ended, how long it ran, and its `result` event's
    subtype (Claude Code's field) and total_cost_usd. ended is None for a session that left no
    log, an interactive one's; seconds, subtype, and cost_usd are None when the log holds no
    result saying so. #2484: on a line written since, launched is the session's own start and
    seconds its own run; end is how the session ended as the gate reads it (walk.End's value,
    or stopped for one a STALLED tick stopped) and is_error its last result's, each None on a
    line written before, for a session with no log, and is_error for a log with no result.
    Spec 138: summary, the first line of its last result's text (summary_of), None with no
    result or no text; touched, the numbers of the gate repo's items its `shipmill gh` writes
    named, ascending, None for a session with no log; both None on a line written before.
    Spec 157: unpushed, for a session the usage limit ended, its worktrees with commits not on
    origin (S-157-4), empty when there are none; None, and no key on the line, for any other end
    and on a line written before"""

    session: str
    item: str | None
    launched: dt.datetime
    ended: dt.datetime | None
    seconds: int | None
    subtype: str | None
    cost_usd: float | None
    end: str | None = None
    is_error: bool | None = None
    summary: str | None = None
    touched: tuple[int, ...] | None = None
    unpushed: tuple[Unpushed, ...] | None = None

    def __post_init__(self) -> None:
        if self.end is not None and self.end not in SESSION_ENDS:
            raise ValueError(f"end must be one of {', '.join(sorted(SESSION_ENDS))}, got {self.end!r}")
        if self.touched is not None and (
            any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.touched)
            or list(self.touched) != sorted(set(self.touched))
        ):
            raise ValueError("touched must be whole numbers, each once, ascending")
        if self.unpushed is not None and self.end != End.LIMIT.value:  # S-157-7
            raise ValueError("unpushed is kept for a limit end alone")

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "item": self.item,
            "launched": self.launched.isoformat(),
            "ended": None if self.ended is None else self.ended.isoformat(),
            "seconds": self.seconds,
            "subtype": self.subtype,
            "cost_usd": self.cost_usd,
            "end": self.end,
            "is_error": self.is_error,
            "summary": self.summary,
            "touched": None if self.touched is None else list(self.touched),
        } | ({} if self.unpushed is None else {UNPUSHED: [u.record() for u in self.unpushed]})

    def how(self) -> str:
        """How it ended: the gate's reading, else, on a line written before #2484, its subtype"""
        return self.end or self.subtype or "no result"

    def line(self) -> str:
        """`ended 10:42 after 28 min, ok, $1.23: Landed #12`, in UTC (S-138-9), with its summary
        when it has one (S-138-5)"""
        if self.ended is None:
            return "its end is unknown: it left no log"
        return f"ended {utc(self.ended)}{self._after()}"

    def followed(self) -> str:
        """S-138-7: its own line as --follow prints it once it is appended, `07:45 session 2de3451e
        ended after 22 min, ok, $15.70: Landed #2522`; one with no log at its launch"""
        who = f"session {self.session[:8]}"
        if self.ended is None:
            return f"{utc(self.launched)} {who} {self.line()}"
        return f"{utc(self.ended)} {who} ended{self._after()}"

    def _after(self) -> str:
        """` after 28 min, ok, $1.23: Landed #12`: its run, how it ended, its cost, its summary, and
        a limit end's unpushed worktrees, `; unpushed: <branch> @ <sha7> (<n> commits)` (S-157-5)"""
        parts = ["" if self.seconds is None else f" after {self.seconds // 60} min", self.how()]
        if self.cost_usd is not None:
            parts.append(f"${self.cost_usd:.2f}")
        said = "" if self.summary is None else f": {self.summary}"
        left = f"; unpushed: {', '.join(u.line() for u in self.unpushed)}" if self.unpushed else ""
        return ", ".join(parts) + said + left


def load_sessions(path: Path, complete: bool = False) -> dict[str, SessionEnd]:
    """sessions.jsonl by session; a session recorded twice keeps its first line. Each pair of
    later keys, SESSION_LATER and SESSION_DID, is on a line whole or not at all, and unpushed on
    a limit end's line alone (S-157-4). With complete, its whole lines alone (_lines)"""
    found: dict[str, SessionEnd] = {}
    pairs = (set(SESSION_LATER), set(SESSION_DID))
    later = set().union(*pairs, {UNPUSHED})
    for number, data in _lines(path, complete):
        try:
            keys = set(data)
            if keys - later != set(SESSION_KEYS) or any(len(pair & keys) == 1 for pair in pairs):
                raise ValueError(
                    f"expected exactly {', '.join(SESSION_KEYS)}, and {' and '.join(SESSION_LATER)},"
                    f" and {' and '.join(SESSION_DID)}"
                )
            end = _session(data)
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.setdefault(end.session, end)
    return found


def _session(data: Mapping[str, object]) -> SessionEnd:
    session, item, subtype = data["session"], data["item"], data["subtype"]
    seconds, cost = data["seconds"], data["cost_usd"]
    if not isinstance(session, str) or not session:
        raise ValueError("session must be a non-empty string")
    if item is not None and not isinstance(item, str):
        raise ValueError("item must be a string or null")
    if subtype is not None and not isinstance(subtype, str):
        raise ValueError("subtype must be a string or null")
    if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0):
        raise ValueError("seconds must be a whole number or null")
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0):
        raise ValueError("cost_usd must be a number or null")
    how, is_error = data.get("end"), data.get("is_error")
    if how is not None and not isinstance(how, str):
        raise ValueError("end must be a string or null")
    if is_error is not None and not isinstance(is_error, bool):
        raise ValueError("is_error must be true, false, or null")
    summary, touched = data.get("summary"), data.get("touched")
    if summary is not None and not isinstance(summary, str):
        raise ValueError("summary must be a string or null")
    if touched is not None and not isinstance(touched, list):
        raise ValueError("touched must be a list of numbers or null")
    left = data.get(UNPUSHED)
    if UNPUSHED in data and (how != End.LIMIT.value or not isinstance(left, list)):
        raise ValueError("unpushed must be a list, on a limit end's line alone")
    unpushed = None if not isinstance(left, list) else tuple(Unpushed.of(u) for u in left)
    ended = data["ended"]
    return SessionEnd(
        session,
        item,
        moment(data["launched"], "launched"),
        None if ended is None else moment(ended, "ended"),
        seconds,
        subtype,
        None if cost is None else float(cost),
        how,
        is_error,
        summary,
        None if touched is None else tuple(touched),
        unpushed,
    )


def stopped(ticks: Sequence[TickLine]) -> set[str]:
    """#2484: the sessions a journalled STALLED tick names as the one it waits on, each one the
    gate stopped as stalled"""
    found: set[str] = set()
    for tick in ticks:
        running = tick.record.get("running")
        named = running.get("session") if isinstance(running, dict) else None
        if tick.action == STALLED and isinstance(named, str):
            found.add(named)
    return found


def unended(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd]) -> list[Launched]:
    """Each session a LAUNCH tick started that has no line in sessions.jsonl yet, each once, every
    one a tick's launches names included (#2340)"""
    seen: set[str] = set()
    found = []
    for tick in ticks:
        for launch in tick.started():
            if launch.session in ends or launch.session in seen:
                continue
            seen.add(launch.session)
            found.append(launch)
    return found


def summary_of(text: str) -> str | None:
    """S-138-2: a result's text as the session's summary: its first line with anything but
    whitespace and control characters, its runs of whitespace one space, its control characters
    (U+0000 to U+001F, U+007F to U+009F) removed, one leading markdown marker (a run of `#`, or a
    `>`, `-` or `*`, each followed by a space) dropped, and cut to SUMMARY_CUT characters, `…` the
    last; None for a text with no such line"""
    for raw in text.split("\n"):
        # a tab or other whitespace control is a space; the rest go, and the spaces they leave are one
        shown = re.sub(r"\s+", " ", CONTROL.sub("", re.sub(r"\s", " ", raw))).strip()
        if not shown:
            continue
        marker = SUMMARY_MARKER.match(shown)
        if marker is not None:
            shown = shown[marker.end() :].strip()
        if not shown:
            return None
        return shown if len(shown) <= SUMMARY_CUT else shown[: SUMMARY_CUT - 1] + "…"
    return None


def result_end(
    session: str,
    item: str | None,
    launched: dt.datetime,
    ended: dt.datetime | None,
    events: Sequence[Mapping[str, object]],
    end: str | None = None,
    touched: tuple[int, ...] | None = None,
) -> SessionEnd:
    """A session's end from its log's events: the last `result` event's subtype, is_error and
    total_cost_usd, and its seconds the wall-clock span from launched, the session's own start
    (#2484), to its log's last write (ended); end, how it ended as the gate reads it. A result's
    duration_ms is not read: a multi-turn session writes one result per turn, and the last
    counts its own turn alone (#2116). Spec 138: summary, its result text's first line
    (summary_of), None with no result or no text; touched, as the gate read it from the log. A
    field of another type than Claude Code writes fails, so an end is never guessed"""
    results = [e for e in events if e.get("type") == "result"]
    result = results[-1] if results else {}
    subtype, cost, is_error = result.get("subtype"), result.get("total_cost_usd"), result.get("is_error")
    if subtype is not None and not isinstance(subtype, str):
        raise ValueError(f"a result's subtype must be a string, got {subtype!r}")
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0):
        raise ValueError(f"a result's total_cost_usd must be a number, got {cost!r}")
    if is_error is not None and not isinstance(is_error, bool):
        raise ValueError(f"a result's is_error must be true or false, got {is_error!r}")
    said = result.get("result", "")
    if not isinstance(said, str):
        raise ValueError(f"a result's result must be a string, got {said!r}")
    seconds = None if ended is None else max(0, int((ended - launched).total_seconds()))
    spent = None if cost is None else float(cost)
    return SessionEnd(session, item, launched, ended, seconds, subtype, spent, end, is_error, summary_of(said), touched)


# -- the host's pauses (spec 115) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PauseLine:
    """One line of the host's pauses.jsonl (S-115-9): when, whether the pause started or lifted,
    its cause, a github_limit pause's bucket (a disk pause's None), and why"""

    at: dt.datetime
    event: str
    cause: str
    bucket: Bucket | None
    reason: str

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("at must carry its offset")
        if self.event not in PAUSE_EVENTS:
            raise ValueError(f"event must be start or lift, got {self.event!r}")
        if self.cause not in PAUSE_CAUSES:
            raise ValueError(f"cause must be one of {', '.join(PAUSE_CAUSES)}, got {self.cause!r}")
        if (self.bucket is None) is (self.cause in BUCKETED):
            raise ValueError("a github_limit, github_auth, or network pause names its bucket, and the others none")
        if not self.reason:
            raise ValueError("reason must be a non-empty string")

    def record(self) -> dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "event": self.event,
            "cause": self.cause,
            "bucket": None if self.bucket is None else self.bucket.name,
            "reason": self.reason,
        }

    def holds(self, owner: str | None) -> bool:
        """S-115-10: whether the pause holds a gate whose repo's owner is owner: a disk pause, or
        a github_limit pause of the host bucket or of an App bucket on that owner"""
        if self.bucket is None or self.bucket == HOST:
            return True
        app = APP_BUCKET.fullmatch(self.bucket.name)
        return app is not None and owner is not None and app.group(1) == owner.lower()

    def what(self) -> str:
        """`github_limit on host`, `disk`"""
        return self.cause if self.bucket is None else f"{self.cause} on {self.bucket}"

    def line(self) -> str:
        """`03:25 PAUSE start github_limit on host: ...`, in UTC (S-115-11, S-138-9)"""
        return f"{utc(self.at)} PAUSE {self.event} {self.what()}: {self.reason}"


def load_pauses(path: Path) -> list[PauseLine]:
    """pauses.jsonl, in the order it was written; a line of another shape fails, naming it"""
    found = []
    for number, data in _lines(path):
        try:
            if set(data) != set(PAUSE_KEYS):
                raise ValueError(f"expected exactly {', '.join(PAUSE_KEYS)}")
            event, cause, bucket, reason = data["event"], data["cause"], data["bucket"], data["reason"]
            if not isinstance(event, str) or not isinstance(cause, str) or not isinstance(reason, str):
                raise ValueError("event, cause, and reason must be strings")
            if bucket is not None and not isinstance(bucket, str):
                raise ValueError("bucket must be a string or null")
            try:
                named = None if bucket is None else Bucket(bucket)
            except ReleaseError as exc:
                raise ValueError(str(exc)) from None
            line = PauseLine(moment(data["at"], "at"), event, cause, named, reason)
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.append(line)
    return found


@dataclass(frozen=True, slots=True)
class PauseSpan:
    """A journalled pause from its start to its lift, None while it holds"""

    start: PauseLine
    lift: PauseLine | None

    @property
    def end(self) -> dt.datetime | None:
        return None if self.lift is None else self.lift.at


def pause_spans(lines: Sequence[PauseLine]) -> list[PauseSpan]:
    """Each start paired with the next lift of its cause and bucket. A second start of one still
    held is the same pause; a lift with no start in the journal ends a pause that started before
    the journal, which spec 115 leaves out (Out of scope)"""
    open_: dict[tuple[str, Bucket | None], PauseLine] = {}
    found: list[PauseSpan] = []
    for line in sorted(lines, key=lambda p: p.at):
        key = (line.cause, line.bucket)
        if line.event == "start":
            open_.setdefault(key, line)
            continue
        start = open_.pop(key, None)
        if start is not None:
            found.append(PauseSpan(start, line))
    found.extend(PauseSpan(start, None) for start in open_.values())
    return sorted(found, key=lambda s: s.start.at)


# -- retention ---------------------------------------------------------------------------------


def prune_journal(path: Path, key: str, now: dt.datetime, keep: dt.timedelta = RETENTION) -> int:
    """Drop the lines whose key is older than keep, rewriting the file through a temporary one
    only when its first line is; returns how many it dropped"""
    lines = list(_lines(path))
    if not lines:
        return 0
    cutoff = now - keep

    def old(data: Mapping[str, object], number: int) -> bool:
        try:
            return moment(data.get(key), key) < cutoff
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None

    if not old(lines[0][1], lines[0][0]):
        return 0
    kept = [data for number, data in lines if not old(data, number)]
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text("".join(json.dumps(d, separators=(",", ":")) + "\n" for d in kept), encoding="utf-8")
    os.replace(temp, path)
    return len(lines) - len(kept)


def prune_logs(folder: Path, now: dt.datetime, named: Iterable[str], keep: dt.timedelta = RETENTION) -> int:
    """Delete each `<session>.log` in folder not written for keep, save the sessions named,
    those gate.json and handed.json still read (D-122); returns how many it deleted"""
    if not folder.is_dir():
        return 0
    spared = set(named)
    cutoff = (now - keep).timestamp()
    removed = 0
    for log in folder.glob("*.log"):
        if log.stem in spared or log.stat().st_mtime >= cutoff:
            continue
        log.unlink()
        removed += 1
    return removed


# -- shipmill history --------------------------------------------------------------------------


def utc(when: dt.datetime) -> str:
    """A time as history prints it, `HH:MM` in UTC, as the gate's text log and decision text (S-138-9)"""
    return when.astimezone(dt.UTC).strftime("%H:%M")


def since_of(text: str, now: dt.datetime, flag: str = "--since", local: bool = False) -> dt.datetime:
    """--since, or --until in the same forms (S-136-10): `today` (UTC midnight), `<N>h` or `<N>d`
    back from now, a date (YYYY-MM-DD, its UTC midnight), or an ISO time with its offset; with
    local, as --chart reads them, `today` and a date are the host's local midnight (S-138-9)"""
    here = now.astimezone() if local else now.astimezone(dt.UTC)
    if text == "today":
        return here.replace(hour=0, minute=0, second=0, microsecond=0)
    span = SINCE_SPAN.fullmatch(text)
    if span is not None:
        unit = dt.timedelta(hours=1) if span.group(2) == "h" else dt.timedelta(days=1)
        return now - int(span.group(1)) * unit
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return dt.datetime.combine(dt.date.fromisoformat(text), dt.time(), tzinfo=here.tzinfo)
        found = dt.datetime.fromisoformat(text)
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise ReleaseError(
            f"{flag} {text!r} is not a time: use today, <N>h, <N>d, YYYY-MM-DD, or an ISO time with its offset"
        )
    return found


@dataclass(frozen=True, slots=True)
class Entry:
    """One tick of the history, and the end of the session it launched, if it ended; ends, the
    end of each session it started, in launch order (TickLine.started), None for one not ended
    (S-138-6)"""

    tick: TickLine
    end: SessionEnd | None
    ends: tuple[SessionEnd | None, ...] = ()

    def record(self) -> dict[str, object]:
        return dict(self.tick.record) | {
            "session_end": None if self.end is None else self.end.record(),
            "session_ends": [None if e is None else e.record() for e in self.ends],
        }

    def lines(self) -> list[str]:
        """`09:15-09:16 QUIET no change since ...`; a LAUNCH names its item and the numbers its
        findings name (#1972), its session, and its end, with the numbers its session touched
        that it didn't hand (S-138-5); one line per session it started, each later one indented
        under the first, with its own item and end (S-138-6)"""
        span = f"{utc(self.tick.at)}-{utc(self.tick.ended)}"
        why = self.tick.why
        checked = f"; checked: {', '.join(why)}" if why else ""  # #2484: as the gate's decision line ends
        if self.tick.session is None:
            return [f"{span} {self.tick.action} {self.tick.reason}{checked}"]
        lead = f"{span} {self.tick.action} "
        found = []
        for k, launch in enumerate(self.tick.started()):
            end = self.ends[k] if k < len(self.ends) else (self.end if k == 0 else None)
            said = launched_line(launch, self.tick.numbers if k == 0 else (), end)
            found.append(f"{lead}{said}{checked}" if k == 0 else f"{' ' * len(lead)}{said}")
        return found

    def line(self) -> str:
        """Its lines as one text, a line per session it started"""
        return "\n".join(self.lines())


def launched_line(launch: Launched, numbers: Sequence[int], end: SessionEnd | None) -> str:
    """`ISSUES NEW #12 #14: session abc, ended ...; also #15`: a session's item and the numbers
    handed with it, its session, its end, and the numbers it touched that weren't handed"""
    named = launch.item or "an item"
    shown = [int(n) for n in NUMBER.findall(named)]  # a `#N` subject, as LAND_DUE's, is named once
    item = " ".join([named, *(f"#{n}" for n in numbers if n not in shown)])
    said = "still running or not read yet" if end is None else end.line()
    handed = {*shown, *numbers}
    more = [n for n in (end.touched or ()) if n not in handed] if end is not None else []
    also = f"; also {' '.join(f'#{n}' for n in more)}" if more else ""
    return f"{item}: session {launch.session}, {said}{also}"


def _within(at: dt.datetime, since: dt.datetime, until: dt.datetime | None) -> bool:
    """at falls at since or later and, with until, before it (S-136-10)"""
    return at >= since and (until is None or at < until)


def history(
    ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd], since: dt.datetime, until: dt.datetime | None = None
) -> list[Entry]:
    """The ticks that started at since or later, and before until when given, in time order, each
    LAUNCH with its session's end and the end of each session it started (S-138-6)"""
    found = [t for t in ticks if _within(t.at, since, until)]
    found.sort(key=lambda t: t.at)
    return [entry_of(t, ends) for t in found]


def entry_of(tick: TickLine, ends: Mapping[str, SessionEnd]) -> Entry:
    """A tick with its session's end and the end of each session it started, those that ended"""
    first = None if tick.session is None else ends.get(tick.session)
    return Entry(tick, first, tuple(ends.get(o.session) for o in tick.started()))


def read(state: Path, since: dt.datetime, until: dt.datetime | None = None) -> list[Entry]:
    """The history of the gate whose state folder is state"""
    return history(load_ticks(state / TICKS), load_sessions(state / SESSIONS_JOURNAL), since, until)


def held_pauses(
    lines: Sequence[PauseLine], owner: str | None, since: dt.datetime, until: dt.datetime | None = None
) -> list[PauseLine]:
    """The journalled pause lines from since on, and before until when given, that hold a gate
    whose repo's owner is owner (S-115-10, S-115-11), in time order"""
    return sorted((p for p in lines if _within(p.at, since, until) and p.holds(owner)), key=lambda p: p.at)


def text(entries: Sequence[Entry], repo: str | None = None, pauses: Sequence[PauseLine] = ()) -> str:
    """One line per tick, and one per pause line, in time order (S-115-11); with repo, each line
    starts with it, as a fleet's do"""
    if not entries and not pauses:
        return ("" if repo is None else f"{repo}: ") + "no tick recorded in that time\n"
    lead = "" if repo is None else f"{repo} "
    timed = [(e.tick.at, line) for e in entries for line in e.lines()] + [(p.at, p.line()) for p in pauses]
    timed.sort(key=lambda t: t[0])  # stable: a tick's lines stay in launch order
    return "".join(f"{lead}{line}\n" for _, line in timed)


# -- shipmill history --follow (spec 138) --------------------------------------------------------

POLL = 1.0  # the seconds between two looks at the journals while following (S-138-7)
Stamp = tuple[int, int] | None  # a journal's size and modification time in ns; None while it doesn't exist


def stamp(path: Path) -> Stamp:
    try:
        found = path.stat()
    except FileNotFoundError:  # not written yet, or between a rewrite's steps: read as absent
        return None
    return (found.st_size, found.st_mtime_ns)


class Stop:
    """S-138-7: whether --follow was asked to stop; handle is the SIGINT and SIGTERM handler
    trapped installs, and a test calls it itself"""

    def __init__(self) -> None:
        self.asked = False

    def handle(self, signum: int, frame: FrameType | None) -> None:
        self.asked = True


@contextmanager
def trapped(stop: Stop) -> Iterator[None]:
    """SIGINT and SIGTERM ask stop while it holds; each signal's handler before is put back after"""
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    for s in before:
        signal.signal(s, stop.handle)
    try:
        yield
    finally:
        for s, handler in before.items():
            if handler is not None:  # None: a handler not installed from Python, which can't be put back
                signal.signal(s, handler)


@dataclass(frozen=True, slots=True)
class Pace:
    """S-138-7: how --follow waits between two looks, and the stop that ends it; the CLI's sleeps
    for real, a test's returns at once and asks the stop when it is done"""

    sleep: Callable[[float], None]
    stop: Stop


class Journals:
    """S-138-7: one gate's ticks.jsonl and sessions.jsonl as --follow reads them, and what it
    printed: each tick by its at, each session end by its session, so a journal the retention
    step rewrote prints nothing again. Each read takes whole lines alone, so a line a tick is
    still appending is printed once it is whole, and a journal that doesn't exist yet reads empty"""

    def __init__(self, state: Path, repo: str | None = None) -> None:
        self.state = state
        self.repo = repo
        self._stamps: tuple[Stamp, Stamp] | None = None
        self._ticks: set[dt.datetime] = set()
        self._ends: set[str] = set()

    def _read(self) -> tuple[list[TickLine], dict[str, SessionEnd]] | None:
        """Both journals when either's size or modification time changed since the last read; None
        when neither did. The stamps are taken before the read, so a line appended while it reads
        changes them for the next look"""
        stamps = (stamp(self.state / TICKS), stamp(self.state / SESSIONS_JOURNAL))
        if stamps == self._stamps:
            return None
        self._stamps = stamps
        return load_ticks(self.state / TICKS, True), load_sessions(self.state / SESSIONS_JOURNAL, True)

    def begin(self, since: dt.datetime) -> list[Entry]:
        """The history since since, as `shipmill history` reads it; every tick and session end the
        journals hold now counts as printed"""
        ticks, ends = self._read() or ([], {})
        self._ticks.update(t.at for t in ticks)
        self._ends.update(ends)
        return history(ticks, ends, since)

    def new(self) -> list[Entry | SessionEnd]:
        """What the journals gained since the last read, each once, in time order: each tick with
        the ends its sessions have, and each session end at its end (one with no log at its launch)"""
        read = self._read()
        if read is None:
            return []
        ticks, ends = read
        found: list[tuple[dt.datetime, Entry | SessionEnd]] = []
        for tick in ticks:
            if tick.at not in self._ticks:
                self._ticks.add(tick.at)
                found.append((tick.at, entry_of(tick, ends)))
        for session, end in ends.items():
            if session not in self._ends:
                self._ends.add(session)
                found.append((end.ended or end.launched, end))
        found.sort(key=lambda f: f[0])
        return [item for _, item in found]


def begun(entries: Sequence[Entry], pauses: Sequence[PauseLine], repo: str | None, as_json: bool) -> str:
    """The history --follow starts with: as `shipmill history` prints it, or with as_json one
    object per line, `{"tick": ...}` or `{"pause": ...}` in time order, with repo when given"""
    if not as_json:
        return text(entries, repo, pauses)
    head: dict[str, object] = {} if repo is None else {"repo": repo}
    timed = [(e.tick.at, head | {"tick": e.record()}) for e in entries]
    timed += [(p.at, head | {"pause": p.record()}) for p in pauses]
    timed.sort(key=lambda t: t[0])
    return "".join(json.dumps(o) + "\n" for _, o in timed)


def followed(item: Entry | SessionEnd, repo: str | None, as_json: bool) -> str:
    """S-138-7: an item --follow prints as it comes: a tick's lines or a session end's line, each
    starting with repo when given, or with as_json one object, `{"tick": ...}` or `{"session_end": ...}`"""
    if as_json:
        key = "tick" if isinstance(item, Entry) else "session_end"
        return json.dumps(({} if repo is None else {"repo": repo}) | {key: item.record()}) + "\n"
    lead = "" if repo is None else f"{repo} "
    lines = item.lines() if isinstance(item, Entry) else [item.followed()]
    return "".join(f"{lead}{line}\n" for line in lines)


def follow(gates: Sequence[Journals], as_json: bool, write: Callable[[str], None], pace: Pace) -> int:
    """S-138-7: until pace's stop is asked, look at each gate's journals every POLL seconds and
    write what they gained; 0 once it stops. A malformed line fails it as history fails"""
    while not pace.stop.asked:
        pace.sleep(POLL)
        if pace.stop.asked:
            break
        for gate in gates:
            for item in gate.new():
                write(followed(item, gate.repo, as_json))
    return 0


# -- shipmill history --waits (spec 136) ---------------------------------------------------------

NO_DATA_GAP = dt.timedelta(hours=1)  # a gap between ticks over this reads no data (S-115-12)
NO_WAIT = "no wait recorded in that window"
Span = tuple[dt.datetime, dt.datetime]


def uncovered(ticks: Sequence[TickLine], since: dt.datetime, until: dt.datetime) -> list[Span]:
    """S-115-12: the spans of since to until no journal covers: before the gate's first journalled
    tick (the whole window without one), and each gap over NO_DATA_GAP between one tick's end and
    the next tick's start; clipped to the window"""
    ordered = sorted(ticks, key=lambda t: t.at)
    if not ordered:
        return [(since, until)] if since < until else []
    found: list[Span] = [(since, ordered[0].at)]
    reached = ordered[0].ended
    for tick in ordered[1:]:
        if tick.at - reached > NO_DATA_GAP:
            found.append((reached, tick.at))
        reached = max(reached, tick.ended)
    clipped = [(max(s, since), min(e, until)) for s, e in found]
    return [(s, e) for s, e in clipped if s < e]


def minutes(seconds: int) -> str:
    """A wait as `3 min 5 s`"""
    return f"{seconds // 60} min {seconds % 60} s"


def hours(seconds: int) -> str:
    """A time at a count of sessions as `3 h 10 min`"""
    return f"{seconds // 3600} h {seconds % 3600 // 60} min"


def nearest_rank(ordered: Sequence[int], percent: int) -> int:
    """S-136-8: the percent-th of the waits sorted ascending, the one at rank ceil(p × n / 100)"""
    if not ordered:
        raise ValueError("a percentile needs a wait")
    if not 0 < percent <= 100:
        raise ValueError(f"a percentile is above 0 and at most 100, got {percent}")
    return ordered[-(-percent * len(ordered) // 100) - 1]


@dataclass(frozen=True, slots=True)
class TimedWait:
    """One wait of the window: its LAUNCH tick's start, the journal's wait, and the item its
    session was handed (None: the line named none)"""

    at: dt.datetime
    wait: Wait
    item: str | None

    def record(self) -> dict[str, object]:
        return self.wait.record() | {"at": self.at.isoformat()}

    def line(self) -> str:
        """`  12-01 09:20 #12 waited 3 min 5 s (updated), session 1a2b3c4d`, in UTC (S-138-9)"""
        subject = self.wait.subject
        what = f"#{subject}" if subject is not None else (self.item or "an item")
        when = self.at.astimezone(dt.UTC).strftime("%m-%d %H:%M")
        said = f"waited {minutes(self.wait.seconds)} ({self.wait.source}), session {self.wait.session[:8]}"
        return f"  {when} {what} {said}"


@dataclass(frozen=True, slots=True)
class AtOnce:
    """S-136-9: the most sessions running at once, and the whole seconds the gate ran each count
    of them, from 0 up to the peak"""

    peak: int
    seconds: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.seconds) != self.peak + 1 or any(s < 0 for s in self.seconds):
            raise ValueError("at once keeps the seconds of each count from 0 to its peak, each 0 or more")

    def record(self) -> dict[str, object]:
        return {"peak": self.peak, "seconds": {str(n): s for n, s in enumerate(self.seconds)}}

    def text(self) -> str:
        """`sessions at once: peak 2, 2 for 3 h 10 min, 1 for 40 h 5 min, 0 for 124 h 45 min`"""
        counts = ", ".join(f"{n} for {hours(self.seconds[n])}" for n in range(self.peak, -1, -1))
        return f"sessions at once: peak {self.peak}, {counts}"


def session_spans(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd]) -> list[Span]:
    """S-136-9: each session's run: from sessions.jsonl's launched to its ended, one with a null
    ended left out; a session a LAUNCH tick started that sessions.jsonl doesn't end yet from that
    tick's ended to the newest journalled tick's ended"""
    found = [(e.launched, e.ended) for e in ends.values() if e.ended is not None]
    newest = max((t.ended for t in ticks), default=None)
    seen: set[str] = set()
    for tick in ticks:
        for launch in tick.started():
            if launch.session in ends or launch.session in seen or newest is None:
                continue
            seen.add(launch.session)
            found.append((tick.ended, newest))
    return [(s, e) for s, e in found if s < e]


def at_once(spans: Sequence[Span], since: dt.datetime, until: dt.datetime, gaps: Sequence[Span]) -> AtOnce:
    """S-136-9: the sessions running at once over since to until, each span clipped to the window,
    the gaps (no data, S-115-12) counted in no count"""
    delta: Counter[dt.datetime] = Counter()
    for start, end in spans:
        s, e = max(start, since), min(end, until)
        if s < e:
            delta[s] += 1
            delta[e] -= 1
    points = sorted({since, until, *delta, *(p for gap in gaps for p in gap)})
    spent: dict[int, dt.timedelta] = {}
    running = 0
    for a, b in pairwise(points):
        running += delta[a]
        if a < since or b > until or any(gs <= a and b <= ge for gs, ge in gaps):
            continue
        spent[running] = spent.get(running, dt.timedelta()) + (b - a)
    peak = max((n for n, s in spent.items() if s > dt.timedelta()), default=0)
    whole = dt.timedelta(seconds=1)
    return AtOnce(peak, tuple(spent.get(n, dt.timedelta()) // whole for n in range(peak + 1)))


@dataclass(frozen=True, slots=True)
class WaitReport:
    """S-136-8, S-136-9: a gate's waits whose LAUNCH tick started in the window, in time order,
    and its sessions at once over that window"""

    waits: tuple[TimedWait, ...]
    at_once: AtOnce

    def summary(self) -> dict[str, object]:
        """The count, the nearest-rank p50 and p90 and the max in seconds (null with no wait), and
        the count by from, every from named"""
        ordered = sorted(w.wait.seconds for w in self.waits)
        by = Counter(w.wait.source for w in self.waits)
        return {
            "count": len(ordered),
            "p50": nearest_rank(ordered, 50) if ordered else None,
            "p90": nearest_rank(ordered, 90) if ordered else None,
            "max": ordered[-1] if ordered else None,
            "from": {source.value: by[source] for source in WaitFrom},
        }

    def record(self) -> dict[str, object]:
        return {"waits": [w.record() for w in self.waits], "summary": self.summary(), "at_once": self.at_once.record()}

    def text(self, repo: str | None = None) -> str:
        """The summary line, starting with repo when given, then one indented line per wait"""
        lead = "" if repo is None else f"{repo}: "
        if not self.waits:
            return f"{lead}{NO_WAIT}; {self.at_once.text()}\n"
        ordered = sorted(w.wait.seconds for w in self.waits)
        n = len(ordered)
        by = Counter(w.wait.source for w in self.waits)
        named = ", ".join(f"{source} {by[source]}" for source in WaitFrom if by[source])
        said = (
            f"{n} wait{'' if n == 1 else 's'}, p50 {minutes(nearest_rank(ordered, 50))},"
            f" p90 {minutes(nearest_rank(ordered, 90))}, max {minutes(ordered[-1])} ({named})"
        )
        return f"{lead}{said}; {self.at_once.text()}\n" + "".join(f"{w.line()}\n" for w in self.waits)


def waits_report(
    ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd], since: dt.datetime, until: dt.datetime
) -> WaitReport:
    """S-136-8, S-136-9: the waits of the LAUNCH ticks that started at since or later and before
    until, in time order (a tick's in launch order), and the sessions at once over that window
    and the journalled span"""
    found: list[TimedWait] = []
    for tick in sorted((t for t in ticks if _within(t.at, since, until)), key=lambda t: t.at):
        items = {o.session: o.item for o in tick.started()}
        found.extend(TimedWait(tick.at, w, items.get(w.session)) for w in tick.waits)
    spans = session_spans(ticks, ends)
    return WaitReport(tuple(found), at_once(spans, since, until, uncovered(ticks, since, until)))
