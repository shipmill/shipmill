"""A run of the gate for v2's lasting tests (spec 173): `tick_world`'s tick with every port of
`reconcile.recording` and `reconcile.journal` faked around it. As made, the tick is quiet, no file holds anything, no
prune is due to fail and the branch is up to date; a test changes the one thing it is about. `seen` is the tick's own,
so a test can say what came before what"""

import datetime as dt
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.decision import PluginRead
from shipmill.domain.gate.gate_records import (
    End,
    Launched,
    LiveRecord,
    NotTaken,
    PruneRecord,
    SandboxRefused,
    SessionEnd,
    TickLine,
    TickRecord,
    Unpushed,
)
from shipmill.domain.gate.host import Worktrees
from shipmill.domain.gate.launch import Launches, Process
from shipmill.domain.gate.prompt import StateScripts
from shipmill.domain.gate.tick_journal import LogResult, TickEntry
from shipmill.domain.gate.tick_report import TickReport, TickTold
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.worktrees import SESSION_TREE, SESSION_TREES, Judged, TreeVerdict, Worktree
from shipmill.domain.items.item_rules import Roles
from shipmill.ops.session_start import Confined, HeadlessStart
from shipmill.reconcile.launching import LaunchPorts, WalkRead
from shipmill.reconcile.recording import PhaseClock, RunPorts, UnreadSandbox, run

from .tick_world import MINUTE, NOW, World, calm

ONE, TWO, THREE = (f"{n}{n}{n}{n}{n}{n}{n}{n}-{n}{n}{n}{n}-4{n}{n}{n}-8{n}{n}{n}-{str(n) * 12}" for n in (1, 2, 3))
"""Session ids"""
ENDED = NOW + 2 * MINUTE  # when each tick ends
GATE = Path("/gates/app")


def session_path(session: str) -> Path:
    return GATE / SESSION_TREES / f"{SESSION_TREE}{session}"


@dataclass
class RunFiles:
    """The state files beside the tick's own. `ticks` is each tick.json kept, the last one what the next tick reads"""

    seen: list[str]
    ticks: list[TickRecord] = field(default_factory=list)
    broken: ShipmillError | None = None  # tick.json can't be read
    unread: UnreadSandbox | None = None
    denials: dict[str, tuple[str, ...]] = field(default_factory=dict)
    alive: LiveRecord | None = None
    waits: NotTaken | None = None
    snapped: tuple[Snapshot | None, Roles | None] = (None, None)
    pruned: PruneRecord | ShipmillError | None = None
    going: tuple[str, ...] = ()

    def tick(self) -> TickRecord | None:
        self.seen.append("read tick.json")
        if self.broken is not None:
            raise self.broken
        return self.ticks[-1] if self.ticks else None

    def keep_tick(self, record: TickRecord) -> None:
        self.seen.append("write tick.json")
        self.ticks.append(record)

    def unread_sandbox(self) -> UnreadSandbox | None:
        return self.unread

    def keep_sandbox_read(self, session: str) -> None:
        self.seen.append(f"sandbox of {session} read")

    def denied(self, session: str) -> tuple[str, ...]:
        self.seen.append(f"denials of {session}")
        return self.denials.get(session, ())

    def live(self) -> LiveRecord | None:
        return self.alive

    def not_taken(self) -> NotTaken | None:
        return self.waits

    def snapshot(self) -> tuple[Snapshot | None, Roles | None]:
        self.seen.append("read snapshot.json")
        return self.snapped

    def running(self) -> Collection[str]:
        self.seen.append("which sessions run")
        return self.going

    def prune(self) -> PruneRecord | None:
        if isinstance(self.pruned, ShipmillError):
            raise self.pruned
        return self.pruned

    def keep_prune(self, record: PruneRecord) -> None:
        self.seen.append("write prune.json")
        self.pruned = record


@dataclass
class Log:
    """An ended session's log"""

    path: Path
    at: dt.datetime
    said: LogResult | ValueError
    ended: End
    numbers: tuple[int, ...]

    def written(self) -> dt.datetime:
        return self.at

    def result(self) -> LogResult:
        if isinstance(self.said, ValueError):
            raise self.said
        return self.said

    def end(self) -> End:
        return self.ended

    def touched(self) -> tuple[int, ...]:
        return self.numbers


def line(entry: TickEntry) -> TickLine:
    """A tick's entry as history reads its line back"""
    record, launches = entry.record, tuple(Launched(o.session, o.item, entry.record.at) for o in entry.launches)
    return TickLine(
        record.at,
        entry.ended,
        record.action,
        record.reason,
        entry.session,
        entry.item,
        record.record(),
        launches=launches or None,
        starts={one.session: one.at for one in entry.begun} or None,
    )


