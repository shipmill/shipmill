"""`shipmill gate` (specs 004 to 158; spec 173 section 3): one tick of the gate on this machine. It builds what a
tick reads and writes through, runs `reconcile.recording.run` with it, and gives the report `views.gate` prints.
A log keeps its output: `--json` prints the tick's own record, anything else its lines, and a refusal is lines
on stderr"""

import argparse
import contextlib
import datetime as dt
import functools
import io
import os
import shutil
import sys
import time
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property, partial
from pathlib import Path
from typing import TYPE_CHECKING

from shipmill import ops
from shipmill.commands import Arguments, ahead, arguments
from shipmill.commands.frame import status_comment
from shipmill.commands.script_precheck import read as read_precheck
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, Identity, session_key
from shipmill.domain.gate.app_tokens import BOT_IDS, CACHE, HELPERS
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.change_check import Changes, Source, queued
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.credential import KEY_FLAG, TOKEN_FLAG, ClaudeAuth, Credential, Token
from shipmill.domain.gate.credential_pause import CredentialPause, UsageProbe
from shipmill.domain.gate.decision import PluginRead
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import (
    End,
    Hand,
    Handed,
    LastResult,
    LiveRecord,
    NotTaken,
    PrecheckRun,
    PruneRecord,
    ReadsAs,
    Running,
    SessionEnd,
    Switch,
    TickLine,
    TickRecord,
    Unpushed,
)
from shipmill.domain.gate.gate_records import Reader as ReadIdentity
from shipmill.domain.gate.host_pause import HostHeld, HostPause, refused_until
from shipmill.domain.gate.launch import Launch, Launches, Process, StartTime
from shipmill.domain.gate.launch_preflight import (
    GitHubVerdict,
    LaunchRefusal,
    PausedBy,
    as_app,
    github_answers,
    host_wide_pause,
    login_passes,
)
from shipmill.domain.gate.listing import LISTING_VIEWS, GateVerdict, ListingReads, VerdictRead, Verdicts
from shipmill.domain.gate.live_sessions import LiveChecked, LiveSessions, StallStop
from shipmill.domain.gate.precheck import WHY_SWEEP_NOW, WHY_WALK, KeptRead, PrecheckReads, Prechecks, Transport
from shipmill.domain.gate.preflight_pause import PreflightPause
from shipmill.domain.gate.prompt import StateScripts, product_gh
from shipmill.domain.gate.proposed import Proposes
from shipmill.domain.gate.session_launch import Session, session_name
from shipmill.domain.gate.session_log import Denial
from shipmill.domain.gate.session_state import Dead, StillRuns
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.tick_answer import answer
from shipmill.domain.gate.tick_journal import LogResult, TickEntry
from shipmill.domain.gate.tick_report import FAILING, TickReport, TickTold
from shipmill.domain.gate.verified import Planned, Planner, Verified
from shipmill.domain.gate.walk_records import (
    CURSOR_OVERLAP,
    Cursor,
    ListedMark,
    Questions,
    Snapshot,
    StartHeld,
    SweepFailed,
    Swept,
)
from shipmill.domain.gate.watch_row import GateRead
from shipmill.domain.gate.worktrees import Judged, OpenSessions, TreePulls, judge
from shipmill.domain.grammar import LOGIN, SHA
from shipmill.domain.items.change import Change, changed
from shipmill.domain.items.item_rules import Roles
from shipmill.domain.items.listing import Listing, ListingRead
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.forge import gh_call
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.app_installation import app_check, app_login
from shipmill.forge.app_tokens import app_token
from shipmill.forge.auth_preflight import GH_MISSING_FIX, GitHubAuth, github_auth
from shipmill.forge.budget import HOST, PRIORITY_ENV, SHIMS, BudgetRecord, Priority, write_shim
from shipmill.forge.change_check import ChangeReads, through_gh
from shipmill.forge.claim_refs import ClaimRefs
from shipmill.forge.command import run_command
from shipmill.forge.host_rate import at_reserve, rate_probe
from shipmill.forge.installation_reads import api_reads
from shipmill.forge.issue_gh import GhCli, WriteThrough
from shipmill.forge.open_pulls import open_pulls
from shipmill.forge.person_login import UrllibWeb, Web
from shipmill.forge.plugin_release import loaded
from shipmill.forge.precheck import paths as precheck_paths
from shipmill.forge.precheck import through_tick
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.tick_read import Settle, TickReads, settle
from shipmill.forge.worktree_pulls import WorktreePulls
from shipmill.forge.writer import AppReach, Writer, as_host, say_refused
from shipmill.forge.writer import as_app as token_env
from shipmill.host import checkout as host_checkout
from shipmill.host.app_key import Openssl, Signer
from shipmill.host.claude import HOST as HOST_FILES
from shipmill.host.claude import TokenFs, credential_id, inspect, named_source, preflight_auth, usage_probe
from shipmill.host.claude_session import Claude, ClaudeCli, stop_group
from shipmill.host.disk import free_space, mounts
from shipmill.host.gate_checkout import GitCheckout, check_origin, clear_drafts, origin_head, shared_landing
from shipmill.host.gh_path import resolve_gh
from shipmill.host.git import Git, state_dir
from shipmill.host.landing_config import head_config
from shipmill.host.origin_head import kept_folder
from shipmill.host.plugin import (
    SWITCHED,
    Exec,
    PluginHost,
    Runner,
    plugin_version,
    session_project,
    switch,
)
from shipmill.host.processes import start_time
from shipmill.host.replaced import replace_process
from shipmill.host.sandbox import EXPERIMENTAL, Sandbox
from shipmill.host.sandbox_grant import Deferred, Grant, GrantReads
from shipmill.host.session_sandbox import Sandboxer, item_granting, sandbox_for
from shipmill.host.verify import Headless, plan, plugin_root
from shipmill.host.watch_checkout import watched
from shipmill.host.workflow_files import at_landing_head
from shipmill.host.worktrees import ClaudeSessions, GitTreeReads, GitWorktrees
from shipmill.host.worktrees import unpushed as unpushed_trees
from shipmill.ops.checkout import refresh
from shipmill.ops.claim import HOLDER_ENV
from shipmill.ops.due_writes import Proposing
from shipmill.ops.permission_issue import Seams, sweep_permissions
from shipmill.ops.session_start import Confined, HeadlessStart
from shipmill.ops.session_stop import Stop, attend, stop_stalled
from shipmill.ops.upgrade_issue import UpgradeIssues, Upgrader, config_digest, sweep_upgrades
from shipmill.ops.worktrees import prune
from shipmill.policy import requires
from shipmill.policy.agents import AgentsConfig, RolesConfig, WriteAs, checked, sessions_cap
from shipmill.policy.autonomy import Hold
from shipmill.policy.environments import OperateConfig
from shipmill.policy.gate_job import CHECK_FAILURES
from shipmill.policy.land_window import LandWindow
from shipmill.policy.land_window import read as read_window
from shipmill.policy.plugin import Loaded
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.requires import running
from shipmill.policy.roles import LoginReader, ResolvedRole, resolve
from shipmill.policy.table import CONFIG_PATH, Table, loads, raw
from shipmill.reconcile import precheck, recording
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.launching import LaunchPorts, WalkRead
from shipmill.reconcile.pausing import CredentialPauses, HostPauses
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.recording import PhaseClock, RunPorts, UnreadSandbox
from shipmill.reconcile.state_read import Drifting, Lister, Snapshotted, StateRead, WatchState
from shipmill.reconcile.tick_ports import Given, Ports
from shipmill.reconcile.tick_ports import Identity as TickIdentity
from shipmill.reconcile.walking import Proposal, WalkedTick, WalkMet
from shipmill.store import gate_records, gate_snapshot, kept_report, proposed, session_waits, walk_records
from shipmill.store.app_files import BotIds
from shipmill.store.cache import read_listing, recorded_waits
from shipmill.store.credential_pauses import held_pause, noted_end, pauses_dir
from shipmill.store.follow import follow
from shipmill.store.gate_cli import CLI_RECORD, save_cli
from shipmill.store.gate_job import gate_cli
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.gates import gate_credential
from shipmill.store.host_pause import HostSeams, bucket_paused, host_paused, noted_host, noted_refusal
from shipmill.store.host_pauses import host_folder
from shipmill.store.launchd_jobs import read_job
from shipmill.store.launches import (
    RECORD,
    UNRELEASED,
    load_launches,
    load_unreleased,
    running_launches,
    save_launch,
    save_launches,
    save_unreleased,
)
from shipmill.store.live_sessions import checked_live, live_record, live_sessions, running_of, still_running
from shipmill.store.precheck import LANDED_TITLES, PRECHECK, keep_prechecks, known_changes, load_prechecks
from shipmill.store.precheck_side import GateSide
from shipmill.store.preflight_pauses import (
    EndSeams,
    end_reads,
    github_held,
    held_by_end,
    noted_by_end,
    preflight_held,
    start_preflight,
)
from shipmill.store.proposed import PROPOSED
from shipmill.store.session_helpers import prepare_session
from shipmill.store.session_log import (
    SESSIONS,
    SessionLog,
    ended_dead,
    ended_with_result,
    hand_died,
    hand_end,
    listed_dead,
    prune_logs,
    session_ended,
)
from shipmill.store.session_waits import unread_sandboxed
from shipmill.store.tick_journal import entry_record, log_result
from shipmill.store.tick_reads import KNOWN, ReadsFolder
from shipmill.store.token_files import TokenFiles
from shipmill.store.verified import VERIFY, load_verified, save_verified
from shipmill.store.walk_records import restored

