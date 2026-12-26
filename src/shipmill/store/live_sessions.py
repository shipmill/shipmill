"""Which of the gate's sessions live, as gate.json records them (D-17, specs 048 and 116): a headless one runs
while a process with its pid and recorded start time does, and stalls when its log stays silent; `ops.session_stop`
stops it. Each answer is a small type; the tick makes its decision of it.
Lifted from `gate.py` (spec 173, slice 8)"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from shipmill.domain.gate.gate_records import End, LiveRecord, LiveRunning, Running, minutes_between
from shipmill.domain.gate.launch import Launch, Launches, StartTime
from shipmill.domain.gate.live_sessions import LiveChecked, LiveSessions, StallStop
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import StillRuns, Working
from shipmill.policy.agents import AgentsConfig, sessions_cap
from shipmill.store.launches import RECORD, load_launches, running_launches
from shipmill.store.session_log import SessionLog, session_ended


def log_grew(launch: Launch, state: Path, now: dt.datetime) -> int:
    """The whole minutes since a headless session's log last grew, as of now (S-048-15)"""
    return minutes_between(SessionLog.of(state, launch.session).written(launch.at), now)


def running_of(launch: Launch, state: Path, now: dt.datetime) -> Running:
    """A headless launch as `running` names it (S-048-16): its item, the minutes since its
    launch, and the minutes since its log last grew, as of now"""
    return Running(launch.session, launch.item, launch.minutes(now), log_grew(launch, state, now))


def still_running(
    last: Launch | None, state: Path, started: StartTime, now: dt.datetime, stall: Callable[[], int] | None = None
) -> StillRuns | None:
    """D-17: a headless session runs while a process with its pid and recorded start time
    exists; another start time means the pid was reused. It never reads as waiting. Its line
    names its item, how long it ran, and when its log last grew, as of now (S-048-15). stall
    reads [agents] stall_minutes, only once the process is found running; a log silent that
    many minutes or more makes it stalled (S-048-19), which `ops.session_stop` then stops.
    None, or 0, never reads it as stalled"""
    if last is None or not last.runs(started):
        return None
    working = Working(running_of(last, state, now), last.named, SessionLog.of(state, last.session).path)
    return working.answer(0 if stall is None else stall())


def checked_live(
    live: Sequence[Launch],
    state: Path,
    started: StartTime,
    stop: Callable[[Launch], StallStop],
    now: dt.datetime,
    stall: Callable[[], int],
) -> LiveChecked:
    """S-116-4, S-116-5: each launch in gate.json's live checked on its own, as still_running
    checks the newest: running, it stays; its log silent for stall_minutes, STALLED, its process
    group stopped as spec 048 stops one, whatever the others do, and it stays until its process is
    gone; ended, its end read from its own log (SessionLog.end), and it leaves live. stop is
    `ops.session_stop.stop_stalled`, given what the tick knows"""
    kept: list[Launch] = []
    held: StillRuns | None = None
    ended: list[tuple[Launch, End]] = []
    runs: list[str] = []
    for launch in live:
        working = still_running(launch, state, started, now, stall)
        if working is None:
            ended.append((launch, session_ended(state, launch)))
            continue
        if working.stalled:
            stopped = stop(launch)
            working = replace(working, reason=f"{working.reason}; {stopped.said}")
            launch = launch if stopped.first is None else stopped.first
        else:
            runs.append(launch.session)
        kept.append(launch)
        held = working if held is None else held
    return LiveChecked(tuple(kept), held, tuple(ended), tuple(runs))


def live_sessions(
    launches: Launches | None,
    sessions: Sequence[Session],
    started: StartTime,
    cap: int,
) -> LiveSessions:
    """Spec 116: the live sessions of a tick as LiveSessions counts them; a launch is live while a
    process with its pid and recorded start time runs (D-17), a STALLED one too, until it is gone"""
    launched = () if launches is None else (launches.newest, *launches.others)
    own = tuple(o for o in launched if o.runs(started))
    ids = {o.session for o in launched}
    others = tuple(s.id for s in sessions if s.running and s.id not in ids)
    return LiveSessions(own, others, cap)


def sessions_held(
    launches: Launches | None, agents: AgentsConfig, sessions: Sequence[Session], started: StartTime, one: bool
) -> bool:
    """Whether the sessions hold the repo from the change check and the walk, for a gate.json
    written above max_sessions 1 (its live key): at max_sessions 1, the one session busy or
    still_running finds (one), as before spec 116; above it, a session waiting on the user, or
    max_sessions live ones (S-116-6)"""
    cap = sessions_cap(agents)
    if cap == 1:
        return one
    if any(s.blocked for s in sessions):
        return True
    return live_sessions(launches, sessions, started, cap).room == 0


def live_record(state: Path, started: StartTime, now: dt.datetime, cap: Callable[[], int]) -> LiveRecord | None:
    """S-116-16, after the tick's decision: each launch gate.json holds whose process runs, this
    tick's own included (running_launches), the newest first, as running_of names it, with its
    worktree; cap reads [agents] max_sessions. None for a gate.json without its live key, as a gate
    at max_sessions 1 writes it (S-116-2), and then cap isn't read"""
    launches = load_launches(state / RECORD)
    if launches is None or launches.live is None:
        return None
    alive = running_launches(launches, started, now)
    every = (launches.newest, *reversed(launches.others))  # live holds the oldest first
    newest_first = sorted((o for o in every if o.session in alive), key=lambda o: o.at, reverse=True)
    sessions = tuple(
        LiveRunning(running_of(o, state, now), None if o.worktree is None else str(o.worktree)) for o in newest_first
    )
    return LiveRecord(sessions, cap())


def own_live(record: Path, running: LiveSessions) -> list[Launch]:
    """Spec 116: the gate's launches still live beside a tick's launches, as gate.json holds them
    now, after any renewal this tick wrote (S-102-9), the oldest first"""
    ids = {o.session for o in running.own}
    found = load_launches(record)
    every = () if found is None else (*found.others, found.newest)
    return [o for o in every if o.session in ids]


def kept_live(live: Sequence[Launch], cap: int) -> tuple[Launch, ...] | None:
    """gate.json's live as written: a list with [agents] max_sessions above 1, and at 1 only while
    a launch in it is still live, so a gate at 1 writes no live key (S-116-2)"""
    return tuple(live) if cap > 1 or live else None
