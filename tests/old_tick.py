"""What the old cases still read of a tick, over v2's report (spec 173, slice 18): the decision as one record, the
record of `gate --json` and the printed lines by the arguments the old gate's own functions took. Slice 22 deletes
this file with the cases"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from shipmill.app import Identity
from shipmill.commands.gate import (
    CheckoutConfig,
    EndedLog,
    Files,
    HostSide,
    Journal,
    Plugin,
    Prechecker,
    RunFiles,
    first_read,
    prune_trees,
    watched_tier,
)
from shipmill.domain.gate import depends
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.change_check import Changes, Source
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.credential import ClaudeAuth, CredentialKind
from shipmill.domain.gate.decision import (
    Checks,
    Handing,
    TickDecision,
    TickFacts,
    TickWalk,
    WalkDecision,
    WalkSaid,
    walk_decided,
)
from shipmill.domain.gate.gate_records import (
    Action,
    CatchUp,
    End,
    Hand,
    Handed,
    InFlight,
    LiveRecord,
    NotTaken,
    PruneRun,
    ReadsAs,
    Ready,
    Running,
    Switch,
    TickRecord,
    WaitedItem,
    WalkRun,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HostHeld
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.launched import OneLaunch, SessionBegun, TickLaunch
from shipmill.domain.gate.listing import LISTING_VIEWS, Listed
from shipmill.domain.gate.precheck import WHY_SWEEP_NOW, WHY_WALK
from shipmill.domain.gate.prompt import StateScripts
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.start import Room
from shipmill.domain.gate.tick_answer import answer
from shipmill.domain.gate.tick_items import TickItems
from shipmill.domain.gate.tick_journal import TickEntry, noted
from shipmill.domain.gate.tick_report import TickBeside, TickReport, TickTold
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP, Cursor, ListedMark, Questions, StartHeld, Swept
from shipmill.domain.gate.walked import Live, Met, Picked, Walked
from shipmill.domain.gate.watch_row import GateRead, WatchRow
from shipmill.domain.gate.worktrees import Judged, OpenSessions, TreePulls
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import ChangeReads, through_gh
from shipmill.forge.command import run_command
from shipmill.forge.open_pulls import open_pulls
from shipmill.forge.tick_read import TickReads
from shipmill.github import GhCli
from shipmill.github_auth import GitHubAuth
from shipmill.host.git import Git
from shipmill.host.hook_test import HookTest
from shipmill.ops import gate_prune
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.policy.autonomy import Autonomy, Hold
from shipmill.policy.plugin import Loaded
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.requires import running
from shipmill.reconcile import walking
from shipmill.reconcile.deciding import NO_WALK
from shipmill.reconcile.journal import journal_step
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.running import busy
from shipmill.reconcile.state_read import StateRead, WatchState
from shipmill.reconcile.walk import Rows, WalkInput, walk
from shipmill.refused import CATALOGUE
from shipmill.store import gate_records
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.host_pause import HostSeams
from shipmill.store.preflight_pauses import EndSeams, end_reads, held_by_end, noted_by_end
from shipmill.store.session_log import SessionLog
from shipmill.store.tick_reads import ReadsFolder
from shipmill.version import Version
from shipmill.views import gate as view


@dataclass(frozen=True)
class SessionStart:
    session: str
    at: dt.datetime


@dataclass(frozen=True)
class Decision:
    """A tick's report under the names the old cases read"""

    action: Action
    reason: str
    work: tuple[WatchRow, ...] = ()
    stop: tuple[str, ...] = ()
    identity: str | None = None
    follow: str | None = None
    mode: Mode | None = None
    decisions: tuple[Asked, ...] = ()
    asks_as: str | None = None
    loaded: Loaded | None = None
    switched: Switch | None = None
    detached: Detached | None = None
    hooks: HookTest | None = None
    auth: ClaudeAuth | None = None
    github: GitHubAuth | None = None
    dead: Dead | None = None
    credential: CredentialKind = CredentialKind.LOGIN
    prune: PruneRun | None = None
    catch_up: CatchUp | None = None
    walk: WalkRun | None = None
    tier: int | None = None
    subjects: tuple[int, ...] = ()
    idle: tuple[tuple[int, int], ...] = ()
    running: Running | None = None
    in_flight: InFlight | None = None
    refused: tuple[RefusedKey, ...] = ()
    upgrades: str | None = None
    permissions: str | None = None
    verify: str | None = None
    denied: tuple[str, ...] = ()
    reads_as: ReadsAs | None = None
    history_error: str | None = None
    cache_error: str | None = None
    sandbox_refused: object = None
    sandbox_grant: tuple[str, ...] = ()
    questions: Questions | None = None
    wip: Room | None = None
    held: StartHeld | None = None
    more: tuple[Picked, ...] = ()
    live: LiveRecord | None = None
    rows: tuple[WatchRow, ...] = ()
    not_taken: NotTaken | None = None
    starts: tuple[SessionStart, ...] = field(default=(), compare=False)
    ready: tuple[Ready, ...] = field(default=(), compare=False)
    listing: Listed | None = None
    items: TickItems | None = None
    report: TickReport | None = field(default=None, compare=False, repr=False)

    def told(self) -> TickReport:
        """The report it reads, which `gate --json` and the lines are written from"""
        return _made(self) if self.report is None else self.report


