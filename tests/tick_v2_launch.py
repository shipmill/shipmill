"""v2's launch, record and journal behind the old gate's parameters (spec 173, slice 17): the ports they start
sessions and write through, built of what a golden case gives `gate`, and the report as the old gate's return.
Slice 18 builds the same ports in `commands`; slice 22 deletes this file"""

import datetime as dt
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import gate as old
from shipmill import history as journal
from shipmill.domain.gate.change_check import Source
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.decision import PluginRead
from shipmill.domain.gate.gate_records import (
    End,
    LiveRecord,
    NotTaken,
    PrecheckRun,
    PruneRecord,
    SessionEnd,
    TickLine,
    TickRecord,
    Unpushed,
)
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.prompt import StateScripts
from shipmill.domain.gate.session_launch import session_name
from shipmill.domain.gate.tick_journal import LogResult, TickEntry
from shipmill.domain.gate.tick_report import TickReport, TickTold
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.worktrees import Judged
from shipmill.domain.items.item_rules import Roles
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.sandbox import Sandbox
from shipmill.host.sandbox_grant import Grant
from shipmill.host.session_sandbox import item_granting
from shipmill.host.worktrees import GitWorktrees
from shipmill.host.worktrees import unpushed as unpushed_trees
from shipmill.ops.claim import HOLDER_ENV
from shipmill.ops.session_start import Confined, HeadlessStart
from shipmill.policy.agents import AgentsConfig, checked, sessions_cap
from shipmill.policy.refused_key import RefusedKey
from shipmill.reconcile.launching import LaunchPorts, WalkRead
from shipmill.reconcile.recording import PhaseClock, RunPorts, UnreadSandbox, run
from shipmill.reconcile.state_read import Drifting, Snapshotted, StateRead
from shipmill.reconcile.tick_ports import Given
from shipmill.refused import Refusal
from shipmill.store import gate_records, gate_snapshot, session_waits, walk_records
from shipmill.store.gate_records import HANDED, load_handed
from shipmill.store.launches import RECORD, load_launches
from shipmill.store.live_sessions import live_record, live_sessions
from shipmill.store.session_log import SESSIONS, SessionLog
from shipmill.store.tick_journal import entry_record, log_result
from shipmill.verify import Planned, Verified

from . import tick_v2
from .tick_v2 import Call, Plugin, ports

WALK_FILES = (walk_records.CURSOR, HANDED, walk_records.LISTED)


@dataclass(frozen=True, slots=True)
class Starts:
    call: Call
    host: Callable[[], str]

    @property
    def name(self) -> str:
        return f"{session_name(self.call.repo)} {self.call.now:%Y-%m-%d %H:%M}"

    def env(self, holder: Holder | None) -> Mapping[str, str] | None:
        given: Mapping[str, str] | None = self.call.env
        return given if holder is None else {**(given or {}), HOLDER_ENV: str(holder)}

    def attached(self, text: str, holder: Holder | None) -> str:
        c = self.call
        return c.claude.launch(c.git.root, self.name, text, self.env(holder), c.token)

    def headless(self, start: HeadlessStart[Sandbox]) -> int:
        c, folder = self.call, self.call.git.root if start.tree is None else start.tree
        log = SessionLog.of(c.state, str(start.session)).path
        env = self.env(start.holder)
        return c.claude.start(
            folder, self.name, start.text, start.session, log, env, c.token, maintainer=self.host(), sandbox=start.box
        )

    def process(self, pid: int) -> Process:
        return Process(pid, self.call.started(pid))

    def stop(self, session: str) -> None:
        self.call.claude.stop(session)

    def confined(self, number: int | None, bot_login: str | None, tree: Path | None) -> Confined[Sandbox] | None:
        c = self.call
        if c.sandbox is None:
            return None
        grant: list[Grant] = []
        numbers = None if number is None else (number,)
        granting = None if c.grants is None else item_granting(numbers, c.grants, bot_login, grant)
        box = c.sandbox(c.env, granting) if tree is None else c.sandbox(c.env, granting, tree)
        return Confined(box, tuple(grant[0].lines) if grant else ())

    def clear_drafts(self) -> None:
        old.clear_drafts(self.call.git.root)


@dataclass(frozen=True, slots=True)
class LaunchedFiles:
    call: Call

    @property
    def snapshot(self) -> Path:
        return self.call.state.absolute() / gate_snapshot.SNAPSHOT

    def keep_snapshot(self, read: WalkRead) -> None:
        kept = tuple(one.record() for one in read.reads)
        gate_snapshot.save_snapshot(
            self.snapshot, self.call.now, read.flags, kept, read.tiers, read.rows, read.sweep_rows
        )

    def log(self, session: str) -> Path:
        return SessionLog.of(self.call.state, session).path

    def log_end(self, session: str) -> dt.datetime | None:
        log = self.log(session)
        return dt.datetime.fromtimestamp(log.stat().st_mtime, tz=dt.UTC) if log.is_file() else None

    def put_back(self) -> Callable[[], None]:
        state = self.call.state
        kept = {name: (state / name).read_bytes() for name in WALK_FILES if (state / name).is_file()}
        return partial(old.restored, state, kept)


