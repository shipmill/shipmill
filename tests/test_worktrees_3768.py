"""#3768: the prune removes a finished agent worktree before its 24-hour floor once its pull request
merged or closed and the session that started its subagent exited, and an outer worktree together
with the clean detached baseline checkouts inside it (S-002-25, S-002-26). Each test builds its own
throwaway repository, as `test_worktrees` does"""

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.gate.worktrees import EndedPull, Judged, LiveSession, ParentSession, TreeVerdict, judge
from shipmill.host.worktrees import ClaudeSessions, GitTreeReads, GitWorktrees
from shipmill.ops.worktrees import prune

from .test_worktrees import OLD, Checkout, repo, template

__all__ = ["repo", "template"]  # the fixtures, imported for the tests below

PARENT = "08a35915-fd0c-4e16-9dac-c16189447356"
OTHER = "e03b29e5-e935-4ca0-9cb3-1eff5fb704bd"


@dataclass
class Parents:
    """Claude Code's sessions, with the parent session of each subagent worktree by its folder's name"""

    rows: list[LiveSession] = field(default_factory=list)
    parents: dict[str, ParentSession] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def live(self) -> list[LiveSession]:
        return list(self.rows)

    def parent(self, tree: Path) -> ParentSession:
        self.asked.append(tree.name)
        return self.parents.get(tree.name, ParentSession.UNKNOWN)


def judged(repo: Checkout, sessions: Parents) -> dict[str, Judged]:
    reads = GitTreeReads(repo.git())
    return {j.path: j for j in judge(reads, repo.pulls, sessions, dt.datetime.now(dt.UTC))}


def finished_agent(repo: Checkout, name: str, number: int, *, merged: bool = True, hours: float = 5) -> Path:
    """An agent's worktree `.claude/worktrees/<name>`, hours old, whose one commit went out as pull
    request #number, merged at that commit or closed unmerged"""
    tree = repo.add(f".claude/worktrees/{name}", "-b", f"fix/{number}", hours=hours)
    tip = repo.commit(tree, {f"f{number}.py": "X = 1\n"}, f"Fix #{number}")
    heads = frozenset({tip}) if merged else frozenset()
    repo.pulls.merged.append(EndedPull(number, f"fix/{number}", heads, "main", heads, merged))
    return tree


# -- part 1: the floor, for a finished pull request whose parent session exited


def test_s002_25_3768_a_young_worktree_whose_pr_merged_and_parent_exited_is_removed(repo: Checkout) -> None:
    """S-002-25: under a day old, its pull request merged, its parent session gone: removed with its branch"""
    tree = finished_agent(repo, "agent-a1", 1)
    sessions = Parents(parents={"agent-a1": ParentSession.EXITED})
    found = judged(repo, sessions)[".claude/worktrees/agent-a1"]
    assert (found.verdict, found.reason, found.age_hours) == (TreeVerdict.REMOVABLE, None, 5)
    done = {j.path: j.verdict for j in prune(GitWorktrees(repo.git()), list(judged(repo, sessions).values()), False)}
    assert done[".claude/worktrees/agent-a1"] is TreeVerdict.REMOVED
    assert not tree.exists()
    assert "fix/1" not in repo.git().run("branch", "--list")


def test_s002_25_3768_a_young_worktree_whose_pr_closed_and_parent_exited_keeps_its_branch(repo: Checkout) -> None:
    """S-002-25: a pull request closed unmerged lifts the floor too, and the branch stays (D-127)"""
    finished_agent(repo, "agent-a2", 2, merged=False)
    found = judged(repo, Parents(parents={"agent-a2": ParentSession.EXITED}))[".claude/worktrees/agent-a2"]
    assert found.verdict is TreeVerdict.REMOVABLE and found.keeps_branch
    assert found.reason is not None and found.reason.startswith("branch fix/2 kept: 1 commit(s) not proven landed")


