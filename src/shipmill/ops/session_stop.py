"""The gate's own stops of a session (specs 003 and 048): a headless one whose log stayed silent, and one that
waited on the user too long. Each records the stop it made, or that it didn't make one"""

import datetime as dt
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Launch, StartTime
from shipmill.domain.gate.live_sessions import StallStop
from shipmill.domain.gate.session_waits import Wait, Waiting
from shipmill.policy.agents import AgentsConfig

type Stop = Callable[[int], bool]
"""pid -> SIGTERM sent to the process group it leads; False when no such group"""


class Blockable(Protocol):
    """A session as its wait is kept: `domain.gate.session_launch.Session`"""

    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def blocked(self) -> bool: ...


class Waits(Protocol):
    """waiting.json, which `store.session_waits.WaitingFile` keeps"""

    def load(self) -> dict[str, Wait]: ...
    def save(self, waits: Mapping[str, Wait]) -> None: ...
    def drop(self) -> None: ...


def stop_stalled(
    last: Launch, log: Path, started: StartTime, stop: Stop | None, now: dt.datetime, dry_run: bool
) -> StallStop:
    """Spec 048: reads the process's start time again and, only while it still matches gate.json, sends
    SIGTERM to the session's process group, so a reused pid is never signalled. A dry run stops nothing
    and says it would"""
    if last.process is None:
        raise ValueError("an interactive session is never STALLED")
    if last.starting:  # its pid is the tick's that started it (#3809), so no run stops it, dry or not
        return StallStop(f"its pid isn't on record, so nothing is stopped; fix: end the process `lsof {log}` lists")
    fix = f"fix: tail -n 20 {log}"
    if dry_run:
        return StallStop(f"would stop it; {fix}")
    if stop is None:
        raise ShipmillError(f"session {last.session} is stalled, but no way to stop it was given; nothing is stopped")
    if not last.runs(started) or not stop(last.process.pid):
        return StallStop(f"it ended before the gate stopped it; {fix}")
    # a later tick sends SIGTERM again
    return StallStop(f"stopped it; {fix}", None if last.stopped is not None else replace(last, stopped=now))


def attend(
    record: Waits,
    sessions: Iterable[Blockable],
    config: Callable[[], AgentsConfig],
    now: dt.datetime,
    dry_run: bool,
    stop: Callable[[str], None],
) -> tuple[Waiting, ...]:
    """Spec 003's waiting step: record each blocked session's wait, and stop one that waited
    max_wait_minutes (> 0). It sends no notification (D-161). With none blocked it only drops
    the record and reads nothing. A failed stop raises after saving the record with that
    session's entry kept, so the next tick tries again"""
    blocked = [s for s in sessions if s.blocked]
    if not blocked:
        if not dry_run:
            record.drop()
        return ()
    agents = config()  # the checkout as it stands: a busy tick never moves it
    limit = dt.timedelta(minutes=agents.max_wait_minutes)
    known = record.load()
    waits: dict[str, Wait] = {}  # only the blocked sessions: any other entry is dropped
    report = []
    for index, s in enumerate(blocked):
        wait = known.get(s.id) or Wait(now, None)
        minutes = max(0, int((now - wait.since).total_seconds() // 60))
        expired = agents.max_wait_minutes > 0 and now - wait.since >= limit
        if expired and not dry_run:
            try:
                stop(s.id)
            except ShipmillError:
                rest = {b.id: known.get(b.id) or Wait(now, None) for b in blocked[index:]}
                record.save(waits | rest)
                raise
        if not expired:  # a stopped session's entry is dropped
            waits[s.id] = wait
        report.append(Waiting(GateSession(s.id), s.name, wait.since, minutes, expired))
    if not dry_run:
        record.save(waits)
    return tuple(report)
