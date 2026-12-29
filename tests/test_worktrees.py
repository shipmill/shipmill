"""`shipmill worktrees` judges every worktree of a repository (spec 002); each test builds
its own throwaway repository under tmp_path"""

import datetime as dt
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import forge
from shipmill.commands import worktrees
from shipmill.commands.factory import Worktrees, worktrees_check
from shipmill.commands.worktrees import Machine
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.worktrees import (
    BranchPull,
    EndedPull,
    Judged,
    LiveSession,
    OpenSessions,
    ParentSession,
    TreePulls,
    TreeVerdict,
    judge,
    pull_number,
)
from shipmill.forge.worktree_pulls import BRANCHES_PER_QUERY, WorktreePulls
from shipmill.host.git import Git
from shipmill.host.worktrees import (
    ClaudeSessions,
    GitTreeReads,
    GitWorktrees,
    parse_live_sessions,
    parse_worktrees,
    verbatim_patch_ids,
)
from shipmill.ops.worktrees import prune
from shipmill.views.worktrees import age

from .conftest import FakePulls, copy_tree, no_auto_maintenance
from .fixtures.worktrees import scene
from .moved_commands import Ran, answer, command, refused_by, text

CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n"
OLD = 72  # hours: past the 24-hour floor


@dataclass
class FakeSessions:
    rows: list[LiveSession] = field(default_factory=list)

    def live(self) -> list[LiveSession]:
        return list(self.rows)

    def parent(self, tree: Path) -> ParentSession:
        return ParentSession.UNKNOWN  # no subagent's parent is found: the floor stays (#3768)


@dataclass
class Checkout:
    """A main checkout of a repository whose origin is a bare repository beside it"""

    root: Path
    pulls: FakePulls = field(default_factory=FakePulls)
    sessions: FakeSessions = field(default_factory=FakeSessions)

    def git(self, where: Path | None = None) -> Git:
        return Git(where or self.root, "t", "t@example.com")

    def add(self, rel: str, *flags: str, hours: float = OLD, base: str = "origin/main") -> Path:
        """`git worktree add` at rel under the main checkout, created hours ago"""
        path = self.root / rel
        self.git().run("worktree", "add", "-q", *flags, str(path), base)
        self.age(path, hours)
        return path

    def age(self, path: Path, hours: float) -> None:
        admin = Path(self.git(path).run("rev-parse", "--path-format=absolute", "--git-dir").strip())
        when = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)).timestamp()
        os.utime(admin / "commondir", (when, when))

    def commit(self, where: Path, files: dict[str, str], message: str) -> str:
        for name, content in files.items():
            (where / name).write_text(content, encoding="utf-8")
        git = self.git(where)
        if files:
            git.run("add", "--", *files)  # never -A: the main checkout holds the worktrees under it
        git.run("commit", "-q", "-m", message)
        return git.sha()

    def push_main(self) -> None:
        self.git().run("push", "-q", "origin", "main")

    def judge(self, where: Path | None = None) -> dict[str, Judged]:
        reads = GitTreeReads(self.git(where))
        return {j.path: j for j in judge(reads, self.pulls, self.sessions, dt.datetime.now(dt.UTC))}

    def reasons(self, where: Path | None = None) -> dict[str, str | None]:
        return {path: j.reason for path, j in self.judge(where).items()}

    def state(self) -> tuple[str, str]:
        """The worktrees and the local branches, to show nothing was removed"""
        git = self.git()
        return git.run("worktree", "list", "--porcelain"), git.run("branch", "--list")


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=True, capture_output=True, text=True)


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The repo fixture's origin.git and work, built once"""
    base = tmp_path_factory.mktemp("worktrees")
    origin = base / "origin.git"
    run("git", "init", "-q", "--bare", "-b", "main", str(origin))
    root = base / "work"
    run("git", "clone", "-q", str(origin), str(root))
    no_auto_maintenance(origin, root)
    c = Checkout(root)
    c.git().run("checkout", "-q", "-b", "main")
    c.commit(root, {"CHANGELOG.md": CHANGELOG, "app.py": "VALUE = 1\n"}, "Start")
    c.push_main()
    return base


@pytest.fixture
def repo(tmp_path: Path, template: Path) -> Checkout:
    copy_tree(template, tmp_path)
    return Checkout(tmp_path / "work")


def listing(
    repo: Checkout,
    *flags: str,
    pulls: TreePulls | None = None,
    sessions: OpenSessions | None = None,
    tty: bool = False,
) -> Ran:
    """`shipmill worktrees` on repo's main checkout, run as the runner runs it"""
    machine = Machine(lambda root: pulls or repo.pulls, lambda root: sessions or repo.sessions)
    return command(worktrees, "--repo", str(repo.root), *flags, tty=tty, machine=machine)


def gh_at(root: Path, bin_dir: Path) -> WorktreePulls:
    """The pull requests read with the gh in bin_dir"""
    return WorktreePulls(
        root, lambda cmd: forge.call([str(bin_dir / "gh"), *cmd[1:]], root, folder=lambda _: root / "host-ledger")
    )


def changelog(*entries: str) -> str:
    return CHANGELOG + "".join(f"- {e}\n" for e in entries)


def test_s002_1_the_table_lists_every_worktree_and_removes_nothing(repo: Checkout) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    repo.add("tmp/wt-young", "-b", "feat/young", hours=5)
    before = repo.state()
    lines = text(listing(repo, tty=True)).splitlines()
    assert lines[0].split() == ["verdict", "path", "branch", "age", "reason"]
    rows = [line.split(None, 4) for line in lines[1:]]
    assert rows == [
        ["KEPT", ".", "main", "-", "main checkout"],
        ["REMOVABLE", ".claude/worktrees/done", "feat/done", "3d"],
        ["KEPT", "tmp/wt-young", "feat/young", "5h", "created 5h ago"],
    ]
    assert repo.state() == before


def test_s002_1_age_is_whole_hours_under_two_days_then_days(repo: Checkout) -> None:
    repo.add("tmp/wt-a", "-b", "a", hours=30.5)
    repo.add("tmp/wt-b", "-b", "b", hours=47.9)
    repo.add("tmp/wt-c", "-b", "c", hours=49)
    judged = repo.judge()
    assert [age(judged[p].age_hours) for p in ("tmp/wt-a", "tmp/wt-b", "tmp/wt-c")] == ["30h", "47h", "2d"]


def test_s002_2_json_holds_each_worktrees_fields(repo: Checkout) -> None:
    done = repo.add(".claude/worktrees/done", "-b", "feat/done")
    repo.add("tmp/wt-detached", "--detach")
    found = answer(listing(repo))
    assert list(found) == ["worktrees"]
    rows = {row["path"]: row for row in found["worktrees"]}
    assert set(rows) == {".", ".claude/worktrees/done", "tmp/wt-detached"}
    for row in rows.values():
        assert list(row) == ["path", "branch", "head", "verdict", "reason", "created", "age_hours"]
    row = rows[".claude/worktrees/done"]
    assert (row["branch"], row["verdict"], row["reason"]) == ("feat/done", "REMOVABLE", None)
    assert row["head"] == repo.git(done).sha()
    created = dt.datetime.fromisoformat(row["created"])
    assert created.utcoffset() is not None
    assert row["age_hours"] == OLD
    assert abs((dt.datetime.now(dt.UTC) - created) - dt.timedelta(hours=OLD)) < dt.timedelta(minutes=5)
    detached = rows["tmp/wt-detached"]
    assert (detached["branch"], detached["verdict"], detached["reason"]) == (None, "KEPT", "detached HEAD")
    main_row = rows["."]
    assert (main_row["branch"], main_row["reason"], main_row["created"], main_row["age_hours"]) == (
        "main",
        "main checkout",
        None,
        None,
    )


def test_s002_3_main_current_and_foreign_worktrees_are_kept(repo: Checkout, tmp_path: Path) -> None:
    gate = repo.add("tmp/shipmill-gate", "--detach")
    nested = repo.root / "tmp/shipmill-gate/tmp/wt-nested"
    repo.git().run("worktree", "add", "-q", "-b", "nested", str(nested), "origin/main")
    repo.age(nested, OLD)
    current = repo.add(".claude/worktrees/me", "-b", "me")
    elsewhere = tmp_path / "other/.claude/worktrees/x"
    repo.git().run("worktree", "add", "-q", "-b", "x", str(elsewhere), "origin/main")
    repo.age(elsewhere, OLD)
    repo.add("tmp/own", "-b", "own")
    repo.add(".claude/worktrees/me/deeper", "-b", "deeper")
    reasons = repo.reasons(current)
    assert reasons["."] == "main checkout"
    assert reasons[".claude/worktrees/me"] == "current checkout"
    assert reasons["tmp/shipmill-gate"] == "not a shipmill worktree"
    assert reasons["../other/.claude/worktrees/x"] == "not a shipmill worktree"
    assert reasons["tmp/own"] == "not a shipmill worktree"
    assert reasons[".claude/worktrees/me/deeper"] == "not a shipmill worktree"
    assert reasons["tmp/shipmill-gate/tmp/wt-nested"] is None  # under another worktree, so a candidate
    assert gate.is_dir()


def test_s002_3_a_gate_checkout_outside_the_repo_is_kept(repo: Checkout, tmp_path: Path) -> None:
    # #1156: shipmill-setup puts the gate's checkout at ~/.local/share/shipmill/gates/<owner>/<repo>
    gate = repo.add(str(tmp_path / "home/.local/share/shipmill/gates/acme/web"), "--detach")
    session = repo.add(str(gate / ".claude/worktrees/s"), "-b", "s")  # a session's, under the gate's checkout

    def by_gate(where: Path | None) -> dict[str, str | None]:
        return {path.rpartition("gates/")[2]: reason for path, reason in repo.reasons(where).items()}

    assert by_gate(None)["acme/web"] == "not a shipmill worktree"
    assert by_gate(None)["acme/web/.claude/worktrees/s"] != "not a shipmill worktree"  # still the prune's to judge
    assert by_gate(gate)["acme/web"] == "current checkout"  # the gate's own tick
    assert gate.is_dir() and session.is_dir()


def test_s002_4_missing_locked_detached_and_default_branch_are_kept(repo: Checkout) -> None:
    gone = repo.add("tmp/wt-gone", "-b", "gone")
    shutil.rmtree(gone)
    locked = repo.add("tmp/wt-locked", "-b", "locked")
    repo.git().run("worktree", "lock", "--reason", "claude agent a1 (pid 7)", str(locked))
    bare_lock = repo.add("tmp/wt-bare-lock", "-b", "bare-lock")
    repo.git().run("worktree", "lock", str(bare_lock))
    repo.add("tmp/wt-detached", "--detach")
    repo.git().run("switch", "-q", "-c", "elsewhere")
    repo.add(".claude/worktrees/main", hours=OLD, base="main")
    reasons = repo.reasons()
    assert reasons["tmp/wt-gone"] == "directory missing"
    assert reasons["tmp/wt-locked"] == "locked: claude agent a1 (pid 7)"
    assert reasons["tmp/wt-bare-lock"] == "locked"
    assert reasons["tmp/wt-detached"] == "detached HEAD"
    assert reasons[".claude/worktrees/main"] == "holds the default branch"


