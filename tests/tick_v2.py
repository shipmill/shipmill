"""v2's tick behind the old gate's parameters (spec 173, slice 16): the ports it reads and writes through,
built of what a golden case gives `gate`, and its decision as the old one, so its `--json` and lines are held
to the golden files. Slice 18 builds the same ports in `commands`; slice 22 deletes this file"""

import datetime as dt
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from functools import cached_property, partial
from pathlib import Path
from typing import Any

from shipmill import gate as old
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.change_check import Changes, Source
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.credential import ClaudeAuth, Credential, Token
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, LastResult, Running
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.launch_preflight import (
    GitHubVerdict,
    HookVerdict,
    LaunchRefusal,
    LoadedPlugin,
    PausedBy,
    as_app,
    github_answers,
    host_version,
    host_wide_pause,
    login_passes,
)
from shipmill.domain.gate.listing import ListingReads
from shipmill.domain.gate.live_sessions import LiveChecked, LiveSessions, StallStop
from shipmill.domain.gate.precheck import WHY_SWEEP_NOW, WHY_WALK, Prechecks
from shipmill.domain.gate.preflight_pause import PreflightPause, PreflightReads
from shipmill.domain.gate.proposed import Proposes
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead, StillRuns
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.walk_records import (
    Cursor,
    ListedMark,
    Questions,
    Snapshot,
    StartHeld,
    SweepFailed,
    Swept,
)
from shipmill.domain.items.item_rules import Roles
from shipmill.domain.items.listing import ListingRead
from shipmill.errors import ReleaseError
from shipmill.forge.open_pulls import open_pulls
from shipmill.github_auth import GitHubAuth
from shipmill.hooks import HookTest
from shipmill.host.claude import credential_id
from shipmill.host.claude_session import Claude
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.ops.checkout import refresh
from shipmill.ops.due_writes import Proposing
from shipmill.ops.permission_issue import sweep_permissions
from shipmill.ops.session_stop import attend, stop_stalled
from shipmill.ops.upgrade_issue import config_digest, sweep_upgrades
from shipmill.plugin import CLI_RECORD, Loaded, save_cli
from shipmill.policy.agents import AgentsConfig, Mode, RolesConfig, checked
from shipmill.policy.autonomy import Hold
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.deciding import NO_WALK, Ready
from shipmill.reconcile.pausing import CredentialPauses, HostPauses
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.state_read import Lister, Snapshotted, StateRead
from shipmill.reconcile.tick import tick
from shipmill.reconcile.tick_ports import Ended, Given, Identity, Ports
from shipmill.reconcile.walking import Proposal, WalkedTick, WalkMet
from shipmill.store import gate_snapshot, proposed, session_waits, walk_records
from shipmill.store.credential_pauses import held_pause
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.host_pause import host_paused, noted_host
from shipmill.store.launches import RECORD, load_launches, save_launch, save_launches
from shipmill.store.live_sessions import checked_live, live_sessions, running_of, still_running
from shipmill.store.precheck import keep_prechecks
from shipmill.store.preflight_pauses import (
    EndSeams,
    github_held,
    held_by_end,
    noted_by_end,
    preflight_held,
    start_preflight,
)
from shipmill.store.proposed import PROPOSED
from shipmill.store.session_log import SessionLog, ended_dead, hand_died, hand_end, session_ended


