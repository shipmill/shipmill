"""A tick as it is recorded and printed (specs 048, 113 and 116; spec 173, slice 17): its decision and launches,
what it knew beside them, and what ran after"""

import datetime as dt
from dataclasses import dataclass, replace

from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import (
    ERROR,
    Action,
    CatchUp,
    Failing,
    LiveRecord,
    NotTaken,
    Phases,
    PrecheckRun,
    PruneRun,
    ReadsAs,
    Refused,
    SandboxRefused,
    SweepMark,
    Switch,
    TickRecord,
    WalkRun,
)
from shipmill.domain.gate.launched import TickLaunch
from shipmill.domain.gate.session_waits import Waiting
from shipmill.domain.gate.tick_items import TickItems
from shipmill.domain.gate.watch_plugin import USER_INSTALL
from shipmill.domain.gate.worktrees import Judged

FAILING = frozenset({Action.CLAUDE_AUTH, Action.GITHUB_AUTH, Action.PLUGIN_MISSING})
"""Spec 048: a tick with one of these decisions fails, exits 2, and counts in tick.json's run"""

WAITS_SHOWN = frozenset({Action.QUIET, Action.UNCHANGED})  # #2486: the lines that end with what waits


@dataclass(frozen=True, slots=True)
class TickTold:
    """What a tick's reads tell of the tick, whatever it decided or failed on: the config keys it ran without
    (S-052-10), whose budget its reads drew on (spec 093), its pre-check (S-103-11), the issues its tier 6 read
    found patched wrong (S-103-21), and its re-exec on the plugin's version (D-164)"""

    refused: tuple[Refused, ...] = ()
    reads_as: ReadsAs | None = None
    precheck: PrecheckRun | None = None
    drift: tuple[int, ...] = ()
    switched: Switch | None = None


@dataclass(frozen=True, slots=True)
class TickBeside:
    """What a tick reads of its state folder beside its decision, and decides nothing by: the tools the last
    session was denied (S-095-7), what its sandbox refused (S-087-14), the live sessions above max_sessions 1
    (S-116-16), the issues a walk can't take (#2486) and the open items (S-149-10)"""

    denied: tuple[str, ...] = ()
    sandbox_refused: SandboxRefused | None = None
    live: LiveRecord | None = None
    not_taken: NotTaken | None = None
    items: TickItems | None = None


@dataclass(frozen=True, slots=True)
class TickReport:
    """The tick whole. walk: how far its walk went and what its pre-check did, None when it ran neither. prune,
    pruned, catch_up and history_error are what ran after the decision, which none of them changes (D-56)"""

    launch: TickLaunch
    waiting: tuple[Waiting, ...]
    told: TickTold
    beside: TickBeside
    walk: WalkRun | None = None
    prune: PruneRun = PruneRun(False)
    pruned: tuple[Judged, ...] = ()
    catch_up: CatchUp | None = None
    history_error: str | None = None

    @property
    def decision(self) -> TickDecision:
        return self.launch.chosen.decision

    @property
    def failing(self) -> bool:
        return self.decision.action in FAILING

    @property
    def fix(self) -> str | None:
        """A failing decision's fix, as its reason ends with it"""
        checks, action = self.decision.checks, self.decision.action
        if action is Action.CLAUDE_AUTH and checks.login is not None:
            return checks.login.fix
        if action is Action.GITHUB_AUTH and checks.github is not None:
            return checks.github.fix
        return USER_INSTALL if action is Action.PLUGIN_MISSING else None


def said_beside(launch: TickLaunch, beside: TickBeside, now: dt.datetime) -> TickLaunch:
    """The launch with its decision as the tick prints it: running names the newest live session (S-116-16), and a
    line that starts nothing ends with what waits, and how old that read is (#2486)"""
    decision = launch.chosen.decision
    if decision.running is not None and beside.live is not None and beside.live.sessions:
        decision = replace(decision, running=beside.live.sessions[0].running)
    if beside.not_taken is not None and decision.action in WAITS_SHOWN:
        shown = beside.not_taken.line(now)
        decision = decision if shown is None else replace(decision, reason=f"{decision.reason}; {shown}")
    return replace(launch, chosen=replace(launch.chosen, decision=decision))


def failing_run(previous: TickRecord | None, now: dt.datetime) -> Failing:
    """A failing tick after a failing one counts one more in its run; after any other it starts one"""
    before = None if previous is None else previous.failing
    return Failing(now, 1) if before is None else Failing(before.since, before.count + 1)


def recorded(report: TickReport, previous: TickRecord | None, now: dt.datetime, phases: Phases) -> TickRecord:
    """tick.json for a decision (S-048-9). A refused key or a sandbox's refusal never makes a tick fail"""
    decision, told, beside, walk = report.decision, report.told, report.beside, report.walk
    return TickRecord(
        now,
        decision.action.value,
        decision.reason,
        report.fix,
        failing_run(previous, now) if report.failing else None,
        decision.running,
        decision.in_flight,
        told.refused,
        told.reads_as,
        told.precheck,
        beside.sandbox_refused,
        report.launch.chosen.grant,
        told.drift,
        beside.live,
        SweepMark(False) if walk is None else SweepMark(walk.sweep, walk.backoff),
        phases,
        switched=told.switched,
        not_taken=beside.not_taken,
        items=None if beside.items is None else beside.items.record(),
    )


def errored(
    line: str, fix: str, told: TickTold, previous: TickRecord | None, now: dt.datetime, phases: Phases
) -> TickRecord:
    """tick.json for a tick an error ended: its first line, its fix, and what it read before"""
    run = failing_run(previous, now)
    return TickRecord(
        now,
        ERROR,
        line,
        fix,
        run,
        refused=told.refused,
        reads_as=told.reads_as,
        precheck=told.precheck,
        phases=phases,
        switched=told.switched,
    )
