"""The sessions a tick finds running (spec 173, slice 16): the one that holds the repo at max_sessions 1 (D-157),
the live ones a tick above it goes on beside (spec 116), whose ends, stalls and claims it settles first, and the
line each is named by. No step here reads GitHub but to renew a claim that is due (S-102-9)"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Action, End, Handed, Running
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.live_sessions import LiveChecked, LiveSessions, StallStop
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import StillRuns
from shipmill.ops.limit_report import LimitReport, report_limit
from shipmill.reconcile.claims import TickClaims


class Machine(Protocol):
    """The gate's own sessions as their processes and logs show them (D-17)"""

    def still_runs(self, launch: Launch) -> StillRuns | None:
        """None once its process is gone; stalled by [agents] stall_minutes, read only for a running one"""
        ...

    def running(self, launch: Launch) -> Running:
        """A headless launch as `running` names it (S-048-16)"""
        ...

    def end(self, launch: Launch) -> End:
        """How a headless session ended, by its log"""
        ...

    def stop_stalled(self, launch: Launch) -> StallStop: ...

    def check(self, live: Sequence[Launch]) -> LiveChecked:
        """S-116-4, S-116-5: each on its own, a stalled one stopped"""
        ...

    def count(self, launches: Launches | None, sessions: Sequence[Session], cap: int) -> LiveSessions: ...


class LaunchRecord(Protocol):
    """gate.json"""

    def load(self) -> Launches | None: ...

    def newest(self, launch: Launch) -> None:
        """The newest launch written, the others kept"""
        ...

    def save(self, launches: Launches) -> None: ...

    def restore(self, launches: Launches | None) -> None:
        """gate.json as load found it, None being no file: a launch on record that didn't start is taken back"""
        ...

    def unreleased(self) -> tuple[Launch, ...]:
        """S-157-1: the launches that left gate.json with their claims, which wait for the host's pause to end"""
        ...

    def keep_unreleased(self, launches: Sequence[Launch]) -> None: ...


class HandRecord(Protocol):
    """handed.json as the end of a live session changes it"""

    def load(self) -> Handed: ...

    def save(self, handed: Handed) -> None: ...

    def died(self, session: str, at: dt.datetime) -> dt.datetime:
        """When a session's log was last written, at without one"""
        ...


class Lease(Protocol):
    """The settings these steps read, each only when it is needed, so a busy tick reads no config"""

    def claim_minutes(self) -> int: ...

    def cap(self) -> int:
        """[agents] max_sessions in headless mode, 1 in interactive mode (Q-3)"""
        ...

    def max_sessions(self) -> int:
        """As the config sets it, whatever the mode"""
        ...

    def retry(self) -> dt.timedelta: ...


@dataclass(frozen=True, slots=True)
class Holding:
    """A session that holds the repo: RUNNING, WAITING or STALLED, and the words the tick says"""

    action: Action
    reason: str
    running: Running | None = None


@dataclass(slots=True)
class WalkPast:
    """#3220: a dry run with --walk goes on past the first RUNNING a real tick stops at, to list every item
    (spec 141), and prints that one with the listing. Every other tick stops"""

    on: bool = False
    kept: list[Holding] = field(default_factory=list)

    def stops(self, found: Holding) -> bool:
        if not self.on or found.action is not Action.RUNNING:
            return True
        if not self.kept:
            self.kept.append(found)
        return False


def busy(sessions: Sequence[Session], last: Launch | None, now: dt.datetime) -> Holding | None:
    """A session that waits on the user, else one still working. The gate's own names its item and how long it
    ran (S-048-15)"""
    waits = next((s for s in sessions if s.blocked), None)
    if waits is not None:
        return Holding(Action.WAITING, f"session {waits.id} waits on you: claude attach {waits.id}")
    works = next((s for s in sessions if s.running), None)
    if works is None:
        return None
    follow = f"claude attach {works.id}"
    if last is None or works.id != last.session:
        none = Running(works.id, None, None, None)
        return Holding(Action.RUNNING, f"session {works.id} is still working: {follow}", none)
    minutes = last.minutes(now)
    said = f"session {works.id} on {last.named}, running {minutes} min: {follow}"
    return Holding(Action.RUNNING, said, Running(works.id, last.item, minutes, None))