@dataclass(slots=True)
class Call:
    """One call of the gate's `decided`, its parameters by their old names, and what the tick has read so far
    that its later ports need"""

    git: Git
    repo: str
    config: Callable[[], AgentsConfig]
    claude: Claude
    findings: Callable[[StateRead], Any]
    now: dt.datetime
    hold: Callable[[], Hold]
    phases: Any
    started: Any
    version: Any
    clock: Callable[[], dt.datetime]
    new_session: Any
    refresh_checkout: bool = False
    dry_run: bool = False
    app: Any = None
    app_key_named: bool = False
    app_env: Any = None
    login: Callable[[], str] | None = None
    plugin: Any = None
    hooks: Any = None
    auth: Callable[[Token | None], ClaudeAuth] | None = None
    roles: Any = None
    credential: Callable[[], Credential] | None = None
    walk_now: bool = False
    sweep_now: bool = False
    github: Any = None
    stop: Any = None
    upgrades: Any = None
    verify: Any = None
    permissions: Any = None
    pauses: Path | None = None
    usage: Any = None
    sandbox: Any = None
    host_seams: Any = None
    precheck: old.PrecheckStep | None = None
    grants: Any = None
    claims: Any = None
    verdicts: Any = None
    progress: Any = None
    unpushed: Any = None
    cache: Any = None
    running: list[old.Decision] | None = None
    token: Token | None = None
    loaded: Any = None

    @property
    def state(self) -> Path:
        return old.state_dir(self.git)

    @property
    def account(self) -> str:
        return credential_id(self.token)

    def stall(self) -> int:
        return self.config().stall_minutes


@dataclass(frozen=True, slots=True)
class Checkout:
    call: Call

    @property
    def root(self) -> Path:
        return self.call.git.root

    @property
    def origin(self) -> Git:
        return self.call.git

    def check(self) -> None:
        old.check_checkout(self.call.git, self.call.repo)

    def refresh(self) -> Detached | None:
        if not self.call.refresh_checkout or self.call.dry_run:
            return None
        return refresh(GitCheckout(self.call.git), lambda: self.call.now, old.to_stderr, detach=True)

    def landing(self, current: bool) -> str | None:
        return old.shared_landing(self.call.git, current)

    def config_copy(self, branch: str | None) -> Path | None:
        return old.config_copy(self.call.git, self.call.state, branch, self.call.dry_run)


@dataclass(frozen=True, slots=True)
class Sessions:
    call: Call

    def listed(self) -> Sequence[Session]:
        return self.call.claude.sessions(self.call.git.root, self.call.repo)

    def attend(self, sessions: Sequence[Session]) -> tuple[Waiting, ...]:
        c = self.call
        waits = session_waits.WaitingFile(c.state / session_waits.WAITING)
        return attend(waits, sessions, c.config, c.now, c.dry_run, c.claude.stop)

    def died(self, last: Launch, sessions: Sequence[Session]) -> Dead | None:
        return ended_dead(last, self.call.state) or old.listed_dead(last, sessions, self.call.now)

    def ended_with_result(self, last: Launch, sessions: Sequence[Session]) -> LastResult | None:
        return old.ended_with_result(last, self.call.state, sessions, self.call.now)

    def hand_end(self, last: Launch | None) -> Callable[[str], End | None]:
        return partial(hand_end, self.call.state, last)


@dataclass(frozen=True, slots=True)
class Machine:
    call: Call

    def still_runs(self, launch: Launch) -> StillRuns | None:
        c = self.call
        return still_running(launch, c.state, c.started, c.now, c.stall)

    def running(self, launch: Launch) -> Running:
        return running_of(launch, self.call.state, self.call.now)

    def end(self, launch: Launch) -> End:
        return session_ended(self.call.state, launch)

    def stop_stalled(self, launch: Launch) -> StallStop:
        c = self.call
        return stop_stalled(launch, SessionLog.of(c.state, launch.session).path, c.started, c.stop, c.now, c.dry_run)

    def check(self, live: Sequence[Launch]) -> LiveChecked:
        c = self.call
        return checked_live(live, c.state, c.started, self.stop_stalled, c.now, c.stall)

    def count(self, launches: Launches | None, sessions: Sequence[Session], cap: int) -> LiveSessions:
        return live_sessions(launches, sessions, self.call.started, cap)


@dataclass(frozen=True, slots=True)
class LaunchFile:
    path: Path

    def load(self) -> Launches | None:
        return load_launches(self.path)

    def newest(self, launch: Launch) -> None:
        save_launch(self.path, launch)

    def save(self, launches: Launches) -> None:
        save_launches(self.path, launches)


@dataclass(frozen=True, slots=True)
class HandFile:
    state: Path

    def load(self) -> Handed:
        return load_handed(self.state / HANDED)

    def save(self, handed: Handed) -> None:
        save_handed(self.state / HANDED, handed)

    def died(self, session: str, at: dt.datetime) -> dt.datetime:
        return SessionLog.of(self.state, session).written(at)


