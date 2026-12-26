"""Which of the gate's sessions live, as gate.json records them (D-17, specs 048 and 116): a headless one runs
while a process with its pid and recorded start time does, stalls when its log stays silent, and is stopped
only while that process is still its own. Each answer is a small type; the tick makes its decision of it.
Lifted from `gate.py` (spec 173, slice 8)"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import End, LiveRecord, LiveRunning, Running, minutes_between
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import StillRuns, Working
from shipmill.domain.gate.walked import Live
from shipmill.policy.agents import AgentsConfig, sessions_cap
from shipmill.store.launches import RECORD, Launch, Launches, StartTime, load_launches, running_launches
from shipmill.store.session_log import SessionLog, session_ended

type Stop = Callable[[int], bool]
"""pid -> SIGTERM sent to the process group it leads; False when no such group"""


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
    many minutes or more makes it stalled (S-048-19), which stop_stalled then stops. None, or 0,
    never reads it as stalled"""
    if last is None or not last.runs(started):
        return None
    working = Working(running_of(last, state, now), last.named, SessionLog.of(state, last.session).path)
    return working.answer(0 if stall is None else stall())


@dataclass(frozen=True, slots=True)
class StallStop:
    """What came of stopping a stalled session: said, the words a STALLED tick's reason ends in; first, the
    launch to record with when it was first stopped, so `ended_dead` never reads it as dead (DEAD_STREAK),
    None when there is nothing to record"""

    said: str
    first: Launch | None = None


def stop_stalled(
    last: Launch, state: Path, started: StartTime, stop: Stop | None, now: dt.datetime, dry_run: bool
) -> StallStop:
    """Spec 048: reads the process's start time again and, only while it still matches gate.json, sends
    SIGTERM to the session's process group, so a reused pid is never signalled. A dry run stops nothing
    and says it would"""
    if last.process is None:
        raise ValueError("an interactive session is never STALLED")
    fix = f"fix: tail -n 20 {SessionLog.of(state, last.session).path}"
    if dry_run:
        return StallStop(f"would stop it; {fix}")
    if stop is None:
        raise ShipmillError(f"session {last.session} is stalled, but no way to stop it was given; nothing is stopped")
    if not last.runs(started) or not stop(last.process.pid):
        return StallStop(f"it ended before the gate stopped it; {fix}")
    # a later tick sends SIGTERM again
    return StallStop(f"stopped it; {fix}", None if last.stopped is not None else replace(last, stopped=now))


@dataclass(frozen=True, slots=True)
class LiveChecked:
    """Spec 116: gate.json's live launches, each checked on its own: live, those whose process
    still runs, a stalled one with when a tick first stopped it; held, the answer
    for the first of them, None when none runs; ended, each one whose process is gone
    with its end as read from its own log; working, the sessions of those whose check read
    RUNNING, whose claims S-102-9 renews (S-116-15)"""

    live: tuple[Launch, ...]
    held: StillRuns | None
    ended: tuple[tuple[Launch, End], ...]
    working: tuple[str, ...] = ()


def checked_live(
    live: Sequence[Launch],
    state: Path,
    started: StartTime,
    stop: Stop | None,
    now: dt.datetime,
    stall: Callable[[], int],
    dry_run: bool,
) -> LiveChecked:
    """S-116-4, S-116-5: each launch in gate.json's live checked on its own, as still_running
    checks the newest: running, it stays; its log silent for stall_minutes, STALLED, its process
    group stopped as spec 048 stops one, whatever the others do, and it stays until its process is
    gone; ended, its end read from its own log (SessionLog.end), and it leaves live"""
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
            stopped = stop_stalled(launch, state, started, stop, now, dry_run)
            working = replace(working, reason=f"{working.reason}; {stopped.said}")
            launch = launch if stopped.first is None else stopped.first
        else:
            runs.append(launch.session)
        kept.append(launch)
        held = working if held is None else held
    return LiveChecked(tuple(kept), held, tuple(ended), tuple(runs))


@dataclass(frozen=True, slots=True)
class LiveSessions:
    """Spec 116 (S-116-6): the sessions that count toward [agents] max_sessions on a tick: own,
    the gate's launches whose process runs, the newest first; others, the sessions `claude
    agents` lists running for the repo that the gate didn't launch; cap, max_sessions as the
    tick reads it"""

    own: tuple[Launch, ...]
    others: tuple[str, ...]
    cap: int

    @property
    def count(self) -> int:
        return len(self.own) + len(self.others)

    @property
    def room(self) -> int:
        """How many more sessions the tick may start"""
        return max(0, self.cap - self.count)

    def line(self, now: dt.datetime) -> str:
        """`<n> of <M> sessions running: session <id8> on <item>, running <m> min; ...`"""
        named = [f"session {o.session[:8]} on {o.named}, running {o.minutes(now)} min" for o in self.own]
        named += [f"session {s[:8]}, not started by the gate" for s in self.others]
        return f"{self.count} of {self.cap} sessions running: {'; '.join(named)}"

    def left(self, now: dt.datetime) -> str:
        """The live sessions a paused tick leaves running (S-116-14), each by its whole id"""
        named = [f"session {o.session} on {o.named}, running {o.minutes(now)} min" for o in self.own]
        named += [f"session {s}, not started by the gate" for s in self.others]
        return "; ".join(named)

    def live(self) -> Live:
        """The walk's view of the gate's own live sessions (S-116-7)"""
        return Live(
            {GateSession(o.session): o.at for o in self.own},
            {o.fingerprint: GateSession(o.session) for o in self.own},
            {n: GateSession(o.session) for o in self.own if o.claims is not None for n in o.claims.numbers},
        )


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
