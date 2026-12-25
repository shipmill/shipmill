"""Spec 157, a limit end's report: the tick that releases the claims of a session the usage limit
ended posts on each released item its status comment through spec 147's progress operation,
naming the limit, the end in UTC, the released claim, and each unpushed worktree whose branch
names the item; the session's sessions.jsonl line keeps those worktrees under unpushed, and
`shipmill history` prints them. Another end and a dry run do neither. GitHub's claim refs are
test_claims.py's FakeHub, the status comments FakeProgress, both in memory; the worktrees are
read from a throwaway repository with their creation times given, never the filesystem's"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import history, model
from shipmill.claims import Until
from shipmill.claude_token import Credential
from shipmill.commands import history as command
from shipmill.errors import ReleaseError
from shipmill.gate import Action, limit_status, state_dir
from shipmill.gitrepo import Git
from shipmill.operations import Refusal
from shipmill.walk import End
from shipmill.worktrees import Unpushed, unpushed

from . import writes as wt
from .test_claims import FakeHub
from .test_gate import checkout
from .test_gate_claims import EARLIER, OTHER, claimed, tip, until
from .test_gate_ended_hands import ENDS
from .test_gate_limit_end_claims import MINE, ended, folder, found, tick
from .test_gate_walk import NOW, REPO
from .test_history import ends, launch_line
from .test_worktrees import Checkout, repo, template

__all__ = ["checkout", "folder", "found", "repo", "template"]  # the fixtures, imported for the tests below

LAUNCHED = NOW - dt.timedelta(minutes=10)  # the ended session's launch, as ended() records it
LOG_END = NOW - dt.timedelta(minutes=1)  # its log's last write, as ended() leaves it
TREES = (
    Unpushed(".claude/worktrees/agent-a", "feat/842-limit-report", "a" * 40, 3),
    Unpushed("tmp/wt-84", "fix/84-other", "b" * 40, 1),  # names 84, never 842
    Unpushed(".claude/worktrees/agent-b", "worktree-agent-b", "c" * 40, 2),  # names no item
)


@dataclass
class FakeProgress:
    """spec 147's ProgressHub: each status comment written, by number; failing's writes raise"""

    failing: frozenset[int] = frozenset()
    written: dict[int, str] = field(default_factory=dict)
    repo: str = REPO

    def write(self, number: int, text: str) -> model.Commented:
        if number in self.failing:
            raise ReleaseError(f"gh issue comment {number} --status exited 1")
        self.written[number] = text
        return wt.posted(f"https://github.com/{REPO}/issues/{number}#issuecomment-{number}", text)

    def viewer(self) -> str:
        return "shipmill-demo[bot]"

    def vet(self, number: int, body: str) -> list[Refusal]:
        return []

    def comments(self, number: int) -> Sequence[tuple[int, str, str]]:
        return []


@dataclass
class Trees:
    """The gate's unpushed seam: each window it was asked about, and TREES"""

    asked: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)

    def __call__(self, git: Git, launched: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]:
        self.asked.append((launched, ended))
        return TREES


def limit_ended(git: Git, found: Credential, end: End = End.LIMIT) -> FakeHub:
    """The gate's last session, holding 842 by gate.json and 900 it took itself, ended with end;
    the journal's LAUNCH line names it, so the tick that records its end writes its line"""
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=40)
    claimed(hub, 900, MINE, minutes=40)
    claimed(hub, 950, OTHER, minutes=40)  # another holder's: no comment
    ended(git, found.token, (842,), *ENDS[end])
    history.append(state_dir(git) / history.TICKS, launch_line(str(EARLIER), LAUNCHED, "ISSUES NEW #842"))
    return hub


def held_until(hub: FakeHub, number: int) -> Until:
    found = tip(hub, number)[0]
    assert found is not None
    return found.until


def session_line(git: Git) -> dict[str, object]:
    [line] = [e for e in ends(state_dir(git)) if e["session"] == str(EARLIER)]
    return line


# -- S-157-3: a dry run ---------------------------------------------------------------------------


def test_s157_3_a_dry_run_tick_recording_a_limit_end_releases_nothing_writes_no_unpushed_and_posts_nothing(
    checkout: Git, folder: Path, found: Credential
) -> None:
    hub = limit_ended(checkout, found)
    progress, trees = FakeProgress(), Trees()

    decision, _ = tick(
        checkout, hub, folder, found, dry_run=True, progress=lambda: progress, unpushed=trees, clock=lambda: NOW
    )

    assert decision.action is Action.PAUSED
    assert not {"commit", "create", "update"} & set(hub.calls)
    assert held_until(hub, 900) == until(40)
    assert progress.written == {} and trees.asked == []
    assert all(history.UNPUSHED not in e for e in ends(state_dir(checkout)))


# -- S-157-4: sessions.jsonl's unpushed ----------------------------------------------------------