@dataclass(frozen=True, slots=True)
class Files:
    call: Call

    @property
    def state(self) -> Path:
        return self.call.state

    def cursor(self) -> Cursor | None:
        return walk_records.load_cursor(self.state / walk_records.CURSOR)

    def handed(self) -> Handed | None:
        path = self.state / HANDED
        return load_handed(path) if path.is_file() else None

    def swept(self) -> Swept | None:
        return walk_records.load_swept(self.state / walk_records.SWEEP)

    def sweep_failed(self) -> SweepFailed | None:
        return walk_records.load_sweep_failed(self.state / walk_records.SWEEP_FAILED)

    def listed(self) -> ListedMark | None:
        return walk_records.load_listed(self.state / walk_records.LISTED)

    def questions(self) -> Questions | None:
        return walk_records.load_questions(self.state / walk_records.QUESTIONS)

    def linked(self) -> frozenset[int]:
        return gate_snapshot.kept_links(self.state / gate_snapshot.SNAPSHOT)

    def died(self, hand: Hand) -> dt.datetime:
        return hand_died(self.state, hand)

    def last_result(self) -> LastResult | None:
        return session_waits.load_last_result(self.state / session_waits.LAST_RESULT)

    def keep_result(self, result: LastResult) -> None:
        if not self.call.dry_run:
            session_waits.save_last_result(self.state / session_waits.LAST_RESULT, result)

    def keep_cli(self) -> None:
        if self.call.plugin is not None and not self.call.dry_run:
            save_cli(self.state / CLI_RECORD, self.call.plugin.cli.version)

    def check_held(self) -> None:
        walk_records.load_held(self.state / walk_records.HELD)

    def decisions(self) -> Sequence[int]:
        return list(session_waits.load_decisions(self.state / session_waits.DECISIONS))

    def ask(self, items: Sequence[int]) -> tuple[Asked, ...]:
        return session_waits.ask(self.state / session_waits.DECISIONS, items, self.call.now, self.call.dry_run)

    def keep_sweep_failed(self, failed: SweepFailed | None) -> None:
        path = self.state / walk_records.SWEEP_FAILED
        if self.call.dry_run:
            return
        if failed is None:
            path.unlink(missing_ok=True)
        else:
            walk_records.save_sweep_failed(path, failed)

    def keep_questions(self, limit: int | None, tiers: Sequence[int], found: Questions | None) -> None:
        walk_records.keep_questions(self.state, limit, tiers, found, self.call.dry_run)

    def keep_held(self, tiers: Sequence[int], found: StartHeld | None) -> None:
        walk_records.keep_held(self.state, tiers, found, self.call.now, self.call.dry_run)

    def keep_swept(self, swept: Swept) -> None:
        if not self.call.dry_run:
            walk_records.save_swept(self.state / walk_records.SWEEP, swept)

    def keep_walk(self, walked: WalkedTick) -> None:
        hands = self.state / HANDED
        if self.call.dry_run:
            return
        if walked.cursor is None:
            if walked.handed != load_handed(hands):
                save_handed(hands, walked.handed)
            return
        walk_records.save_cursor(self.state / walk_records.CURSOR, walked.cursor)
        save_handed(hands, walked.handed)
        if walked.listed is not None:
            walk_records.save_listed(self.state / walk_records.LISTED, walked.listed)
        elif walked.unlisted:
            (self.state / walk_records.LISTED).unlink(missing_ok=True)

    def snapshot(self, source: Source) -> tuple[Snapshot | None, Roles | None]:
        found = gate_snapshot.snapshot_of(kept_at(source, self.state) / gate_snapshot.SNAPSHOT)
        return found, gate_snapshot.snapshot_roles(found)


def kept_at(source: Source, state: Path) -> Path:
    """Where the walk's tier 6 read left its snapshot, a dry run's in its scratch (S-141-8)"""
    return source.snapshot_at() if isinstance(source, Snapshotted) else state