def test_s002_5_a_worktree_younger_than_a_day_is_kept(repo: Checkout) -> None:
    repo.add("tmp/wt-new", "-b", "new", hours=0.2)
    repo.add("tmp/wt-day", "-b", "day", hours=23.5)
    repo.add("tmp/wt-older", "-b", "older", hours=24.1)
    reasons = repo.reasons()
    assert reasons["tmp/wt-new"] == "created 0h ago"
    assert reasons["tmp/wt-day"] == "created 23h ago"
    assert reasons["tmp/wt-older"] is None


def test_s002_6_a_live_sessions_cwd_in_the_worktree_keeps_it(repo: Checkout, tmp_path: Path) -> None:
    inside = repo.add("tmp/wt-inside", "-b", "inside")
    (inside / "sub").mkdir()
    at = repo.add("tmp/wt-at", "-b", "at")
    link = tmp_path / "link"
    link.symlink_to(at)  # a session may name the worktree through a symlink, as /var for /private/var
    repo.add("tmp/wt-free", "-b", "free")
    repo.add("tmp/wt-free-x", "-b", "free-x")
    repo.sessions.rows = [
        LiveSession("deep", inside / "sub"),
        LiveSession("linked", link),
        LiveSession("parent", repo.root),
        LiveSession("prefix", repo.root / "tmp/wt-free-x-not"),
    ]
    reasons = repo.reasons()
    assert reasons["tmp/wt-inside"] == "live session deep"
    assert reasons["tmp/wt-at"] == "live session linked"
    assert reasons["tmp/wt-free"] is None
    assert reasons["tmp/wt-free-x"] is None


def test_s002_6_sessions_parse_from_claude_agents_json() -> None:
    text = json.dumps(
        [
            {
                "pid": 1,
                "id": "29a3cf82",
                "cwd": "/r/a",
                "kind": "background",
                "name": "shipmill o/r",
                "state": "blocked",
            },
            {"pid": 2, "cwd": "/r/b", "kind": "interactive", "sessionId": "7332", "name": "py-98", "status": "idle"},
            {"pid": 3, "cwd": "/r/c", "kind": "interactive", "sessionId": "abc"},
        ]
    )
    assert parse_live_sessions(text) == [
        LiveSession("shipmill o/r", Path("/r/a")),
        LiveSession("py-98", Path("/r/b")),
        LiveSession("abc", Path("/r/c")),
    ]