def test_s002_25_3768_a_young_worktree_is_kept_while_its_parent_runs_or_cannot_be_found(repo: Checkout) -> None:
    """S-002-25: a running parent, or one Claude Code's files don't name, keeps the floor"""
    finished_agent(repo, "agent-a3", 3)
    finished_agent(repo, "agent-a4", 4)
    sessions = Parents(parents={"agent-a3": ParentSession.RUNNING})
    reasons = {path: j.reason for path, j in judged(repo, sessions).items()}
    assert reasons[".claude/worktrees/agent-a3"] == "created 5h ago"
    assert reasons[".claude/worktrees/agent-a4"] == "created 5h ago"
    assert sorted(sessions.asked) == ["agent-a3", "agent-a4"]


def test_s002_25_3768_a_young_worktree_with_no_finished_pr_keeps_the_floor(repo: Checkout) -> None:
    """S-002-25: its parent exited, but no pull request of its merged or closed: the floor stays"""
    tree = repo.add(".claude/worktrees/agent-a5", "-b", "fix/5", hours=5)
    repo.commit(tree, {"f5.py": "X = 1\n"}, "Unfinished")
    repo.add(".claude/worktrees/agent-a6", "-b", "fix/6", hours=5)  # no commit of its own: nothing to find
    sessions = Parents(parents={"agent-a5": ParentSession.EXITED, "agent-a6": ParentSession.EXITED})
    reasons = {path: j.reason for path, j in judged(repo, sessions).items()}
    assert reasons[".claude/worktrees/agent-a5"] == "created 5h ago"
    assert reasons[".claude/worktrees/agent-a6"] == "created 5h ago"


def test_s002_25_3768_a_young_finished_worktree_with_uncommitted_work_or_a_live_session_is_kept(repo: Checkout) -> None:
    """S-002-25: every other check stays: an untracked file or a session inside keeps it"""
    dirty = finished_agent(repo, "agent-a7", 7)
    (dirty / "notes.txt").write_text("unsaved\n", encoding="utf-8")
    busy = finished_agent(repo, "agent-a8", 8)
    sessions = Parents(
        rows=[LiveSession("inside", busy)],
        parents={"agent-a7": ParentSession.EXITED, "agent-a8": ParentSession.EXITED},
    )
    found = judged(repo, sessions)
    assert found[".claude/worktrees/agent-a7"].verdict is TreeVerdict.KEPT
    assert found[".claude/worktrees/agent-a8"].verdict is TreeVerdict.KEPT
    before = repo.state()
    prune(GitWorktrees(repo.git()), list(found.values()), False)
    assert repo.state() == before and (dirty / "notes.txt").is_file()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def claude_home(tmp_path: Path, *, parent: str = PARENT, agent: str = "a1b2c3", running: tuple[str, ...] = ()) -> Path:
    """A home whose Claude Code holds agent's transcript under its parent session, and a session file per
    running session id"""
    home = tmp_path / "home"
    transcript = home / ".claude/projects/-work-repo" / parent / "subagents" / f"agent-{agent}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text('{"type": "user"}\n', encoding="utf-8")
    (home / ".claude/sessions").mkdir(parents=True)
    for pid, session in enumerate((OTHER, *running), start=100):
        write_json(home / ".claude/sessions" / f"{pid}.json", {"pid": pid, "sessionId": session, "status": "busy"})
    return home


def parent_of(home: Path, tree: str = "/work/repo/.claude/worktrees/agent-a1b2c3") -> ParentSession:
    return ClaudeSessions(Path("/work/repo"), home=home).parent(Path(tree))


def test_s002_25_3768_claude_sessions_find_the_parent_from_the_subagents_transcript(tmp_path: Path) -> None:
    """S-002-25: the transcript names the parent; a session file with its id means it still runs"""
    assert parent_of(claude_home(tmp_path / "gone")) is ParentSession.EXITED
    assert parent_of(claude_home(tmp_path / "runs", running=(PARENT,))) is ParentSession.RUNNING


