"""Spec 116 (#2214): above [agents] max_sessions 1 each session runs in its own worktree,
`<gate checkout>/.claude/worktrees/gate-<session id>`, created detached at the commit the tick's
refresh checked out; a sandboxed session may write its own worktree, not the gate's checkout;
and the gate removes a session's worktree once its session ended, only when it is proved clean
and landed. Every git operation runs against real temporary repositories"""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands.factory import Worktrees, sessions_kept, worktrees_check
from shipmill.domain.gate.gate_records import Action, PruneRecord
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.worktrees import Judged, TreeVerdict, Worktree, session_tree, tree_session
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.host.worktrees import GitWorktrees
from shipmill.ops.worktrees import add_session, remove_sessions
from shipmill.policy.sandbox import SandboxConfig
from shipmill.store.gate_records import PRUNE, save_prune
from shipmill.store.launches import RECORD, load_launches, save_launches

from .test_gate_live_launches import NEWEST, OTHER, Where, launch, running
from .test_gate_max_sessions import FIRST, NEW_TWO, SECOND, FailsSecond, headless, ids, tick
from .test_gate_walk import INCIDENT, NEEDS_PR, NOW, Source
from .test_sandbox_launch import GIT, checkout, filesystem, home, sandboxer

__all__ = ["checkout", "home"]  # the fixtures, imported for the tests below


def head(path: Path) -> str:
    return Git(path).run("rev-parse", "HEAD").strip()


def detached(path: Path) -> bool:
    return not Git(path).ok("symbolic-ref", "-q", "HEAD")


def listed(git: Git) -> set[Path]:
    """The worktrees git lists, resolved"""
    out = git.run("worktree", "list", "--porcelain").splitlines()
    return {Path(line.removeprefix("worktree ")).resolve() for line in out if line.startswith("worktree ")}


def commit(path: Path, message: str) -> str:
    subprocess.run([*GIT, "-C", str(path), "commit", "-q", "--allow-empty", "-m", message], check=True)
    return head(path)


def gate_checkout(git: Git) -> str:
    """The gate's checkout as a gate keeps it, detached at origin/main; its commit"""
    git.run("switch", "-q", "--detach", "origin/main")
    return head(git.root)


def no_prune_due(git: Git) -> dict[str, Any]:
    """A tick's flags with its prune not due: prune.json records one now, every 24 hours"""
    save_prune(state_dir(git) / PRUNE, PruneRecord(NOW, True, None, None, 0))
    return {"prune_hours": lambda: 24}


# -- S-116-10: each session in its own worktree, detached at the refreshed commit


def test_s116_10_each_session_starts_in_its_own_worktree_detached_at_the_gates_commit(checkout: Git) -> None:
    at = gate_checkout(checkout)
    claude = Where()

    decision, _ = tick(checkout, Source({6: [NEW_TWO]}), headless(2), started=lambda pid: None, claude=claude)

    assert decision.action is Action.LAUNCH
    trees = [checkout.root.absolute() / ".claude" / "worktrees" / f"gate-{s}" for s in (FIRST, SECOND)]
    assert claude.workspaces == trees
    for tree in trees:
        assert tree.resolve() in listed(checkout) and head(tree) == at and detached(tree)
    found = load_launches(state_dir(checkout) / RECORD)
    assert found is not None
    assert [(o.session, o.worktree) for o in (*found.others, found.newest)] == [
        (str(FIRST), trees[0]),
        (str(SECOND), trees[1]),
    ]
    assert head(checkout.root) == at and detached(checkout.root)  # the gate's checkout as it was


def test_s116_10_a_tick_with_live_sessions_under_the_cap_refreshes_the_gates_checkout(checkout: Git) -> None:
    old = gate_checkout(checkout)
    live = add_session(GitWorktrees(checkout), str(NEWEST))
    (live / "draft.md").write_text("the live session's work\n", encoding="utf-8")
    save_launches(state_dir(checkout) / RECORD, Launches(launch(NEWEST, "NEW #842", worktree=live), ()))
    checkout.run("switch", "-q", "main")  # origin/main moves on, as another landing moves it
    new = commit(checkout.root, "second")
    checkout.run("push", "-q", "origin", "main")
    checkout.run("switch", "-q", "--detach", old)
    claude = Where()

    decision, _ = tick(
        checkout,
        Source({6: [NEEDS_PR]}),
        headless(2),
        started=running(NEWEST),
        claude=claude,
        refresh_checkout=True,
    )

    assert decision.action is Action.LAUNCH
    assert decision.reason.endswith("1 of 2 sessions running: session 11111111 on NEW #842, running 20 min")
    assert head(checkout.root) == new and detached(checkout.root)  # refreshed beside the live session
    assert head(live) == old and (live / "draft.md").read_text(encoding="utf-8") == "the live session's work\n"
    (tree,) = claude.workspaces
    assert tree == session_tree(checkout.root, str(FIRST)) and head(tree) == new  # at the refreshed commit