@dataclass(frozen=True, slots=True)
class Report:
    given: old.LimitReport

    def ended(self, launch: Launch, now: dt.datetime) -> dt.datetime:
        return SessionLog.of(self.given.state, launch.session).written(now)

    def unpushed(self, launched: dt.datetime, ended: dt.datetime) -> Sequence[Any]:
        return self.given.unpushed(launched, ended)

    def writer(self) -> Callable[[int, str], object] | None:
        return self.given.progress()

    def warn(self, line: str) -> None:
        self.given.warn(line)


@dataclass(frozen=True, slots=True)
class CredentialSide:
    call: Call
    folder: Path

    @property
    def credential(self) -> str:
        return self.call.account

    def note(self, launch: Launch, end: End | None) -> CredentialPause | None:
        return old.noted_end(self.folder, self.call.state, launch, end, self.call.dry_run)

    def holds(self, noted: CredentialPause | None, retry: dt.timedelta) -> str | None:
        c = self.call
        return held_pause(self.folder, c.account, noted, c.token, c.auth, c.usage, retry, c.now, c.dry_run)


@dataclass(frozen=True, slots=True)
class HostSide:
    call: Call
    bucket_of: Bucket

    @property
    def ends(self) -> EndSeams:
        return EndSeams(self.call.host_seams.folder, self.bucket_of, self.call.repo, self.call.account)

    def note(self, launch: Launch, end: End | None) -> HostPause | None:
        c = self.call
        died = SessionLog.of(c.state, launch.session).written(launch.at)
        return noted_host(c.host_seams, end, launch.session, died, c.dry_run, self.bucket_of)

    def holds(self, noted: HostPause | None) -> str | None:
        c = self.call
        found = host_paused(c.host_seams, noted, c.git.root, c.now, c.dry_run, self.bucket_of)
        return None if found is None else found.reason

    def note_end(self, launch: Launch, end: End) -> PreflightPause | None:
        c = self.call
        return noted_by_end(self.ends, launch, end, old.end_reads(c.state, launch), c.now, c.dry_run)

    def holds_end(self, written: Sequence[PreflightPause]) -> str | None:
        found = held_by_end(self.ends, written, self.call.now, self.call.dry_run)
        return None if found is None else found.reason

    def bucket(self) -> str | None:
        c = self.call
        found = old.bucket_held(c.host_seams, self.bucket_of, c.now, c.dry_run)
        if found is None:
            answers = github_answers(old.github_asked(c.config().app_id, c.app, c.github, c.repo))
            found = github_held(c.host_seams.folder, self.bucket_of, answers, c.now, c.dry_run)
        return None if found is None else found.reason

    def preflight(self) -> str | None:
        c = self.call
        reads = PreflightReads(
            host_version(old.plugin_read_again(c.git, c.plugin)),
            login_passes(None if c.auth is None else partial(c.auth, c.token)),
        )
        headless = c.config().mode is Mode.HEADLESS
        found = preflight_held(c.host_seams.folder, c.account, reads, c.now, c.dry_run, headless, c.repo)
        return None if found is None else found.reason


class Pauses:
    """Each side made when a step first asks for it, by when the credential is read"""

    def __init__(self, call: Call) -> None:
        self._call = call

    @cached_property
    def credentials(self) -> CredentialPauses | None:
        return None if self._call.pauses is None else CredentialSide(self._call, self._call.pauses)

    @cached_property
    def bucket(self) -> Bucket | None:
        c = self._call
        return None if c.host_seams is None else Bucket.of_gate(c.config().app_id, c.repo)

    @cached_property
    def host(self) -> HostPauses | None:
        return None if self.bucket is None else HostSide(self._call, self.bucket)


@dataclass(frozen=True, slots=True)
class Writes:
    proposing: Proposing
    path: Path
    dry_run: bool

    def upgrades(self, sweeping: bool) -> Proposal[Proposals] | None:
        return self.proposing.upgrades(sweeping)

    def permissions(self, sweeping: bool) -> Proposal[Notice] | None:
        return self.proposing.permissions(sweeping)

    def keep(self) -> None:
        if not self.dry_run and self.proposing.ran != self.proposing.last:
            proposed.save(self.path, self.proposing.ran)