if TYPE_CHECKING:
    from shipmill.commands.script_pr__gate import Asked as GateAsked
    from shipmill.commands.script_pr__gate import Place, PrGate, PullVerdict

NAME = "gate"
HELP = "start a Claude Code session only when the repo's state needs one; every tick prunes the worktrees that landed"
ERRORS_AS_LINES = True

AUTH = "claude-auth.json"  # the failing Claude Code login's episode: since, and its one notification (#500)
CONFIG_COPY = "config.toml"  # #2502: the config the tick read at its landing branch, for the state read's --config
GOAL_REPORT = "goal-report.json"  # an older sweep's kept goal report (D-125); no sweep writes it since D-165
METRICS = "metrics"  # the metrics windows the sweep's goal report cached (spec 112)

STATE_FILES = (
    RECORD,
    UNRELEASED,
    session_waits.WAITING,
    session_waits.DECISIONS,
    SESSIONS,
    AUTH,
    gate_records.PRUNE,
    gate_records.TICK,
    session_waits.LAST_RESULT,
    VERIFY,
    session_waits.SANDBOX_READ,
    session_waits.DENIED_RECORD,
    PRECHECK,
    LANDED_TITLES,
    gate_snapshot.SNAPSHOT,
    walk_records.CURSOR,
    HANDED,
    KNOWN,
    walk_records.SWEEP,
    walk_records.SWEEP_FAILED,
    GOAL_REPORT,
    METRICS,
    CONFIG_COPY,
    PROPOSED,
    gate_records.TICKS,
    gate_records.SESSIONS_JOURNAL,
    CLI_RECORD,
    BOT_IDS,
    HELPERS,
    SHIMS,
    walk_records.QUESTIONS,
    walk_records.HELD,
    walk_records.LISTED,
    kept_report.REPORT,
    kept_report.WALKED,
    kept_report.GOALS_KEPT,
)
"""The entries the gate writes in its state folder, which a sandboxed session may not write whether or not they
exist yet (S-087-6): the gate reads them unsandboxed. Every name the code joins onto the folder is here, save
the session's token caches and gh-config (#2029)"""

ANSWER_TIMEOUT = 120.0
"""Seconds `claude plugin list --json` and the `uvx shipmill==<v> --version` probe each get, uvx's first install
of a release included, so a hung one is a failed read and never holds the tick (#2497, #2594)"""

EVERY = (5, 24 * 60)  # `--every`'s minutes, accepted for a job written before spec 138 and read by nothing (S-138-15)

type PrunedTrees = Callable[[dt.datetime, bool], Sequence[Judged]]
"""Every worktree as the prune leaves it at a time, or on a dry run as it would"""

type Findings = Callable[[StateRead], Source]
type UnpushedRead = Callable[[Git, dt.datetime, dt.datetime], Sequence[Unpushed]]
type ProgressWriter = Callable[[], Callable[[int, str], object] | None]
"""What writes an item's status comment, made at the first ask; None where nothing writes (S-157-6)"""

type ListingCache = Callable[
    [Path, str, str | None, Callable[[], Listing], Callable[[], dt.datetime]],
    ListingRead,
]
"""A real tick's list read made through the item cache (S-158-38), `store.cache.read_listing`"""


@dataclass(frozen=True, slots=True)
class Prechecker:
    """What the pre-check reads (spec 103): GitHub, the watched workflows (D-58), the default branch before the
    first change check read one, and whether a pull request waits for an open land window (spec 056)"""

    transport: Transport
    workflows: Callable[[], tuple[str, ...]]
    branch: Callable[[], str]
    queued: Callable[[dt.datetime], bool] = lambda now: False

    def read(self, repo: str, default: str, kept: Sequence[KeptRead]) -> PrecheckReads:
        """At once (#2482), each against the entry kept for its path"""
        paths = precheck_paths(repo, default, self.workflows())
        return read_precheck(paths, kept, self.transport, at_once=len(paths))


@dataclass(slots=True)
class Tick:
    """What one tick is given, a check or a write None where the gate has none, and what it has read so far that
    its later steps need: the credential, the session's environment, and what it tells of its reads"""

    git: Git
    repo: str
    config: Callable[[], AgentsConfig]
    claude: Claude
    findings: Findings
    now: dt.datetime
    hold: Callable[[], Hold]
    worktrees: PrunedTrees
    refresh_checkout: bool = False
    dry_run: bool = False
    app: Callable[[int], Identity] | None = None
    app_key_named: bool = False
    app_env: Callable[[Identity], Mapping[str, str]] | None = None
    login: Callable[[], str] | None = None
    plugin: PluginHost | None = None
    auth: Callable[[Token | None], ClaudeAuth] | None = None
    roles: Callable[[RolesConfig, LoginReader], Sequence[ResolvedRole]] | None = None
    credential: Callable[[], Credential] | None = None
    prune_hours: Callable[[], int] = lambda: 0
    walk_now: bool = False
    sweep_now: bool = False
    github: Callable[[Identity | None], GitHubVerdict] | None = None
    stop: Stop | None = None
    catch_up: Callable[[], bool] | None = None
    upgrades: Upgrader[Identity] | None = None
    verify: Planner | None = None
    permissions: Seams[Identity] | None = None
    pauses: Path | None = None
    usage: UsageProbe | None = None
    sandbox: Sandboxer | None = None
    host_seams: HostSeams | None = None
    reads: TickReads | None = None
    precheck: Prechecker | None = None
    grants: GrantReads | None = None
    claims: Callable[[], ClaimsHub | None] | None = None
    urgent_claims: Callable[[], ClaimsHub | None] | None = None  # D-238: claims's, at the write's reserve
    progress: ProgressWriter | None = None
    verdicts: VerdictRead | None = None
    cache: ListingCache | None = None
    switched: Switch | None = None
    unpushed: UnpushedRead = unpushed_trees
    started: StartTime = start_time
    version: Callable[[], Version] = running
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    timer: Callable[[], float] = time.monotonic
    new_session: Callable[[], uuid.UUID] = uuid.uuid4
    token: Token | None = field(default=None, init=False)
    env: Mapping[str, str] | None = field(default=None, init=False)
    phases: PhaseClock = field(init=False)
    settings: Callable[[], AgentsConfig] = field(init=False)
    refused: tuple[RefusedKey, ...] = field(default=(), init=False)
    refreshed: bool = field(default=False, init=False)
    detached: Detached | None = field(default=None, init=False)
    prechecked: PrecheckRun | None = field(default=None, init=False)
    sources: list[Source] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self.phases = PhaseClock(self.timer)
        self.settings = checked(self._reading, self.claude.args, self.sandbox is not None)

    def _reading(self) -> AgentsConfig:
        """[agents] as it reads now, its refused keys kept for the tick's line (S-052-10)"""
        try:
            found = self.config()
        except ShipmillError:
            if not self._mended():
                raise
            found = self.config()
        self.refused = found.refused
        return found

    def _mended(self) -> bool:
        """Whether a config that can't be read is worth reading again: the settings are read before the tick's
        refresh, so without one here a checkout on a broken config would never reach the commit that mends it.
        It moves the checkout where the tick's own refresh would, never beside a live session, whose files it
        would move, and once a tick; what keeps it still is said beside the config's fault (S-175-27)"""
        if not self.refresh_checkout or self.dry_run or self.refreshed:
            return False
        still = "shipmill: the checkout isn't refreshed past a config that can't be read"
        try:
            if live := sorted(self.live_sessions()):
                to_stderr(f"{still}: session {', '.join(live)} is live in it")
                return False
            check_origin(self.git, self.repo)
            walk_records.load_held(self.state / walk_records.HELD)
            self.refresh()
        except ShipmillError as exc:
            to_stderr(f"{still}: {exc}")
            return False
        return True

    def live_sessions(self) -> set[str]:
        """The sessions of the gate that still run: those it launched, and those `claude agents` lists"""
        launched = running_launches(load_launches(self.state / RECORD), self.started, self.now)
        return launched | {s.id for s in self.claude.sessions(self.git.root, self.repo) if s.running or s.blocked}

    def refresh(self) -> Detached | None:
        """The checkout at the head of the branch releases land on, moved once a tick; the branch it was taken off"""
        if not self.refresh_checkout or self.dry_run:
            return None
        if self.refreshed:
            return self.detached
        self.refreshed = True
        self.detached = refresh(
            GitCheckout(self.git), lambda: self.now, to_stderr, detach=True, live=self.live_sessions
        )
        return self.detached

    @property
    def state(self) -> Path:
        return state_dir(self.git)

    @property
    def account(self) -> str:
        """The name of the credential the sessions run with, never its value (spec 089)"""
        return credential_id(self.token)

    def stall(self) -> int:
        return self.settings().stall_minutes

    def source(self, read: StateRead) -> Source:
        found = self.findings(read)
        self.sources.append(found)
        return found

    def snapshot_folder(self) -> Path:
        """Where the walk's tier 6 read left its snapshot, a dry run's in its scratch (S-141-8)"""
        return next((one.snapshot_at() for one in self.sources if isinstance(one, Snapshotted)), self.state)

    def told(self) -> TickTold:
        drift = tuple(n for one in self.sources if isinstance(one, Drifting) for n in one.drift)
        by = None if self.reads is None else self.reads.reads_as
        return TickTold(self.refused, by, self.prechecked, drift, self.switched)


