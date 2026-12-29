"""The launch of a tick for v2's lasting tests (spec 173, slice 17): every port of `reconcile.launching`, faked, over
`tick_world`'s world. `seen` is one list for both, so a test can say what came before a session started"""

import datetime as dt
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.decision import PluginRead
from shipmill.domain.gate.host import SessionTree
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.launched import OneLaunch, TickLaunch
from shipmill.domain.gate.prompt import StateScripts
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.ops.session_start import Confined, HeadlessStart
from shipmill.ops.verify_commands import Verifier
from shipmill.reconcile.launching import LaunchPorts, WalkRead, launch_all
from shipmill.reconcile.tick import tick

from .claims_hub import FakeHub
from .tick_world import NOW, World, calm, claims, config, issue, moved, ready

FIRST, SECOND, THIRD = (str(uuid.UUID(int=n << 96 | 4 << 76 | 8 << 60)) for n in (1, 2, 3))
STARTED = "Sun Oct  4 12:00:00 2026"
TICK = Process(77, "Sun Oct  4 11:59:58 2026")  # the tick's own


@dataclass
class Starts:
    """Claude Code. `begun` holds each headless start and `texts` each interactive one's prompt"""

    seen: list[str]
    begun: list[HeadlessStart[str]] = field(default_factory=list)
    texts: list[tuple[str, Holder | None]] = field(default_factory=list)
    boxed: Confined[str] | None = None
    asked: list[tuple[int | None, str | None, Path | None]] = field(default_factory=list)  # each sandbox asked for
    unconfined: ShipmillError | None = None
    fails_at: int | None = None  # which start fails, the first being 1
    process_read: bool = True
    refused_at: tuple[int, ShipmillError] | None = None  # which session's sandbox can't be read, and why

    def _start(self, what: str) -> None:
        self.seen.append(what)
        if len(self.begun) + len(self.texts) + 1 == self.fails_at:
            raise ShipmillError("claude could not be started", fix="claude --version")

    def attached(self, text: str, holder: Holder | None) -> str:
        self._start("start an interactive session")
        self.texts.append((text, holder))
        return "s9"

    def headless(self, start: HeadlessStart[str]) -> int:
        self._start(f"start {start.session}")
        self.begun.append(start)
        return 100 + len(self.begun)

    def process(self, pid: int) -> Process:
        return Process(pid, STARTED if self.process_read else None)

    def own(self) -> Process:
        return TICK

    def stop(self, session: str) -> None:
        self.seen.append(f"stop {session}")

    def confined(self, number: int | None, bot_login: str | None, tree: Path | None) -> Confined[str] | None:
        self.seen.append("sandbox")
        self.asked.append((number, bot_login, tree))
        if self.refused_at is not None and len(self.asked) == self.refused_at[0]:
            raise self.refused_at[1]
        if self.unconfined is not None:
            raise self.unconfined
        return self.boxed

    def clear_drafts(self) -> None:
        self.seen.append("clear the drafts")


@dataclass
class LaunchedFiles:
    world: World
    snapshot: Path = Path("/state/snapshot.json")
    kept: list[WalkRead] = field(default_factory=list)
    ends: dict[str, dt.datetime] = field(default_factory=dict)  # when each session's log was last written

    def keep_snapshot(self, read: WalkRead) -> None:
        self.world.seen.append("write snapshot.json")
        self.kept.append(read)

    def log(self, session: str) -> Path:
        return Path(f"/state/logs/{session}.log")

    def log_end(self, session: str) -> dt.datetime | None:
        return self.ends.get(session)

    def put_back(self) -> Callable[[], None]:
        before = self.world.files.kept_walk

        def back() -> None:
            self.world.seen.append("put the walk back")
            self.world.files.kept_walk = before

        return back


@dataclass
class Facts:
    asked: list[PluginRead | None] = field(default_factory=list)
    product: str | None = None

    def scripts(self, plugin: PluginRead | None) -> StateScripts:
        self.asked.append(plugin)
        return StateScripts("1.2.3")

    def product_gh(self, plugin: PluginRead | None) -> str | None:
        return self.product


@dataclass
class Tree:
    """A session's worktree as git tells of it: clean, on a commit a local branch holds"""

    changes: tuple[str, ...] = ()

    def inside(self) -> Sequence[Path]:
        return ()

    def changed(self) -> Sequence[str]:
        return self.changes

    def head(self) -> str:
        return "a" * 40

    def on_local_branch(self, commit: str) -> bool:
        return True

    def on_origin(self, commit: str, branch: str) -> bool:
        return True