@dataclass
class Journal:
    """ticks.jsonl and sessions.jsonl, whose lines a test may start with, and the sessions' logs"""

    seen: list[str]
    kept: Callable[[], Launches | None]
    lines: list[TickLine] = field(default_factory=list)
    entries: list[TickEntry] = field(default_factory=list)  # the lines this world's ticks added
    ended: dict[str, SessionEnd] = field(default_factory=dict)
    logs: dict[str, Log] = field(default_factory=dict)
    going: tuple[str, ...] = ()
    counted: Mapping[str, int] | None = None
    trees: tuple[Unpushed, ...] = ()
    hands: tuple[str, ...] = ()
    broken: ShipmillError | None = None
    asked: list[tuple[object, ...]] = field(default_factory=list)  # each time a log or a push was asked about
    retained: list[tuple[dt.datetime, set[str]]] = field(default_factory=list)

    def launches(self) -> Launches | None:
        return self.kept()

    def running(self, launches: Launches) -> Collection[str]:
        return self.going

    def states(self) -> Mapping[str, int] | None:
        self.seen.append("count the states")
        return self.counted

    def add_tick(self, entry: TickEntry) -> None:
        self.seen.append("journal the tick")
        if self.broken is not None:
            raise self.broken
        self.entries.append(entry)
        self.lines.append(line(entry))

    def ticks(self) -> Sequence[TickLine]:
        return self.lines

    def ends(self) -> Mapping[str, SessionEnd]:
        return self.ended

    def add_end(self, end: SessionEnd) -> None:
        self.ended[end.session] = end

    def log(self, session: str, begun: dt.datetime) -> Log | None:
        self.asked.append(("log", session, begun))
        return self.logs.get(session)

    def unpushed(self, begun: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        self.asked.append(("unpushed", begun, ended))
        return self.trees

    def handed(self) -> Collection[str]:
        return self.hands

    def retain(self, now: dt.datetime, named: Collection[str]) -> None:
        self.retained.append((now, set(named)))


@dataclass
class Tree:
    """A session's worktree, landed, with those uncommitted changes"""

    changes: tuple[str, ...]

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
    """The sessions' worktrees under the gate's checkout: each session's uncommitted changes"""

    seen: list[str]
    root: Path = GATE
    held: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def landing_branch(self) -> str:
        return "main"

    def any_session(self) -> bool:
        return bool(self.held)

    def present(self) -> Sequence[Path]:
        return [session_path(session) for session in self.held]

    def own(self, path: Path) -> bool:
        return True

    def session(self, path: Path, others: Collection[Path]) -> Tree:
        return Tree(self.held[path.name.removeprefix(SESSION_TREE)])

    def add(self, path: Path) -> None:
        self.held[path.name.removeprefix(SESSION_TREE)] = ()

    def remove(self, path: Path) -> None:
        session = path.name.removeprefix(SESSION_TREE)
        self.seen.append(f"remove the worktree of {session}")
        del self.held[session]

    def drop_branch(self, branch: str) -> None:
        raise AssertionError("a session's worktree has no branch")


@dataclass
class Branch:
    """The gate's checkout as the catch-up sees it: main, up to date, in the main checkout"""

    seen: list[str]
    root: Path = GATE
    local: str | None = "a" * 40
    ahead: int = 0
    behind: int = 0
    trees: tuple[Worktree, ...] = (Worktree(Path("/work/app"), "a" * 40, "main"),)
    dirty: bool = False
    broken: ShipmillError | None = None

    def landing_branch(self) -> str:
        return "main"

    def track(self, branch: str) -> None:
        self.seen.append(f"track {branch}")

    def main(self, branch: str) -> Main:
        return Main(branch, self.local, "b" * 40, self.ahead, self.behind, False)

    def worktrees(self) -> Sequence[Worktree]:
        return self.trees

    def clean(self, path: Path) -> bool:
        return not self.dirty

    def move(self, main: Main) -> None:
        if self.broken is not None:
            raise self.broken
        self.seen.append(f"move {main.branch}")

    def forward(self, path: Path, branch: str) -> None:
        if self.broken is not None:
            raise self.broken
        self.seen.append(f"forward {path} on {branch}")

    # the refresh's side, which no catch-up asks

    def linked(self) -> bool:
        raise AssertionError("a catch-up refreshes nothing")

    def changed(self) -> Sequence[str]:
        raise AssertionError("a catch-up refreshes nothing")

    def on(self) -> str | None:
        raise AssertionError("a catch-up refreshes nothing")

    def added(self, branch: str) -> Collection[str]:
        raise AssertionError("a catch-up refreshes nothing")

    def untracked(self) -> Collection[str]:
        raise AssertionError("a catch-up refreshes nothing")

    def displace(self, files: Sequence[str], now: dt.datetime) -> Path:
        raise AssertionError("a catch-up refreshes nothing")

    def set_aside(self, now: dt.datetime) -> Path:
        raise AssertionError("a catch-up refreshes nothing")

    def detach(self, branch: str) -> None:
        raise AssertionError("a catch-up refreshes nothing")


@dataclass
class Started:
    """Claude Code starting sessions, no more than a run's record needs; the launch has a world of its own"""

    seen: list[str]
    grant: tuple[str, ...] = ()

    def attached(self, text: str, holder: Holder | None) -> str:
        self.seen.append("start")
        return ONE

    def headless(self, start: HeadlessStart[str]) -> int:
        self.seen.append("start")
        return 7

    def process(self, pid: int) -> Process:
        return Process(pid, "Sun Oct  4 12:00:00 2026")

    def own(self) -> Process:
        return Process(77, None)

    def stop(self, session: str) -> None:
        raise AssertionError("no finished session waits to be stopped")

    def confined(self, number: int | None, bot_login: str | None, tree: Path | None) -> Confined[str] | None:
        return Confined("box", self.grant) if self.grant else None

    def clear_drafts(self) -> None:
        pass


@dataclass
class LaunchFiles:
    snapshot: Path = Path("/state/snapshot.json")

    def keep_snapshot(self, read: WalkRead) -> None:
        pass

    def log(self, session: str) -> Path:
        return Path(f"/state/sessions/{session}.log")

    def log_end(self, session: str) -> dt.datetime | None:
        return None

    def put_back(self) -> Callable[[], None]:
        return lambda: None


@dataclass
class Facts:
    def scripts(self, plugin: PluginRead | None) -> StateScripts:
        return StateScripts("1.2.3")

    def product_gh(self, plugin: PluginRead | None) -> str | None:
        return None


@dataclass
class Seconds:
    """A timer each of whose readings is a second after the last, so a phase that runs once takes one"""

    now: float = 0.0

    def __call__(self) -> float:
        self.now += 1
        return self.now


@dataclass
class RunWorld:
    """`world.run()` is the gate's run in it"""

    tick: World = field(default_factory=calm)
    told: TickTold = TickTold()
    judged: tuple[Judged, ...] | ShipmillError = ()  # the worktrees as the prune leaves them, or why it failed
    hours: int | ShipmillError = 6  # prune_hours
    catch_up: Callable[[], bool] | None = None
    said: list[str] = field(default_factory=list)
    begun: dt.datetime = NOW + MINUTE  # when each session starts

    def __post_init__(self) -> None:
        self.seen = self.tick.seen
        self.files = RunFiles(self.seen)
        self.journal = Journal(self.seen, lambda: self.tick.launches.kept)
        self.trees = Trees(self.seen)
        self.branch = Branch(self.seen)
        self.starts = Started(self.seen)
        self.dry: list[bool] = []  # what each prune was told of a dry run

    def judge(self, dry_run: bool) -> Sequence[Judged]:
        self.seen.append("prune")
        self.dry.append(dry_run)
        if isinstance(self.judged, ShipmillError):
            raise self.judged
        return self.judged

    def prune_hours(self) -> int:
        if isinstance(self.hours, ShipmillError):
            raise self.hours
        return self.hours

    def run(self, *, later: dt.timedelta = dt.timedelta(), dry_run: bool = False, walk: bool = False) -> TickReport:
        """later: how long after the first tick's time"""
        phases, sessions = PhaseClock(Seconds()), iter([uuid.UUID(s) for s in (ONE, TWO, THREE)])
        trees: Worktrees = self.trees
        return run(
            replace(self.tick.ports(), timed=phases.timed),
            LaunchPorts(
                self.starts,
                LaunchFiles(),
                Facts(),
                trees,
                None,
                lambda: None,
                lambda: next(sessions),
                lambda: self.begun,
                self.said.append,
            ),
            RunPorts(
                self.files,
                self.journal,
                lambda: self.told,
                phases,
                self.prune_hours,
                self.judge,
                trees,
                self.branch,
                self.catch_up,
                lambda: ENDED + later,
                self.said.append,
            ),
            replace(self.tick.given(dry_run=dry_run, walk=walk), now=NOW + later),
        )

    def recorded(self) -> TickRecord:
        """tick.json as the last run left it"""
        return self.files.ticks[-1]

    def seconds(self) -> dict[str, float]:
        """Each phase the last run timed"""
        phases = self.recorded().phases
        assert phases is not None
        return dict(phases.seconds)


def judged(path: str, verdict: TreeVerdict = TreeVerdict.REMOVED) -> Judged:
    return Judged(Worktree(Path("/work/app") / path, "a" * 40, "feat/x"), path, NOW, 30, verdict, None)


def refused_in(session: str) -> SandboxRefused:
    return SandboxRefused(session, 2, "curl https://example.org", "example.org", "add it to the sandbox's hosts")