def of_report(report: TickReport) -> tuple[Decision, str | None, tuple[Waiting, ...], tuple[Judged, ...]]:
    """The old gate's return: the decision, the launched session, the waiting ones and the pruned worktrees"""
    found, one, told, beside = report.decision, report.launch.chosen, report.told, report.beside
    facts, handing, walked, checks = found.facts, found.handing, found.walk, found.checks
    taken = () if walked is None or walked.taken is None else (walked.taken,)
    decision = Decision(
        found.action,
        found.reason,
        taken if handing is None else (handing.item,),
        identity=found.writes_as,
        follow=one.follow,
        mode=None if facts.headless is None else Mode.HEADLESS if facts.headless else Mode.INTERACTIVE,
        asks_as=found.asks_as,
        loaded=checks.plugin.raw if isinstance(checks.plugin, Plugin) else None,
        switched=told.switched,
        detached=facts.detached,
        hooks=checks.hooks if isinstance(checks.hooks, HookTest) else None,
        auth=checks.login,
        github=checks.github if isinstance(checks.github, GitHubAuth) else None,
        dead=facts.dead,
        credential=facts.credential,
        prune=report.prune,
        catch_up=report.catch_up,
        walk=report.walk,
        running=found.running,
        in_flight=found.in_flight,
        refused=tuple(key for key in told.refused if isinstance(key, RefusedKey)),
        verify=one.verify,
        denied=beside.denied,
        reads_as=told.reads_as,
        history_error=report.history_error,
        sandbox_refused=beside.sandbox_refused,
        sandbox_grant=one.grant,
        live=beside.live,
        not_taken=beside.not_taken,
        starts=tuple(SessionStart(begun.session, begun.at) for begun in report.launch.begun),
        ready=report.launch.ready,
        items=beside.items,
        report=report,
    )
    if handing is not None:
        decision = replace(
            decision,
            stop=handing.finished,
            tier=handing.tier,
            subjects=handing.subjects,
            idle=handing.idle,
            more=handing.more,
        )
    if walked is not None:
        said = walked.said
        decision = replace(
            decision,
            decisions=walked.asked,
            upgrades=said.upgrades,
            permissions=said.permissions,
            cache_error=walked.unkept,
            questions=said.questions,
            wip=said.wip,
            held=said.held,
            rows=walked.rows,
            listing=walked.listing,
        )
    return decision, one.session, report.waiting, report.pruned


def _whole(
    decision: Decision, launched: str | None, waiting: Sequence[Waiting], pruned: Sequence[Judged]
) -> TickReport:
    """The report the decision reads, with the session, the waiting ones and the worktrees a case names"""
    report = _launched(decision.told(), launched)
    chosen, walked = report.launch.chosen, report.decision.walk
    if walked is not None and walked.listing is not decision.listing:
        told = replace(chosen.decision, walk=replace(walked, listing=decision.listing))
        report = replace(report, launch=replace(report.launch, chosen=replace(chosen, decision=told)))
    return replace(report, waiting=tuple(waiting), pruned=tuple(pruned))


