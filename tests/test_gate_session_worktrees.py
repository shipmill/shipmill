"""Spec 116 (#2214): above [agents] max_sessions 1 each session runs in its own worktree,
`<gate checkout>/.claude/worktrees/gate-<session id>`, created detached at the commit the tick's
refresh checked out; a sandboxed session may write its own worktree, not the gate's checkout;
and the gate removes a session's worktree once its session ended, only when it is proved clean
and landed. Every git operation runs against real temporary repositories"""

import subprocess
from pathlib import Path

from shipmill.commands.factory import Worktrees, sessions_kept, worktrees_check
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.worktrees import Judged, TreeVerdict, Worktree, session_tree, tree_session
from shipmill.host.git import Git, state_dir
from shipmill.host.worktrees import GitWorktrees
from shipmill.ops.worktrees import add_session, remove_sessions
from shipmill.store.launches import RECORD, save_launches

from .live_world import FIRST
from .test_gate_live_launches import NEWEST, OTHER, launch, running
from .test_gate_walk import NOW
from .test_sandbox_launch import GIT, checkout

__all__ = ["checkout"]  # the fixtures, imported for the tests below


def head(path: Path) -> str:
    return Git(path).run("rev-parse", "HEAD").strip()


def commit(path: Path, message: str) -> str:
    subprocess.run([*GIT, "-C", str(path), "commit", "-q", "--allow-empty", "-m", message], check=True)
    return head(path)


def gate_checkout(git: Git) -> str:
    """The gate's checkout as a gate keeps it, detached at origin/main; its commit"""
    git.run("switch", "-q", "--detach", "origin/main")
    return head(git.root)


# -- S-116-10: each session in its own worktree, detached at the refreshed commit


def test_s116_10_a_session_worktree_path_names_its_session() -> None:
    root = Path("/gate")
    assert tree_session(session_tree(root, str(FIRST))) == str(FIRST)
    assert tree_session(root / ".claude" / "worktrees" / "gate-x") is None
    assert tree_session(root / "tmp" / f"gate-{FIRST}") is None
    assert tree_session(root / ".claude" / "worktrees" / f"wt-{FIRST}") is None


# -- S-116-12: the gate removes a session's worktree only once it is clean and landed


def test_s116_12_a_nested_worktree_keeps_it(checkout: Git) -> None:
    gate_checkout(checkout)
    tree = add_session(GitWorktrees(checkout), str(OTHER))
    nested = tree / ".claude" / "worktrees" / "fix"
    checkout.run("worktree", "add", "-q", "--detach", str(nested))

    found = remove_sessions(GitWorktrees(checkout), None, ())

    (kept,) = found.kept
    assert (kept.session, kept.path.resolve()) == (str(OTHER), tree.resolve())
    assert kept.why == f"holds worktree {nested.resolve()}" and found.removed == ()
    assert tree.is_dir() and nested.is_dir()


def test_s116_12_a_head_on_no_local_branch_and_not_in_origin_keeps_it(checkout: Git) -> None:
    gate_checkout(checkout)
    tree = add_session(GitWorktrees(checkout), str(OTHER))
    lone = commit(tree, "a commit no branch holds")

    found = remove_sessions(GitWorktrees(checkout), None, ())

    assert [k.why for k in found.kept] == [f"HEAD {lone[:12]} is on no local branch and not in origin/main"]
    assert tree.is_dir() and found.removed == ()


def test_s116_12_a_head_in_origin_default_and_on_no_local_branch_is_removed(checkout: Git) -> None:
    gate_checkout(checkout)
    tree = add_session(GitWorktrees(checkout), str(OTHER))
    landed = commit(tree, "landed")
    Git(tree).run("push", "-q", "origin", "HEAD:refs/heads/main")
    checkout.run("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    assert checkout.run("for-each-ref", "--contains", landed, "refs/heads").strip() == ""  # local main is behind

    found = remove_sessions(GitWorktrees(checkout), None, ())

    assert [s for s, _ in found.removed] == [str(OTHER)] and found.kept == () and not tree.exists()


def test_s116_12_a_running_sessions_worktree_is_never_tried(checkout: Git) -> None:
    gate_checkout(checkout)
    tree = add_session(GitWorktrees(checkout), str(OTHER))

    found = remove_sessions(GitWorktrees(checkout), None, (str(OTHER),))

    assert found.removed == () and found.kept == () and tree.is_dir()


def test_s116_12_a_session_named_worktree_outside_the_gates_own_folder_is_never_tried(
    checkout: Git, tmp_path: Path
) -> None:
    """Another gate's checkout of the same repository keeps its sessions' worktrees in a folder of its own"""
    gate_checkout(checkout)
    own = add_session(GitWorktrees(checkout), str(OTHER))
    another = session_tree(tmp_path / "another-gate", str(NEWEST))
    checkout.run("worktree", "add", "-q", "--detach", str(another))

    found = remove_sessions(GitWorktrees(checkout), None, ())

    assert [s for s, _ in found.removed] == [str(OTHER)] and found.kept == ()
    assert another.is_dir() and not own.exists()


def test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why(checkout: Git) -> None:
    gate_checkout(checkout)
    kept = add_session(GitWorktrees(checkout), str(OTHER))
    (kept / "notes.txt").write_text("unlanded\n", encoding="utf-8")
    alive = add_session(GitWorktrees(checkout), str(NEWEST))
    (alive / "work.txt").write_text("in progress\n", encoding="utf-8")
    save_launches(state_dir(checkout) / RECORD, Launches(launch(NEWEST, "NEW #842", worktree=alive), ()))

    def judged(path: Path) -> Judged:
        tree = Worktree(path, head(path), None)
        return Judged(tree, str(path.relative_to(checkout.root)), None, 1, TreeVerdict.KEPT, "detached HEAD")

    found = Worktrees([judged(kept), judged(alive)], checkout.root, "main")

    details = sessions_kept(found, NOW, running(NEWEST))
    lines = worktrees_check(found, "shipmill", details).lines()

    assert [d.value for d in details] == ["kept: gate session 22222222: uncommitted changes (1 path)"]
    assert any(line.strip() == "kept: gate session 22222222: uncommitted changes (1 path)" for line in lines)


def test_s116_12_factory_reads_nothing_without_a_gate_session_worktree(tmp_path: Path) -> None:
    other = Worktree(tmp_path / "x" / "tmp" / "wt-fix", "0" * 40, None)
    found = Worktrees(
        [Judged(other, "tmp/wt-fix", None, 1, TreeVerdict.KEPT, "detached HEAD")], tmp_path / "nowhere", "main"
    )
    assert sessions_kept(found, NOW, lambda pid: None) == ()