def test_s002_7_uncommitted_changes_keep_a_worktree(repo: Checkout) -> None:
    modified = repo.add("tmp/wt-modified", "-b", "modified")
    (modified / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    staged = repo.add("tmp/wt-staged", "-b", "staged")
    (staged / "new.py").write_text("X = 1\n", encoding="utf-8")
    repo.git(staged).run("add", "new.py")
    untracked = repo.add("tmp/wt-untracked", "-b", "untracked")
    (untracked / "deep").mkdir()
    (untracked / "deep" / "note.txt").write_text("x\n", encoding="utf-8")
    repo.git(untracked).run("config", "status.showUntrackedFiles", "no")
    reasons = repo.reasons()
    for path in ("tmp/wt-modified", "tmp/wt-staged", "tmp/wt-untracked"):
        assert reasons[path] == "uncommitted changes", path


def test_s002_19_a_worktree_holding_another_worktree_is_kept(repo: Checkout) -> None:
    """git worktree remove deletes a worktree nested under an ignored path with its work,
    and the outer one's git status never shows it"""
    (repo.root / ".gitignore").write_text("tmp/\n", encoding="utf-8")
    repo.commit(repo.root, {".gitignore": "tmp/\n"}, "Ignore tmp")
    repo.push_main()
    outer = repo.add("tmp/wt-outer", "-b", "outer")
    inner = outer / "tmp/wt-inner"
    repo.git().run("worktree", "add", "-q", "-b", "inner", str(inner), "origin/main")
    repo.age(inner, OLD)
    (inner / "work.txt").write_text("unsaved\n", encoding="utf-8")
    reasons = repo.reasons()
    assert reasons["tmp/wt-outer"] == "holds worktree tmp/wt-outer/tmp/wt-inner"
    assert reasons["tmp/wt-outer/tmp/wt-inner"] == "uncommitted changes"


def test_s002_8_commits_not_on_the_default_branch_keep_a_worktree(repo: Checkout) -> None:
    open_ = repo.add("tmp/wt-open", "-b", "open")
    repo.commit(open_, {"feature.py": "A = 1\n"}, "Feature")
    repo.commit(open_, {"more.py": "B = 1\n"}, "More")
    half = repo.add("tmp/wt-half", "-b", "half")
    landed = repo.commit(half, {"half.py": "H = 1\n"}, "Half one")
    repo.commit(half, {"other.py": "O = 1\n"}, "Half two")
    notes = repo.add("tmp/wt-notes", "-b", "notes")
    repo.commit(notes, {"CHANGELOG.md": changelog("Notes (#3)")}, "Notes only")
    repo.commit(repo.root, {"CHANGELOG.md": changelog("Other (#4)")}, "Other")
    repo.git().run("cherry-pick", landed)
    repo.push_main()
    reasons = repo.reasons()
    assert reasons["tmp/wt-open"] == "2 commit(s) not landed"
    assert reasons["tmp/wt-half"] == "1 commit(s) not landed"  # its whole diff matches no commit either
    assert reasons["tmp/wt-notes"] == "1 commit(s) not landed"  # CHANGELOG.md only: no id without it


def test_s002_8_a_repo_flag_naming_a_subdirectory_still_compares_whole_commits(repo: Checkout) -> None:
    """--repo defaults to the working directory, which may be a subdirectory of the checkout;
    the patch ids without CHANGELOG.md must still cover the whole tree, not that subdirectory"""
    (repo.root / "sub").mkdir()
    repo.commit(repo.root, {"sub/x.py": "X = 1\n"}, "Sub")
    repo.push_main()
    feat = repo.add("tmp/wt-feat", "-b", "feat")
    repo.commit(feat, {"sub/x.py": "X = 2\n", "top.py": "T = 1\n"}, "Both")
    repo.commit(repo.root, {"sub/x.py": "X = 2\n"}, "Only the subdirectory's half")
    repo.push_main()
    assert repo.reasons(repo.root / "sub")["tmp/wt-feat"] == "1 commit(s) not landed"


def test_s002_8_a_commit_only_on_the_local_default_branch_has_not_landed(repo: Checkout) -> None:
    feat = repo.add("tmp/wt-feat", "-b", "feat")
    sha = repo.commit(feat, {"feature.py": "A = 1\n"}, "Feature")
    repo.git().run("merge", "-q", "--ff-only", sha)  # on local main, never pushed to origin
    assert repo.reasons()["tmp/wt-feat"] == "1 commit(s) not landed"


def test_s002_9_a_rebase_merged_branch_is_removable(repo: Checkout) -> None:
    feat = repo.add("tmp/wt-rebased", "-b", "rebased")
    one = repo.commit(feat, {"a.py": "A = 1\n"}, "One")
    two = repo.commit(feat, {"b.py": "B = 1\n", "CHANGELOG.md": changelog("Rebased (#1)")}, "Two")
    resolved = repo.add("tmp/wt-resolved", "-b", "resolved")
    repo.commit(resolved, {"c.py": "C = 1\n", "CHANGELOG.md": changelog("Resolved (#2)")}, "Three")
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Someone else first")
    repo.git().run("cherry-pick", one, two)
    repo.commit(repo.root, {"c.py": "C = 1\n", "CHANGELOG.md": changelog("Rebased (#1)", "Resolved (#2)")}, "Three")
    repo.push_main()
    reasons = repo.reasons()
    assert reasons["tmp/wt-rebased"] is None
    assert reasons["tmp/wt-resolved"] is None  # landed but for its CHANGELOG.md, resolved by hand


def test_s002_9_a_branch_merged_with_a_merge_commit_is_removable(repo: Checkout) -> None:
    feat = repo.add(".claude/worktrees/merged", "-b", "merged")
    repo.commit(feat, {"a.py": "A = 1\n"}, "One")
    repo.commit(feat, {"b.py": "B = 1\n"}, "Two")
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Someone else first")
    repo.git().run("merge", "-q", "--no-ff", "-m", "Merge merged", "merged")
    repo.push_main()
    assert repo.judge()[".claude/worktrees/merged"].verdict is TreeVerdict.REMOVABLE


@pytest.mark.parametrize("hand_resolved", [False, True])
def test_s002_9_a_branch_squashed_from_several_commits_is_removable(repo: Checkout, hand_resolved: bool) -> None:
    feat = repo.add(".claude/worktrees/squashed", "-b", "squashed")
    repo.commit(feat, {"a.py": "A = 1\n"}, "One")
    repo.commit(feat, {"b.py": "B = 1\n", "CHANGELOG.md": changelog("Squashed (#1)")}, "Two")
    repo.commit(feat, {"a.py": "A = 2\n"}, "Three")
    if hand_resolved:
        repo.commit(repo.root, {"CHANGELOG.md": changelog("Other (#2)")}, "Other")
    clean = repo.git().ok("merge", "-q", "--squash", "squashed")
    assert clean is not hand_resolved  # both sides added to CHANGELOG.md: a person resolves it
    if hand_resolved:
        (repo.root / "CHANGELOG.md").write_text(changelog("Other (#2)", "Squashed (#1)"), encoding="utf-8")
        repo.git().run("add", "CHANGELOG.md")
    repo.commit(repo.root, {}, "Squashed (#1)")
    repo.push_main()
    judged = repo.judge()[".claude/worktrees/squashed"]
    assert (judged.verdict, judged.reason) == (TreeVerdict.REMOVABLE, None)


def test_s002_9_a_branch_with_no_commits_of_its_own_is_removable(repo: Checkout) -> None:
    repo.add("tmp/wt-empty", "-b", "empty")
    assert repo.judge()["tmp/wt-empty"].verdict is TreeVerdict.REMOVABLE


def policy_branch_repo(repo: Checkout, branch: str = "v1") -> Path:
    """#694: origin/HEAD is main, an older branch that diverged; the config there, the trusted
    one (#697), names branch, which holds a worktree's merged work. Returns that worktree"""
    (repo.root / ".github").mkdir()
    config = {".github/shipmill.toml": f'branch = "{branch}"\n'}
    repo.commit(repo.root, {"old.py": "OLD = 1\n", **config}, "Only on the old default branch")
    repo.push_main()
    repo.git().run("checkout", "-q", "-b", branch, "HEAD~1")
    (repo.root / ".github").mkdir(exist_ok=True)
    repo.commit(repo.root, config, "Config")
    repo.git().run("push", "-q", "-u", "origin", branch)
    feat = repo.add("tmp/wt-feat", "-b", "feat", base=f"origin/{branch}")
    sha = repo.commit(feat, {"feature.py": "A = 1\n"}, "Feature")
    repo.git().run("cherry-pick", sha)
    repo.git().run("push", "-q", "origin", branch)
    return feat


def test_s002_9_694_a_branch_merged_into_the_policys_branch_is_removable(repo: Checkout) -> None:
    """#694: landing is measured against the config's branch, not origin/HEAD, which here is an
    older diverged branch the work never reached"""
    policy_branch_repo(repo)
    assert repo.git().default_branch() == "main"
    judged = repo.judge()["tmp/wt-feat"]
    assert (judged.verdict, judged.reason) == (TreeVerdict.REMOVABLE, None)
    assert [j.verdict for j in prune(GitWorktrees(repo.git()), [judged], dry_run=True)] == [TreeVerdict.WOULD_REMOVE]


def test_s002_20_694_a_pr_merged_into_the_policys_branch_proves_landing(repo: Checkout) -> None:
    feat = policy_branch_repo(repo)
    head = repo.commit(feat, {"b.py": "B = 1\n"}, "Fixed in review")
    repo.commit(repo.root, {"b.py": "B = 2\n"}, "Feature, reviewed (#5)")
    repo.git().run("push", "-q", "origin", "v1")
    repo.pulls.merged = [EndedPull(5, "feat", frozenset({head}), "main")]
    assert repo.reasons()["tmp/wt-feat"] == "1 commit(s) not landed"  # merged into GitHub's default, not v1
    repo.pulls.merged = [EndedPull(5, "feat", frozenset({head}), "v1")]
    assert repo.reasons()["tmp/wt-feat"] is None


def test_s002_8_694_a_config_without_branch_still_compares_against_origin_head(repo: Checkout) -> None:
    (repo.root / ".github").mkdir()
    repo.commit(repo.root, {".github/shipmill.toml": 'name = "demo"\n'}, "Config without branch")
    repo.push_main()
    feat = repo.add("tmp/wt-feat", "-b", "feat")
    repo.commit(feat, {"feature.py": "A = 1\n"}, "Feature")
    assert repo.reasons()["tmp/wt-feat"] == "1 commit(s) not landed"
    repo.git().run("merge", "-q", "--ff-only", "feat")
    repo.push_main()
    assert repo.reasons()["tmp/wt-feat"] is None


@pytest.mark.parametrize(("trusted", "want"), [(None, "main"), ("v1", "v1")])
def test_s002_9_697_landing_reads_the_branch_at_origins_default_never_the_checkout(
    repo: Checkout, trusted: str | None, want: str
) -> None:
    """#697: the prune judges landing against the `branch` the config at origin's default branch
    names, else that default branch; a config a session left in the checkout, on a pull
    request's branch, never picks it (D-16, D-48)"""
    (repo.root / ".github").mkdir()
    if trusted is not None:
        repo.commit(repo.root, {".github/shipmill.toml": f'branch = "{trusted}"\n'}, "Trusted config")
        repo.push_main()
    repo.git().run("push", "-q", "origin", "main:v1")  # v1: the work below lands on want alone
    feat = repo.add("tmp/wt-feat", "-b", "feat")
    repo.commit(feat, {"feature.py": "A = 1\n"}, "Feature")
    repo.git().run("merge", "-q", "--ff-only", "feat")
    repo.git().run("push", "-q", "origin", f"main:{want}")
    other = "main" if want == "v1" else "v1"
    repo.git().run("switch", "-q", "-c", "pr", "HEAD~1")
    repo.commit(repo.root, {".github/shipmill.toml": f'branch = "{other}"\n'}, "Steer")
    assert repo.git().landing_branch() == want
    assert repo.reasons()["tmp/wt-feat"] is None


def test_697_a_malformed_branch_at_origins_default_is_refused_naming_the_ref(repo: Checkout) -> None:
    (repo.root / ".github").mkdir()
    repo.commit(repo.root, {".github/shipmill.toml": "branch = 1\n"}, "Bad config")
    repo.push_main()
    with pytest.raises(ShipmillError, match=r"^\.github/shipmill\.toml at origin/main: branch must be a non-empty"):
        repo.git().landing_branch()


def fake_sha(n: int) -> str:
    """A commit SHA GitHub knows and this clone never had: a review's rebase or fix"""
    return f"{n:040x}"


def test_s002_20_a_force_pushed_head_squash_merged_is_removable(repo: Checkout) -> None:
    """romamo/treaty#75: the worktree's only commit was the PR's head until a force-push
    replaced it, and the replacement was squash-merged"""
    feat = repo.add(".claude/worktrees/audit", "-b", "feat/54-audit-false")
    old = repo.commit(feat, {"audit.py": "AUDIT = False\n"}, "Audit off")
    repo.git(feat).run("push", "-q", "-u", "origin", "feat/54-audit-false")
    repo.commit(repo.root, {"audit.py": "AUDIT = False  # reviewed\n"}, "Audit off (#75)")
    repo.push_main()
    assert repo.reasons()[".claude/worktrees/audit"] == "1 commit(s) not landed"  # S-002-8 alone
    repo.pulls.merged = [EndedPull(75, "feat/54-audit-false", frozenset({fake_sha(1), old}), "main")]
    judged = repo.judge()[".claude/worktrees/audit"]
    assert (judged.verdict, judged.reason) == (TreeVerdict.REMOVABLE, None)
    assert repo.pulls.merged_reads[-1] == ("feat/54-audit-false",)


def test_s002_20_a_rebased_and_fixed_pr_squash_merged_is_removable(repo: Checkout) -> None:
    """The PR's head was the local tip, then review rebased it and added a fix before the
    squash merge; the local branch name differs from its upstream's"""
    feat = repo.add("tmp/wt-local", "-b", "local-name")
    repo.commit(feat, {"a.py": "A = 1\n"}, "One")
    tip = repo.commit(feat, {"b.py": "B = 1\n"}, "Two")
    repo.git(feat).run("push", "-q", "-u", "origin", "local-name:feat/remote-name")
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Someone else first")
    repo.commit(repo.root, {"a.py": "A = 1\n", "b.py": "B = 2\n"}, "Feature (#9)")
    repo.push_main()
    rebased, fix = fake_sha(2), fake_sha(3)
    repo.pulls.merged = [EndedPull(9, "feat/remote-name", frozenset({tip, rebased, fake_sha(4), fix}), "main")]
    assert repo.reasons()["tmp/wt-local"] is None


def branch_kept(branch: str, *commits: str) -> str:
    """The note of a worktree whose pull request merged though these commits aren't proven landed (#1926)"""
    named = ", ".join(c[:12] for c in commits)
    return f"branch {branch} kept: {len(commits)} commit(s) not proven landed ({named})"


def test_s002_20_a_commit_after_the_merged_head_keeps_the_branch(repo: Checkout) -> None:
    """Only the commit after the merged head counts; since #1926 the pull request merged, so
    the worktree goes and its branch stays"""
    feat = repo.add("tmp/wt-more", "-b", "feat/more")
    head = repo.commit(feat, {"a.py": "A = 1\n"}, "One")
    after = repo.commit(feat, {"c.py": "C = 1\n"}, "After the merge")
    repo.commit(repo.root, {"a.py": "A = 2\n"}, "One, fixed in review (#5)")
    repo.push_main()
    repo.pulls.merged = [EndedPull(5, "feat/more", frozenset({head, fake_sha(5)}), "main")]
    judged = repo.judge()["tmp/wt-more"]
    assert (judged.verdict, judged.reason) == (TreeVerdict.REMOVABLE, branch_kept("feat/more", after))


def test_s002_20_a_merged_pr_from_a_reused_branch_name_proves_nothing(repo: Checkout) -> None:
    """Matched by the commits that were its head, never by the branch name alone: the commit
    isn't proven landed, so its branch is kept (#1926)"""
    feat = repo.add("tmp/wt-reused", "-b", "feat/reused")
    new = repo.commit(feat, {"r.py": "R = 1\n"}, "New work on an old name")
    repo.pulls.merged = [EndedPull(2, "feat/reused", frozenset({fake_sha(6), fake_sha(7)}), "main")]
    other = repo.add("tmp/wt-other", "-b", "feat/other")
    sha = repo.commit(other, {"o.py": "O = 1\n"}, "Other")
    repo.pulls.merged.append(EndedPull(3, "feat/unrelated", frozenset({sha}), "main"))  # another branch's PR
    reasons = repo.reasons()
    assert reasons["tmp/wt-reused"] == branch_kept("feat/reused", new)
    assert reasons["tmp/wt-other"] == "1 commit(s) not landed"


def test_s002_20_a_pr_merged_into_another_branch_proves_nothing(repo: Checkout) -> None:
    """A stacked PR merged into its parent branch, which never reached main, didn't land"""
    feat = repo.add("tmp/wt-child", "-b", "feat/child")
    tip = repo.commit(feat, {"c.py": "C = 1\n"}, "Child")
    repo.pulls.merged = [EndedPull(8, "feat/child", frozenset({tip}), "feat/parent")]
    assert repo.reasons()["tmp/wt-child"] == "1 commit(s) not landed"


def pull_in_origin(repo: Checkout, number: int, commits: list[dict[str, str]]) -> list[str]:
    """Pull request #number's commits, made in a clone of origin from its main and pushed to
    refs/pull/<number>/head only, so the main checkout never had them until it fetches them"""
    other = repo.root.parent / f"pull-{number}"
    run("git", "clone", "-q", str(repo.root.parent / "origin.git"), str(other))
    shas = [repo.commit(other, files, f"Pull #{number}, commit {i}") for i, files in enumerate(commits)]
    repo.git(other).run("push", "-q", "origin", f"HEAD:refs/pull/{number}/head")
    return shas


def squash_on_main(repo: Checkout, files: dict[str, str], message: str) -> None:
    """The merged pull request as a squash commit that also holds review's own change, so no
    commit of the worktree's matches it by patch id"""
    repo.commit(repo.root, {**files, "review.py": f"# {message}\n"}, message)
    repo.push_main()


def test_s002_20_1207_a_review_worktree_at_the_merged_head_is_removable(repo: Checkout) -> None:
    """#1207: github-pr-triage's `review-<N>` has no upstream and isn't #N's head branch; the
    number in its name finds #N, and its tip is #N's head"""
    review = repo.add(".claude/worktrees/r", "-b", "review-5")
    tip = repo.commit(review, {"a.py": "A = 1\n"}, "Feature")
    push = repo.add("tmp/wt-push", "-b", "push-6")
    pushed = repo.commit(push, {"p.py": "P = 1\n"}, "Pushed")
    again = repo.add("tmp/wt-again", "-b", "review-7-r2")
    second = repo.commit(again, {"r.py": "R = 1\n"}, "Second round")
    squash_on_main(repo, {"a.py": "A = 1\n", "p.py": "P = 1\n", "r.py": "R = 1\n"}, "Features (#5, #6, #7)")
    assert repo.reasons()[".claude/worktrees/r"] == "1 commit(s) not landed"  # S-002-8 alone
    repo.pulls.merged = [
        EndedPull(5, "feat/a", frozenset({tip}), "main", frozenset({tip})),
        EndedPull(6, "feat/p", frozenset({pushed}), "main", frozenset({pushed})),
        EndedPull(7, "feat/r", frozenset({second}), "main", frozenset({second})),
    ]
    reasons = repo.reasons()
    assert (reasons[".claude/worktrees/r"], reasons["tmp/wt-push"], reasons["tmp/wt-again"]) == (None, None, None)
    assert repo.pulls.merged_reads[-1] == ("push-6", "review-5", "review-7-r2", "#5", "#6", "#7")


def test_s002_20_1207_a_locally_rebased_copy_of_the_merged_commits_is_removable(repo: Checkout) -> None:
    """#1207: review rebased #7's commits onto a newer main and never pushed them, so no SHA
    matches; their patch ids match #7's commits, the CHANGELOG.md one only without it"""
    pr = pull_in_origin(repo, 7, [{"a.py": "A = 1\n"}, {"b.py": "B = 1\n", "CHANGELOG.md": changelog("B (#7)")}])
    repo.commit(repo.root, {"CHANGELOG.md": changelog("Other (#4)")}, "Other first")
    repo.push_main()
    review = repo.add(".claude/worktrees/r7", "-b", "land-7")
    repo.commit(review, {"a.py": "A = 1\n"}, "One, rebased")
    repo.commit(review, {"b.py": "B = 1\n", "CHANGELOG.md": changelog("Other (#4)", "B (#7)")}, "Two, rebased")
    squash_on_main(repo, {"a.py": "A = 1\n", "b.py": "B = 1\n"}, "Feature (#7)")
    repo.pulls.merged = [EndedPull(7, "feat/7", frozenset({pr[-1]}), "main", frozenset(pr))]
    assert repo.reasons()[".claude/worktrees/r7"] is None
    assert not repo.git().ok("rev-parse", "--verify", "-q", "refs/pull/7/head")  # objects only, no ref


def test_s002_20_1207_a_rebased_copy_with_a_commit_of_its_own_keeps_its_branch(repo: Checkout) -> None:
    """An unpushed review fix is a change #7 never had: it isn't proven landed, counted alone,
    so the branch that holds it is kept (#1926)"""
    pr = pull_in_origin(repo, 7, [{"a.py": "A = 1\n"}])
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Other first")
    repo.push_main()
    review = repo.add(".claude/worktrees/r7", "-b", "review-7")
    repo.commit(review, {"a.py": "A = 1\n"}, "One, rebased")
    fix = repo.commit(review, {"fix.py": "F = 1\n"}, "Review fix, never pushed")
    squash_on_main(repo, {"a.py": "A = 1\n"}, "Feature (#7)")
    repo.pulls.merged = [EndedPull(7, "feat/7", frozenset(pr), "main", frozenset(pr))]
    assert repo.reasons()[".claude/worktrees/r7"] == branch_kept("review-7", fix)


def test_s002_20_1207_a_changelog_only_difference_is_the_only_one_forgiven(repo: Checkout) -> None:
    """Without CHANGELOG.md the patch ids leave out that file alone: a commit whose other
    files differ from every commit of #7 has not landed"""
    pr = pull_in_origin(repo, 7, [{"a.py": "A = 1\n", "CHANGELOG.md": changelog("A (#7)")}])
    review = repo.add(".claude/worktrees/r7", "-b", "review-7")
    changed = repo.commit(review, {"a.py": "A = 2\n", "CHANGELOG.md": changelog("A (#7)")}, "One, changed")
    squash_on_main(repo, {"a.py": "A = 1\n"}, "Feature (#7)")
    repo.pulls.merged = [EndedPull(7, "feat/7", frozenset(pr), "main", frozenset(pr))]
    assert repo.reasons()[".claude/worktrees/r7"] == branch_kept("review-7", changed)


def test_s002_20_1207_an_open_or_elsewhere_merged_number_proves_nothing(repo: Checkout) -> None:
    """`review-<N>` of an open #N, of #N merged into a branch that isn't the default one, or of
    a number GitHub has no merged pull request for, keeps its worktree"""
    pr = pull_in_origin(repo, 8, [{"c.py": "C = 1\n"}])
    for name in ("review-8", "review-9", "review-10"):
        tree = repo.add(f"tmp/wt-{name}", "-b", name)
        repo.commit(tree, {"c.py": "C = 1\n"}, name)
    squash_on_main(repo, {"c.py": "C = 1\n"}, "Feature (#8)")
    repo.pulls.pulls = [BranchPull(8, "feat/8")]  # open: GitHub lists no merged #8
    repo.pulls.merged = [EndedPull(9, "feat/9", frozenset(pr), "feat/parent", frozenset(pr))]
    reasons = repo.reasons()
    assert reasons["tmp/wt-review-8"] == "1 commit(s) not landed"
    assert reasons["tmp/wt-review-9"] == "1 commit(s) not landed"
    assert reasons["tmp/wt-review-10"] == "1 commit(s) not landed"


def test_s002_20_1207_a_pull_head_that_cannot_be_fetched_keeps_the_branch(repo: Checkout) -> None:
    """GitHub says #7 merged, but origin has no refs/pull/7/head: the commits can't be compared,
    so they count as not proven landed and the branch is kept (#1926)"""
    review = repo.add(".claude/worktrees/r7", "-b", "review-7")
    one = repo.commit(review, {"a.py": "A = 1\n"}, "One, rebased")
    squash_on_main(repo, {"a.py": "A = 1\n"}, "Feature (#7)")
    repo.pulls.merged = [EndedPull(7, "feat/7", frozenset({fake_sha(9)}), "main", frozenset({fake_sha(9)}))]
    assert repo.reasons()[".claude/worktrees/r7"] == branch_kept("review-7", one)


INDENTED = "if READY:\n    A = 1\n    B = 2\n"
REINDENTED = "if READY:\n    A = 1\nB = 2\n"  # B moved out of the if: whitespace alone, a change of meaning


def test_s002_21_1213_a_whitespace_only_change_of_a_landed_commit_is_kept(repo: Checkout) -> None:
    """#1213: `git patch-id --stable` ignores whitespace, so a commit that only re-indents the
    landed one hashed the same and its worktree was removed; a byte-identical copy still lands"""
    same = repo.add("tmp/wt-same", "-b", "same")
    repo.commit(same, {"w.py": INDENTED}, "Indented, rebased")
    moved = repo.add("tmp/wt-moved", "-b", "moved")
    repo.commit(moved, {"w.py": REINDENTED}, "Re-indented, never pushed")
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Someone else first")
    repo.commit(repo.root, {"w.py": INDENTED}, "Indented")
    repo.push_main()
    reasons = repo.reasons()
    assert reasons["tmp/wt-same"] is None
    assert reasons["tmp/wt-moved"] == "1 commit(s) not landed"


def test_s002_21_1213_a_whitespace_only_change_of_a_merged_prs_commit_is_kept(repo: Checkout) -> None:
    """The merged pull request's own commits are hashed with whitespace kept too (#1207's rule)"""
    pr = pull_in_origin(repo, 7, [{"w.py": INDENTED}])
    same = repo.add(".claude/worktrees/r7", "-b", "review-7")
    repo.commit(same, {"w.py": INDENTED}, "One, rebased")
    moved = repo.add(".claude/worktrees/l7", "-b", "land-7")
    indented = repo.commit(moved, {"w.py": REINDENTED}, "One, re-indented")
    squash_on_main(repo, {"w.py": INDENTED}, "Feature (#7)")
    repo.pulls.merged = [EndedPull(7, "feat/7", frozenset(pr), "main", frozenset(pr))]
    reasons = repo.reasons()
    assert reasons[".claude/worktrees/r7"] is None
    assert reasons[".claude/worktrees/l7"] == branch_kept("land-7", indented)  # #1926: #7 merged


def test_s002_22_1213_a_git_without_verbatim_matches_no_commit_by_patch_id(repo: Checkout) -> None:
    """A git older than 2.40 has no `--verbatim`: no commit lands by patch id, the window's or a
    merged pull request's, so a rebased copy stays KEPT; ancestry and a merged head still land"""
    assert verbatim_patch_ids(repo.git())  # this host's git has it; the old one is injected below
    rebased = repo.add("tmp/wt-rebased", "-b", "rebased")
    one = repo.commit(rebased, {"a.py": "A = 1\n"}, "One")
    pulled = repo.add(".claude/worktrees/r7", "-b", "review-7")
    pr = pull_in_origin(repo, 7, [{"p.py": "P = 1\n"}])
    copy = repo.commit(pulled, {"p.py": "P = 1\n"}, "Pull, rebased")
    ancestor = repo.add("tmp/wt-ancestor", "-b", "ancestor")
    repo.commit(ancestor, {"m.py": "M = 1\n"}, "Merged")
    repo.commit(repo.root, {"other.py": "O = 1\n"}, "Someone else first")
    repo.git().run("cherry-pick", one)
    repo.git().run("merge", "-q", "--no-ff", "-m", "Merge ancestor", "ancestor")
    squash_on_main(repo, {"p.py": "P = 1\n"}, "Feature (#7)")
    headed = repo.add("tmp/wt-headed", "-b", "headed")
    head = repo.commit(headed, {"h.py": "H = 1\n"}, "Head")
    repo.pulls.merged = [
        EndedPull(7, "feat/7", frozenset(pr), "main", frozenset(pr)),
        EndedPull(8, "headed", frozenset({head}), "main"),
    ]
    now = dt.datetime.now(dt.UTC)
    reasons = {
        j.path: j.reason for j in judge(GitTreeReads(repo.git(), verbatim=False), repo.pulls, repo.sessions, now)
    }
    assert reasons["tmp/wt-rebased"] == "1 commit(s) not landed"
    assert reasons[".claude/worktrees/r7"] == branch_kept("review-7", copy)  # #1926: #7 merged
    assert reasons["tmp/wt-ancestor"] is None
    assert reasons["tmp/wt-headed"] is None
    assert not repo.git().ok("cat-file", "-e", f"{pr[0]}^{{commit}}")  # nothing fetched for a patch id
    found = {j.path: j.reason for j in judge(GitTreeReads(repo.git()), repo.pulls, repo.sessions, now)}
    assert (found["tmp/wt-rebased"], found[".claude/worktrees/r7"]) == (None, None)


@pytest.mark.parametrize(
    ("branch", "number"),
    [
        ("review-12", 12),
        ("review-12-r2", 12),
        ("push-3", 3),
        ("land-40", 40),
        ("review-", None),
        ("review-0", None),
        ("review-12x", None),
        ("feat/review-12", None),
        ("land-4-x", None),
        ("fix/12-x", None),
        ("myreview-12", None),
        # #2875: the briefs name each branch with the session's first 8 id characters
        ("review-12-0e006b19", 12),
        ("review-12-0e006b19-verify", 12),
        ("land-40-0e006b19", 40),
        ("land-40-0e006b1", None),
        ("land-40-0e006b19-x", None),
        ("review-999999999", 999999999),
        # GitHub refuses the whole read for a number its Int can't hold, failing every prune
        ("review-99999999999999999999", None),
        ("push-1234567890", None),
    ],
)
def test_s002_20_1207_the_numbered_branch_names(branch: str, number: int | None) -> None:
    assert pull_number(branch) == number


def test_s002_20_merged_prs_are_read_once_for_the_branches_ahead_only(repo: Checkout) -> None:
    ahead = repo.add("tmp/wt-ahead", "-b", "ahead")
    repo.commit(ahead, {"x.py": "X = 1\n"}, "Ahead")
    repo.git(ahead).run("push", "-q", "-u", "origin", "ahead:feat/ahead-up")
    repo.add("tmp/wt-even", "-b", "even")
    repo.judge()
    assert repo.pulls.merged_reads == [("ahead", "feat/ahead-up")]
    repo.pulls.merged_reads.clear()
    repo.git(ahead).run("reset", "-q", "--hard", "origin/main")
    repo.judge()
    assert repo.pulls.merged_reads == []  # nothing ahead: no read at all


def test_s002_20_merged_prs_are_read_only_for_worktrees_the_local_checks_leave(repo: Checkout) -> None:
    """A worktree kept for a local reason is kept whatever GitHub says: its branch isn't asked"""
    for rel, branch, hours in (
        ("tmp/wt-ahead", "ahead", OLD),
        ("tmp/wt-young", "young", 5),
        ("tmp/wt-dirty", "dirty", OLD),
    ):
        tree = repo.add(rel, "-b", branch, hours=hours)
        repo.commit(tree, {f"{branch}.py": "X = 1\n"}, branch)
    (repo.root / "tmp/wt-dirty/new.py").write_text("Y = 1\n", encoding="utf-8")
    reasons = repo.reasons()
    assert (reasons["tmp/wt-young"], reasons["tmp/wt-dirty"]) == ("created 5h ago", "uncommitted changes")
    assert reasons["tmp/wt-ahead"] == "1 commit(s) not landed"
    assert repo.pulls.merged_reads == [("ahead",)]


def test_s002_11_a_failing_merged_pr_read_judges_nothing(repo: Checkout) -> None:
    feat = repo.add(".claude/worktrees/ahead", "-b", "feat/ahead")
    repo.commit(feat, {"x.py": "X = 1\n"}, "Ahead")
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    before = repo.state()
    repo.pulls.merged_error = "HTTP 502"
    for flags in ([], ["--prune"]):
        assert "gh api graphql failed: HTTP 502" in refused_by(listing(repo, *flags))
    assert repo.state() == before


GRAPHQL = {
    "data": {
        "repository": {
            "b0": {
                "nodes": [
                    {
                        "number": 75,
                        "headRefName": "feat/54",
                        "baseRefName": "main",
                        "headRefOid": "c" * 40,
                        "commits": {"nodes": [{"commit": {"oid": "c" * 40}}]},
                        "timelineItems": {
                            "nodes": [
                                {"beforeCommit": {"oid": "a" * 40}, "afterCommit": {"oid": "b" * 40}},
                                {"beforeCommit": None, "afterCommit": {"oid": "c" * 40}},
                            ]
                        },
                    }
                ]
            },
            "b1": {"nodes": []},
            "c0": {"nodes": []},
            "c1": {"nodes": []},
        }
    }
}


def test_s002_20_gh_reads_each_merged_heads_history(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    out.write_text(json.dumps(GRAPHQL), encoding="utf-8")
    args = tmp_path / "args.txt"
    bin_dir = fake_tool(tmp_path, "gh", f'printf "%s\\n" "$@" > "{args}"\ncat "{out}"\n')
    gh = gh_at(tmp_path, bin_dir)
    assert gh.ended(["feat/54", "feat/x", "feat/54"]) == [
        EndedPull(75, "feat/54", frozenset({"a" * 40, "b" * 40, "c" * 40}), "main", frozenset({"c" * 40}))
    ]
    sent = args.read_text(encoding="utf-8").splitlines()
    assert sent[:2] == ["api", "graphql"]
    assert "b0=feat/54" in sent and "b1=feat/x" in sent and "owner={owner}" in sent
    assert gh.ended([]) == []


def test_s002_20_gh_reads_many_branches_in_queries_github_accepts(tmp_path: Path) -> None:
    # 126 branches in one query asked GitHub for 506,520 nodes, over its 500,000 (shipmill status)
    calls = tmp_path / "calls.txt"
    script = (
        'n=0; for a in "$@"; do case "$a" in b[0-9]*=*) n=$((n+1));; esac; done\n'
        f'echo "$n" >> "{calls}"\n'
        'printf \'{"data":{"repository":{\'\n'
        'i=0; while [ "$i" -lt "$n" ]; do [ "$i" -gt 0 ] && printf ,; nodes=\n'
        '  if [ "$n" -lt 50 ] && [ "$i" -eq 0 ]; then nodes=\'{"number":9,"headRefName":"x","baseRefName":"main",'
        '"headRefOid":"cccccccccccccccccccccccccccccccccccccccc",'
        '"commits":{"nodes":[{"commit":{"oid":"cccccccccccccccccccccccccccccccccccccccc"}}]},'
        '"timelineItems":{"nodes":[]}}\'; fi\n'
        '  printf \'"b%s":{"nodes":[%s]},"c%s":{"nodes":[]}\' "$i" "$nodes" "$i"; i=$((i+1)); done\n'
        "printf '}}}'\n"
    )
    bin_dir = fake_tool(tmp_path, "gh", script)
    pulls = gh_at(tmp_path, bin_dir).ended([f"feat/{n}" for n in range(126)])
    assert [p.number for p in pulls] == [9]
    sizes = [int(line) for line in calls.read_text(encoding="utf-8").split()]
    assert sizes == [BRANCHES_PER_QUERY, BRANCHES_PER_QUERY, 26]
    assert (20 + 20 * 2 * 100 + 20) * BRANCHES_PER_QUERY <= 500_000  # #2062: and the closed ones


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ({"errors": [{"message": "boom"}], "data": None}, "errors"),
        ({"data": {"repository": None}}, "no repository"),
        ({"data": {"repository": {"b0": {"nodes": []}}}}, "no b1 connection"),
        ({"data": {"repository": {"b0": {"nodes": [{"number": 1}]}, "b1": {"nodes": []}}}}, "without a number"),
        ({"data": {"repository": {"b0": {"nodes": []}, "b1": {"nodes": []}}}}, "no c0 connection"),
        (
            {
                "data": {
                    "repository": {
                        **{f"b{i}": {"nodes": []} for i in range(2)},
                        "c0": {"nodes": [{"number": 1, "headRefName": "a"}]},
                        "c1": {"nodes": []},
                    }
                }
            },
            "a closed pull request without",
        ),
    ],
)
def test_s002_11_a_merged_pr_answer_shipmill_cannot_read_is_refused(
    tmp_path: Path, answer: dict[str, object], message: str
) -> None:
    out = tmp_path / "out.json"
    out.write_text(json.dumps(answer), encoding="utf-8")
    bin_dir = fake_tool(tmp_path, "gh", f'cat "{out}"\n')
    with pytest.raises(ShipmillError, match=message):
        gh_at(tmp_path, bin_dir).ended(["a", "b"])
    bin_dir = fake_tool(tmp_path, "gh", "echo 'HTTP 401' >&2\nexit 1\n")
    with pytest.raises(ShipmillError, match="HTTP 401"):
        gh_at(tmp_path, bin_dir).ended(["a"])