def test_s157_4_a_limit_ends_line_carries_its_unpushed_worktrees(
    checkout: Git, folder: Path, found: Credential
) -> None:
    hub = limit_ended(checkout, found)
    trees = Trees()

    decision, _ = tick(checkout, hub, folder, found, progress=FakeProgress, unpushed=trees, clock=lambda: NOW)

    assert decision.action is Action.PAUSED and decision.history_error is None
    line = session_line(checkout)
    assert line["end"] == "limit"
    assert line[history.UNPUSHED] == [t.record() for t in TREES]
    assert (LAUNCHED, LOG_END) in trees.asked  # between its launch and its end


def test_s157_4_a_limit_end_with_no_unpushed_worktree_keeps_an_empty_list(
    checkout: Git, folder: Path, found: Credential
) -> None:
    hub = limit_ended(checkout, found)

    tick(checkout, hub, folder, found, unpushed=lambda git, since, until: [], clock=lambda: NOW)

    assert session_line(checkout)[history.UNPUSHED] == []


def test_s157_4_unpushed_reads_the_worktrees_made_in_the_window_with_commits_not_on_origin(repo: Checkout) -> None:
    launched = dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.UTC)
    inside = repo.add(".claude/worktrees/agent-a", "-b", "feat/842-a")
    repo.commit(inside, {"a.py": "A = 1\n"}, "A")
    head = repo.commit(inside, {"b.py": "B = 1\n"}, "B")
    before = repo.add("tmp/wt-old", "-b", "feat/843-old")
    repo.commit(before, {"old.py": "OLD = 1\n"}, "made before the launch")
    pushed = repo.add("tmp/wt-pushed", "-b", "feat/844-pushed")
    repo.commit(pushed, {"p.py": "P = 1\n"}, "pushed")
    repo.git(pushed).run("push", "-q", "-u", "origin", "feat/844-pushed")
    ahead = repo.add("tmp/wt-ahead", "-b", "feat/845-ahead")
    repo.commit(ahead, {"h.py": "H = 1\n"}, "pushed too")
    repo.git(ahead).run("push", "-q", "-u", "origin", "feat/845-ahead")
    later = repo.commit(ahead, {"h.py": "H = 2\n"}, "not pushed")
    empty = repo.add("tmp/wt-empty", "-b", "feat/846-empty")  # no commit of its own
    detached = repo.add("tmp/wt-detached", "--detach")
    made = {
        inside: launched + dt.timedelta(minutes=5),
        before: launched - dt.timedelta(minutes=1),
        pushed: launched + dt.timedelta(minutes=10),
        ahead: launched + dt.timedelta(minutes=20),
        empty: launched + dt.timedelta(minutes=30),
        detached: launched + dt.timedelta(minutes=40),
    }
    asked: list[Path] = []

    def created(common: Path) -> dict[Path, dt.datetime]:
        asked.append(common)
        return {path.resolve(): when for path, when in made.items()}

    found = unpushed(repo.git(), launched, launched + dt.timedelta(hours=1), created)

    assert sorted(found, key=lambda u: u.path) == [
        Unpushed(".claude/worktrees/agent-a", "feat/842-a", head, 2),
        Unpushed("tmp/wt-ahead", "feat/845-ahead", later, 1),
    ]
    common = repo.git().run("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    assert asked == [Path(common)]  # the creation times kept under the repository's common dir
    assert unpushed(repo.git(), launched + dt.timedelta(hours=2), launched + dt.timedelta(hours=3), created) == []


# -- S-157-5: shipmill history --------------------------------------------------------------------


def test_s157_5_history_prints_a_limit_ends_unpushed_worktrees_on_its_end_line(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", LAUNCHED, "ISSUES NEW #842"))
    end = history.SessionEnd("abc", "ISSUES NEW #842", LAUNCHED, LOG_END, 540, None, None, "limit", None, None, ())
    history.append(tmp_path / history.SESSIONS_JOURNAL, end.record() | {history.UNPUSHED: [t.record() for t in TREES]})

    [entry] = command.entries(tmp_path, LAUNCHED)

    assert entry.lines()[0].endswith(
        "session abc, ended 11:59 after 9 min, limit; unpushed: feat/842-limit-report @ aaaaaaa (3 commits),"
        " fix/84-other @ bbbbbbb (1 commits), worktree-agent-b @ ccccccc (2 commits)"
    )
    assert entry.end is not None and entry.end.unpushed == TREES


def test_s157_5_a_limit_end_with_none_and_a_line_written_before_print_as_before(tmp_path: Path) -> None:
    end = history.SessionEnd("abc", None, LAUNCHED, LOG_END, 540, None, None, "limit", None, None, ())
    old = history.SessionEnd("old", None, LAUNCHED, LOG_END, 540, None, None, "limit", None, None, None)
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, end.record() | {history.UNPUSHED: []})
    history.append(path, old.record())
    read = history.load_sessions(path)
    assert (read["abc"].unpushed, read["old"].unpushed) == ((), None)
    assert read["abc"].line() == read["old"].line() == "ended 11:59 after 9 min, limit"


@pytest.mark.parametrize(
    "more",
    [
        {"end": "ok", history.UNPUSHED: []},  # another end keeps none (S-157-7)
        {history.UNPUSHED: None},
        {history.UNPUSHED: [{"path": "tmp/wt-a", "branch": "b", "head": "a" * 40}]},
        {history.UNPUSHED: [{"path": "tmp/wt-a", "branch": "b", "head": "short", "ahead": 1}]},
        {history.UNPUSHED: [{"path": "tmp/wt-a", "branch": "b", "head": "a" * 40, "ahead": 0}]},
    ],
)
def test_s157_5_a_malformed_unpushed_fails_naming_its_line(tmp_path: Path, more: dict[str, object]) -> None:
    end = history.SessionEnd("abc", None, LAUNCHED, LOG_END, 540, None, None, "limit", None, None, None)
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, end.record() | more)
    with pytest.raises(ReleaseError, match="line 1 is malformed"):
        history.load_sessions(path)


