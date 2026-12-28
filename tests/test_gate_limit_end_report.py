"""Spec 157, a limit end's report: the tick that releases the claims of a session the usage limit
ended posts on each released item its status comment through spec 147's progress operation,
naming the limit, the end in UTC, the released claim, and each unpushed worktree whose branch
names the item; the session's sessions.jsonl line keeps those worktrees under unpushed, and
`shipmill history` prints them. Another end and a dry run do neither. GitHub's claim refs are
claims_hub.py's FakeHub, the status comments FakeProgress, both in memory; the worktrees are
read from a throwaway repository with their creation times given, never the filesystem's"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill import history
from shipmill.commands import history as command
from shipmill.domain.gate.gate_records import Unpushed
from shipmill.errors import ReleaseError
from shipmill.host.git import Git
from shipmill.host.worktrees import unpushed
from shipmill.ops.limit_report import limit_status

from .test_gate_walk import NOW
from .test_history import launch_line
from .test_worktrees import Checkout, repo, template

__all__ = ["repo", "template"]  # the fixtures, imported for the tests below

LAUNCHED = NOW - dt.timedelta(minutes=10)  # the ended session's launch, as ended() records it
LOG_END = NOW - dt.timedelta(minutes=1)  # its log's last write, as ended() leaves it
TREES = (
    Unpushed(".claude/worktrees/agent-a", "feat/842-limit-report", "a" * 40, 3),
    Unpushed("tmp/wt-84", "fix/84-other", "b" * 40, 1),  # names 84, never 842
    Unpushed(".claude/worktrees/agent-b", "worktree-agent-b", "c" * 40, 2),  # names no item
)


# -- S-157-4: sessions.jsonl's unpushed ----------------------------------------------------------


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

    def created(git: Git) -> dict[Path, dt.datetime]:
        asked.append(git.root)
        return {path.resolve(): when for path, when in made.items()}

    found = unpushed(repo.git(), launched, launched + dt.timedelta(hours=1), created)

    assert sorted(found, key=lambda u: u.path) == [
        Unpushed(".claude/worktrees/agent-a", "feat/842-a", head, 2),
        Unpushed("tmp/wt-ahead", "feat/845-ahead", later, 1),
    ]
    assert asked == [repo.root]  # the creation times git keeps in this repository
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


@pytest.mark.parametrize("cost", [float("nan"), float("inf")])
def test_3492_a_cost_that_is_no_finite_number_fails_naming_its_line(tmp_path: Path, cost: float) -> None:
    end = history.SessionEnd("abc", None, LAUNCHED, LOG_END, 540, None, cost, "limit", None, None, None)
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, end.record())
    with pytest.raises(ReleaseError, match="line 1 is malformed.*cost_usd"):
        history.load_sessions(path)