def numbered_node(number: int, merged: bool, state: str = "") -> dict[str, object]:
    return {
        "number": number,
        "merged": merged,
        "state": state or ("MERGED" if merged else "OPEN"),
        "headRefName": f"feat/{number}",
        "baseRefName": "main",
        "headRefOid": "d" * 40,
        "commits": {"nodes": [{"commit": {"oid": "e" * 40}}, {"commit": {"oid": "d" * 40}}]},
        "timelineItems": {"nodes": []},
    }


def test_s002_20_1207_gh_reads_pull_requests_by_number_in_the_same_request(tmp_path: Path) -> None:
    """#1207: a number GitHub has no pull request for is a NOT_FOUND error on its alias, and gh
    exits 1 printing the answer; that alone is read as no pull request, an open one is dropped"""
    answer = {
        "data": {
            "repository": {
                "b0": {"nodes": []},
                "c0": {"nodes": []},
                "n0": numbered_node(5, merged=True),
                "n1": numbered_node(6, merged=False),
                "n2": None,
            }
        },
        "errors": [{"type": "NOT_FOUND", "path": ["repository", "n2"], "message": "Could not resolve"}],
    }
    out = tmp_path / "out.json"
    out.write_text(json.dumps(answer), encoding="utf-8")
    args = tmp_path / "args.txt"
    bin_dir = fake_tool(tmp_path, "gh", f'printf "%s\\n" "$@" > "{args}"\ncat "{out}"\necho Could not >&2\nexit 1\n')
    gh = gh_at(tmp_path, bin_dir)
    assert gh.ended(["review-5"], [6, 5, 404, 5]) == [
        EndedPull(5, "feat/5", frozenset({"d" * 40, "e" * 40}), "main", frozenset({"d" * 40, "e" * 40}))
    ]
    sent = args.read_text(encoding="utf-8").splitlines()
    assert sent.count("api") == 1 and "b0=review-5" in sent
    assert [a for a in sent if a[:1] == "n" and a[1:2].isdigit()] == ["n0=5", "n1=6", "n2=404"]
    query = next(a for a in sent if a.startswith("query="))
    assert "n0: pullRequest(number: $n0)" in query and "$n0: Int!" in query
    assert gh.ended([], []) == []


