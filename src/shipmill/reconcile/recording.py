"""One run of the gate (spec 173, slice 17): the tick, its launch, its record, then what follows it. tick.json is
written once the decision stands and again with what ran after it; the prune, the sessions' worktrees, the catch-up
and the journal change neither the decision nor the exit code (D-56, S-173-24)"""

import datetime as dt
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import (
    PHASES,
    Action,
    After,
    CatchUp,
    LiveRecord,
    NotTaken,
    Phases,
    SandboxRefused,
    TickRecord,
    WalkRun,
)
from shipmill.domain.gate.host import Checkout, Worktrees
from shipmill.domain.gate.host_pause import LIMIT_HELD
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.launched import OneLaunch, SessionBegun, TickLaunch
from shipmill.domain.gate.tick_items import still_items
from shipmill.domain.gate.tick_report import TickBeside, TickReport, TickTold, errored, recorded, said_beside
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.worktrees import Judged
from shipmill.domain.items.item_rules import Roles
from shipmill.ops.checkout import catch_up_step
from shipmill.ops.gate_prune import PruneFile, prune_step
from shipmill.ops.limit_report import first_line
from shipmill.ops.worktrees import Say, clear_sessions
from shipmill.reconcile.deciding import NO_WALK
from shipmill.reconcile.journal import JournalPort, journal_step
from shipmill.reconcile.launching import LaunchPorts, launch_all
from shipmill.reconcile.tick import tick
from shipmill.reconcile.tick_ports import Ended, Given, Ports

DRY_RUN_FIX = "shipmill gate --dry-run"  # an error's fix when it names none: the same tick, printing it again


@dataclass(slots=True)
class PhaseClock:
    """#2484: the seconds of each phase a tick ran, a phase that runs more than once added up"""

    timer: Callable[[], float] = time.monotonic
    _seconds: dict[str, float] = field(default_factory=dict)

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        if name not in PHASES:
            raise ValueError(f"no phase {name!r}")
        start = self.timer()
        try:
            yield
        finally:
            self._seconds[name] = self._seconds.get(name, 0.0) + max(0.0, self.timer() - start)

    def drop(self, name: str) -> None:
        """A phase timed only to find it had nothing to do didn't run"""
        self._seconds.pop(name, None)

    def phases(self) -> Phases:
        return Phases(tuple((name, self._seconds[name]) for name in PHASES if name in self._seconds))


@dataclass(frozen=True, slots=True)
class UnreadSandbox:
    """S-087-14: a sandboxed session whose end no tick read yet, and what its sandbox refused"""

    session: str
    refused: SandboxRefused | None


class RunFiles(PruneFile, Protocol):
    """The state files a run of the gate reads and leaves beside its tick's own"""

    def tick(self) -> TickRecord | None: ...

    def keep_tick(self, record: TickRecord) -> None: ...

    def unread_sandbox(self) -> UnreadSandbox | None: ...

    def keep_sandbox_read(self, session: str) -> None: ...

    def denied(self, session: str) -> tuple[str, ...]:
        """S-095-7: each tool the session was denied and no tick recorded yet, recorded and said once. A dry run
        says it would"""
        ...

    def live(self) -> LiveRecord | None:
        """S-116-16: every live session as the tick leaves gate.json, None at max_sessions 1"""
        ...

    def not_taken(self) -> NotTaken | None:
        """#2486: from the snapshot this tick's tier 6 read patched, a dry run's in its scratch (S-141-8)"""
        ...

    def snapshot(self) -> tuple[Snapshot | None, Roles | None]: ...

    def running(self) -> Collection[str]:
        """The sessions gate.json holds that still run"""
        ...


@dataclass(frozen=True, slots=True)
class RunPorts:
    """What a run of the gate does around its tick. told: what the tick's reads tell so far, asked again once it
    ended; prune_hours: read only once a prune is on record; judge: every worktree as the prune leaves it, or on a
    dry run would; catch_up: [agents] catch_up, None where the gate runs none"""

    files: RunFiles
    journal: JournalPort
    told: Callable[[], TickTold]
    phases: PhaseClock
    prune_hours: Callable[[], int]
    judge: Callable[[bool], Sequence[Judged]]
    trees: Worktrees
    checkout: Checkout
    catch_up: Callable[[], bool] | None
    clock: Callable[[], dt.datetime]
    say: Say