@dataclass(frozen=True, slots=True)
class Facts:
    call: Call

    def scripts(self, plugin: PluginRead | None) -> StateScripts:
        return old.state_scripts(plugin.raw if isinstance(plugin, Plugin) else None)

    def product_gh(self, plugin: PluginRead | None) -> str | None:
        return old.product_gh(self.call.git.root, plugin.raw if isinstance(plugin, Plugin) else None)


@dataclass(frozen=True, slots=True)
class Made:
    found: Verified
    path: Path

    def line(self) -> str:
        return self.found.line()

    def save(self) -> None:
        self.found.save(self.path)


@dataclass(frozen=True, slots=True)
class PlannedCheck:
    planned: Planned
    path: Path
    now: dt.datetime

    @property
    def fingerprint(self) -> str:
        return self.planned.fingerprint

    def run(self) -> Made:
        return Made(Verified(self.fingerprint, self.now, tuple(self.planned.run()), None), self.path)


@dataclass(frozen=True, slots=True)
class Verify:
    call: Call

    @property
    def path(self) -> Path:
        return self.call.state / old.VERIFY

    def prior(self) -> Verified | None:
        return Verified.load(self.path)

    def plan(self, commands: tuple[str, ...]) -> PlannedCheck:
        return PlannedCheck(self.call.verify(commands), self.path, self.call.now)


def launch_ports(call: Call, host: Callable[[], str]) -> LaunchPorts[Sandbox]:
    new_session: Callable[[], uuid.UUID] = call.new_session
    return LaunchPorts(
        Starts(call, host),
        LaunchedFiles(call),
        Facts(call),
        GitWorktrees(call.git),
        None if call.verify is None else Verify(call),
        lambda: None if call.pauses is None else call.account,
        new_session,
        call.clock,
        old.to_stderr,
    )


@dataclass(frozen=True, slots=True)
class RunFiles:
    call: Call
    config: Callable[[], Any]
    kept: Callable[[], Path]

    @property
    def state(self) -> Path:
        return self.call.state

    def tick(self) -> TickRecord | None:
        return gate_records.load_tick(self.state / gate_records.TICK)  # R-16: its refusals as written

    def keep_tick(self, record: TickRecord) -> None:
        gate_records.save_tick(self.state / gate_records.TICK, record)

    def unread_sandbox(self) -> UnreadSandbox | None:
        last = old.unread_sandboxed(self.state, self.call.started)
        return None if last is None else UnreadSandbox(last.session, SessionLog.of(self.state, last.session).refused())

    def keep_sandbox_read(self, session: str) -> None:
        session_waits.save_sandbox_read(self.state / session_waits.SANDBOX_READ, session)

    def denied(self, session: str) -> tuple[str, ...]:
        def denials(state: Path, one: str) -> Any:
            return SessionLog.of(state, one).denials()

        return session_waits.denied_step(self.state, session, denials, self.call.now, self.call.dry_run)

    def live(self) -> LiveRecord | None:
        return live_record(self.state, self.call.started, self.call.now, lambda: sessions_cap(self.config()))

    def not_taken(self) -> NotTaken | None:
        return gate_snapshot.not_taken(self.kept() / gate_snapshot.SNAPSHOT)

    def snapshot(self) -> tuple[Snapshot | None, Roles | None]:
        found = gate_snapshot.snapshot_of(self.kept() / gate_snapshot.SNAPSHOT)
        return found, None if found is None else gate_snapshot.snapshot_roles(found)

    def prune(self) -> PruneRecord | None:
        return gate_records.load_prune(self.state / gate_records.PRUNE)

    def keep_prune(self, record: PruneRecord) -> None:
        gate_records.save_prune(self.state / gate_records.PRUNE, record)

    def running(self) -> Collection[str]:
        return old.running_launches(load_launches(self.state / RECORD), self.call.started, self.call.now)


@dataclass(frozen=True, slots=True)
class EndedLog:
    log: SessionLog
    begun: dt.datetime
    repo: str

    @property
    def fix(self) -> str:
        return f"tail -n 20 {self.log.path}"

    def written(self) -> dt.datetime:
        return self.log.written(self.begun)

    def result(self) -> LogResult:
        return log_result(self.log.events(self.log.lines()) if self.log.streams() else [])

    def end(self) -> End:
        return self.log.end(stopped=False)

    def touched(self) -> tuple[int, ...]:
        return self.log.touched(self.repo)