@dataclass
class Trees:
    seen: list[str]
    root: Path = Path("/gates/app")
    there: list[Path] = field(default_factory=list)
    found: Tree = field(default_factory=Tree)

    def landing_branch(self) -> str:
        return "main"

    def any_session(self) -> bool:
        return bool(self.there)

    def present(self) -> Sequence[Path]:
        return [self.root, *self.there]

    def own(self, path: Path) -> bool:
        return path.parent == self.root / ".claude" / "worktrees"

    def session(self, path: Path, others: Collection[Path]) -> SessionTree:
        return self.found

    def add(self, path: Path) -> None:
        self.seen.append(f"add {path.name}")
        self.there.append(path)

    def remove(self, path: Path) -> None:
        self.seen.append(f"remove {path.name}")
        self.there.remove(path)

    def drop_branch(self, branch: str) -> None:
        raise AssertionError("a session's worktree is detached")


@dataclass
class LaunchWorld:
    """`launch(world)` is a tick in it and the launch of what it hands"""

    world: World
    verifier: Verifier | None = None
    named: str | None = "login"  # the credential its sessions run with
    said: list[str] = field(default_factory=list)
    clock: Callable[[], dt.datetime] = lambda: NOW

    def __post_init__(self) -> None:
        self.starts = Starts(self.world.seen)
        self.files = LaunchedFiles(self.world)
        self.facts = Facts()
        self.trees = Trees(self.world.seen)
        self.sessions = iter((FIRST, SECOND, THIRD))

    def ports(self) -> LaunchPorts[str]:
        return LaunchPorts(
            self.starts,
            self.files,
            self.facts,
            self.trees,
            self.verifier,
            lambda: self.named,
            lambda: uuid.UUID(next(self.sessions)),
            self.clock,
            self.said.append,
        )

    def kept(self) -> Launch:
        """gate.json's newest launch"""
        assert self.world.launches.kept is not None
        return self.world.launches.kept.newest

    def hands(self) -> dict[str, str]:
        """The session each item's newest hand went to, as the tick left handed.json"""
        assert self.world.files.kept_walk is not None
        return {key: hand.session for key, hand in self.world.files.kept_walk.handed.hands.items()}


def launch(made: LaunchWorld) -> TickLaunch:
    world, given = made.world, made.world.given()
    return launch_all(world.ports(), made.ports(), given, ready(tick(world.ports(), given)))


def only(made: LaunchWorld) -> OneLaunch:
    return launch(made).chosen


def handing(
    *rows: WatchRow, max_sessions: int = 1, tier: int = 6, agents: Mapping[str, object] | None = None
) -> LaunchWorld:
    """A gate whose walk finds those rows, its sessions headless unless told otherwise"""
    world = moved(calm())
    world.agents = replace(config(max_sessions=max_sessions), **(agents or {}))  # type: ignore[arg-type]
    world.state.tiers[tier] = list(rows)
    return LaunchWorld(world)


def issues(*numbers: int) -> WatchRow:
    """One row that names each of those issues"""
    return replace(issue(3), detail="NEW " + " ".join(f"#{n}" for n in numbers))


def two(**agents: object) -> LaunchWorld:
    """Two items, a session each"""
    return handing(issue(5), issue(6), max_sessions=2, agents=agents)


class Raced(FakeHub):
    """GitHub's claims as another gate changes them right after this tick's walk read them"""

    def __init__(self, *numbers: int) -> None:
        super().__init__()
        self.numbers = numbers

    def create_ref(self, ref: str, sha: str) -> bool:
        if any(ref.endswith(f"/{n}") for n in self.numbers):
            self.calls.append("create")
            return False
        return super().create_ref(ref, sha)


def raced(made: LaunchWorld, *numbers: int) -> Raced:
    """Another holder claims those numbers after the walk"""
    claims(made.world)
    hub = Raced(*numbers)
    before = made.world.claims
    assert before is not None
    made.world.claims = replace(before, make=lambda: hub)
    return hub


@dataclass
class Check:
    """The gate's check of [agents] verify"""

    seen: list[str]
    due: bool = True
    error: ShipmillError | None = None
    print: str = "f1"
    planned: list[tuple[str, ...]] = field(default_factory=list)
    kept: str | None = None  # the inputs of the result on record

    def prior(self) -> Prior | None:
        return None if self.kept is None else Prior(self.kept, self.due)

    def plan(self, commands: tuple[str, ...]) -> Plan:
        self.planned.append(commands)
        return Plan(self)


@dataclass
class Prior:
    fingerprint: str
    old: bool

    def due(self, current: str, now: dt.datetime, retry: dt.timedelta) -> bool:
        return current != self.fingerprint or self.old


@dataclass
class Plan:
    check: Check

    @property
    def fingerprint(self) -> str:
        return self.check.print

    def run(self) -> Plan:
        self.check.seen.append("run the check")
        if self.check.error is not None:
            raise self.check.error
        return self

    def line(self) -> str:
        return "1 of 2 commands fail: pnpm test (not found)"

    def save(self) -> None:
        self.check.kept = self.check.print


def verifying(made: LaunchWorld, **given: object) -> Check:
    check = Check(made.world.seen, **given)  # type: ignore[arg-type]
    made.verifier = check
    return check