def run[Box](ports: Ports, launch: LaunchPorts[Box], around: RunPorts, given: Given) -> TickReport:
    """The gate's run. A tick a shipmill error ends records ERROR with its fix, on tick.json and in the journal, and
    the error goes on; any other exception records nothing (S-048-9)"""
    previous = None if given.dry_run else around.files.tick()  # malformed, it fails the tick before it acts
    begun: list[SessionBegun] = []
    try:
        before = ports.launches.load()  # S-116-12: the sessions whose end the tick may record
        unread = around.files.unread_sandbox()
        report = decide(ports, launch, around, given, unread, begun)
    except ShipmillError as exc:
        if not given.dry_run:
            phases = around.phases.phases()
            failed = errored(first_line(exc), exc.fix or DRY_RUN_FIX, around.told(), previous, given.now, phases)
            around.files.keep_tick(failed)
            journal_step(around.journal, failed, around.clock(), None, begun)
        raise
    record: TickRecord | None = None
    if not given.dry_run:
        if unread is not None:  # the next tick reads it no more
            around.files.keep_sandbox_read(unread.session)
        record = recorded(report, previous, given.now, around.phases.phases())
        around.files.keep_tick(record)
    report = after(around, given, before, report)
    if record is None:
        return report
    record = replace(record, phases=around.phases.phases(), after=After(report.prune, report.catch_up))
    around.files.keep_tick(record)
    return replace(report, history_error=journal_step(around.journal, record, around.clock(), report))


def decide[Box](
    ports: Ports,
    launch: LaunchPorts[Box],
    around: RunPorts,
    given: Given,
    unread: UnreadSandbox | None,
    begun: list[SessionBegun],
) -> TickReport:
    """The tick and its launch, then what its state folder says beside them. begun: the sessions it starts"""
    found = tick(ports, given)
    if isinstance(found, Ended):
        done = TickLaunch(OneLaunch(found.decision))
    else:
        done = launch_all(ports, launch, given, found, begun)
    files, decision = around.files, done.chosen.decision
    session = ended_session(ports, decision)
    denied = () if session is None else files.denied(session)
    live, not_taken = files.live(), files.not_taken()
    items = None if decision.walk is None else decision.walk.items
    if items is None:  # S-149-10: a tick that didn't walk: the issues of snapshot.json alone
        items = still_items(given.repo, *files.snapshot())
    beside = TickBeside(denied, None if unread is None else unread.refused, live, not_taken, items)
    told = around.told()
    return TickReport(said_beside(done, beside, given.now), found.waiting, told, beside, walk_run(decision, told))


def ended_session(ports: Ports, decision: TickDecision) -> str | None:
    """The last session that ended: the dead one this tick read, else the last that ended with a result"""
    if decision.facts.dead is not None:
        return decision.facts.dead.session
    result = ports.files.last_result()
    return None if result is None else result.session


def walk_run(decision: TickDecision, told: TickTold) -> WalkRun | None:
    run = None if decision.walk is None or decision.walk.said.run is NO_WALK else decision.walk.said.run
    return run if told.precheck is None else replace(run or NO_WALK, precheck=told.precheck)


def after(around: RunPorts, given: Given, before: Launches | None, report: TickReport) -> TickReport:
    """D-56: the prune when due, held or not, save after a tick GitHub's limit paused (S-114-9), then the
    worktrees of the sessions that ended, one of which it may free (S-116-12), then the default branch's
    catch-up (#886)"""
    phases = around.phases
    limited = report.decision.action is Action.PAUSED and report.decision.reason.startswith(LIMIT_HELD)
    with phases.timed("prune"):
        prune, pruned = prune_step(around.files, around.prune_hours, around.judge, given.now, given.dry_run, limited)
    if not prune.ran:
        phases.drop("prune")
    if not given.dry_run:
        known = () if before is None else (before.newest, *before.others)
        named = [one.session for one in known if one.worktree is not None]
        clear_sessions(around.trees, named, around.files.running, prune.ran, around.say)
    caught: CatchUp | None = None
    if around.catch_up is not None:
        with phases.timed("catch_up"):
            caught = catch_up_step(around.checkout, around.catch_up, given.dry_run)
        if caught is None:
            phases.drop("catch_up")
    return replace(report, prune=prune, pruned=pruned, catch_up=caught)