@dataclass(frozen=True, slots=True)
class Journal:
    call: Call
    trees: Callable[[dt.datetime, dt.datetime], Sequence[Unpushed]]

    @property
    def ticks_file(self) -> Path:
        return self.call.state / journal.TICKS

    @property
    def ends_file(self) -> Path:
        return self.call.state / journal.SESSIONS_JOURNAL

    def launches(self) -> Launches | None:
        return load_launches(self.call.state / RECORD)

    def running(self, launches: Launches) -> Collection[str]:
        nobody: tuple[Launch, ...] = live_sessions(launches, (), self.call.started, 1).own
        return {one.session for one in nobody}

    def states(self) -> Mapping[str, int] | None:
        return gate_snapshot.state_counts(self.call.state / gate_snapshot.SNAPSHOT)

    def add_tick(self, entry: TickEntry) -> None:
        journal.append(self.ticks_file, entry_record(entry))

    def ticks(self) -> Sequence[TickLine]:
        return journal.load_ticks(self.ticks_file)

    def ends(self) -> Mapping[str, SessionEnd]:
        return journal.load_sessions(self.ends_file)

    def add_end(self, end: SessionEnd) -> None:
        journal.append(self.ends_file, end.record())

    def log(self, session: str, begun: dt.datetime) -> EndedLog | None:
        log = SessionLog.of(self.call.state, session)
        return EndedLog(log, begun, self.call.repo) if log.exists else None

    def unpushed(self, begun: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        return self.trees(begun, ended)

    def handed(self) -> Collection[str]:
        return {hand.session for hand in load_handed(self.call.state / HANDED).hands.values()}

    def retain(self, now: dt.datetime, named: Collection[str]) -> None:
        journal.prune_journal(self.ticks_file, "at", now)
        journal.prune_journal(self.ends_file, "launched", now)
        journal.prune_logs(self.call.state / SESSIONS, now, named)


def run_ports(
    call: Call,
    given: Mapping[str, Any],
    told: Callable[[], TickTold],
    phases: PhaseClock,
    kept: Callable[[], Path],
) -> RunPorts:
    """given: the gate's parameters by name, those of its tick in call"""
    prune: Callable[[dt.datetime, bool], Sequence[Judged]] = given["worktrees"]
    return RunPorts(
        RunFiles(call, given["config"], kept),
        Journal(call, call.unpushed),
        told,
        phases,
        given.get("prune_hours") or (lambda: 0),
        lambda dry_run: prune(call.now, dry_run),
        GitWorktrees(call.git),
        GitCheckout(call.git),
        given.get("catch_up"),
        call.clock,
        old.to_stderr,
    )


def as_old(
    report: TickReport, decision: old.Decision
) -> tuple[old.Decision, str | None, tuple[Any, ...], tuple[Any, ...]]:
    """The old gate's return, for `--json` and the lines until slice 18 has v2's"""
    one, told, beside, launch = report.launch.chosen, report.told, report.beside, report.launch
    shown = replace(
        decision,
        verify=one.verify,
        sandbox_grant=one.grant,
        follow=one.follow,
        starts=tuple(old.SessionStart(begun.session, begun.at) for begun in launch.begun),
        ready=launch.ready,
        denied=beside.denied,
        live=beside.live,
        not_taken=beside.not_taken,
        items=beside.items,
        refused=tuple(one for one in told.refused if isinstance(one, RefusedKey)),
        reads_as=told.reads_as,
        sandbox_refused=beside.sandbox_refused,
        switched=told.switched,
        walk=report.walk,
        prune=report.prune,
        catch_up=report.catch_up,
        history_error=report.history_error,
    )
    return shown, one.session, report.waiting, report.pruned


TICK = frozenset(field.name for field in fields(Call)) - {"token", "env", "loaded"}


def gate(**given: Any) -> tuple[old.Decision, str | None, tuple[Any, ...], tuple[Any, ...]]:
    """`shipmill.gate.gate` by v2's run"""
    git, reads, unpushed = given["git"], given.get("reads"), given.get("unpushed", unpushed_trees)
    refused: list[tuple[Refusal, ...]] = []  # of the last config the tick read
    ran: list[PrecheckRun] = []
    sources: list[Source] = []
    phases = PhaseClock(given["timer"])

    def reading() -> AgentsConfig:
        agents: AgentsConfig = given["config"]()
        refused[:] = [agents.refused]
        return agents

    def sourcing(read: StateRead) -> Source:
        found = old.as_source(given["findings"](read))
        sources.append(found)
        return found

    def told() -> TickTold:
        drift = tuple(n for one in sources if isinstance(one, Drifting) for n in one.drift)
        by = None if reads is None else reads.reads_as
        return TickTold(refused[0] if refused else (), by, ran[0] if ran else None, drift, given.get("switched"))

    prechecker = given.get("precheck")
    call = Call(
        **{name: value for name, value in given.items() if name in TICK}
        | {
            "config": checked(reading, given["claude"].args, given.get("sandbox") is not None),
            "findings": sourcing,
            "phases": phases,
            "precheck": None if prechecker is None else old.PrecheckStep(prechecker, given["config"], ran),
            "unpushed": partial(unpushed, git),
        }
    )

    def snapshot_folder() -> Path:
        kept = next((one for one in sources if isinstance(one, Snapshotted)), None)
        return call.state if kept is None else kept.snapshot_at()

    host = old.once(call.login)
    tick = Given(call.repo, call.now, call.dry_run, call.walk_now, call.sweep_now, call.app_key_named)
    around = run_ports(call, given, told, phases, snapshot_folder)
    report = run(ports(call, host), launch_ports(call, host), around, tick)
    return as_old(report, tick_v2.as_old(report.decision))