def test_s002_20_a_query_of_numbers_alone_defines_no_unused_fragment(tmp_path: Path) -> None:
    """GitHub refuses a query that defines a fragment it doesn't use, and a batch past the last
    branch name holds only numbers, so one such batch failed the whole prune"""
    out = tmp_path / "out.json"
    out.write_text(json.dumps({"data": {"repository": {"n0": numbered_node(5, merged=True)}}}), encoding="utf-8")
    script = (
        'case "$*" in *"...merged"*) ;; *"fragment merged"*) '
        "echo 'gh: Fragment merged was defined, but not used' >&2; exit 1;; esac\n"
        f'cat "{out}"\n'
    )
    bin_dir = fake_tool(tmp_path, "gh", script)
    pulls = gh_at(tmp_path, bin_dir).ended([], [5])
    assert [p.number for p in pulls] == [5]


@pytest.mark.parametrize(
    "answer",
    [
        {"data": {"repository": {"n0": None}}, "errors": [{"type": "FORBIDDEN", "path": ["repository", "n0"]}]},
        {"data": {"repository": {"n0": None}}, "errors": [{"type": "NOT_FOUND", "path": ["repository", "b0"]}]},
        {"data": {"repository": {"n0": None}}},
        {"data": {"repository": {"n0": {**numbered_node(5, merged=True), "merged": None}}}},
        {"data": {"repository": {"n0": {**numbered_node(5, merged=False), "state": None}}}},
        {"data": {"repository": {"n0": numbered_node(5, merged=False, state="DRAFT")}}},
        {"data": None, "errors": [{"type": "NOT_FOUND", "path": ["repository"]}]},
    ],
)
def test_s002_11_1207_any_other_error_on_a_number_is_refused(tmp_path: Path, answer: dict[str, object]) -> None:
    out = tmp_path / "out.json"
    out.write_text(json.dumps(answer), encoding="utf-8")
    code = "exit 1\n" if "errors" in answer else ""
    bin_dir = fake_tool(tmp_path, "gh", f'cat "{out}"\necho boom >&2\n{code}')
    with pytest.raises(ShipmillError):
        gh_at(tmp_path, bin_dir).ended([], [5])