def tick(given: Tick) -> TickReport:
    """One tick of the gate, its records written"""
    login = once(given.login)
    asked = Given(given.repo, given.now, given.dry_run, given.walk_now, given.sweep_now, given.app_key_named)
    return recording.run(ports(given, login), launch_ports(given, login), run_ports(given), asked)


def app_identity(found: TickIdentity | None) -> Identity | None:
    """The App a tick's check gave it, back from the tick, which knows its login alone"""
    if found is None or isinstance(found, Identity):
        return found
    raise TypeError(f"the gate's App check gives an app.Identity, not {found!r}")


def once(login: Callable[[], str] | None) -> LoginReader:
    """The host's login, read at most once a tick, whoever asks first"""

    @functools.cache
    def host() -> str:
        if login is None:
            raise ShipmillError("a gate session's questions mention your gh login, but no login read was given")
        return login()

    return host


def host_login(root: Path, run: Callable[[list[str], Path], str] = run_command) -> str:
    """The host's gh login, whom a session's needs-decision comment mentions (spec 005, D-21)"""
    try:
        found = run(["gh", "api", "user", "-q", ".login"], root).strip()
    except FileNotFoundError:
        raise ShipmillError("gh is not on PATH; the gate reads your login with it", GH_MISSING_FIX) from None
    if LOGIN.fullmatch(found) is None or found.endswith("[bot]"):
        raise ShipmillError(f"gh api user -q .login printed {found[:100]!r}, not a GitHub login")
    return found


def to_stderr(line: str) -> None:
    print(line, file=sys.stderr)


# -- the tick's ports ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Checkout:
    tick: Tick

    @property
    def root(self) -> Path:
        return self.tick.git.root

    @property
    def origin(self) -> Git:
        return self.tick.git

    def check(self) -> None:
        check_origin(self.tick.git, self.tick.repo)

    def refresh(self) -> Detached | None:
        return self.tick.refresh()

    def landing(self, current: bool) -> str | None:
        return shared_landing(self.tick.git, current)

    def config_copy(self, branch: str | None) -> Path | None:
        """#2502: None, and the state read takes the checkout's own config, with no such branch, no config at it,
        or on a dry run, which writes nothing"""
        text = None if branch is None or self.tick.dry_run else self.tick.git.config_at(branch)
        if text is None:
            return None
        path = self.tick.state.absolute() / CONFIG_COPY
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


@dataclass(frozen=True, slots=True)
class Sessions:
    tick: Tick

    def listed(self) -> Sequence[Session]:
        return self.tick.claude.sessions(self.tick.git.root, self.tick.repo)

    def attend(self, sessions: Sequence[Session]) -> tuple[Waiting, ...]:
        c = self.tick
        waits = session_waits.WaitingFile(c.state / session_waits.WAITING)
        return attend(waits, sessions, c.settings, c.now, c.dry_run, c.claude.stop)

    def died(self, last: Launch, sessions: Sequence[Session]) -> Dead | None:
        return ended_dead(last, self.tick.state) or listed_dead(last, sessions, self.tick.now)

    def ended_with_result(self, last: Launch, sessions: Sequence[Session]) -> LastResult | None:
        return ended_with_result(last, self.tick.state, sessions, self.tick.now)

    def hand_end(self, last: Launch | None) -> Callable[[str], End | None]:
        return partial(hand_end, self.tick.state, last)


@dataclass(frozen=True, slots=True)
class Host:
    tick: Tick

    def still_runs(self, launch: Launch) -> StillRuns | None:
        c = self.tick
        return still_running(launch, c.state, c.started, c.now, c.stall)

    def running(self, launch: Launch) -> Running:
        return running_of(launch, self.tick.state, self.tick.now)

    def end(self, launch: Launch) -> End:
        return session_ended(self.tick.state, launch)

    def stop_stalled(self, launch: Launch) -> StallStop:
        c = self.tick
        return stop_stalled(launch, SessionLog.of(c.state, launch.session).path, c.started, c.stop, c.now, c.dry_run)

    def check(self, live: Sequence[Launch]) -> LiveChecked:
        c = self.tick
        return checked_live(live, c.state, c.started, self.stop_stalled, c.now, c.stall)

    def count(self, launches: Launches | None, sessions: Sequence[Session], cap: int) -> LiveSessions:
        return live_sessions(launches, sessions, self.tick.started, cap)