def test_s002_25_3768_claude_sessions_cannot_tell_and_never_raise(tmp_path: Path) -> None:
    """S-002-25: anything unexpected in Claude Code's files is UNKNOWN, so the floor stays"""
    home = claude_home(tmp_path / "plain")
    assert parent_of(home, "/work/repo/tmp/wt-agent-a1b2c3") is ParentSession.UNKNOWN  # not an agent's worktree
    assert parent_of(home, "/work/repo/.claude/worktrees/agent-ffff") is ParentSession.UNKNOWN  # no transcript
    assert parent_of(home, "/work/repo/.claude/worktrees/agent-*") is ParentSession.UNKNOWN
    assert parent_of(tmp_path / "nobody") is ParentSession.UNKNOWN  # no ~/.claude at all

    twice = claude_home(tmp_path / "twice")
    again = twice / ".claude/projects/-other" / OTHER / "subagents/agent-a1b2c3.jsonl"
    again.parent.mkdir(parents=True)
    again.write_text("{}\n", encoding="utf-8")
    assert parent_of(twice) is ParentSession.UNKNOWN  # two parents claim it

    assert parent_of(claude_home(tmp_path / "named", parent="not-a-session-id")) is ParentSession.UNKNOWN

    broken = claude_home(tmp_path / "broken")
    (broken / ".claude/sessions/7.json").write_text("{not json", encoding="utf-8")
    assert parent_of(broken) is ParentSession.UNKNOWN

    huge = claude_home(tmp_path / "huge")  # json reads an integer past Python's digit limit as a ValueError
    (huge / ".claude/sessions/10.json").write_text('{"pid": ' + "9" * 5000 + "}", encoding="utf-8")
    assert parent_of(huge) is ParentSession.UNKNOWN

    odd = claude_home(tmp_path / "odd")
    write_json(odd / ".claude/sessions/8.json", {"pid": 8, "sessionId": 8})
    assert parent_of(odd) is ParentSession.UNKNOWN

    listed = claude_home(tmp_path / "listed")
    write_json(listed / ".claude/sessions/9.json", [PARENT])
    assert parent_of(listed) is ParentSession.UNKNOWN

    gone = claude_home(tmp_path / "no-sessions")
    for one in (gone / ".claude/sessions").iterdir():
        one.unlink()
    (gone / ".claude/sessions").rmdir()
    assert parent_of(gone) is ParentSession.UNKNOWN


# -- part 2: a clean detached baseline checkout inside a finished worktree


def outer_with_inner(repo: Checkout, inner: str = "tmp/wt-main", *, at: str = "origin/main") -> tuple[Path, Path]:
    """A finished agent worktree, landed, holding a detached checkout at inner, both past the floor"""
    (repo.root / ".gitignore").write_text("tmp/\n", encoding="utf-8")
    repo.commit(repo.root, {".gitignore": "tmp/\n"}, "Ignore tmp")
    repo.push_main()
    outer = repo.add(".claude/worktrees/agent-b1", "-b", "fix/b1")
    nested = outer / inner
    repo.git().run("worktree", "add", "-q", "--detach", str(nested), at)
    repo.age(nested, OLD)
    return outer, nested


def test_s002_26_3768_an_outer_worktree_goes_with_a_clean_detached_inner_one_at_a_landed_commit(repo: Checkout) -> None:
    """S-002-26: removable, its reason naming the inner one; the dry run touches nothing, the prune
    removes the inner one with git, then the outer one and its branch"""
    outer, inner = outer_with_inner(repo)
    found = judged(repo, Parents())
    row = found[".claude/worktrees/agent-b1"]
    assert (row.verdict, row.reason) == (TreeVerdict.REMOVABLE, "with worktree .claude/worktrees/agent-b1/tmp/wt-main")
    assert found[".claude/worktrees/agent-b1/tmp/wt-main"].reason == "detached HEAD"

    before = repo.state()
    dry = {j.path: (j.verdict, j.reason) for j in prune(GitWorktrees(repo.git()), list(found.values()), True)}
    assert dry[".claude/worktrees/agent-b1"][0] is TreeVerdict.WOULD_REMOVE
    assert dry[".claude/worktrees/agent-b1/tmp/wt-main"] == (
        TreeVerdict.WOULD_REMOVE,
        "inside worktree .claude/worktrees/agent-b1",
    )
    assert repo.state() == before

    done = {j.path: j.verdict for j in prune(GitWorktrees(repo.git()), list(judged(repo, Parents()).values()), False)}
    assert done[".claude/worktrees/agent-b1"] is TreeVerdict.REMOVED
    assert done[".claude/worktrees/agent-b1/tmp/wt-main"] is TreeVerdict.REMOVED
    assert not inner.exists() and not outer.exists()
    listed = repo.git().run("worktree", "list", "--porcelain")
    assert "agent-b1" not in listed
    assert "fix/b1" not in repo.git().run("branch", "--list")


