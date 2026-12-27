"""The gate's history after a tick (specs 113, 116 and 138; spec 173, slice 17): the tick's line, the end of each
session it finds ended, and what retention drops. Its failure is one line and changes nothing else in the tick"""

import datetime as dt
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import STOPPED, End, Launched, SessionEnd, TickLine, TickRecord, Unpushed
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.launched import SessionBegun
from shipmill.domain.gate.tick_journal import (
    SETTLED,
    LogResult,
    TickEntry,
    session_end,
    started_now,
    stopped,
    tick_entry,
    unended,
)
from shipmill.domain.gate.tick_report import TickReport
from shipmill.ops.limit_report import first_line


class EndedLog(Protocol):
    """An ended session's log"""

    @property
    def path(self) -> Path: ...

    def written(self) -> dt.datetime: ...

    def result(self) -> LogResult:
        """What its last result says; malformed, it raises ValueError"""
        ...

    def end(self) -> End: ...

    def touched(self) -> tuple[int, ...]:
        """S-138-3: the numbers of the gate repo's items its writes named"""
        ...


class JournalPort(Protocol):
    """ticks.jsonl, sessions.jsonl and the sessions' logs"""

    def launches(self) -> Launches | None: ...

    def running(self, launches: Launches) -> Collection[str]:
        """Those whose process runs (D-17)"""
        ...

    def states(self) -> Mapping[str, int] | None:
        """S-129-1: how many open issues each triage state holds in snapshot.json"""
        ...

    def add_tick(self, entry: TickEntry) -> None: ...

    def ticks(self) -> Sequence[TickLine]: ...

    def ends(self) -> Mapping[str, SessionEnd]: ...

    def add_end(self, end: SessionEnd) -> None: ...

    def log(self, session: str, begun: dt.datetime) -> EndedLog | None:
        """None for a session without one, an interactive one's. begun: its start, read as its last write once it
        is gone"""
        ...

    def unpushed(self, begun: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]: ...

    def handed(self) -> Collection[str]:
        """The sessions handed.json names"""
        ...

    def retain(self, now: dt.datetime, named: Collection[str]) -> None:
        """S-113-5, D-122: what is older than RETENTION goes, save the logs of the sessions named"""
        ...


def journal_step(
    port: JournalPort,
    record: TickRecord,
    ended: dt.datetime,
    report: TickReport | None,
    begun: Sequence[SessionBegun] = (),
) -> str | None:
    """Spec 113, after tick.json. report None: a tick an error ended, whose line is all it
    adds, with begun, the sessions it had started"""
    try:
        launches = port.launches()
        every = () if launches is None else (launches.newest, *launches.others)
        port.add_tick(tick_entry(record, ended, report, launches, port.states, begun))
        if report is not None and report.decision.action in SETTLED:
            own = {report.launch.chosen.session, *(o.session for o in started_now(launches, record))}
            live = () if launches is None or launches.live is None else port.running(launches)
            ticks = port.ticks()
            halted = stopped(ticks) | {o.session for o in every if o.stopped is not None}
            for launch in unended(ticks, port.ends()):
                if launch.session not in own and launch.session not in live:
                    port.add_end(ended_session(port, launch, launch.session in halted))
        port.retain(ended, {*port.handed(), *(o.session for o in every)})
    except ShipmillError as exc:
        return first_line(exc)
    return None


def ended_session(port: JournalPort, launch: Launched, halted: bool) -> SessionEnd:
    """S-113-3: a session's end, read once from its log. halted: the gate stopped it, whatever its log says"""
    begun = launch.at if launch.start is None else launch.start
    log = port.log(launch.session, begun)
    if log is None:
        return SessionEnd(launch.session, launch.item, begun, None, None, None, None)
    ended = log.written()
    try:
        result = log.result()
        end = STOPPED if halted else log.end().value
        found = session_end(launch, ended, result, end, log.touched())
    except ValueError as exc:
        raise ShipmillError(
            f"session {launch.session}'s log {log.path} is malformed: {exc}", f"tail -n 20 {log.path}"
        ) from None
    if end != End.LIMIT.value:
        return found
    return replace(found, unpushed=tuple(port.unpushed(begun, ended)))  # S-157-4