def test_s002_10_an_open_pull_request_keeps_a_worktree(repo: Checkout) -> None:
    repo.add("tmp/wt-head", "-b", "feat/head")
    upstream = repo.add("tmp/wt-up", "-b", "local-name")
    repo.git(upstream).run("push", "-q", "-u", "origin", "local-name:feat/remote-name")
    repo.add("tmp/wt-free", "-b", "feat/free")
    repo.pulls.pulls = [BranchPull(9, "feat/remote-name"), BranchPull(7, "feat/head"), BranchPull(8, "other")]
    reasons = repo.reasons()
    assert reasons["tmp/wt-head"] == "open PR #7"
    assert reasons["tmp/wt-up"] == "open PR #9"
    assert reasons["tmp/wt-free"] is None


def test_the_checks_run_in_the_spec_order(repo: Checkout) -> None:
    """A worktree failing several checks names the first: locked before young before dirty"""
    both = repo.add("tmp/wt-both", "-b", "both", hours=1)
    repo.git().run("worktree", "lock", "--reason", "busy", str(both))
    young = repo.add("tmp/wt-young", "-b", "young", hours=1)
    (young / "x.txt").write_text("x\n", encoding="utf-8")
    dirty = repo.add("tmp/wt-dirty", "-b", "dirty")
    repo.commit(dirty, {"y.py": "Y = 1\n"}, "Unlanded")
    (dirty / "x.txt").write_text("x\n", encoding="utf-8")
    repo.pulls.pulls = [BranchPull(1, "dirty")]
    reasons = repo.reasons()
    assert reasons == {
        ".": "main checkout",
        "tmp/wt-both": "locked: busy",
        "tmp/wt-young": "created 1h ago",
        "tmp/wt-dirty": "uncommitted changes",
    }