def test_s002_26_3768_an_inner_checkout_of_any_name_at_an_older_landed_commit_goes_too(repo: Checkout) -> None:
    """S-002-26: `tmp/main-<N>` reads `not a shipmill worktree` on its own row, and a commit the default
    branch holds below its tip is landed"""
    base = repo.git().sha()
    repo.commit(repo.root, {"later.py": "L = 1\n"}, "Later")
    repo.push_main()
    outer_with_inner(repo, "tmp/main-3543", at=base)
    found = judged(repo, Parents())
    assert found[".claude/worktrees/agent-b1"].verdict is TreeVerdict.REMOVABLE
    assert found[".claude/worktrees/agent-b1/tmp/main-3543"].reason == "not a shipmill worktree"


def test_s002_26_3768_an_inner_checkout_at_the_merged_prs_commit_goes_too(repo: Checkout) -> None:
    """S-002-26: an inner HEAD among the landed pull request's commits, though not on the default branch"""
    (repo.root / ".gitignore").write_text("tmp/\n", encoding="utf-8")
    repo.commit(repo.root, {".gitignore": "tmp/\n"}, "Ignore tmp")
    repo.push_main()
    outer = finished_agent(repo, "agent-b2", 12, hours=OLD)
    tip = repo.git(outer).sha()
    nested = outer / "tmp/wt-pr"
    repo.git().run("worktree", "add", "-q", "--detach", str(nested), tip)
    repo.age(nested, OLD)
    row = judged(repo, Parents())[".claude/worktrees/agent-b2"]
    assert (row.verdict, row.reason) == (TreeVerdict.REMOVABLE, "with worktree .claude/worktrees/agent-b2/tmp/wt-pr")


def test_s002_26_3768_an_inner_checkout_with_changes_keeps_the_outer_one(repo: Checkout) -> None:
    """S-002-26: an inner one with a modified or untracked file keeps both, as before"""
    outer, inner = outer_with_inner(repo)
    (inner / "scratch.py").write_text("unsaved\n", encoding="utf-8")
    found = judged(repo, Parents())
    assert found[".claude/worktrees/agent-b1"].reason == "holds worktree .claude/worktrees/agent-b1/tmp/wt-main"
    before = repo.state()
    prune(GitWorktrees(repo.git()), list(found.values()), False)
    assert repo.state() == before and (inner / "scratch.py").is_file()


def test_s002_26_3768_an_inner_checkout_at_a_commit_found_nowhere_else_keeps_the_outer_one(repo: Checkout) -> None:
    """S-002-26: an inner HEAD neither on the default branch nor in a landed pull request keeps both"""
    outer, inner = outer_with_inner(repo)
    lone = repo.commit(inner, {"lone.py": "L = 1\n"}, "Only here")
    found = judged(repo, Parents())
    assert found[".claude/worktrees/agent-b1"].reason == "holds worktree .claude/worktrees/agent-b1/tmp/wt-main"
    before = repo.state()
    prune(GitWorktrees(repo.git()), list(found.values()), False)
    assert repo.state() == before and repo.git(inner).sha() == lone


def test_s002_26_3768_a_locked_or_branched_inner_checkout_keeps_the_outer_one(repo: Checkout) -> None:
    """S-002-26: only a detached, unlocked inner one goes with its outer one"""
    outer, inner = outer_with_inner(repo)
    repo.git().run("worktree", "lock", "--reason", "claude agent x", str(inner))
    other = outer / "tmp/wt-branch"
    repo.git().run("worktree", "add", "-q", "-b", "inner-branch", str(other), "origin/main")
    repo.age(other, OLD)
    reason = judged(repo, Parents())[".claude/worktrees/agent-b1"].reason
    assert reason is not None and reason.startswith("holds worktree .claude/worktrees/agent-b1/tmp/wt-")