@dataclass(frozen=True, slots=True)
class GitHub:
    call: Call
    host: Callable[[], str]

    def hold(self) -> Hold:
        return self.call.hold()

    def login(self) -> str:
        return self.host()

    def app(self, app_id: int) -> Identity:
        found: Identity = as_app(app_id, self.call.app)
        return found

    def app_failed(self, error: Any, app_id: int) -> GitHubVerdict | None:
        return None if self.call.app is None else GitHubAuth.app_failed(error, app_id, self.call.repo)

    def roles(self, roles: RolesConfig) -> tuple[ResolvedRole, ...]:
        return () if self.call.roles is None else tuple(self.call.roles(roles, self.host))

    def state(self, read: StateRead) -> Source:
        return old.as_source(self.call.findings(read))

    def pulls(self, changes: Changes) -> tuple[ListedPull, ...]:
        return open_pulls(changes)

    def listing(self, lister: Lister, read: StateRead) -> ListingRead:
        c = self.call
        if c.dry_run or c.cache is None:
            return ListingRead(lister.listing(), None)
        found: ListingRead = c.cache(c.state, c.repo, read.bot_login, lister.listing, c.clock)
        return found

    def writes(self, identity: Identity | None, maintainers: tuple[str, ...]) -> Writes:
        c = self.call
        up, notice = c.upgrades, c.permissions
        proposing = Proposing(
            proposed.load(c.state / PROPOSED),
            c.version(),
            None if up is None else partial(sweep_upgrades, up, identity, c.repo, c.dry_run),
            (lambda: None) if up is None else partial(config_digest, up, identity),
            None if notice is None else partial(sweep_permissions, notice, identity, c.repo, maintainers, c.dry_run),
        )
        return Writes(proposing, c.state / PROPOSED, c.dry_run)

    def listing_reads(self, source: Source, met: WalkMet, read: StateRead) -> ListingReads:
        c = self.call
        walked = old.ListingWalk(
            met.decided, met.listed, met.trace, met.changes, met.pull_waits, False, dt.timedelta(0), 0
        )
        return old.listing_reads(kept_at(source, c.state), c.git.root, walked, read.bot_login, c.verdicts)


@dataclass(frozen=True, slots=True)
class Plugin:
    raw: Loaded

    def loads(self) -> LoadedPlugin | None:
        return None if self.raw.error is not None else old.loaded_plugin(self.raw.install, self.raw.project)


@dataclass(frozen=True, slots=True)
class Preflights:
    call: Call
    pauses: Pauses

    def login(self) -> ClaudeAuth | None:
        return None if self.call.auth is None else self.call.auth(self.call.token)

    def note_login(self, passes: bool) -> None:
        session_waits.note_login(self.call.state / old.AUTH, passes, self.call.now, self.call.dry_run)

    def github(self, identity: Identity | None) -> GitHubVerdict | None:
        found: GitHubVerdict | None = None if self.call.github is None else self.call.github(identity)
        return found

    def plugin(self) -> Plugin | None:
        found = old.plugin_read(old.Decision(Action.LAUNCH, "", ()), self.call.git, self.call.plugin).loaded
        self.call.loaded = found
        return None if found is None else Plugin(found)

    def hooks(self) -> HookVerdict | None:
        found: HookVerdict | None = None if self.call.hooks is None else self.call.hooks()
        return found

    def prepare(self, identity: Identity | None) -> None:
        if identity is None:
            return
        if self.call.app_env is None:
            app_id = self.call.config().app_id
            raise ReleaseError(f"app_id {app_id} is set, but no session env was given; no session starts")
        self.call.app_env(identity)

    def pause_host(self, refused: LaunchRefusal) -> None:
        c = self.call
        if c.host_seams is None or c.dry_run:
            return
        by = PausedBy(c.repo, c.account, self.pauses.bucket, (str(c.git.root), str(c.git.root.resolve())))
        pause = host_wide_pause(refused, by, c.now)
        if pause is not None:
            start_preflight(c.host_seams.folder, pause)


def read_credential(call: Call, read: Callable[[], Credential]) -> Credential:
    found = read()
    call.token = found.token
    return found