# -- S-157-6: the status comments -----------------------------------------------------------------


def test_s157_6_each_released_item_gets_its_status_comment_naming_the_limit_and_its_worktrees(
    checkout: Git, folder: Path, found: Credential
) -> None:
    hub = limit_ended(checkout, found)
    progress = FakeProgress()

    decision, _ = tick(checkout, hub, folder, found, progress=lambda: progress, unpushed=Trees(), clock=lambda: NOW)

    assert decision.action is Action.PAUSED
    assert sorted(progress.written) == [842, 900]  # the released claims, not another holder's 950
    first = progress.written[842]
    assert "usage limit at 2026-10-27 11:59 UTC" in first
    assert "Its claim on #842 was released" in first
    assert "- branch `feat/842-limit-report` @ `aaaaaaa` (3 commits), worktree `.claude/worktrees/agent-a`" in first
    assert "fix/84-other" not in first  # names 84, never 842
    assert "Its claim on #900 was released" in progress.written[900]
    assert "It left no unpushed worktree naming this item." in progress.written[900]
    assert all("worktree-agent-b" not in text for text in progress.written.values())


def test_s157_6_a_failed_status_write_stops_neither_the_tick_nor_the_other_items(
    checkout: Git, folder: Path, found: Credential, capsys: pytest.CaptureFixture[str]
) -> None:
    hub = limit_ended(checkout, found)
    progress = FakeProgress(failing=frozenset({842}))

    decision, _ = tick(checkout, hub, folder, found, progress=lambda: progress, unpushed=Trees(), clock=lambda: NOW)

    assert decision.action is Action.PAUSED and decision.history_error is None
    assert sorted(progress.written) == [900]
    assert "#842's status comment after session" in capsys.readouterr().err
    assert held_until(hub, 842) == until(0)  # released all the same


def test_s157_6_a_repo_with_no_writer_posts_nothing(checkout: Git, folder: Path, found: Credential) -> None:
    hub = limit_ended(checkout, found)

    decision, _ = tick(checkout, hub, folder, found, progress=lambda: None, unpushed=Trees(), clock=lambda: NOW)

    assert decision.action is Action.PAUSED
    assert session_line(checkout)[history.UNPUSHED] == [t.record() for t in TREES]  # sessions.jsonl still


@pytest.mark.parametrize(
    ("branch", "number", "names"),
    [
        ("feat/2882-limit-end-unpushed", 2882, True),
        ("feat/2882-limit-end-unpushed", 28, False),
        ("feat/28820-other", 2882, False),
        ("fix-#28", 28, True),
        ("issue-2882", 2882, True),
        ("review-2882-b", 2882, True),
        ("v2882", 2882, False),
        ("worktree-agent-a87e3b07", 87, False),
    ],
)
def test_s157_6_a_branch_names_an_item_by_its_whole_number(branch: str, number: int, names: bool) -> None:
    assert Unpushed("tmp/wt-a", branch, "a" * 40, 1).names(number) is names


def test_s157_6_worktrees_that_could_not_be_read_are_said_so() -> None:
    text = limit_status("abc", 842, LOG_END, None)
    assert "couldn't read the checkout's worktrees" in text and "Its claim on #842 was released" in text


# -- S-157-7: any other end ----------------------------------------------------------------------


@pytest.mark.parametrize("end", [End.OK, End.AUTH, End.ERROR])
def test_s157_7_another_end_writes_no_unpushed_and_posts_nothing(
    checkout: Git, folder: Path, found: Credential, end: End
) -> None:
    hub = limit_ended(checkout, found, end)
    progress, trees = FakeProgress(), Trees()

    tick(checkout, hub, folder, found, progress=lambda: progress, unpushed=trees, clock=lambda: NOW)

    assert held_until(hub, 900) == until(0)  # its claims released all the same (S-157-2)
    assert progress.written == {} and trees.asked == []
    line = session_line(checkout)
    assert line["end"] == end.value and history.UNPUSHED not in line


@pytest.mark.parametrize("cost", [float("nan"), float("inf")])
def test_3492_a_cost_that_is_no_finite_number_fails_naming_its_line(tmp_path: Path, cost: float) -> None:
    end = history.SessionEnd("abc", None, LAUNCHED, LOG_END, 540, None, cost, "limit", None, None, None)
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, end.record())
    with pytest.raises(ReleaseError, match="line 1 is malformed.*cost_usd"):
        history.load_sessions(path)