def test_s116_10_a_launch_whose_session_didnt_start_leaves_no_worktree(checkout: Git) -> None:
    gate_checkout(checkout)
    source = Source({1: [INCIDENT], 6: [NEEDS_PR]})

    with pytest.raises(ReleaseError, match="could not be started"):
        tick(checkout, source, headless(2), started=lambda pid: None, claude=FailsSecond())

    assert session_tree(checkout.root, str(FIRST)).is_dir()
    assert not session_tree(checkout.root, str(SECOND)).exists()


def test_s116_10_a_session_worktree_path_names_its_session() -> None:
    root = Path("/gate")
    assert tree_session(session_tree(root, str(FIRST))) == str(FIRST)
    assert tree_session(root / ".claude" / "worktrees" / "gate-x") is None
    assert tree_session(root / "tmp" / f"gate-{FIRST}") is None
    assert tree_session(root / ".claude" / "worktrees" / f"wt-{FIRST}") is None


# -- S-116-11: the sandbox writes the session's own worktree, not the gate's checkout


def test_s116_11_a_sandboxed_session_writes_its_own_worktree_and_not_the_gates_checkout(
    checkout: Git, home: Path
) -> None:
    gate_checkout(checkout)
    config = SandboxConfig(write=())
    claude = Where()

    decision, _ = tick(
        checkout,
        Source({6: [NEEDS_PR]}),
        headless(2),
        started=lambda pid: None,
        claude=claude,
        sandbox=sandboxer(checkout, home, config),
        new_session=ids(FIRST),
    )

    assert decision.action is Action.LAUNCH
    (built,) = claude.sandboxes
    assert built is not None
    root = checkout.root.resolve()
    uv = home / ".cache" / "shipmill" / "romamo-demo" / "uv"
    tree = session_tree(checkout.root, str(FIRST)).resolve()
    scope = filesystem(dict(built.settings))["allowWrite"]
    assert scope == [str(tree), str(root / ".claude" / "worktrees"), str(root / ".git"), str(uv)]
    assert str(root) not in scope  # the gate's checkout: not the session's to write


# -- S-116-12: the gate removes a session's worktree only once it is clean and landed


@pytest.fixture
def ended(checkout: Git) -> Path:
    """OTHER's worktree, at the gate's commit, which main holds; OTHER is a live launch whose
    process is gone and NEWEST runs on"""
    gate_checkout(checkout)
    tree = add_session(GitWorktrees(checkout), str(OTHER))
    newest = launch(NEWEST, "NEW #842", worktree=add_session(GitWorktrees(checkout), str(NEWEST)))
    save_launches(state_dir(checkout) / RECORD, Launches(newest, (launch(OTHER, "NEW #900", worktree=tree),)))
    return tree


def test_s116_12_the_tick_that_records_a_sessions_end_removes_its_clean_landed_worktree(
    checkout: Git, ended: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = no_prune_due(checkout)

    tick(checkout, Source({}), headless(2), started=running(NEWEST), **flags)

    assert not ended.exists() and ended.resolve() not in listed(checkout)
    assert session_tree(checkout.root, str(NEWEST)).is_dir()  # the running session's stays
    assert f"removed gate session 22222222's worktree {ended}" in capsys.readouterr().err


def test_s116_12_an_untracked_file_keeps_it_and_the_tick_says_why(
    checkout: Git, ended: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (ended / "notes.txt").write_text("unlanded\n", encoding="utf-8")
    flags = no_prune_due(checkout)

    decision, _ = tick(checkout, Source({}), headless(2), started=running(NEWEST), **flags)

    assert decision.action is Action.QUIET  # the tick stands (D-56)
    assert (ended / "notes.txt").is_file() and ended.resolve() in listed(checkout)
    err = capsys.readouterr().err
    assert f"kept gate session 22222222's worktree {ended}: uncommitted changes (1 path)" in err


def test_s116_12_each_prune_step_tries_a_kept_one_again(checkout: Git, ended: Path) -> None:
    (ended / "notes.txt").write_text("unlanded\n", encoding="utf-8")
    no_prune_due(checkout)
    hours = [24]  # prune_hours, which the last tick lowers so its prune is due
    flags: dict[str, Any] = {"prune_hours": lambda: hours[0]}
    tick(checkout, Source({}), headless(2), started=running(NEWEST), **flags)
    (ended / "notes.txt").unlink()  # its work went elsewhere

    tick(checkout, Source({}), headless(2), started=running(NEWEST), **flags)
    assert ended.is_dir()  # OTHER left live: no tick records its end again, and no prune was due

    hours[0] = 0
    tick(checkout, Source({}), headless(2), started=running(NEWEST), **flags)
    assert not ended.exists()  # the prune step's retry
    assert session_tree(checkout.root, str(NEWEST)).is_dir()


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
