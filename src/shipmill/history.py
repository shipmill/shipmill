"""Spec 113: a gate's history. Each real tick appends its record to `ticks.jsonl` in the gate's
state folder, tick.json's record plus its end, the session it launched, and its findings as
fields; each session the gate launched has its end appended to `sessions.jsonl` once no
session runs, read from its log's last `result` event. Both keep RETENTION of records, and a
session log not written for RETENTION is deleted, save the ones gate.json or handed.json name
(D-122).

Spec 169, slice 11: this is the gate's side, what a tick writes, until phase 4.3 moves the gate.
`shipmill history`, which reads both journals, is `commands.history`.

#2484: a tick's line also says why its change check ran (its precheck's why), whether it swept,
the seconds of each phase that ran (PhaseClock), and its prune and catch-up; a LAUNCH tick's
line keeps when each session it started began (starts), so a session's seconds are its own run,
and a session's line says how it ended as the gate reads it (end) and its result's is_error.
Lines written before #2484, without these, read as before.

Spec 136: a LAUNCH tick's line also keeps waits, when each subject it handed (or each item it
handed without subjects) became ready, which read gave that time, and the whole seconds from
then to its session's start. A line without waits reads as one with none.

Spec 138: a session's line also keeps summary, the first line of its last result's text, and
touched, the numbers of the gate repo's items its `shipmill gh` writes named; a line without
both reads as both null."""

import datetime as dt
import json
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

# S-169-21: the journals' types and codec are the core's, kept here under their old names
from shipmill.domain import grammar
from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.gate_records import PHASES as PHASES
from shipmill.domain.gate.gate_records import RETENTION as RETENTION
from shipmill.domain.gate.gate_records import SESSION_ENDS as SESSION_ENDS
from shipmill.domain.gate.gate_records import STOPPED as STOPPED
from shipmill.domain.gate.gate_records import UNPUSHED as UNPUSHED
from shipmill.domain.gate.gate_records import Launched as Launched
from shipmill.domain.gate.gate_records import Phases as Phases
from shipmill.domain.gate.gate_records import Ready as Ready
from shipmill.domain.gate.gate_records import SessionEnd as SessionEnd
from shipmill.domain.gate.gate_records import TickLine as TickLine
from shipmill.domain.gate.gate_records import Wait as Wait
from shipmill.domain.gate.gate_records import WaitFrom as WaitFrom
from shipmill.domain.gate.gate_records import utc as utc
from shipmill.domain.gate.host_pauses import PauseLine as PauseLine
from shipmill.domain.gate.watch_row import ISSUES
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.item_list import Listed
from shipmill.store.gate_records import LAUNCHES as LAUNCHES
from shipmill.store.gate_records import SESSIONS_JOURNAL as SESSIONS_JOURNAL
from shipmill.store.gate_records import STARTS as STARTS
from shipmill.store.gate_records import STATES as STATES
from shipmill.store.gate_records import TICKS as TICKS
from shipmill.store.gate_records import WAITS as WAITS
from shipmill.store.gate_records import append as append
from shipmill.store.gate_records import journal_moment
from shipmill.store.gate_records import launched_numbers as launched_numbers
from shipmill.store.gate_records import lines_of as _lines
from shipmill.store.gate_records import load_sessions as load_sessions
from shipmill.store.gate_records import load_ticks as load_ticks
from shipmill.store.gate_records import malformed_line as _malformed
from shipmill.store.host_pauses import PAUSES as PAUSES

moment = journal_moment  # a journal's time, under the name old code reads it by

SUMMARY_CUT = 200  # the characters a summary keeps, its last `…` when cut (S-138-2)
SUMMARY_MARKER = re.compile(r"(?:#+|[>*-]) ")  # one leading markdown marker, dropped
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
STALLED = "STALLED"  # the decision of a tick that stopped its session as stalled (spec 048)
NUMBER = re.compile(rf"#({grammar.NUMBER})(?!\d)")
ONLY_NUMBERS = re.compile(
    rf"#{grammar.NUMBER}(?: #{grammar.NUMBER})*"
)  # a detail that is only `#N` tokens, as PRS_OPEN's (#1972)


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