def fake_tool(tmp_path: Path, name: str, script: str) -> Path:
    """A directory holding an executable `name` and git, to put on PATH"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    tool = bin_dir / name
    tool.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    git = shutil.which("git")
    assert git is not None
    if not (bin_dir / "git").exists():
        (bin_dir / "git").symlink_to(git)
    return bin_dir


@pytest.mark.parametrize(
    ("script", "message"),
    [
        ("echo 'not logged in' >&2\nexit 3\n", "exit 3: not logged in"),
        ('echo \'{"cwd": "/x"}\'\n', "not a JSON array"),
        ("echo 'sessions: none'\n", "printed no JSON"),
        ('echo \'[{"name": "a"}]\'\n', "without a string cwd"),
        ('echo \'[{"name": "a", "cwd": 7}]\'\n', "without a string cwd"),
        ("echo '[\"/x\"]'\n", "without a string cwd"),
    ],
)
def test_s002_11_a_failing_claude_agents_is_refused(tmp_path: Path, script: str, message: str) -> None:
    bin_dir = fake_tool(tmp_path, "claude", script)
    with pytest.raises(ShipmillError, match=message):
        ClaudeSessions(tmp_path, str(bin_dir / "claude")).live()


def test_s002_11_a_missing_claude_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ShipmillError, match="not on PATH"):
        ClaudeSessions(tmp_path, str(tmp_path / "no-claude")).live()


def test_s002_11_the_command_exits_2_and_removes_nothing_when_claude_fails(repo: Checkout, tmp_path: Path) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    before = repo.state()
    for script in (None, "exit 1\n", "echo '[{\"pid\": 1}]'\n"):
        bin_dir = tmp_path / "bin"
        shutil.rmtree(bin_dir, ignore_errors=True)
        if script is None:
            bin_dir.mkdir()
            git = shutil.which("git")
            assert git is not None
            (bin_dir / "git").symlink_to(git)
        else:
            fake_tool(tmp_path, "claude", script)
        fake_tool(tmp_path, "gh", "exit 1\n")  # found when built (#1000); claude fails before gh runs
        env = {**os.environ, "PATH": str(bin_dir)}
        cmd = [
            sys.executable,
            "-c",
            "from shipmill.commands.entry import run; run()",
            "--repo",
            str(repo.root),
            "worktrees",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
        assert proc.returncode == 2, proc.stderr
        [refusal] = json.loads(proc.stdout)["refusals"]
        assert "claude" in refusal["message"] and proc.stderr == ""
    assert repo.state() == before


def test_s002_11_a_failing_gh_pr_list_judges_nothing(repo: Checkout) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    before = repo.state()
    repo.pulls.pulls_error = "HTTP 502"
    assert "gh pr list failed: HTTP 502" in refused_by(listing(repo))
    assert repo.state() == before


def test_s002_11_gh_pr_list_fails_or_prints_bad_rows(tmp_path: Path) -> None:
    bin_dir = fake_tool(tmp_path, "gh", "echo 'HTTP 401' >&2\nexit 1\n")
    with pytest.raises(ShipmillError, match="HTTP 401"):
        gh_at(tmp_path, bin_dir).open()
    fake_tool(tmp_path, "gh", 'echo \'[{"number": "7", "headRefName": "a"}]\'\n')
    with pytest.raises(ShipmillError, match="needs a number and a headRefName"):
        gh_at(tmp_path, bin_dir).open()
    fake_tool(tmp_path, "gh", 'echo \'[{"number": 9, "headRefName": "b"}, {"number": 7, "headRefName": "a"}]\'\n')
    assert gh_at(tmp_path, bin_dir).open() == [
        BranchPull(7, "a"),
        BranchPull(9, "b"),
    ]


def test_worktree_list_parses_every_kind_of_record() -> None:
    text = "\0".join(
        [
            "worktree /r",
            "bare",
            "",
            "worktree /r/a",
            "HEAD " + "1" * 40,
            "branch refs/heads/feat/a",
            "locked",
            "",
            "worktree /r/b",
            "HEAD " + "2" * 40,
            "detached",
            "locked claude agent b (pid 1)",
            "prunable gitdir file points to non-existent location",
            "",
            "",
        ]
    )
    bare, a, b = parse_worktrees(text)
    assert (bare.bare, bare.head, bare.branch) == (True, None, None)
    assert (a.branch, a.locked, a.prunable) == ("feat/a", "", False)
    assert (b.branch, b.locked, b.prunable) == (None, "claude agent b (pid 1)", True)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "HEAD 1\0\0",
        "worktree /r\0HEAD 1\0\0",  # neither on a branch nor detached
        "worktree /r\0HEAD 1\0detached\0sparse\0\0",
    ],
)
def test_a_worktree_list_shipmill_cannot_read_is_refused(text: str) -> None:
    with pytest.raises(ShipmillError):
        parse_worktrees(text)


def branches(c: Checkout) -> set[str]:
    return set(c.git().run("for-each-ref", "--format=%(refname:short)", "refs/heads/").split())


def remote_branches(c: Checkout) -> set[str]:
    return set(c.git().run("for-each-ref", "--format=%(refname:short)", "refs/remotes/").split())


def rows_by_path(out: str) -> dict[str, list[str]]:
    rows = [line.split(None, 4) for line in out.splitlines()[1:]]
    return {r[1]: r for r in rows}


def test_s002_12_prune_removes_each_removable_worktree_and_its_branch_only(repo: Checkout) -> None:
    done = repo.add(".claude/worktrees/done", "-b", "feat/done")
    pushed = repo.add("tmp/wt-pushed", "-b", "feat/pushed")
    repo.git(pushed).run("push", "-q", "-u", "origin", "feat/pushed")
    young = repo.add("tmp/wt-young", "-b", "feat/young", hours=5)
    open_ = repo.add("tmp/wt-open", "-b", "feat/open")
    repo.commit(open_, {"feature.py": "A = 1\n"}, "Unlanded")
    gate = repo.add("tmp/shipmill-gate", "--detach")
    repo.git().run("branch", "landed-alone", "origin/main")  # landed, but no worktree holds it
    remotes = remote_branches(repo)
    assert "origin/feat/pushed" in remotes
    assert rows_by_path(text(listing(repo, "--prune", "--text"))) == {
        ".": ["KEPT", ".", "main", "-", "main checkout"],
        ".claude/worktrees/done": ["REMOVED", ".claude/worktrees/done", "feat/done", "3d"],
        "tmp/wt-pushed": ["REMOVED", "tmp/wt-pushed", "feat/pushed", "3d"],
        "tmp/wt-young": ["KEPT", "tmp/wt-young", "feat/young", "5h", "created 5h ago"],
        "tmp/wt-open": ["KEPT", "tmp/wt-open", "feat/open", "3d", "1 commit(s) not landed"],
        "tmp/shipmill-gate": ["KEPT", "tmp/shipmill-gate", "-", "3d", "not a shipmill worktree"],
    }
    assert not done.exists() and not pushed.exists()
    assert young.is_dir() and open_.is_dir() and gate.is_dir()
    assert branches(repo) == {"main", "feat/young", "feat/open", "landed-alone"}
    assert remote_branches(repo) == remotes
    assert "refs/heads/feat/pushed" in repo.git().run("ls-remote", "--heads", "origin")
    listed = repo.git().run("worktree", "list", "--porcelain")
    assert "wt-pushed" not in listed and ".claude/worktrees/done" not in listed


def test_s002_12_prune_json_marks_the_removed_rows(repo: Checkout) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    repo.add("tmp/wt-detached", "--detach")
    rows = {row["path"]: row for row in answer(listing(repo, "--prune"))["worktrees"]}
    assert (rows[".claude/worktrees/done"]["verdict"], rows[".claude/worktrees/done"]["reason"]) == ("REMOVED", None)
    assert rows["tmp/wt-detached"]["verdict"] == "KEPT"
    assert rows["."]["verdict"] == "KEPT"


def test_s002_13_dry_run_prints_would_remove_and_touches_nothing(repo: Checkout) -> None:
    done = repo.add(".claude/worktrees/done", "-b", "feat/done")
    repo.add("tmp/wt-young", "-b", "feat/young", hours=5)
    before = repo.state()
    shown = text(listing(repo, "--prune", "--dry-run", "--text"))
    verdicts = {path: row[0] for path, row in rows_by_path(shown).items()}
    assert verdicts == {".": "KEPT", ".claude/worktrees/done": "WOULD_REMOVE", "tmp/wt-young": "KEPT"}
    found = answer(listing(repo, "--prune", "--dry-run"))["worktrees"]
    assert {row["path"]: row["verdict"] for row in found}[".claude/worktrees/done"] == "WOULD_REMOVE"
    assert done.is_dir()
    assert repo.state() == before


def test_s002_13_dry_run_without_prune_exits_2_before_judging(repo: Checkout) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    before = repo.state()
    repo.pulls.pulls_error = "gh must not be called"
    assert "--dry-run goes with --prune" in refused_by(listing(repo, "--dry-run"))
    assert repo.state() == before


def removable_in_order(repo: Checkout, *names: str) -> list[Path]:
    """Linked worktrees under tmp/wt-<name>, each REMOVABLE, in the order the prune visits them"""
    paths = {repo.add(f"tmp/wt-{n}", "-b", n).resolve() for n in names}
    order = [j.worktree.path.resolve() for j in repo.judge().values() if j.verdict is TreeVerdict.REMOVABLE]
    assert set(order) == paths
    return order


def test_s002_14_a_branch_git_cannot_delete_stops_the_prune(repo: Checkout) -> None:
    first, second, third = removable_in_order(repo, "a", "b", "c")
    held = second.name.removeprefix("wt-")
    common = Path(repo.git().run("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    (common / "refs/heads" / f"{held}.lock").write_text("", encoding="utf-8")  # another git holds the ref
    root = repo.root.resolve()
    message = (
        rf"(?s)prune stopped at {os.path.relpath(second, root)} \({held}\): git branch -D {held} failed: .+; "
        rf"removed before it: {os.path.relpath(first, root)}$"
    )
    assert re.search(message, refused_by(listing(repo, "--prune")))
    assert not first.exists() and not second.exists()  # its worktree went before its branch failed
    assert third.is_dir()
    assert branches(repo) == {"main", held, third.name.removeprefix("wt-")}


def test_s002_14_a_worktree_git_refuses_to_remove_stops_the_prune(repo: Checkout) -> None:
    """A worktree that changed between the judgement and its removal: git refuses it
    without --force, and nothing after it is touched"""
    first, second, third = removable_in_order(repo, "a", "b", "c")
    judged = judge(GitTreeReads(repo.git()), repo.pulls, repo.sessions, dt.datetime.now(dt.UTC))
    (second / "late.txt").write_text("written after the check\n", encoding="utf-8")
    rel = os.path.relpath(second, repo.root.resolve())
    with pytest.raises(ShipmillError, match=rf"prune stopped at {rel} \(.+\): git worktree remove .+ failed: .+"):
        prune(GitWorktrees(repo.git()), judged, dry_run=False)
    assert not first.exists()
    assert (second / "late.txt").is_file() and third.is_dir()
    assert branches(repo) == {"main", second.name.removeprefix("wt-"), third.name.removeprefix("wt-")}


def rewritten(repo: Checkout, rel: str, branch: str, number: int) -> str:
    """A worktree whose branch was rewritten on origin after it committed (a later push from
    another worktree, a rebase with a resolved conflict) before pull request #number merged:
    its commit, returned, is neither a head of the pull request nor a patch id of its commits"""
    tree = repo.add(rel, "-b", branch)
    name = f"{branch.replace('/', '-')}.py"
    local = repo.commit(tree, {name: "X = 1\n"}, "Before the rewrite")
    repo.git(tree).run("push", "-q", "-u", "origin", branch)
    pr = pull_in_origin(repo, number, [{name: "X = 2\n"}])
    repo.pulls.merged.append(EndedPull(number, branch, frozenset(pr), "main", frozenset(pr)))
    squash_on_main(repo, {name: "X = 2\n"}, f"Feature (#{number})")
    return local


def test_s002_23_1926_a_rewritten_branch_whose_pr_merged_loses_its_worktree_and_keeps_its_branch(
    repo: Checkout,
) -> None:
    """#1926: the merged pull request finds it, but nothing proves its commit landed: the
    listing shows it REMOVABLE with the note, the prune removes its directory only, and a
    worktree whose commits all landed still goes with its branch (D-91)"""
    local = rewritten(repo, ".claude/worktrees/rw", "feat/rw", 7)
    landed = repo.add("tmp/wt-landed", "-b", "feat/landed")
    note = branch_kept("feat/rw", local)
    judged = repo.judge()[".claude/worktrees/rw"]
    assert (judged.verdict, judged.reason) == (TreeVerdict.REMOVABLE, note)
    before = repo.state()
    assert (
        rows_by_path(text(listing(repo, "--prune", "--dry-run", "--text")))[".claude/worktrees/rw"][0] == "WOULD_REMOVE"
    )
    assert repo.state() == before
    rows = rows_by_path(text(listing(repo, "--prune", "--text")))
    assert rows[".claude/worktrees/rw"] == ["REMOVED", ".claude/worktrees/rw", "feat/rw", "3d", note]
    assert rows["tmp/wt-landed"] == ["REMOVED", "tmp/wt-landed", "feat/landed", "3d"]
    assert not (repo.root / ".claude/worktrees/rw").exists() and not landed.exists()
    assert branches(repo) == {"main", "feat/rw"}
    assert repo.git().run("rev-parse", "refs/heads/feat/rw").strip() == local


def test_s002_23_1926_a_rewritten_branch_with_an_uncommitted_change_is_kept(repo: Checkout) -> None:
    """Never removed with a modified or untracked file, though its pull request merged"""
    rewritten(repo, ".claude/worktrees/edited", "feat/edited", 7)
    rewritten(repo, ".claude/worktrees/untracked", "feat/untracked", 8)
    edited, untracked = repo.root / ".claude/worktrees/edited", repo.root / ".claude/worktrees/untracked"
    (edited / "feat-edited.py").write_text("X = 3\n", encoding="utf-8")
    (untracked / "notes.txt").write_text("unsaved\n", encoding="utf-8")
    reasons = repo.reasons()
    assert reasons[".claude/worktrees/edited"] == "uncommitted changes"
    assert reasons[".claude/worktrees/untracked"] == "uncommitted changes"
    before = repo.state()
    text(listing(repo, "--prune", "--text"))
    assert repo.state() == before
    assert (untracked / "notes.txt").is_file()


def test_s002_23_1926_a_rewritten_branch_with_an_open_pr_is_kept(repo: Checkout) -> None:
    """A merged pull request from the branch, then another one opened from it: still in use"""
    rewritten(repo, ".claude/worktrees/again", "feat/again", 7)
    repo.pulls.pulls = [BranchPull(9, "feat/again")]
    assert repo.reasons()[".claude/worktrees/again"] == "open PR #9"


# a fake gh answering `gh pr list` and the pull request read of WorktreePulls.ended
# from a JSON file of pull requests, as GitHub would: a `b<i>` connection holds the merged
# ones with that head, a `c<i>` the closed unmerged ones, and an `n<i>` pull request #N in
# any state; each call's arguments go to a log, one JSON line each
FAKE_GH = """
import json, re, sys
state = json.loads(open(sys.argv[1], encoding="utf-8").read())
args = sys.argv[2:]
with open(state["log"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
pulls = state["pulls"]
if args[:2] == ["pr", "list"]:
    rows = [{"number": p["number"], "headRefName": p["head"]} for p in pulls if p["state"] == "OPEN"]
    print(json.dumps(rows))
    sys.exit(0)
assert args[:2] == ["api", "graphql"], args

def node(p):
    oid = p["oid"]
    return {
        "number": p["number"], "merged": p["state"] == "MERGED", "state": p["state"],
        "headRefName": p["head"], "baseRefName": p["base"], "headRefOid": oid,
        "commits": {"nodes": [{"commit": {"oid": oid}}]}, "timelineItems": {"nodes": []},
    }

repository, errors = {}, []
for arg in args:
    found = re.fullmatch(r"([bn])([0-9]+)=(.+)", arg)
    if found is None:
        continue
    kind, i, value = found.groups()
    if kind == "b":
        repository["b" + i] = {"nodes": [node(p) for p in pulls if p["head"] == value and p["state"] == "MERGED"]}
        repository["c" + i] = {"nodes": [node(p) for p in pulls if p["head"] == value and p["state"] == "CLOSED"]}
    else:
        match = [node(p) for p in pulls if p["number"] == int(value)]
        repository["n" + i] = match[0] if match else None
        if not match:
            errors.append({"type": "NOT_FOUND", "path": ["repository", "n" + i]})
answer = {"data": {"repository": repository}}
if errors:
    answer["errors"] = errors
print(json.dumps(answer))
sys.exit(1 if errors else 0)
"""


def pull(number: int, head: str, state: str, oid: str = "", base: str = "main") -> dict[str, object]:
    return {"number": number, "head": head, "state": state, "oid": oid or fake_sha(number), "base": base}


def gh_answering(tmp_path: Path, root: Path, pulls: list[dict[str, object]]) -> tuple[WorktreePulls, Path]:
    """A WorktreePulls whose gh is FAKE_GH answering from pulls, and the log of its calls"""
    where = tmp_path / "fake-gh"
    where.mkdir()
    log = where / "calls.jsonl"
    data = where / "pulls.json"
    data.write_text(json.dumps({"log": str(log), "pulls": pulls}), encoding="utf-8")
    (where / "gh.py").write_text(FAKE_GH, encoding="utf-8")
    tool = where / "gh"
    tool.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{where / "gh.py"}" "{data}" "$@"\n', encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    return WorktreePulls(
        root, lambda cmd: forge.call([str(tool), *cmd[1:]], root, folder=lambda _: tmp_path / "host-ledger")
    ), log


def graphql_calls(log: Path) -> int:
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return sum(1 for c in calls if c[:2] == ["api", "graphql"])


def test_s002_24_2062_a_worktree_whose_pr_closed_unmerged_loses_its_directory_and_keeps_its_branch(
    repo: Checkout, tmp_path: Path
) -> None:
    """#2062 (D-127): a clean worktree whose pull request closed unmerged, found by its head
    branch or by the number in a `review-<N>` name, is REMOVABLE with its branch kept, as the
    branch holds the only copy of its commits; the prune removes its directory only"""
    gone = repo.add(".claude/worktrees/gone", "-b", "feat/gone")
    abandoned = repo.commit(gone, {"gone.py": "G = 1\n"}, "Abandoned")
    review = repo.add(".claude/worktrees/r7", "-b", "review-7")
    reviewed = repo.commit(review, {"r7.py": "R = 1\n"}, "Review of #7")
    gh, log = gh_answering(tmp_path, repo.root, [pull(6, "feat/gone", "CLOSED"), pull(7, "feat/7", "CLOSED")])
    judged = {j.path: j for j in judge(GitTreeReads(repo.git()), gh, repo.sessions, dt.datetime.now(dt.UTC))}
    notes = {
        ".claude/worktrees/gone": branch_kept("feat/gone", abandoned),
        ".claude/worktrees/r7": branch_kept("review-7", reviewed),
    }
    for path, note in notes.items():
        assert (judged[path].verdict, judged[path].reason) == (TreeVerdict.REMOVABLE, note)
    assert graphql_calls(log) == 1  # the closed pull requests come in the same read
    rows = rows_by_path(text(listing(repo, "--prune", "--text", pulls=gh)))
    for path, note in notes.items():
        assert rows[path][0] == "REMOVED" and rows[path][-1] == note
        assert not (repo.root / path).exists()
    assert branches(repo) == {"main", "feat/gone", "review-7"}
    assert repo.git().run("rev-parse", "refs/heads/feat/gone").strip() == abandoned
    assert repo.git().run("rev-parse", "refs/heads/review-7").strip() == reviewed


def test_s002_24_2062_a_closed_unmerged_pr_with_an_uncommitted_change_is_kept(repo: Checkout, tmp_path: Path) -> None:
    """Never removed with a modified or untracked file, though its pull request closed"""
    edited = repo.add(".claude/worktrees/edited", "-b", "feat/edited")
    repo.commit(edited, {"e.py": "E = 1\n"}, "Edited")
    (edited / "e.py").write_text("E = 2\n", encoding="utf-8")
    untracked = repo.add(".claude/worktrees/untracked", "-b", "feat/untracked")
    repo.commit(untracked, {"u.py": "U = 1\n"}, "Untracked")
    (untracked / "notes.txt").write_text("unsaved\n", encoding="utf-8")
    gh, _ = gh_answering(tmp_path, repo.root, [pull(6, "feat/edited", "CLOSED"), pull(7, "feat/untracked", "CLOSED")])
    reasons = {j.path: j.reason for j in judge(GitTreeReads(repo.git()), gh, repo.sessions, dt.datetime.now(dt.UTC))}
    assert reasons[".claude/worktrees/edited"] == "uncommitted changes"
    assert reasons[".claude/worktrees/untracked"] == "uncommitted changes"
    before = repo.state()
    text(listing(repo, "--prune", "--text", pulls=gh))
    assert repo.state() == before
    assert (untracked / "notes.txt").is_file()


def test_s002_24_2062_a_reopened_or_newer_open_pr_or_another_base_keeps_the_worktree(
    repo: Checkout, tmp_path: Path
) -> None:
    """A reopened #N (open again) finds nothing; a closed pull request beside a newer open one
    from the same branch is still in use; one closed into another branch is not found"""
    for rel, branch in [
        (".claude/worktrees/r8", "review-8"),
        (".claude/worktrees/again", "feat/again"),
        (".claude/worktrees/child", "feat/child"),
    ]:
        tree = repo.add(rel, "-b", branch)
        repo.commit(tree, {f"{tree.name}.py": "X = 1\n"}, branch)
    gh, _ = gh_answering(
        tmp_path,
        repo.root,
        [
            pull(8, "feat/8", "OPEN"),
            pull(9, "feat/again", "CLOSED"),
            pull(10, "feat/again", "OPEN"),
            pull(11, "feat/child", "CLOSED", base="feat/parent"),
        ],
    )
    judged = {j.path: j for j in judge(GitTreeReads(repo.git()), gh, repo.sessions, dt.datetime.now(dt.UTC))}
    assert {p: (judged[p].verdict, judged[p].reason) for p in judged if p != "."} == {
        ".claude/worktrees/r8": (TreeVerdict.KEPT, "1 commit(s) not landed"),
        ".claude/worktrees/again": (TreeVerdict.KEPT, "open PR #10"),
        ".claude/worktrees/child": (TreeVerdict.KEPT, "1 commit(s) not landed"),
    }


def test_s002_24_2062_a_merged_pr_by_the_same_name_takes_precedence(repo: Checkout, tmp_path: Path) -> None:
    """A branch whose tip was a merged pull request's head landed, though an earlier pull
    request from the same name closed unmerged: it goes with its branch, as before"""
    tree = repo.add(".claude/worktrees/both", "-b", "feat/both")
    tip = repo.commit(tree, {"both.py": "B = 1\n"}, "Both")
    gh, _ = gh_answering(
        tmp_path, repo.root, [pull(12, "feat/both", "CLOSED"), pull(13, "feat/both", "MERGED", oid=tip)]
    )
    judged = {j.path: j for j in judge(GitTreeReads(repo.git()), gh, repo.sessions, dt.datetime.now(dt.UTC))}
    both = judged[".claude/worktrees/both"]
    assert (both.verdict, both.reason, both.keeps_branch) == (TreeVerdict.REMOVABLE, None, False)


def test_s002_24_2062_gh_reads_closed_unmerged_prs_in_the_same_request(tmp_path: Path) -> None:
    """The closed pull requests by head come from a `c<i>` alias on the same name variable,
    and #N by number from its state; an open #N finds nothing"""
    answer = {
        "data": {
            "repository": {
                "b0": {"nodes": []},
                "c0": {"nodes": [{"number": 7, "headRefName": "feat/x", "baseRefName": "main"}]},
                "n0": numbered_node(6, merged=False, state="CLOSED"),
                "n1": numbered_node(8, merged=False, state="OPEN"),
            }
        }
    }
    out = tmp_path / "out.json"
    out.write_text(json.dumps(answer), encoding="utf-8")
    args = tmp_path / "args.txt"
    bin_dir = fake_tool(tmp_path, "gh", f'printf "%s\\n" "$@" > "{args}"\ncat "{out}"\n')
    pulls = gh_at(tmp_path, bin_dir).ended(["feat/x"], [6, 8])
    assert [p.number for p in pulls] == [6, 7]
    assert [(p.number, p.head, p.base, p.heads, p.merged) for p in pulls] == [
        (6, "feat/6", "main", frozenset(), False),
        (7, "feat/x", "main", frozenset(), False),
    ]
    query = next(a for a in args.read_text(encoding="utf-8").splitlines() if a.startswith("query="))
    assert "c0: pullRequests(headRefName: $b0, states: CLOSED, last: 20)" in query


@pytest.mark.parametrize("flags", [["--prune"], ["--prune", "--dry-run"]])
def test_s002_11_prune_removes_nothing_when_claude_or_gh_fails(repo: Checkout, flags: list[str]) -> None:
    repo.add(".claude/worktrees/done", "-b", "feat/done")
    before = repo.state()
    repo.pulls.pulls_error = "HTTP 502"
    assert "gh pr list failed: HTTP 502" in refused_by(listing(repo, *flags))
    repo.pulls.pulls_error = ""
    no_claude = ClaudeSessions(repo.root, str(repo.root / "no-claude"))
    assert "claude agents" in refused_by(listing(repo, *flags, sessions=no_claude))
    assert repo.state() == before


WEEK = 7 * 24


def test_s044_12_the_factory_counts_kept_shipmill_worktrees_over_seven_days(repo: Checkout) -> None:
    """The worktrees check reads `shipmill worktrees`' judging of the checkout it runs in, and
    counts what it keeps, with one fix pointing at it (#1674)"""
    current = repo.add(".claude/worktrees/me", "-b", "me", hours=WEEK + 30)
    repo.add("tmp/shipmill-gate", "--detach", hours=WEEK + 30)
    repo.add("tmp/wt-detached", "--detach", hours=WEEK + 30)
    dirty = repo.add(".claude/worktrees/dirty", "-b", "dirty", hours=WEEK + 1)
    (dirty / "notes.txt").write_text("unsaved\n", encoding="utf-8")
    repo.add(".claude/worktrees/young", "--detach", hours=WEEK)
    repo.add(".claude/worktrees/done", "-b", "done", hours=WEEK + 30)
    judged = list(repo.judge(current).values())
    found = worktrees_check(Worktrees(judged, repo.root.resolve(), "main"), "shipmill")
    assert found.value == (
        "1 removable, 6 kept; 3 kept shipmill: 0 with commits not landed, 1 with uncommitted changes, 2 over 7 days old"
    )
    assert not found.ok
    assert (found.fixes, found.details) == (("see each kept worktree and why it is kept: shipmill worktrees",), ())


# -- S-173-5: the last release's answers, recorded ------------------------------------------------

RECORDED = Path(__file__).parent / "fixtures" / "worktrees" / "recorded.json"


def test_s173_5_each_recorded_worktree_gets_the_verdict_reason_and_removal_it_had(tmp_path: Path) -> None:
    """`recorded.json` is what shipmill 0.415.1's wheel said of the scene's worktrees, listed from two
    checkouts, on a dry run, pruned and listed again (`fixtures/worktrees/write.py`)"""
    built = scene.build(tmp_path)
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    ended = [EndedPull(p.number, p.head, p.heads, p.base, p.commits, p.merged) for p in built.ended]
    pulls = FakePulls([BranchPull(*one) for one in built.opened], merged=ended)
    sessions = FakeSessions([LiveSession(*one) for one in built.live])
    machine = Machine(lambda root: pulls, lambda root: sessions, lambda: scene.NOW)

    def rows(where: Path, *flags: str) -> list[dict[str, object]]:
        found = answer(command(worktrees, "--repo", str(where), *flags, machine=machine))["worktrees"]
        for row in found:
            if row["created"] is not None:
                row["created"] = dt.datetime.fromisoformat(row["created"]).isoformat(timespec="seconds")
        return sorted(found, key=lambda row: str(row["path"]))

    assert rows(built.root) == recorded["listed"]
    assert rows(built.root / "tmp" / "wt-ahead") == recorded["listed_from_wt_ahead"]
    assert rows(built.root, "--prune", "--dry-run") == recorded["dry_run"]
    assert rows(built.root, "--prune") == recorded["pruned"]
    left = scene.git(built.root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
    assert left == recorded["branches_left"]
    assert rows(built.root) == recorded["listed_after"]