def prechecked(call: Call, step: old.PrecheckStep, sessions: Sequence[Session], walk: bool, sweep: bool) -> Prechecked:
    forced = tuple(why for why, on in ((WHY_WALK, walk), (WHY_SWEEP_NOW, sweep)) if on)
    proposes = Proposes(call.version(), call.upgrades is not None, call.permissions is not None)
    found = old.prechecked(
        step.prechecker, call.repo, call.state, step.settings, sessions, call.started, call.now, forced, proposes
    )
    step.ran[:] = [found.run]
    return found


def ports(call: Call) -> Ports:
    timed: Callable[[str], AbstractContextManager[None]] = call.phases.timed
    pauses = Pauses(call)
    report = None
    if call.progress is not None:
        report = Report(old.LimitReport(call.state, call.progress, call.unpushed or (lambda since, until: ())))
    keep: Callable[[Prechecks], None] = partial(keep_prechecks, call.state, call.dry_run)
    return Ports(
        checkout=Checkout(call),
        credential=None if call.credential is None else partial(read_credential, call, call.credential),
        settings=call.config,
        sessions=Sessions(call),
        machine=Machine(call),
        launches=LaunchFile(call.state / RECORD),
        hands=HandFile(call.state),
        files=Files(call),
        claims=None if call.claims is None else TickClaims(call.claims, timed, call.now, call.dry_run),
        report=report,
        pauses=pauses,
        precheck=None if call.precheck is None else partial(prechecked, call, call.precheck),
        keep_precheck=keep,
        github=GitHub(call, old.once(call.login)),
        preflights=Preflights(call, pauses),
        timed=timed,
    )


class LaunchDue(AssertionError):
    """v2 is ready to start a session where the golden record names none"""


def decided(*args: Any, **kwargs: Any) -> tuple[old.Decision, str | None, tuple[Waiting, ...]]:
    """`shipmill.gate.decided` by v2's tick, for a tick that starts no session"""
    call = Call(*args, **kwargs)
    call.config = checked(call.config, call.claude.args, call.sandbox is not None)
    given = Given(call.repo, call.now, call.dry_run, call.walk_now, call.sweep_now, call.app_key_named)
    found = tick(ports(call), given)
    if isinstance(found, Ready):
        raise LaunchDue(found.decision.reason)
    assert isinstance(found, Ended)
    decision = as_old(found.decision)
    walk = found.decision.walk
    if call.running is not None and walk is not None and walk.said.run is NO_WALK:
        call.running.append(decision)  # a stop a real tick makes before its walk, which `gate` prints
    return decision, None, found.waiting


def as_old(found: TickDecision) -> old.Decision:
    """The old gate's record of v2's decision, for `--json` and the lines until slice 17 has v2's"""
    facts, handing, walk, checks = found.facts, found.handing, found.walk, found.checks
    said = None if walk is None else walk.said
    work = () if walk is None or walk.taken is None else (walk.taken,)
    mode = None if facts.headless is None else Mode.HEADLESS if facts.headless else Mode.INTERACTIVE
    decision = old.Decision(
        found.action,
        found.reason,
        work if handing is None else (handing.item,),
        identity=found.writes_as,
        asks_as=found.asks_as,
        mode=mode,
        detached=facts.detached,
        dead=facts.dead,
        credential=facts.credential,
        loaded=checks.plugin.raw if isinstance(checks.plugin, Plugin) else None,
        hooks=checks.hooks if isinstance(checks.hooks, HookTest) else None,
        auth=checks.login,
        github=checks.github if isinstance(checks.github, GitHubAuth) else None,
        running=found.running,
        in_flight=found.in_flight,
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
    if walk is None or said is None:
        return decision
    return replace(
        decision,
        walk=None if said.run is NO_WALK else said.run,
        decisions=walk.asked,
        upgrades=said.upgrades,
        permissions=said.permissions,
        cache_error=walk.unkept,
        questions=said.questions,
        wip=said.wip,
        held=said.held,
        rows=walk.rows,
        listing=walk.listing,
        items=walk.items,
    )