def holding(found: StillRuns) -> Holding:
    return Holding(Action.STALLED if found.stalled else Action.RUNNING, found.reason, found.running)


@dataclass(frozen=True, slots=True)
class RunningStep:
    """The ports and facts these steps share"""

    machine: Machine
    record: LaunchRecord
    hands: HandRecord
    claims: TickClaims | None
    lease: Lease
    past: WalkPast
    now: dt.datetime
    dry_run: bool = False

    def renew(self, last: Launch) -> None:
        """S-102-9, for the newest launch, found working"""
        if self.claims is None:
            return
        renewed = self.claims.renew(last, self.lease.claim_minutes)
        if renewed is not last:
            self.record.newest(renewed)


def alone(step: RunningStep, sessions: Sequence[Session]) -> Holding | None:
    """#2499 (D-157): at max_sessions 1 a working session decides RUNNING before the pre-check, so the tick reads
    no hold. A stalled one is returned unstopped: it is stopped only where no hold is on (D-15). None for a
    session that waits on the user, which the hold decides first, and above max_sessions 1"""
    launches = step.record.load()
    if launches is not None and launches.live is not None:
        return None
    last = None if launches is None else launches.newest
    found = busy(sessions, last, step.now) or still(step.machine, last)
    if found is None or found.action is Action.WAITING:
        return None
    if found.action is Action.RUNNING and is_of(found, last) and last is not None:
        step.renew(last)
    return found


def renew_paused(step: RunningStep, sessions: Sequence[Session]) -> None:
    """D-238: a tick the bucket's pause ends still renews the claims of each of its sessions found working, the
    newest's and the live ones' (S-102-9, S-116-15), at the write's reserve. A session's process is read only for
    a renewal that is due; it stops no stalled session and records no end. A renewal GitHub refuses leaves those
    claims to lapse, and the tick ends PAUSED all the same"""
    claims = step.claims
    launches = None if claims is None or step.dry_run else step.record.load()
    if claims is None or launches is None:
        return
    minutes = step.lease.claim_minutes

    def kept(launch: Launch, listed: bool) -> Launch:
        if not claims.due(launch, minutes) or not (listed or works(step.machine, launch)):
            return launch
        try:
            return claims.renew(launch, minutes, urgent=True)
        except ShipmillError:
            return launch

    newest = kept(launches.newest, any(s.running and s.id == launches.newest.session for s in sessions))
    others = tuple(kept(o, False) for o in launches.others)
    if newest is not launches.newest and others == launches.others:
        step.record.newest(newest)
    elif others != launches.others:
        step.record.save(Launches(newest, others))


def works(machine: Machine, launch: Launch) -> bool:
    found = machine.still_runs(launch)
    return found is not None and not found.stalled


def still(machine: Machine, last: Launch | None) -> Holding | None:
    found = None if last is None else machine.still_runs(last)
    return None if found is None else holding(found)


def is_of(found: Holding, last: Launch | None) -> bool:
    return last is not None and found.running is not None and found.running.session == last.session


def own_end(session: str, end: End, of: str) -> End | None:
    return end if of == session else None


def end_live(step: RunningStep, ended: Sequence[tuple[Launch, End]], report: LimitReport | None, waits: bool) -> None:
    """S-116-4: a live session's end on its own hands alone, every other hand as it is, then its claims
    released (S-157-2) and a limit end's report. waits: an end pauses the host, so the claims are kept for the
    first tick it lets read GitHub (S-157-1)"""
    if not ended:
        return
    before = handed = step.hands.load()
    for launch, end in ended:
        mine = [k for k, h in handed.hands.items() if h.session == launch.session and h.ended is None]
        recorded = handed.ending(partial(own_end, launch.session, end))
        handed = recorded.settled(mine, lambda hand: step.hands.died(hand.session, hand.at), step.lease.retry())
    if handed != before:
        step.hands.save(handed)
    if waits:
        if step.claims is not None and (owed := [launch for launch, _ in ended if launch.claims is not None]):
            step.record.keep_unreleased((*step.record.unreleased(), *owed))
        return
    for launch, end in ended:
        if step.claims is not None and launch.claims is not None:
            released = step.claims.release(launch.claims.holder)
            if report is not None:
                report_limit(report, launch, end, released, step.now)