def _launched(report: TickReport, session: str | None) -> TickReport:
    """The report, its launch the session the case names"""
    chosen = replace(report.launch.chosen, session=session)
    return replace(report, launch=replace(report.launch, chosen=chosen))


def tick_record(
    decision: Decision, launched: str | None, waiting: Sequence[Waiting], pruned: Sequence[Judged], dry_run: bool
) -> dict[str, object]:
    return answer(_whole(decision, launched, waiting, pruned), dry_run)


def tick_lines(
    decision: Decision,
    launched: str | None,
    waiting: Sequence[Waiting],
    pruned: Sequence[Judged],
    dry_run: bool,
    by: str = LISTING_VIEWS[0],
) -> list[str]:
    return view.tick_lines(_whole(decision, launched, waiting, pruned), dry_run, by)


def load_tick(path: Path) -> TickRecord | None:
    return gate_records.load_tick(path, CATALOGUE)


def walked_decision(found: Walked, sessions: Sequence[Session], retry: dt.timedelta, land: Autonomy) -> Decision:
    return _of_walk(walk_decided(found, NO_WALK, sessions, retry, land is not Autonomy.OBSERVE))


def _of_walk(found: WalkDecision) -> Decision:
    handing, said = found.handing, found.said
    taken = () if found.taken is None else (found.taken,)
    decision = Decision(found.action, found.reason, taken, questions=said.questions, wip=said.wip, held=said.held)
    if handing is None:
        return decision
    return replace(
        decision,
        work=(handing.item,),
        stop=handing.finished,
        tier=handing.tier,
        subjects=handing.subjects,
        idle=handing.idle,
        more=handing.more,
    )


def decide(
    findings: Sequence[WatchRow],
    sessions: Sequence[Session],
    last: Launch | None,
    now: dt.datetime,
    retry: dt.timedelta,
    land: Autonomy = Autonomy.PROPOSE,
    questions: int | None = None,
) -> Decision:
    """What a tick does about rows read whole: a session that works or waits holds it, else its walk decides,
    the last launch's item the one handed"""
    holding = busy(sessions, last, now)
    if holding is not None:
        return Decision(holding.action, holding.reason, running=holding.running)
    handed = Handed() if last is None else Handed({last.fingerprint: Hand(GateSession(last.session), last.at)})
    rows = Rows(tuple(findings))
    changes = rows.changes(None)
    swept = Swept(now, tuple(rows.sweep(changes)), None)
    lands = land is not Autonomy.OBSERVE
    found = walk(WalkInput(rows, changes, swept, handed, now, retry, lands, questions=questions))
    return walked_decision(found, sessions, retry, land)


# -- a decision made by hand -------------------------------------------------------------------------


def _made(decision: Decision) -> TickReport:
    """The report of a decision a test makes by hand, with no launch"""
    run = NO_WALK if decision.walk is None else decision.walk
    handing = None
    if decision.action is Action.LAUNCH and decision.work:
        handing = Handing(decision.work[0], decision.tier or 6, decision.subjects)
    said = WalkSaid(run)
    walked = None if decision.walk is None else TickWalk(said, rows=decision.rows, unkept=decision.cache_error)
    found = TickDecision(
        decision.action,
        decision.reason,
        TickFacts(decision.credential),
        decision.running,
        walked,
        handing,
        checks=Checks(decision.auth, decision.github, None, decision.hooks),
    )
    beside = TickBeside(not_taken=decision.not_taken)
    begun = tuple(SessionBegun(one.session, one.at) for one in decision.starts)
    launch = TickLaunch(OneLaunch(found), begun=begun, ready=decision.ready)
    report = TickReport(launch, (), TickTold(), beside, decision.walk)
    return report if decision.prune is None else replace(report, prune=decision.prune)


def decision_fix(decision: Decision) -> str | None:
    return decision.told().fix


# -- one step or one read of the tick, by the old function's arguments ----------------------------------


def _tick(state: Path, now: dt.datetime, dry_run: bool = False, **given: Any) -> Any:
    """As much of a `Tick` as one of its ports reads"""
    return SimpleNamespace(state=state, now=now, dry_run=dry_run, **given)


class _UntouchedLog(EndedLog):
    def touched(self) -> Any:
        return None