@dataclass(frozen=True, slots=True)
class LaunchFile:
    path: Path

    def load(self) -> Launches | None:
        return load_launches(self.path)

    def newest(self, launch: Launch) -> None:
        save_launch(self.path, launch)

    def save(self, launches: Launches) -> None:
        save_launches(self.path, launches)

    def restore(self, launches: Launches | None) -> None:
        if launches is None:
            self.path.unlink(missing_ok=True)
        else:
            save_launches(self.path, launches)

    def unreleased(self) -> tuple[Launch, ...]:
        return load_unreleased(self.path.with_name(UNRELEASED))

    def keep_unreleased(self, launches: Sequence[Launch]) -> None:
        save_unreleased(self.path.with_name(UNRELEASED), launches)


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
    tick: Tick

    @property
    def state(self) -> Path:
        return self.tick.state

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
        if not self.tick.dry_run:
            session_waits.save_last_result(self.state / session_waits.LAST_RESULT, result)

    def keep_cli(self) -> None:
        if self.tick.plugin is not None and not self.tick.dry_run:
            save_cli(self.state / CLI_RECORD, self.tick.plugin.cli.version)

    def check_held(self) -> None:
        walk_records.load_held(self.state / walk_records.HELD)

    def decisions(self) -> Sequence[int]:
        return list(session_waits.load_decisions(self.state / session_waits.DECISIONS))

    def ask(self, items: Sequence[int]) -> tuple[Asked, ...]:
        return session_waits.ask(self.state / session_waits.DECISIONS, items, self.tick.now, self.tick.dry_run)

    def keep_sweep_failed(self, failed: SweepFailed | None) -> None:
        path = self.state / walk_records.SWEEP_FAILED
        if self.tick.dry_run:
            return
        if failed is None:
            path.unlink(missing_ok=True)
        else:
            walk_records.save_sweep_failed(path, failed)

    def keep_questions(self, limit: int | None, tiers: Sequence[int], found: Questions | None) -> None:
        walk_records.keep_questions(self.state, limit, tiers, found, self.tick.dry_run)

    def keep_held(self, tiers: Sequence[int], found: StartHeld | None) -> None:
        walk_records.keep_held(self.state, tiers, found, self.tick.now, self.tick.dry_run)

    def keep_swept(self, swept: Swept) -> None:
        if not self.tick.dry_run:
            walk_records.save_swept(self.state / walk_records.SWEEP, swept)

    def keep_walk(self, walked: WalkedTick) -> None:
        hands = self.state / HANDED
        if self.tick.dry_run:
            return
        if walked.cursor is None:
            if walked.handed != load_handed(hands):
                save_handed(hands, walked.handed)
            return
        # D-259: the hands before the cursor, "read" marked last; cut between them, the next walk reads the change
        # again and finds its hand, rather than finding it read and its hand lost (#3871)
        save_handed(hands, walked.handed)
        walk_records.save_cursor(self.state / walk_records.CURSOR, walked.cursor)
        tiers = walked.decision.said.run.tiers
        if tiers:  # #3843: what `status` answers from, whether or not the tick launches; a sweep alone walks none
            with contextlib.suppress(ShipmillError):  # a cache of what status shows (N-2), which fails no tick
                kept_report.save_walk(self.state, self.tick.now, tiers, walked.rows)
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
    """Spec 157: what a limit end's report reads and writes through"""

    tick: Tick
    progress: ProgressWriter

    def ended(self, launch: Launch, now: dt.datetime) -> dt.datetime:
        return SessionLog.of(self.tick.state, launch.session).written(now)

    def unpushed(self, launched: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        return self.tick.unpushed(self.tick.git, launched, ended)

    def writer(self) -> Callable[[int, str], object] | None:
        return self.progress()

    def warn(self, line: str) -> None:
        to_stderr(line)


@dataclass(frozen=True, slots=True)
class CredentialSide:
    tick: Tick
    folder: Path

    @property
    def credential(self) -> str:
        return self.tick.account

    def note(self, launch: Launch, end: End | None) -> CredentialPause | None:
        return noted_end(self.folder, self.tick.state, launch, end, self.tick.dry_run)

    def holds(self, noted: CredentialPause | None, retry: dt.timedelta) -> str | None:
        c = self.tick
        return held_pause(self.folder, c.account, noted, c.token, c.auth, c.usage, retry, c.now, c.dry_run)


@dataclass(frozen=True, slots=True)
class HostSide:
    tick: Tick
    seams: HostSeams
    bucket_of: Bucket

    @property
    def ends(self) -> EndSeams:
        return EndSeams(self.seams.folder, self.bucket_of, self.tick.repo, self.tick.account)

    def note(self, launch: Launch, end: End | None) -> HostPause | None:
        c = self.tick
        died = SessionLog.of(c.state, launch.session).written(launch.at)
        return noted_host(self.seams, end, launch.session, died, c.dry_run, self.bucket_of)

    def holds(self, noted: HostPause | None) -> str | None:
        c = self.tick
        found = host_paused(self.seams, noted, c.git.root, c.now, c.dry_run, self.bucket_of)
        return None if found is None else found.reason

    def note_end(self, launch: Launch, end: End) -> PreflightPause | None:
        c = self.tick
        return noted_by_end(self.ends, launch, end, end_reads(c.state, launch), c.now, c.dry_run)

    def holds_end(self, written: Sequence[PreflightPause]) -> str | None:
        found = held_by_end(self.ends, written, self.tick.now, self.tick.dry_run)
        return None if found is None else found.reason

    def bucket(self) -> str | None:
        c = self.tick
        found = self.at_limit()
        if found is None:
            answers = github_answers(self.asks_github())
            found = github_held(self.seams.folder, self.bucket_of, answers, c.now, c.dry_run)
        return None if found is None else found.reason

    def at_limit(self) -> HostHeld | None:
        """Spec 114 (S-114-9): the bucket's github_limit pause, else the ledger's record of it at the tick's reserve"""
        c = self.tick
        held = bucket_paused(self.seams, self.bucket_of, c.now, c.dry_run)
        if held is not None:
            return held
        return at_reserve(BudgetRecord(self.seams.folder / "github"), self.seams.rate, self.bucket_of, c.now)

    def refused(self) -> str:
        c = self.tick
        held = self.at_limit()
        if held is None:
            pause = noted_refusal(self.seams, c.repo, self.bucket_of, c.clock(), c.dry_run)
            held = HostHeld(refused_until(f"{pause.started()} on {self.bucket_of}", pause.lifts_at()))
        return held.reason

    def asks_github(self) -> Callable[[], GitHubVerdict] | None:
        """#2492: with app_id the App's check, whose first read is GET /app, else the host login's read of the
        repo; None without a check to ask with"""
        c = self.tick
        app_id = c.settings().app_id
        if app_id is None:
            return None if c.github is None else partial(c.github, None)
        if c.app is None:
            return None
        check = c.app

        def ask() -> GitHubVerdict:
            try:
                check(app_id)
            except ShipmillError as exc:
                return GitHubAuth.app_failed(exc, app_id, c.repo)
            return GitHubAuth(None)

        return ask

    def preflight(self) -> str | None:
        c = self.tick
        auth = login_passes(None if c.auth is None else partial(c.auth, c.token))
        found = preflight_held(self.seams.folder, c.account, auth, c.now, c.dry_run, c.repo)
        return None if found is None else found.reason


class Pauses:
    """Each side made when a step first asks for it, by when the credential is read"""

    def __init__(self, tick: Tick) -> None:
        self._tick = tick

    @cached_property
    def credentials(self) -> CredentialPauses | None:
        return None if self._tick.pauses is None else CredentialSide(self._tick, self._tick.pauses)

    @cached_property
    def bucket(self) -> Bucket | None:
        c = self._tick
        return None if c.host_seams is None else Bucket.of_gate(c.settings().app_id, c.repo)

    @cached_property
    def host(self) -> HostPauses | None:
        seams, bucket = self._tick.host_seams, self.bucket
        return None if seams is None or bucket is None else HostSide(self._tick, seams, bucket)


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
    tick: Tick
    host: Callable[[], str]

    def hold(self) -> Hold:
        return self.tick.hold()

    def login(self) -> str:
        return self.host()

    def app(self, app_id: int) -> Identity:
        return as_app(app_id, self.tick.app)

    def app_failed(self, error: ShipmillError, app_id: int) -> GitHubVerdict | None:
        return None if self.tick.app is None else GitHubAuth.app_failed(error, app_id, self.tick.repo)

    def roles(self, roles: RolesConfig) -> tuple[ResolvedRole, ...]:
        return () if self.tick.roles is None else tuple(self.tick.roles(roles, self.host))

    def state(self, read: StateRead) -> Source:
        return self.tick.source(read)

    def pulls(self, changes: Changes) -> tuple[ListedPull, ...]:
        return open_pulls(changes)

    def listing(self, lister: Lister, read: StateRead) -> ListingRead:
        c = self.tick
        if c.dry_run or c.cache is None:
            return ListingRead(lister.listing(), None)
        found: ListingRead = c.cache(c.state, c.repo, read.bot_login, lister.listing, c.clock)
        return found

    def writes(self, identity: TickIdentity | None, maintainers: tuple[str, ...]) -> Writes:
        c = self.tick
        up, notice, app = c.upgrades, c.permissions, app_identity(identity)
        proposing = Proposing(
            proposed.load(c.state / PROPOSED),
            c.version(),
            None if up is None else partial(sweep_upgrades, up, app, c.repo, c.dry_run),
            (lambda: None) if up is None else partial(config_digest, up, app),
            None if notice is None else partial(sweep_permissions, notice, app, c.repo, maintainers, c.dry_run),
        )
        return Writes(proposing, c.state / PROPOSED, c.dry_run)

    def listing_reads(self, source: Source, met: WalkMet, read: StateRead) -> ListingReads:
        c = self.tick
        readings, roles = gate_snapshot.listed_readings(kept_at(source, c.state) / gate_snapshot.SNAPSHOT)
        numbers = sorted(met.changes.pulls)
        if not numbers:
            verdicts = Verdicts({})
        elif c.verdicts is None:
            verdicts = Verdicts({}, "pr_gate.py was not run")
        else:
            verdicts = c.verdicts(numbers, c.git.root, read.bot_login)
        return ListingReads(str(c.git.root), readings, roles, met.pull_waits, verdicts)


@dataclass(frozen=True, slots=True)
class Plugin:
    """The install a session here would load, or why it can't be told (spec 031)"""

    raw: Loaded

    def none_for(self) -> str | None:
        return self.raw.none_for()

    def lines(self) -> list[str]:
        return self.raw.lines()

    def record(self) -> dict[str, object]:
        return self.raw.record()


@dataclass(frozen=True, slots=True)
class Preflights:
    tick: Tick
    pauses: Pauses

    def login(self) -> ClaudeAuth | None:
        return None if self.tick.auth is None else self.tick.auth(self.tick.token)

    def note_login(self, passes: bool) -> None:
        session_waits.note_login(self.tick.state / AUTH, passes, self.tick.now, self.tick.dry_run)

    def github(self, identity: TickIdentity | None) -> GitHubVerdict | None:
        return None if self.tick.github is None else self.tick.github(app_identity(identity))

    def plugin(self) -> Plugin | None:
        host = self.tick.plugin
        if host is None:
            return None
        root = self.tick.git.root
        return Plugin(loaded(root, project_of(self.tick.git), host.run, host.cli, host.bound()))

    def prepare(self, identity: TickIdentity | None) -> None:
        app = app_identity(identity)
        if app is None:
            return
        if self.tick.app_env is None:
            app_id = self.tick.settings().app_id
            raise ShipmillError(f"app_id {app_id} is set, but no session env was given; no session starts")
        self.tick.env = self.tick.app_env(app)

    def pause_host(self, refused: LaunchRefusal) -> None:
        c = self.tick
        if c.host_seams is None or c.dry_run:
            return
        by = PausedBy(c.repo, c.account, self.pauses.bucket)
        pause = host_wide_pause(refused, by, c.now)
        if pause is not None:
            start_preflight(c.host_seams.folder, pause)


def read_credential(tick: Tick, read: Callable[[], Credential]) -> Credential:
    found = read()
    tick.token = found.token
    return found


def project_of(git: Git) -> Path:
    """The folder Claude Code keys a session's project settings by: the main checkout's"""
    common = git.run("rev-parse", "--path-format=absolute", "--git-common-dir")
    return session_project(git.root, common)


def first_read(tick: Tick, reads: Prechecker, sessions: Sequence[Session], walk: bool, sweep: bool) -> Prechecked:
    """Spec 103: the pre-check, the tick's first GitHub read. It reads the config as it is, without keeping its
    refusals, which a tick that reads no config otherwise names none of (S-052-10)"""
    forced = tuple(why for why, on in ((WHY_WALK, walk), (WHY_SWEEP_NOW, sweep)) if on)
    proposes = Proposes(tick.version(), tick.upgrades is not None, tick.permissions is not None)
    kept = load_prechecks(tick.state)
    default = kept.default if kept is not None and kept.default is not None else reads.branch()
    seen = reads.read(tick.repo, default, () if kept is None else kept.reads)
    launches = load_launches(tick.state / RECORD)
    side = GateSide(
        tick.state, tick.config, launches, sessions, tick.now, reads.queued, tick.repo, tick.started, proposes
    )
    found = precheck.prechecked(kept, default, seen, side, tick.now, forced)
    tick.prechecked = found.run
    return found


def ports(tick: Tick, host: Callable[[], str]) -> Ports:
    timed = tick.phases.timed
    pauses = Pauses(tick)
    report = None if tick.progress is None else Report(tick, tick.progress)
    keep: Callable[[Prechecks], None] = partial(keep_prechecks, tick.state, tick.dry_run)
    return Ports(
        checkout=Checkout(tick),
        credential=None if tick.credential is None else partial(read_credential, tick, tick.credential),
        settings=tick.settings,
        sessions=Sessions(tick),
        machine=Host(tick),
        launches=LaunchFile(tick.state / RECORD),
        hands=HandFile(tick.state),
        files=Files(tick),
        claims=None
        if tick.claims is None
        else TickClaims(tick.claims, timed, tick.now, tick.dry_run, tick.urgent_claims),
        report=report,
        pauses=pauses,
        precheck=None if tick.precheck is None else partial(first_read, tick, tick.precheck),
        keep_precheck=keep,
        github=GitHub(tick, host),
        preflights=Preflights(tick, pauses),
        timed=timed,
    )


@dataclass(frozen=True, slots=True)
class Starts:
    tick: Tick
    host: Callable[[], str]

    @property
    def name(self) -> str:
        return f"{session_name(self.tick.repo)} {self.tick.now:%Y-%m-%d %H:%M}"

    def env(self, holder: Holder | None) -> Mapping[str, str] | None:
        given: Mapping[str, str] | None = self.tick.env
        return given if holder is None else {**(given or {}), HOLDER_ENV: str(holder)}

    def attached(self, text: str, holder: Holder | None) -> str:
        c = self.tick
        return c.claude.launch(c.git.root, self.name, text, self.env(holder), c.token)

    def headless(self, start: HeadlessStart[Sandbox]) -> int:
        c, folder = self.tick, self.tick.git.root if start.tree is None else start.tree
        log = SessionLog.of(c.state, str(start.session)).path
        env = self.env(start.holder)
        return c.claude.start(
            folder, self.name, start.text, start.session, log, env, c.token, maintainer=self.host(), sandbox=start.box
        )

    def process(self, pid: int) -> Process:
        return Process(pid, self.tick.started(pid))

    def own(self) -> Process:
        return self.process(os.getpid())

    def stop(self, session: str) -> None:
        self.tick.claude.stop(session)

    def confined(self, number: int | None, bot_login: str | None, tree: Path | None) -> Confined[Sandbox] | None:
        c = self.tick
        if c.sandbox is None:
            return None
        grant: list[Grant] = []
        numbers = None if number is None else (number,)
        granting = None if c.grants is None else item_granting(numbers, c.grants, bot_login, grant)
        box = c.sandbox(c.env, granting) if tree is None else c.sandbox(c.env, granting, tree)
        return Confined(box, tuple(grant[0].lines) if grant else ())

    def clear_drafts(self) -> None:
        clear_drafts(self.tick.git.root)


@dataclass(frozen=True, slots=True)
class LaunchedFiles:
    tick: Tick

    @property
    def snapshot(self) -> Path:
        return self.tick.state.absolute() / gate_snapshot.SNAPSHOT

    def keep_snapshot(self, read: WalkRead) -> None:
        kept = tuple(one.record() for one in read.reads)
        gate_snapshot.save_snapshot(
            self.snapshot, self.tick.now, read.flags, kept, read.tiers, read.rows, read.sweep_rows
        )

    def log(self, session: str) -> Path:
        return SessionLog.of(self.tick.state, session).path

    def log_end(self, session: str) -> dt.datetime | None:
        log = self.log(session)
        return dt.datetime.fromtimestamp(log.stat().st_mtime, tz=dt.UTC) if log.is_file() else None

    def put_back(self) -> Callable[[], None]:
        state = self.tick.state
        kept = {
            name: (state / name).read_bytes()
            for name in (walk_records.CURSOR, HANDED, walk_records.LISTED)
            if (state / name).is_file()
        }
        return partial(restored, state, kept)


@dataclass(frozen=True, slots=True)
class Facts:
    tick: Tick

    def scripts(self, plugin: PluginRead | None) -> StateScripts:
        return StateScripts.of(version_of(plugin), running())

    def product_gh(self, plugin: PluginRead | None) -> str | None:
        """#2219: in a product's repo with an App, the command a headless session reads its other repos with; without
        [agents] app_id it would read as the host's login, so none is named"""
        root = self.tick.git.root
        config = host_checkout.settings(root)
        if config is None or config.product is None or config.agents is None or config.agents.app_id is None:
            return None
        return product_gh(version_of(plugin), running())


def version_of(plugin: PluginRead | None) -> Version | None:
    """The version of the install a session loads, None when no install applies or the read failed"""
    if not isinstance(plugin, Plugin) or plugin.raw.error is not None or plugin.raw.install is None:
        return None
    return plugin.raw.install.version


@dataclass(frozen=True, slots=True)
class Made:
    found: Verified
    path: Path

    def line(self) -> str:
        return self.found.line()

    def save(self) -> None:
        save_verified(self.path, self.found)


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
    tick: Tick
    planner: Planner

    @property
    def path(self) -> Path:
        return self.tick.state / VERIFY

    def prior(self) -> Verified | None:
        return load_verified(self.path)

    def plan(self, commands: tuple[str, ...]) -> PlannedCheck:
        return PlannedCheck(self.planner(commands), self.path, self.tick.now)


def launch_ports(tick: Tick, host: Callable[[], str]) -> LaunchPorts[Sandbox]:
    return LaunchPorts(
        Starts(tick, host),
        LaunchedFiles(tick),
        Facts(tick),
        GitWorktrees(tick.git),
        None if tick.verify is None else Verify(tick, tick.verify),
        lambda: None if tick.pauses is None else tick.account,
        tick.new_session,
        tick.clock,
        to_stderr,
    )


@dataclass(frozen=True, slots=True)
class RunFiles:
    given: Tick

    @property
    def state(self) -> Path:
        return self.given.state

    def tick(self) -> TickRecord | None:
        return gate_records.load_tick(self.state / gate_records.TICK)  # R-16: its refusals as written

    def keep_tick(self, record: TickRecord) -> None:
        gate_records.save_tick(self.state / gate_records.TICK, record)

    def unread_sandbox(self) -> UnreadSandbox | None:
        last = unread_sandboxed(self.state, self.given.started)
        return None if last is None else UnreadSandbox(last.session, SessionLog.of(self.state, last.session).refused())

    def keep_sandbox_read(self, session: str) -> None:
        session_waits.save_sandbox_read(self.state / session_waits.SANDBOX_READ, session)

    def denied(self, session: str) -> tuple[str, ...]:
        def denials(state: Path, one: str) -> Sequence[Denial]:
            return SessionLog.of(state, one).denials()

        return session_waits.denied_step(self.state, session, denials, self.given.now, self.given.dry_run)

    def live(self) -> LiveRecord | None:
        return live_record(self.state, self.given.started, self.given.now, lambda: sessions_cap(self.given.config()))

    def not_taken(self) -> NotTaken | None:
        return gate_snapshot.not_taken(self.given.snapshot_folder() / gate_snapshot.SNAPSHOT)

    def snapshot(self) -> tuple[Snapshot | None, Roles | None]:
        found = gate_snapshot.snapshot_of(self.given.snapshot_folder() / gate_snapshot.SNAPSHOT)
        return found, None if found is None else gate_snapshot.snapshot_roles(found)

    def prune(self) -> PruneRecord | None:
        return gate_records.load_prune(self.state / gate_records.PRUNE)

    def keep_prune(self, record: PruneRecord) -> None:
        gate_records.save_prune(self.state / gate_records.PRUNE, record)

    def running(self) -> Collection[str]:
        return running_launches(load_launches(self.state / RECORD), self.given.started, self.given.now)


@dataclass(frozen=True, slots=True)
class EndedLog:
    log: SessionLog
    begun: dt.datetime
    repo: str

    @property
    def path(self) -> Path:
        return self.log.path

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
    tick: Tick

    @property
    def ticks_file(self) -> Path:
        return self.tick.state / gate_records.TICKS

    @property
    def ends_file(self) -> Path:
        return self.tick.state / gate_records.SESSIONS_JOURNAL

    def launches(self) -> Launches | None:
        return load_launches(self.tick.state / RECORD)

    def running(self, launches: Launches) -> Collection[str]:
        nobody: tuple[Launch, ...] = live_sessions(launches, (), self.tick.started, 1).own
        return {one.session for one in nobody}

    def states(self) -> Mapping[str, int] | None:
        return gate_snapshot.state_counts(self.tick.state / gate_snapshot.SNAPSHOT)

    def add_tick(self, entry: TickEntry) -> None:
        gate_records.append(self.ticks_file, entry_record(entry))

    def ticks(self) -> Sequence[TickLine]:
        return gate_records.load_ticks(self.ticks_file)

    def ends(self) -> Mapping[str, SessionEnd]:
        return gate_records.load_sessions(self.ends_file)

    def add_end(self, end: SessionEnd) -> None:
        gate_records.append(self.ends_file, end.record())

    def log(self, session: str, begun: dt.datetime) -> EndedLog | None:
        log = SessionLog.of(self.tick.state, session)
        return EndedLog(log, begun, self.tick.repo) if log.exists else None

    def unpushed(self, begun: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        return self.tick.unpushed(self.tick.git, begun, ended)

    def handed(self) -> Collection[str]:
        return {hand.session for hand in load_handed(self.tick.state / HANDED).hands.values()}

    def retain(self, now: dt.datetime, named: Collection[str]) -> None:
        gate_records.prune_journal(self.ticks_file, "at", now)
        gate_records.prune_journal(self.ends_file, "launched", now)
        prune_logs(self.tick.state / SESSIONS, now, named)


def run_ports(tick: Tick) -> RunPorts:
    return RunPorts(
        RunFiles(tick),
        Journal(tick),
        tick.told,
        tick.phases,
        tick.prune_hours,
        lambda dry_run: tick.worktrees(tick.now, dry_run),
        GitWorktrees(tick.git),
        GitCheckout(tick.git),
        tick.catch_up,
        tick.clock,
        to_stderr,
    )


# -- the command ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Gated(ops.Result):
    """A tick as the gate prints it. record: its `--json`; failing: it exits 2 after printing (spec 048, Q-1)"""

    report: TickReport
    record: Mapping[str, object]
    dry_run: bool
    listing: str
    printed: dt.datetime
    failing: bool


def answered(cmd: list[str], cwd: Path) -> str:
    """A short answer of a program: a hung read or probe fails like any other (#2497, #2594)"""
    return run_command(cmd, cwd, timeout=ANSWER_TIMEOUT)


@dataclass(frozen=True)
class Machine:
    """What the command asks of this machine and of GitHub, each a parameter a test passes (D-208)"""

    environ: Mapping[str, str] | None = None  # None: this process's own
    home: Path | None = None
    api: Api = field(default_factory=UrllibApi)
    signer: Signer = field(default_factory=Openssl)
    web: Web = field(default_factory=UrllibWeb)
    github: Callable[[Path], UpgradeIssues] = GhCli
    pulls: Callable[[Path], TreePulls] = WorktreePulls
    sessions: Callable[[Path], OpenSessions] = ClaudeSessions
    writer: Callable[..., Writer] = Writer
    run: Runner = answered
    files: TokenFs = HOST_FILES
    execute: Exec = replace_process
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)

    @property
    def env(self) -> Mapping[str, str]:
        return os.environ if self.environ is None else self.environ

    @property
    def user_home(self) -> Path:
        return Path.home() if self.home is None else self.home


def minutes(text: str) -> int:
    """`--every`: whole minutes within EVERY (S-103-9)"""
    low, high = EVERY
    if not (text.isascii() and text.isdigit()):
        raise argparse.ArgumentTypeError(f"whole minutes, {low}..{high}; got {text!r}")
    if not low <= int(text) <= high:
        raise argparse.ArgumentTypeError(f"--every must be {low}..{high} minutes, got {int(text)}")
    return int(text)


def parser() -> Arguments:
    found = arguments(NAME, "Start a Claude Code session only when the repo's state needs one.")
    found.add_argument("slug", metavar="owner/name", help="the GitHub repo; --repo is its checkout")
    found.add_argument("--claude-arg", action="append", default=[], help="extra flag for the session (repeatable)")
    found.add_argument(
        "--refresh",
        action="store_true",
        help="move this detached, clean gate checkout to origin's default branch before reading it",
    )
    found.add_argument(
        "--dry-run",
        action="store_true",
        help="decide and print; start, stop, move, or prune nothing (lists what it would prune when due)",
    )
    found.add_argument(
        "--sandbox",
        action="store_true",
        help='[agents] mode = "headless": run each session in Claude Code\'s sandbox, which keeps it from the'
        f" host's keys and from hosts [agents.sandbox] doesn't declare (spec 087); {EXPERIMENTAL}",
    )
    found.add_argument(
        "--walk",
        action="store_true",
        help="run the change check and walk the work tiers whether or not anything changed (specs 046, 103)",
    )
    found.add_argument(
        "--sweep",
        action="store_true",
        help="run the change check and read the timed sections whether or not a sweep is due",
    )
    found.add_argument(
        "--view",
        choices=LISTING_VIEWS,
        help="with --dry-run --walk: list the open items by holder (the default) or in the walk's tier"
        " and row order (spec 141)",
    )
    found.add_argument(
        "--every",
        type=minutes,
        help=f"accepted and ignored, {EVERY[0]}..{EVERY[1]}, so a launchd job written before spec 138 keeps"
        " running: every tick runs a cheap pre-check, and the change check on the tick that sees a move",
    )
    found.add_argument(
        "--app-key",
        type=Path,
        help="the private key of the App in [agents] app_id (default: ~/.config/shipmill/app-<app_id>.pem)",
    )
    credentials = found.add_mutually_exclusive_group()  # S-100-7: one credential per gate
    credentials.add_argument(
        TOKEN_FLAG,
        type=Path,
        help="the file holding the long-lived token `claude setup-token` printed, mode 600, for the sessions"
        " (default: ~/.config/shipmill/claude-token; without it, the interactive login)",
    )
    credentials.add_argument(
        KEY_FLAG,
        type=Path,
        help="the file holding a Console API key, mode 600, that headless sessions bill to (no default;"
        " with it, the token file and the login are never used)",
    )
    return found


def run(argv: Sequence[str], machine: Machine | None = None) -> Gated:
    here = machine or Machine()
    args = parser().parse_args(argv)
    args.repo = args.repo.resolve()
    if args.view is not None and not (args.dry_run and args.walk):  # S-141-6: before any read
        raise ShipmillError(f"--view orders the listing of `gate --dry-run --walk` alone; drop --view {args.view}")
    switched = as_the_plugin(argv, args.repo, here)
    if here.environ is None:  # read once: the sessions this tick starts don't inherit the marker
        os.environ.pop(SWITCHED, None)
    if args.sandbox:  # #2082: once a tick
        to_stderr(EXPERIMENTAL)
    report = tick(Wiring(args, here).tick(switched))
    walk = report.decision.walk
    if args.dry_run and args.walk and (walk is None or walk.listing is None):  # spec 141: the listing is the walk's
        stopped = report.decision.action.value
        to_stderr(f"shipmill: no listing: the tick stopped at {stopped} before its walk, so it read no item")
    record = answer(report, args.dry_run) | {"refused": [key.record() for key in refusals(args.repo)]}  # S-052-11
    listing = args.view or LISTING_VIEWS[0]
    return Gated(NAME, report, record, args.dry_run, listing, here.now(), report.decision.action in FAILING)


def refusals(root: Path) -> tuple[RefusedKey, ...]:
    """The refused keys of the checkout's config, none of one that can't be read: the tick's own record says so"""
    try:
        found = host_checkout.settings(root)
    except CHECK_FAILURES:
        return ()
    return () if found is None else found.refused


def as_the_plugin(argv: Sequence[str], root: Path, here: Machine) -> Switch | None:
    """D-164 (#2497): before the tick reads GitHub, the gate runs again as `uvx shipmill==<plugin version>` with
    the same arguments when a session in the checkout would load another version than this one"""
    git = Git(root)

    def target() -> Version | None:
        return plugin_version(root, project_of(git), here.run)

    repo, rest = ahead(argv)  # `--repo` stands before the command, where every release reads it
    words = [*repo, NAME, *rest]
    return switch(words, dict(here.env), running(), target, lambda cmd: here.run(cmd, root), here.execute)


class Wiring:
    """One tick's adapters, by the command's arguments and the machine it runs on"""

    def __init__(self, args: argparse.Namespace, here: Machine, reads: TickReads | None = None) -> None:
        self.args, self.here = args, here
        self.root: Path = args.repo
        self.repo: str = args.slug
        self.git = Git(self.root)
        self.state = state_dir(self.git)
        self.path = here.env.get("PATH", "")
        self.ledger = host_folder(here.env, here.user_home) / "github"
        self.reads = reads or TickReads(self._settled(), environ=here.env, shim=self.shim, bucket=self.bucket_name)

    def tick(self, switched: Switch | None) -> Tick:
        args, here, root, repo, git = self.args, self.here, self.root, self.repo, self.git
        now, home, env = here.now(), here.user_home, here.env
        ledger = None if args.dry_run else BudgetRecord(self.ledger)
        confine = sandbox_for(git, repo, home, STATE_FILES, ledger=self.ledger) if args.sandbox else None
        claude = shutil.which("claude", path=self.path)
        return Tick(
            git=git,
            repo=repo,
            config=self.agents,
            claude=ClaudeCli(args.claude_arg, home=home),
            findings=partial(state_read, repo, root, self.state, now, self.reads, dry_run=args.dry_run),
            now=now,
            hold=lambda: Hold.read(GhCli(root, env=self.reads.env())),
            worktrees=partial(prune_trees, git, here.pulls(root), here.sessions(root)),
            refresh_checkout=args.refresh,
            dry_run=args.dry_run,
            app=app_check(
                repo,
                args.app_key,
                home,
                here.signer,
                here.api,
                self.product_repos,
                bots=BotIds(self.state / BOT_IDS, write=not args.dry_run),  # #1034: a dry run only reads
            ),
            app_key_named=args.app_key is not None,
            app_env=self.session_env,
            login=self.login,
            plugin=self.plugin(),
            auth=preflight_auth(env, claude),
            roles=resolve,
            credential=self.credential,
            prune_hours=lambda: self.agents().prune_hours,
            walk_now=args.walk,
            sweep_now=args.sweep,
            github=github_auth(repo, root, here.signer, here.api),
            catch_up=lambda: self.agents().catch_up,
            upgrades=Upgrader(
                lambda: head_config(git), self.as_app, lambda: here.github(root), lambda: at_landing_head(git)
            ),
            verify=self.verifier(confine),
            permissions=Seams(api_reads(repo, here.signer, here.api), self.as_app),
            pauses=pauses_dir(env, home),  # spec 089: every gate of the host shares them
            usage=usage_probe(env, claude),
            sandbox=confine,
            host_seams=HostSeams(host_folder(env, home), rate_probe(self.bucket_env, self.gh, ledger), free_space),
            reads=self.reads,
            precheck=Prechecker(
                through_tick(root, self.reads),
                lambda: watched(root),
                lambda: origin_head(git),
                partial(waits_for_window, root, self.state),
            ),
            # spec 087, Per item: a sandboxed launch's item's labels, read as the tick reads (spec 093)
            grants=Deferred(lambda: GhCli(root, env=self.reads.env())) if args.sandbox else None,
            claims=self.claims,
            urgent_claims=self.urgent_claims,
            progress=self.progress,
            # S-141-5: a dry run with --walk reads `script pr-gate` once for every open pull request
            verdicts=self.verdicts() if args.dry_run and args.walk else None,
            cache=partial(read_listing, mounts=mounts),
            switched=switched,
            stop=stop_group,
        )

    def agents(self) -> AgentsConfig:
        """[agents] as the config reads, each key the settings refused said once on stderr (S-087-26)"""
        found = host_checkout.gate_agents(self.root, self.repo)
        for key in found.refused:
            say_refused(key)
        return found

    def config_text(self) -> str:
        return config_file(self.root).read_text(encoding="utf-8")

    def product_repos(self) -> tuple[str, ...]:
        """S-038-7: in a product's home repo, the repos the App check covers with the product permissions"""
        found = host_checkout.product(self.root)
        return () if found is None else found.repos

    def credential(self) -> Credential:
        args = self.args
        source = named_source(args.claude_token, args.anthropic_api_key, self.here.user_home)
        return gate_credential(source, args.sandbox, self.repo, partial(inspect, fs=self.here.files))

    # -- the reads (spec 093, spec 114)

    def _settled(self) -> Settle:
        """The tick's reads go as the App with a read-only token, settled at the first of them"""
        args, here = self.args, self.here
        return settle(
            self.root,
            self.repo,
            self.state,
            args.app_key,
            here.user_home,
            here.now,
            here.signer,
            here.api,
            TokenFiles(),
            write=not args.dry_run,
        )

    def reading(self) -> Mapping[str, str]:
        found = self.reads.env()
        return self.here.env if found is None else found

    @cached_property
    def gh(self) -> str | None:
        """The real gh, past any budget shim on PATH, so a shim never runs itself"""
        folders = (p for p in self.path.split(os.pathsep) if SHIMS not in Path(p).parts)
        return shutil.which("gh", path=os.pathsep.join(folders))

    def bucket(self, by: ReadsAs) -> Bucket:
        """The App's bucket on the repo's owner when the tick reads as the App, else the host's"""
        return Bucket.of_gate(self.agents().app_id if by.identity is ReadIdentity.APP else None, self.repo)

    def bucket_name(self, by: ReadsAs) -> str:
        return self.bucket(by).name  # S-155-3

    def shim(self, by: ReadsAs) -> Path | None:
        """S-114-3: the tick's `gh`, its reads at the tick's priority on their bucket; none on a dry run, which
        writes nothing"""
        if self.gh is None or self.args.dry_run:
            return None
        bucket = self.bucket(by)
        return write_shim(self.state / SHIMS / bucket.name, Path(sys.executable), Path(self.gh), bucket, Priority.TICK)

    def bucket_env(self, bucket: Bucket) -> Mapping[str, str] | None:
        """S-114-8: the environment that reads a bucket with its own token; None where the tick holds none"""
        if bucket == HOST:
            return as_host(self.here.env)
        env, by = self.reads.env(), self.reads.reads_as
        if env is None or by is None or by.identity is not ReadIdentity.APP or self.bucket(by) != bucket:
            return None
        return env

    def login(self) -> str:
        return host_login(self.root, partial(run_command, env=self.here.environ))

    # -- the checks before a launch

    def session_env(self, identity: Identity) -> Mapping[str, str]:
        """The App's helpers, in the state folder, running this very shipmill"""
        folder = self.state / HELPERS
        real = resolve_gh(folder, self.path)
        return prepare_session(identity, folder, Path(sys.executable), self.root, self.repo, self.path, real)

    def plugin(self) -> PluginHost:
        """Spec 031: what the launch reads the plugin with"""
        here = self.here
        job = read_job(self.repo, here.user_home)
        bound = lambda: requires.check(raw(self.config_text()))  # noqa: E731
        return PluginHost(here.run, gate_cli(running(), job, self.repo), bound, here.user_home)

    def session_plugin(self) -> Callable[[], tuple[Path, str]]:
        """Spec 064: the install a session in the checkout loads"""
        return partial(plugin_root, self.root, self.here.run, self.here.user_home)

    def verifier(self, confine: Sandboxer | None) -> Planner:
        """Spec 064's check of [agents] verify as a headless session here meets it, in its sandbox with
        `--sandbox` (S-087-16)"""
        here, git = self.here, self.git
        session = Headless.of(self.args.claude_arg, here.env, here.user_home)
        boxed = None if confine is None else partial(confine, None)

        def planned(commands: tuple[str, ...]) -> Planned:
            return plan(
                commands, self.root, session, git.default_branch, git.show, self.session_plugin(), run_command, boxed
            )

        return planned

    # -- the writes

    def as_app(self, identity: Identity) -> GhCli:
        """Spec 047: gh as the App, its token limited to the gate's repo and minted only when something is
        proposed. Its writes follow in the item cache (spec 158 section 11)"""
        here = self.here
        cache = self.state / CACHE
        token = app_token(
            TokenFiles(), cache, self.repo, identity.app_id, identity.key, here.now(), here.signer, here.api
        )
        bucket = Bucket.app(identity.app_id, self.repo.partition("/")[0]).name  # S-155-3
        return GhCli(self.root, env=token_env(here.env, token, bucket), through=self.followed(identity.app_id))

    def followed(self, app_id: int) -> WriteThrough | None:
        """Where the App's writes name their changes: the origin's repo and its item cache"""
        found = host_checkout.origin(self.root) if self.git.ok("remote", "get-url", "origin") else None
        if found is None:
            return None

        def bot() -> str | None:
            here = self.here
            key = session_key(app_id, here.env, here.user_home)
            if not key.is_file():
                return None
            try:
                return app_login(here.signer, here.api)(app_id, key)
            except ShipmillError as error:
                to_stderr(f"shipmill: the App's bot login is unknown, so the writes drop their rows: {error}")
                return None

        def apply(changes: Sequence[Change], unnamed: Sequence[ItemRef]) -> None:
            refs = tuple(dict.fromkeys((*(ref for one in changes for ref in changed(one)), *unnamed)))
            follow(lambda: kept_folder(self.root), mounts, "a GitHub write", refs, tuple(changes), bot, kept=app_id)

        return WriteThrough(found, apply)

    def writes(self) -> bool:
        """Whether the repo's config lets anything write to GitHub (D-14, D-54)"""
        config = host_checkout.settings(self.root)
        agents = None if config is None else config.agents
        return agents is not None and (agents.app_id is not None or agents.identity is WriteAs.HOST)

    def writer(self) -> Writer:
        """`shipmill gh`'s way to write, with the key `--app-key` names, as this gate's sessions write"""
        here, key = self.here, self.args.app_key
        env = here.env if key is None else {**here.env, APP_KEY: str(key.expanduser())}
        reach = AppReach(here.api, here.signer, here.web, TokenFiles())
        return here.writer(self.root, self.repo, NAME, environ=env, home=here.user_home, reach=reach)

    def claims(self) -> ClaimsHub | None:
        """Spec 102: the claim refs read as the tick reads, their writer made at the first write, so a tick that
        writes none mints no token (#2201)"""
        if not self.writes():
            return None
        return ClaimRefs(self.repo, RepoGh(self.root, environ=self.reading()), self.writer)

    def urgent_claims(self) -> ClaimsHub | None:
        """D-238: the claim refs as `claims` reads and writes them, their reads at the write's reserve, for the
        renewal of a tick the bucket's pause ends"""
        if not self.writes():
            return None
        reads = RepoGh(self.root, environ=self.at_write())
        return ClaimRefs(self.repo, reads, self.writer, beside=reads)

    def at_write(self) -> Mapping[str, str]:
        """D-238: the tick's read environment, its token included (D-169), whose `gh` is the shim at `write`
        priority in place of the tick's, so its reads go at the write's reserve on the tick's bucket"""
        env = dict(self.reading())
        by = self.reads.reads_as
        if self.gh is None or self.args.dry_run or by is None:
            return env
        bucket = self.bucket(by)
        folder = write_shim(
            self.state / SHIMS / Priority.WRITE.value / bucket.name,
            Path(sys.executable),
            Path(self.gh),
            bucket,
            Priority.WRITE,
        )
        rest = (p for p in env.get("PATH", "").split(os.pathsep) if p and SHIMS not in Path(p).parts)
        env["PATH"] = os.pathsep.join((str(folder), *rest))
        env[PRIORITY_ENV] = Priority.WRITE.value
        return env

    def verdicts(self) -> VerdictRead:
        return listing_verdicts(self.repo, self.reads.env)

    def progress(self) -> Callable[[int, str], object] | None:
        """S-157-6: a limit end's status comments"""
        return partial(status_comment, self.root, self.writer()) if self.writes() else None


def listing_verdicts(
    repo: str, env: Callable[[], Mapping[str, str] | None], judge: Callable[[GateAsked, Place], PrGate] | None = None
) -> VerdictRead:
    """S-141-5, S-173-20: the listing's verdicts of `gate --dry-run --walk`, read in this process, never with
    park or wait, so nothing is written to GitHub, and with no pull request's facts kept (S-158-8). Every command
    it starts runs with env's, the tick's read identity, and nothing is said on stderr. What the gate can't judge,
    and a gh that fails, leaves every verdict unread, its first line the error, as when the tick ran it in a child"""

    from shipmill.commands.script_pr__gate import Asked, Place, read  # here: only a listing loads the merge gate

    judged = judge or read

    def verdicts(numbers: Sequence[int], checkout: Path, bot: str | None) -> Verdicts:
        asked = Asked(tuple(numbers), repo, str(checkout), bot, cache=False)
        place = env() or None  # what the tick can't sign in as fails the tick, as its other reads do
        try:
            with gh_call.environment(place):
                found = judged(asked, Place(notes=io.StringIO()))
        except ShipmillError as exc:
            return Verdicts({}, unread(2, ops.reported(exc).refusals[0].message))
        except OSError as exc:
            return Verdicts({}, unread(1, f"{type(exc).__name__}: {exc}"))
        return Verdicts({one.number: verdict_of(one) for one in found.prs})

    return verdicts


def unread(code: int, said: str) -> str:
    """Why the listing has no verdict: the exit code `script pr-gate` gives for it and the first line it says"""
    return f"pr_gate.py exited {code}: {next(iter(said.strip().splitlines()), 'it named no reason')}"


def verdict_of(found: PullVerdict) -> GateVerdict:
    """A pull request's verdict as the listing keeps it, its head None when it isn't a full SHA"""
    head = found.head.lower()
    return GateVerdict(found.verdict, head if SHA.fullmatch(head) else None, found.lines)


def prune_trees(
    git: Git, pulls: TreePulls, sessions: OpenSessions, now: dt.datetime, dry_run: bool
) -> Sequence[Judged]:
    """`shipmill worktrees --prune`, on a dry run with --dry-run"""
    return prune(GitWorktrees(git), judge(GitTreeReads(git), pulls, sessions, now), dry_run)


@dataclass(frozen=True, slots=True)
class CheckoutConfig:
    """What the change check reads of the gate's checkout (`reconcile.state_read.Checkout`)"""

    root: Path

    def table(self) -> Table:
        path = config_file(self.root)
        return Table(loads(path.read_text(encoding="utf-8"), str(path)), str(path))

    def incident_label(self) -> str:
        return OperateConfig.parse(self.table().table("operate", optional=True)).incident_label

    def workflows(self) -> tuple[str, ...]:
        return watched(self.root)

    def land_window(self) -> LandWindow | None:
        return read_window(self.table())


def config_file(root: Path) -> Path:
    path = root / CONFIG_PATH
    if not path.is_file():
        raise ShipmillError(f"no release policy at {path}")
    return path


def waits_for_window(root: Path, state: Path, now: dt.datetime) -> bool:
    """S-103-5: with [land.window] open now, whether the last change check read a pull request queued for it. A
    queue that changed since is a move the pre-check sees, since labelling moves updated_at"""
    window = CheckoutConfig(root).land_window() if (root / CONFIG_PATH).is_file() else None
    known = None if window is None else known_changes(state / KNOWN)
    if window is None or known is None:
        return False
    return queued(known, window.queued_label) and window.is_open(now)


def state_read(
    repo: str, root: Path, state: Path, now: dt.datetime, reads: TickReads, read: StateRead, *, dry_run: bool
) -> Source:
    """S-093-1: the walk's reads, each in the environment the tick's reads give it: the change check through gh,
    each tier and the sweep by `state watch` in this process"""
    graphql, rest = through_gh(lambda cmd: run_command(cmd, root, reads.env()))
    return WatchState(
        repo,
        root,
        read,
        now,
        ChangeReads(
            repo,
            graphql,
            rest,
            now,
            read.bot_login,
            read.trusted_only,
            partial(recorded_waits, state, repo, read.bot_login, dry_run=dry_run),
        ),
        CheckoutConfig(root),
        ReadsFolder(state, dry_run=dry_run, copied=(gate_snapshot.SNAPSHOT,)),
        gate_snapshot.SNAPSHOT,
        watched_tier,
        reads.env,
        CURSOR_OVERLAP,
    )


def watched_tier(words: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
    """A tier's or the sweep's read, no child started (S-148-10); a tier is given what the change check read"""
    from shipmill.commands.state_watch import GateReader  # its import stays off the start of a tick that walks nothing

    return GateReader(env, known if "--tier" in words else None).read(words)
