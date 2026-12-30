"""A tick's world for v2's lasting tests (spec 173): every port of `reconcile.tick_ports`, faked. As made, nothing
runs, nothing is paused or due, and GitHub shows nothing, so a tick is quiet; a test changes the one thing it is
about. `seen` is what the tick asked and wrote, in order, so a test can say what a tick never reached"""

import datetime as dt
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Marker, Source
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.credential import ClaudeAuth, Credential
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.decision import PluginRead
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import End, Hand, Handed, LastResult, PrecheckRun, Running, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.launch import Claimed, Launch, Launches, Process
from shipmill.domain.gate.launch_preflight import GitHubVerdict, LaunchRefusal
from shipmill.domain.gate.listing import ListingReads, Verdicts
from shipmill.domain.gate.live_sessions import LiveChecked, LiveSessions, StallStop
from shipmill.domain.gate.precheck import KeptRead, Prechecks
from shipmill.domain.gate.preflight_pause import PreflightPause
from shipmill.domain.gate.session_launch import Session, session_name
from shipmill.domain.gate.session_state import Dead, StillRuns
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.sweep_writes import Notice, Proposals
from shipmill.domain.gate.walk_records import Cursor, ListedMark, Questions, Snapshot, StartHeld, SweepFailed, Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.item_rules import Roles
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing, ListingRead
from shipmill.domain.reference import ItemRef
from shipmill.ops.claim import read_claims
from shipmill.ops.limit_report import LimitReport
from shipmill.policy.agents import AgentsConfig, Mode, RolesConfig
from shipmill.policy.autonomy import Hold
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.deciding import Ready
from shipmill.reconcile.pausing import CredentialPauses, HostPauses
from shipmill.reconcile.precheck import Prechecked
from shipmill.reconcile.state_read import Lister, StateRead
from shipmill.reconcile.tick_ports import Ended, Given, Identity, Ports
from shipmill.reconcile.walking import WalkedTick, WalkMet

from .claims_hub import FakeHub, take