@dataclass(frozen=True)
class _OfSeveral(Journal):
    """A launch of several items at once, which only a decision a test makes by hand is"""

    work: Sequence[WatchRow] = ()

    def add_tick(self, entry: TickEntry) -> None:
        Journal.add_tick(self, replace(entry, findings=noted(self.work)))


class _OfNoRepo(Journal):
    def log(self, session: str, begun: dt.datetime) -> EndedLog | None:
        found = SessionLog.of(self.tick.state, session)
        return _UntouchedLog(found, begun, "") if found.exists else None


def history_step(
    state: Path,
    record: TickRecord,
    ended: dt.datetime,
    decision: Decision | None,
    launched: str | None,
    started: Callable[[int], str | None] = lambda pid: None,
    repo: str | None = None,
) -> str | None:
    """The journal's step after tick.json. repo None, which no tick has: the ends name no touched item"""
    given = _tick(state, ended, started=started, repo=repo, git=None, unpushed=lambda *_: ())
    port = Journal(given) if repo is not None else _OfNoRepo(given)
    if decision is not None and len(decision.work) > 1:
        port = _OfSeveral(given, decision.work)
    report = None
    if decision is not None:
        report = _launched(decision.told(), launched)
    return journal_step(port, record, ended, report)


def prune_step(
    path: Path,
    hours: Callable[[], int],
    prune: Callable[[dt.datetime, bool], Sequence[Judged]],
    now: dt.datetime,
    dry_run: bool,
) -> tuple[PruneRun, tuple[Judged, ...]]:
    return gate_prune.prune_step(_run_files(path.parent), hours, lambda dry: prune(now, dry), now, dry_run)


def _run_files(state: Path) -> RunFiles:
    return RunFiles(_tick(state, dt.datetime.now(dt.UTC)))


type Gh = Callable[..., str]
type Reader = Callable[[list[str], Mapping[str, str] | None, Mapping[str, object]], GateRead]


def watch_state(
    repo: str,
    workspace: Path,
    read: StateRead,
    state: Path,
    now: dt.datetime,
    gh: Gh = run_command,
    reader: Reader = watched_tier,
    env: Callable[[], Mapping[str, str] | None] = lambda: None,
    dry_run: bool = False,
) -> WatchState:
    """The tick's state read, over a test's own gh and its own reader of a tier"""
    graphql, rest = through_gh(lambda cmd: gh(cmd, workspace))
    return WatchState(
        repo,
        workspace,
        read,
        now,
        ChangeReads(repo, graphql, rest, now, read.bot_login, read.trusted_only),
        CheckoutConfig(workspace),
        ReadsFolder(state, dry_run=dry_run, copied=(SNAPSHOT,)),
        SNAPSHOT,
        reader,
        env,
        CURSOR_OVERLAP,
    )


def tick_state(
    repo: str,
    workspace: Path,
    state: Path,
    now: dt.datetime,
    reads: TickReads,
    gh: Gh = run_command,
    reader: Reader = watched_tier,
    dry_run: bool = False,
) -> Callable[[StateRead], WatchState]:
    """The same, each read in the environment the tick's reads give it"""

    def source(read: StateRead) -> WatchState:
        def told(cmd: list[str], cwd: Path) -> str:
            return gh(cmd, cwd, reads.env())

        return watch_state(repo, workspace, read, state, now, told, reader, reads.env, dry_run)

    return source


def _gh_in(workspace: Path, env: Mapping[str, str] | None) -> GhCli:
    return GhCli(workspace, env=env)


def tick_hold(
    workspace: Path, reads: TickReads, cli: Callable[[Path, Mapping[str, str] | None], Any] = _gh_in
) -> Callable[[], Hold]:
    return lambda: Hold.read(cli(workspace, reads.env()))


def bucket_held(seams: HostSeams, bucket: Bucket, now: dt.datetime, dry_run: bool) -> HostHeld | None:
    return HostSide(_tick(seams.folder, now, dry_run), seams, bucket).at_limit()


def prechecked(
    prechecker: Prechecker,
    repo: str,
    state: Path,
    settings: Callable[[], AgentsConfig],
    sessions: Sequence[Session],
    started: Callable[[int], str | None],
    now: dt.datetime,
    forced: tuple[str, ...],
) -> Prechecked:
    given = _tick(
        state,
        now,
        repo=repo,
        config=settings,
        started=started,
        upgrades=None,
        permissions=None,
        version=running,
        prechecked=None,
    )
    return first_read(given, prechecker, sessions, WHY_WALK in forced, WHY_SWEEP_NOW in forced)