def renewed(step: RunningStep, live: LiveChecked) -> tuple[Launch, ...]:
    """S-116-15: each live launch still working, its claims renewed as the newest's are"""
    if step.claims is None:
        return live.live
    claims = step.claims
    return tuple(claims.renew(o, step.lease.claim_minutes) if o.session in live.working else o for o in live.live)


@dataclass(frozen=True, slots=True)
class Beside:
    """The tick goes on: last, the newest launch, None while it still runs; running, the live sessions it goes on
    beside, None when none was found"""

    last: Launch | None
    running: LiveSessions | None = None


def settle_live(
    step: RunningStep, launches: Launches, live: LiveChecked, report: LimitReport | None, waits: bool
) -> LiveChecked:
    """The launches besides the newest: those that ended leave gate.json, and the rest keep their claims"""
    if launches.others and not step.dry_run:
        end_live(step, live.ended, report, waits)
        if live.live != launches.others:
            kept = live.live if step.lease.max_sessions() > 1 or live.live else None  # S-116-2: no live key at 1
            step.record.save(Launches(launches.newest, kept))
    after = renewed(step, live)
    if after == live.live:
        return live
    step.record.save(Launches(launches.newest, after))
    return replace(live, live=after)


def beside(
    step: RunningStep, launches: Launches | None, live: LiveChecked, sessions: Sequence[Session], stall: Holding | None
) -> Holding | Beside:
    """Whether a session still holds the repo. Above max_sessions 1 one that runs doesn't by itself, one that
    waits on the user does, and so do max_sessions live ones (S-116-6). stall: what `alone` found stalled, so
    its process is read once"""
    last = None if launches is None else launches.newest

    def cap() -> int:
        return 1 if launches is None or launches.live is None else step.lease.cap()

    pending = busy(sessions, last, step.now)
    if pending is not None and (pending.action is Action.WAITING or cap() == 1) and step.past.stops(pending):
        if pending.action is Action.RUNNING and is_of(pending, last) and last is not None:
            step.renew(last)
        return pending
    working = stall or still(step.machine, last)
    if working is not None and working.action is Action.STALLED and last is not None:
        stopped = step.machine.stop_stalled(last)
        working = replace(working, reason=f"{working.reason}; {stopped.said}")
        if stopped.first is not None:
            step.record.newest(stopped.first)
    held = None if live.held is None else holding(live.held)
    if working is None and held is None and pending is None:
        return Beside(last)
    most = cap()
    if working is not None and working.action is Action.RUNNING and last is not None:
        step.renew(last)
    if most == 1:  # a live launch may be left from a larger max_sessions
        for found in (working, held):
            if found is not None and step.past.stops(found):
                return found
    running = step.machine.count(None if last is None else Launches(last, live.live), sessions, most)
    if running.room == 0:
        full = at_cap(running, working or held or pending, step.now)
        if step.past.stops(full):
            return full
    return Beside(None if working is not None else last, running)  # its end is read once it ends


def at_cap(running: LiveSessions, base: Holding | None, now: dt.datetime) -> Holding:
    """S-116-6: RUNNING naming each live session, or what the first found says when it stalled or waits"""
    if base is None:
        raise ValueError("a tick at max_sessions found no session running")
    note = "" if base.action is Action.RUNNING else f"; {base.reason}"
    return replace(base, reason=f"{running.line(now)}{note}")


def naming(reason: str, running: LiveSessions | None, now: dt.datetime, paused: bool = False) -> str:
    """A tick's reason beside its live sessions; a paused one says it leaves them running (S-116-14)"""
    if running is None or not running.count:
        return reason
    if paused:
        return f"{reason}; still running, left to end on their own: {running.left(now)}"
    return f"{reason}; {running.line(now)}"