REPO = "acme/app"
NOW = dt.datetime(2026, 10, 4, 12, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
HOUR = dt.timedelta(hours=1)


def config(mode: Mode = Mode.HEADLESS, max_sessions: int = 1) -> AgentsConfig:
    return AgentsConfig(prompt="/triage", retry_hours=24, mode=mode, max_sessions=max_sessions)


@dataclass
class Origin:
    seen: list[str]
    shas: dict[str, str] = field(default_factory=dict)

    def ok(self, *args: str) -> bool:
        return any(rev in args[-1] for rev in self.shas)

    def sha(self, rev: str, /) -> str:
        return self.shas[rev]

    def settled(self, branch: str) -> None:
        self.seen.append(f"settled {branch}")


@dataclass
class Checkout:
    seen: list[str]
    root: Path = Path("/gates/app")
    refused: ShipmillError | None = None
    detached: Detached | None = None
    origin: Origin = field(init=False)

    def __post_init__(self) -> None:
        self.origin = Origin(self.seen)

    def check(self) -> None:
        self.seen.append("checkout")
        if self.refused is not None:
            raise self.refused

    def refresh(self) -> Detached | None:
        self.seen.append("refresh")
        return self.detached

    def landing(self, current: bool) -> str | None:
        return "main" if current else None

    def config_copy(self, branch: str | None) -> Path | None:
        return None


@dataclass
class Sessions:
    """What `claude agents` lists, and what became of the sessions it no longer does"""

    seen: list[str]
    found: tuple[Session, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    dead: Dead | None = None
    result: LastResult | None = None
    ends: dict[str, End] = field(default_factory=dict)

    def listed(self) -> Sequence[Session]:
        self.seen.append("sessions")
        return self.found

    def attend(self, sessions: Sequence[Session]) -> tuple[Waiting, ...]:
        return self.waiting

    def died(self, last: Launch, sessions: Sequence[Session]) -> Dead | None:
        return self.dead

    def ended_with_result(self, last: Launch, sessions: Sequence[Session]) -> LastResult | None:
        return self.result

    def hand_end(self, last: Launch | None) -> Callable[[str], End | None]:
        return self.ends.get


@dataclass
class Machine:
    """The gate's own launches: which still run, and how the others ended"""

    seen: list[str]
    runs: dict[str, StillRuns] = field(default_factory=dict)
    ends: dict[str, End] = field(default_factory=dict)
    stop: StallStop = field(default_factory=lambda: StallStop("stopped"))

    def still_runs(self, launch: Launch) -> StillRuns | None:
        return self.runs.get(launch.session)

    def running(self, launch: Launch) -> Running:
        return self.runs[launch.session].running

    def end(self, launch: Launch) -> End:
        return self.ends.get(launch.session, End.OK)

    def stop_stalled(self, launch: Launch) -> StallStop:
        self.seen.append(f"stop {launch.session}")
        return self.stop

    def check(self, live: Sequence[Launch]) -> LiveChecked:
        alive = tuple(o for o in live if o.session in self.runs)
        held = self.runs[alive[0].session] if alive else None
        ended = tuple((o, self.end(o)) for o in live if o.session not in self.runs)
        return LiveChecked(alive, held, ended, tuple(o.session for o in alive if not self.runs[o.session].stalled))

    def count(self, launches: Launches | None, sessions: Sequence[Session], cap: int) -> LiveSessions:
        known = () if launches is None else (launches.newest, *launches.others)
        ours = {o.session for o in known}
        others = tuple(s.id for s in sessions if s.running and s.id not in ours)
        return LiveSessions(tuple(o for o in known if o.session in self.runs), others, cap)


@dataclass
class LaunchFile:
    seen: list[str]
    kept: Launches | None = None
    owed: tuple[Launch, ...] = ()  # those whose claims wait for the host's pause to end
    fails: dict[int, Exception] = field(default_factory=dict)  # which saves fail, the first being 1
    saves: int = 0

    def load(self) -> Launches | None:
        return self.kept

    def restore(self, launches: Launches | None) -> None:
        self.seen.append("put gate.json back")
        self.kept = launches

    def unreleased(self) -> tuple[Launch, ...]:
        return self.owed

    def keep_unreleased(self, launches: Sequence[Launch]) -> None:
        self.seen.append("write unreleased.json")
        self.owed = tuple(launches)

    def newest(self, launch: Launch) -> None:
        self.save(Launches(launch, None if self.kept is None else self.kept.live))

    def save(self, launches: Launches) -> None:
        self.saves += 1
        if self.saves in self.fails:
            raise self.fails[self.saves]
        self.seen.append("write gate.json")
        self.kept = launches


@dataclass
class HandFile:
    seen: list[str]
    kept: Handed = field(default_factory=Handed)
    logs: dict[str, dt.datetime] = field(default_factory=dict)

    def load(self) -> Handed:
        return self.kept

    def save(self, handed: Handed) -> None:
        self.seen.append("write handed.json")
        self.kept = handed

    def died(self, session: str, at: dt.datetime) -> dt.datetime:
        return self.logs.get(session, at)


@dataclass
class Files:
    """The state files. A test sets what one holds; `kept_walk` is the walk the tick left"""

    seen: list[str]
    hands: HandFile
    result: LastResult | None = None
    cursor_kept: Cursor | None = None
    swept_kept: Swept | None = None
    failed: SweepFailed | None = None
    mark: ListedMark | None = None
    questions_kept: Questions | None = None
    links: frozenset[int] = frozenset()
    asked: tuple[int, ...] = ()
    held: ShipmillError | None = None
    kept_walk: WalkedTick | None = None
    recorded: list[tuple[int, ...]] = field(default_factory=list)  # the items each tick said wait on a decision
    holding: list[tuple[tuple[int, ...], StartHeld | None]] = field(default_factory=list)  # the tiers, and who is held

    def last_result(self) -> LastResult | None:
        return self.result

    def keep_result(self, result: LastResult) -> None:
        self.seen.append("write last-result.json")
        self.result = result

    def keep_cli(self) -> None:
        self.seen.append("write cli.json")

    def check_held(self) -> None:
        if self.held is not None:
            raise self.held

    def decisions(self) -> Sequence[int]:
        return self.asked

    def ask(self, items: Sequence[int]) -> tuple[Asked, ...]:
        self.recorded.append(tuple(items))
        return tuple(Asked(n, NOW, 0) for n in items)

    def keep_sweep_failed(self, failed: SweepFailed | None) -> None:
        self.seen.append("write sweep-failed.json")
        self.failed = failed

    def keep_questions(self, limit: int | None, tiers: Sequence[int], found: Questions | None) -> None:
        self.questions_kept = found

    def keep_held(self, tiers: Sequence[int], found: StartHeld | None) -> None:
        self.seen.append("write held.json")
        self.holding.append((tuple(tiers), found))

    def keep_swept(self, swept: Swept) -> None:
        self.seen.append("write sweep.json")
        self.swept_kept = swept

    def keep_walk(self, walked: WalkedTick) -> None:
        self.seen.append("write the walk")
        self.kept_walk = walked

    def snapshot(self, source: Source) -> tuple[Snapshot | None, Roles | None]:
        return None, None

    def cursor(self) -> Cursor | None:
        return self.cursor_kept

    def handed(self) -> Handed | None:
        return self.hands.kept

    def swept(self) -> Swept | None:
        return self.swept_kept

    def sweep_failed(self) -> SweepFailed | None:
        return self.failed

    def listed(self) -> ListedMark | None:
        return self.mark

    def questions(self) -> Questions | None:
        return self.questions_kept

    def linked(self) -> frozenset[int]:
        return self.links

    def died(self, hand: Hand) -> dt.datetime:
        return self.hands.died(hand.session, hand.at)


@dataclass
class HostSide:
    """The host's pauses; each reason None while none holds"""

    seen: list[str]
    early: str | None = None
    late: str | None = None
    paused: str | None = None
    by_end: str | None = None
    notes: dict[str, HostPause] = field(default_factory=dict)
    end_notes: dict[str, PreflightPause] = field(default_factory=dict)
    noted: list[HostPause | None] = field(default_factory=list)  # the tick's own, each time it asked what holds
    ended: list[PreflightPause] = field(default_factory=list)  # and those its sessions' ends wrote
    ends: list[tuple[str, End]] = field(default_factory=list)  # each end asked to pause the host

    def refused(self) -> str:
        self.seen.append("pause the bucket")
        return "github_limit: paused for 10 minutes"

    def note(self, launch: Launch, end: End | None) -> HostPause | None:
        return self.notes.get(launch.session)

    def holds(self, noted: HostPause | None) -> str | None:
        self.noted.append(noted)
        return self.paused

    def note_end(self, launch: Launch, end: End) -> PreflightPause | None:
        self.ends.append((launch.session, end))
        return self.end_notes.get(launch.session)

    def bucket(self) -> str | None:
        self.seen.append("the bucket's pause")
        return self.early

    def preflight(self) -> str | None:
        self.seen.append("the host's own pauses")
        return self.late

    def holds_end(self, written: Sequence[PreflightPause]) -> str | None:
        self.ended += written
        return self.by_end


@dataclass
class CredentialSide:
    credential: str = "login"
    reason: str | None = None
    notes: dict[str, CredentialPause] = field(default_factory=dict)

    def note(self, launch: Launch, end: End | None) -> CredentialPause | None:
        return self.notes.get(launch.session)

    def holds(self, noted: CredentialPause | None, retry: dt.timedelta) -> str | None:
        return self.reason


@dataclass
class Pauses:
    credentials: CredentialPauses | None = None
    host: HostPauses | None = None


@dataclass
class State:
    """GitHub's state as a walk reads it: the change check, each tier's rows, and the sweep's"""

    seen: list[str]
    found: Changes = field(default_factory=lambda: Changes("sig"))
    tiers: dict[int, list[WatchRow]] = field(default_factory=dict)
    swept: list[WatchRow] = field(default_factory=list)
    updated: dict[int, dt.datetime] = field(default_factory=dict)
    markers: dict[int, Marker] = field(default_factory=dict)
    items: dict[ItemRef, WaitedItem] = field(default_factory=dict)
    broken: ShipmillError | None = None  # what each read of a tier fails with
    dated: list[tuple[int, ...]] = field(default_factory=list)  # the issues each read of `updated` was asked for

    def changes(self, since: dt.datetime | None) -> Changes:
        self.seen.append("change check")
        return self.found

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        self.seen.append(f"tier {number}")
        if self.broken is not None:
            raise self.broken
        return list(self.tiers.get(number, []))

    def sweep(self, changes: Changes) -> list[WatchRow]:
        self.seen.append("sweep")
        return list(self.swept)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        self.dated.append(tuple(numbers))
        return {n: self.updated[n] for n in numbers if n in self.updated}

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return {n: self.markers[n] for n in numbers if n in self.markers}

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return {i: self.items[i] for i in items if i in self.items}


class ListingState(State):
    """A state read that can list the open items, as the gate's own does"""

    def listing(self) -> Listing:
        raise AssertionError("the tick lists through its port")


@dataclass(frozen=True, slots=True)
class Did[T]:
    """What one of the two due writes did"""

    stored: T | None
    line: str | None


@dataclass
class Writes:
    """D-171's two writes, neither due"""

    seen: list[str]
    proposal: Did[Proposals] | None = None
    notice: Did[Notice] | None = None

    def upgrades(self, sweeping: bool) -> Did[Proposals] | None:
        return self.proposal

    def permissions(self, sweeping: bool) -> Did[Notice] | None:
        return self.notice

    def keep(self) -> None:
        self.seen.append("write proposed.json")


@dataclass(frozen=True, slots=True)
class Bot:
    login: str


@dataclass
class GitHub:
    seen: list[str]
    source: State
    holding: Hold = field(default_factory=Hold)
    bot: Bot = Bot("app-bot[bot]")
    app_error: ShipmillError | None = None
    app_verdict: GitHubVerdict | None = None
    resolved: tuple[ResolvedRole, ...] = ()
    pulled: tuple[ListedPull, ...] = ()
    items: Listing = field(default_factory=lambda: Listing({}))
    unkept: str | None = None
    login_error: ShipmillError | None = None
    maintainers: tuple[str, ...] = ()  # whom the sweep's writes were made for
    reads: list[StateRead] = field(default_factory=list)  # how each state was read

    def __post_init__(self) -> None:
        self.due = Writes(self.seen)
        self.met: list[WalkMet] = []  # each walk that a listing was made of

    def hold(self) -> Hold:
        self.seen.append("hold")
        return self.holding

    def login(self) -> str:
        if self.login_error is not None:
            raise self.login_error
        return "amy"

    def app(self, app_id: int) -> Identity:
        self.seen.append("app")
        if self.app_error is not None:
            raise self.app_error
        return self.bot

    def app_failed(self, error: ShipmillError, app_id: int) -> GitHubVerdict | None:
        return self.app_verdict

    def roles(self, roles: RolesConfig) -> tuple[ResolvedRole, ...]:
        return self.resolved

    def state(self, read: StateRead) -> Source:
        self.reads.append(read)
        return self.source

    def pulls(self, changes: Changes) -> tuple[ListedPull, ...]:
        return self.pulled

    def listing(self, lister: Lister, read: StateRead) -> ListingRead:
        self.seen.append("list")
        return ListingRead(self.items, self.unkept)

    def writes(self, identity: Identity | None, maintainers: tuple[str, ...]) -> Writes:
        self.maintainers = maintainers
        return self.due

    def listing_reads(self, source: Source, met: WalkMet, read: StateRead) -> ListingReads:
        self.met.append(met)
        return ListingReads("/gates/app", MappingProxyType({}), None, MappingProxyType({}), Verdicts({}))


@dataclass
class Checks:
    """The checks right before a launch, each one the gate doesn't have until a test gives its answer"""

    seen: list[str]
    auth: ClaudeAuth | None = None
    reaches: GitHubVerdict | None = None
    loaded: PluginRead | None = None
    refusals: list[LaunchRefusal] = field(default_factory=list)

    def login(self) -> ClaudeAuth | None:
        self.seen.append("login check")
        return self.auth

    def note_login(self, passes: bool) -> None:
        self.seen.append(f"login {'passes' if passes else 'fails'}")

    def github(self, identity: Identity | None) -> GitHubVerdict | None:
        self.seen.append("github check")
        return self.reaches

    def plugin(self) -> PluginRead | None:
        self.seen.append("plugin read")
        return self.loaded

    def prepare(self, identity: Identity | None) -> None:
        self.seen.append("prepare")

    def pause_host(self, refused: LaunchRefusal) -> None:
        self.refusals.append(refused)


@dataclass
class World:
    """`tick(world.ports(), world.given())` is a tick in it"""

    agents: AgentsConfig = field(default_factory=config)
    credential: Credential | None = None
    precheck: Prechecked | None = None
    claims: TickClaims | None = None
    report: LimitReport | None = None
    pauses: Pauses = field(default_factory=Pauses)
    seen: list[str] = field(default_factory=list)
    prechecks: list[Prechecks] = field(default_factory=list)  # each precheck.json kept

    def __post_init__(self) -> None:
        self.checkout = Checkout(self.seen)
        self.sessions = Sessions(self.seen)
        self.machine = Machine(self.seen)
        self.launches = LaunchFile(self.seen)
        self.hands = HandFile(self.seen)
        self.files = Files(self.seen, self.hands)
        self.state = State(self.seen)
        self.github = GitHub(self.seen, self.state)
        self.checks = Checks(self.seen)
        self.host = HostSide(self.seen)

    def settings(self) -> AgentsConfig:
        self.seen.append("settings")
        return self.agents

    @contextmanager
    def timed(self, phase: str) -> Iterator[None]:
        yield

    def ports(self) -> Ports:
        given, pre = self.credential, self.precheck

        def prechecked(sessions: Sequence[Session], walk: bool, sweep: bool) -> Prechecked:
            assert pre is not None
            self.seen.append("pre-check")
            return pre

        return Ports(
            self.checkout,
            None if given is None else lambda: given,
            self.settings,
            self.sessions,
            self.machine,
            self.launches,
            self.hands,
            self.files,
            self.claims,
            self.report,
            self.pauses,
            None if pre is None else prechecked,
            self.prechecks.append,
            self.github,
            self.checks,
            self.timed,
        )

    def walked_before(self) -> None:
        """An hour ago a walk read all there is, and the sweep isn't due: a tick now has nothing to do"""
        self.files.cursor_kept = Cursor(NOW - HOUR, "sig", base_red=False)
        self.files.swept_kept = Swept(NOW, (), None)

    def lists(self, *items: Listed) -> None:
        """GitHub's list of the open items, which the state read can now ask for"""
        self.state = ListingState(**vars(self.state))
        self.github.source = self.state
        self.github.items = Listing({i.number: i for i in items})

    def given(self, *, dry_run: bool = False, walk: bool = False, sweep: bool = False) -> Given:
        return Given(REPO, NOW, dry_run, walk, sweep)


def launched(session: str = "s1", item: str | None = "NEW #3", minutes: int = 10, pid: int = 7) -> Launch:
    """A headless launch of that session, that many minutes ago"""
    return Launch(
        "sig", GateSession(session), NOW - minutes * MINUTE, Process(pid, "Sun Oct  4 11:50:00 2026"), item=item
    )


def runs(launch: Launch, stalled: bool = False) -> StillRuns:
    """What `Machine.still_runs` says of a launch whose process runs"""
    running = Running(launch.session, launch.item, launch.minutes(NOW), 1)
    return StillRuns(running, stalled, f"session {launch.session} {'is stalled' if stalled else 'runs'}")


def listed(session: str, state: str | None = "working") -> Session:
    """A background session as `claude agents` lists it"""
    return Session(session, session_name(REPO), None, state)


def ended(found: Ended | Ready) -> Ended:
    assert isinstance(found, Ended), f"the tick went on to {type(found).__name__}"
    return found


def ready(found: Ended | Ready) -> Ready:
    assert isinstance(found, Ready), f"the tick ended: {found.decision.action}: {found.decision.reason}"
    return found


def issue(number: int, state: str = "NEW") -> WatchRow:
    """A tier 6 row that names one issue"""
    return WatchRow("ISSUES", REPO, f"{state} #{number}", True)


def calm() -> World:
    """A gate that walked an hour ago"""
    world = World()
    world.walked_before()
    return world


def moved(world: World) -> World:
    """An issue updated since the last walk, so the tick walks"""
    world.state.found = replace(world.state.found, updated=(3,))
    return world


def walk_of(world: World) -> WalkedTick:
    """The walk the tick left on record"""
    assert world.files.kept_walk is not None
    return world.files.kept_walk


def hand(session: str = "s1", hours: float = 1, **given: object) -> Hand:
    """A hand to that session, that many hours ago"""
    return replace(Hand(GateSession(session), NOW - hours * HOUR), **given)  # type: ignore[arg-type]


def an_issue(number: int, updated: dt.datetime) -> Listed:
    """An open issue as GitHub's list gives it"""
    return Listed(number, Kind.ISSUE, "t", updated, Labels())


def prechecked(
    world: World, *, runs: bool = True, wanted: bool | None = None, hold: tuple[str, ...] = (), head: str | None = None
) -> None:
    """The world's gate has a pre-check that found that. Its cursor is an hour old"""
    kept = Prechecks((KeptRead("issues", "etag", "old"),), NOW - HOUR, hold, default="main")
    run = PrecheckRun((), 3, 3)
    reads = (KeptRead("issues", "etag", "new"),)
    cursor = Cursor(NOW - HOUR, "sig")
    world.precheck = Prechecked(kept, runs, runs if wanted is None else wanted, run, cursor, head, reads)


def claimed(launch: Launch, *numbers: int, minutes: int = 60) -> Launch:
    """The launch with its claims on those numbers, which end that many minutes from now"""
    return replace(launch, claims=Claimed(own(launch.session), numbers, NOW + minutes * MINUTE))


def own(session: str) -> Holder:
    """The holder a gate's launch claims as"""
    return Holder(f"gate {session}")


def claims(world: World, *launches: Launch, others: Sequence[tuple[int, int]] = (), dry_run: bool = False) -> FakeHub:
    """GitHub's claim refs as those launches wrote them, and another session's on each (number, minutes left)"""
    hub = FakeHub()
    for launch in launches:
        assert launch.claims is not None
        for number in launch.claims.numbers:
            take(hub, Claim(ClaimNumber(number), launch.claims.holder, Until.at(launch.claims.until)))
    for number, minutes in others:
        take(hub, Claim(ClaimNumber(number), Holder("amy-laptop"), Until.at(NOW + minutes * MINUTE)))
    hub.calls.clear()
    world.claims = TickClaims(lambda: hub, world.timed, NOW, dry_run)
    return hub


def standing(hub: FakeHub) -> dict[int, tuple[str, int]]:
    """Each live claim: its number, its holder and the minutes it still has"""
    return {
        r.claim.number.value: (str(r.claim.holder), int((r.claim.until.value - NOW) / MINUTE))
        for r in read_claims(hub)
        if r.claim is not None and r.claim.live(NOW)
    }


class Failing(State):
    """A state whose sweep fails"""

    def __init__(self, state: State, error: ShipmillError) -> None:
        super().__init__(**vars(state))
        self.error = error

    def sweep(self, changes: Changes) -> list[WatchRow]:
        raise self.error


class Asking(State):
    """A state that says which waited items it was asked for"""

    def __init__(self, state: State, asked: list[tuple[ItemRef, ...]]) -> None:
        super().__init__(**vars(state))
        self.asked = asked

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        self.asked.append(tuple(items))
        return super().waited_items(items)


class NoHands(Files):
    """State files from before `handed.json`"""

    def handed(self) -> Handed | None:
        return None


class Rereading(State):
    """A state whose tier 6 gives other rows at each read, the last of them first"""

    def __init__(self, state: State, given: list[list[WatchRow]]) -> None:
        super().__init__(**vars(state))
        self.given = given

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        return self.given.pop() if number == 6 else super().tier(number, changes)