# -- the change check and walk -----------------------------------------------------------------------


@dataclass(frozen=True)
class ListingWalk:
    decided: Walked
    listed: Walked
    trace: Mapping[int, Met]
    changes: Changes
    pull_waits: Mapping[int, tuple[ItemRef, ...]]
    lands: bool
    retry: dt.timedelta
    idle_days: int


@dataclass(frozen=True)
class Ticked:
    decision: Decision
    changes: Changes
    cursor: Cursor | None
    swept: Swept | None
    handed: Handed
    rows: tuple[WatchRow, ...]
    hand: Hand | None
    sweep_rows: tuple[WatchRow, ...] = ()
    listed: ListedMark | None = None
    unlisted: bool = False
    listing: ListingWalk | None = None
    walked: ListingWalk | None = None


def tick_walk(
    source: Source,
    state: Path,
    sessions: Sequence[Session],
    last: Launch | None,
    dead: Dead | None,
    capped: bool,
    now: dt.datetime,
    retry: dt.timedelta,
    sweep_hours: int,
    land: Autonomy,
    walk_now: bool = False,
    sweep_now: bool = False,
    ends: Callable[[str], End | None] | None = None,
    idle_days: int = 0,
    *,
    repo: str,
    claimed: Callable[[], Mapping[int, Claim]] | None = None,
    questions: int | None = None,
    listing: Callable[[], Listing] | None = None,
    listing_walk: bool = False,
    live: Live | None = None,
    room: int = 1,
) -> Ticked:
    """The change check, the sweep when due, then the walk, over the state folder's own files"""
    lands = land is not Autonomy.OBSERVE
    found = walking.tick_walk(
        walking.Reads(source, open_pulls, claimed, listing),
        Files(_tick(state, now)),
        walking.Before(last, dead, capped, ends, live or Live(), room, tuple(sessions)),
        walking.Limits(retry, sweep_hours, lands, idle_days, questions, None, False),
        None,
        walking.Asked(walk_now, sweep_now, listing_walk),
        now,
        repo,
    )

    def met(one: walking.WalkMet | None) -> ListingWalk | None:
        if one is None:
            return None
        return ListingWalk(one.decided, one.listed, one.trace, one.changes, one.pull_waits, lands, retry, idle_days)

    decision = replace(_of_walk(found.decision), walk=found.decision.said.run)
    return Ticked(
        decision,
        found.changes,
        found.cursor,
        found.swept,
        found.handed,
        found.rows,
        found.hand,
        found.sweep_rows,
        found.listed,
        found.unlisted,
        met(found.listing),
        met(found.own),
    )


# -- small reads --------------------------------------------------------------------------------------

type SessionEnv = Callable[[Identity], Mapping[str, str]]


def state_scripts(found: Loaded | None, version: Version | None = None) -> StateScripts:
    install = None if found is None or found.error is not None else found.install
    return StateScripts.of(None if install is None else install.version, version or running())


def pruner(git: Git, pulls: TreePulls, sessions: OpenSessions) -> Callable[[dt.datetime, bool], Sequence[Judged]]:
    return partial(prune_trees, git, pulls, sessions)


def held_items(changes: Changes, repo: str) -> list[ItemRef]:
    return depends.held_items(open_pulls(changes), changes.pulls, repo)


def pull_waits(changes: Changes, read: Mapping[ItemRef, WaitedItem]) -> dict[int, tuple[ItemRef, ...]]:
    return depends.pull_waits(open_pulls(changes), read)


def cleared_pulls(changes: Changes, read: Mapping[ItemRef, WaitedItem]) -> dict[int, dt.datetime]:
    return depends.cleared_pulls(open_pulls(changes), read)


def ends_hold(seams: EndSeams, state: Path, last: Launch, end: End, now: dt.datetime) -> HostHeld | None:
    """What holds the tick that noted its last session's end (#2493)"""
    noted = noted_by_end(seams, last, end, end_reads(state, last), now, False)
    return held_by_end(seams, () if noted is None else (noted,), now, False)
