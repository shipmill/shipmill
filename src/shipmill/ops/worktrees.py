"""Worktrees made and removed: the prune of those that landed (spec 002), and a gate session's own
(spec 116). Nothing is removed by force"""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.host import Worktrees, why_kept
from shipmill.domain.gate.worktrees import Judged, TreeVerdict, session_tree, tree_session
from shipmill.policy.gate_job import first_line

type Say = Callable[[str], None]
"""Takes one line for the tick's stderr"""


def prune(trees: Worktrees, judged: Sequence[Judged], dry_run: bool) -> list[Judged]:
    """Remove each REMOVABLE worktree of judged (git refuses one that changed since it was judged),
    the worktrees inside it the row names first, the deepest first (#3768), then delete the local
    branch it held, unless the row keeps its branch (#1926), whose branch is never deleted; those
    rows, and the rows of the worktrees removed inside them, come back REMOVED, or WOULD_REMOVE under
    dry_run, which touches nothing. Every other row comes back unchanged. The first failure stops the
    prune: what it removed before stays removed, and no worktree after it is touched"""
    done: list[str] = []
    out = []
    inside: dict[Path, str] = {}  # each worktree removed inside another, and that one's path
    gone = TreeVerdict.WOULD_REMOVE if dry_run else TreeVerdict.REMOVED
    for one in judged:
        if one.verdict is not TreeVerdict.REMOVABLE:
            out.append(one)
            continue
        branch = one.worktree.branch
        if branch is None:
            raise ShipmillError(f"{one.path} was judged REMOVABLE without a branch")
        if not dry_run:
            try:
                for inner in one.inner:
                    trees.remove(inner.path)
                trees.remove(one.worktree.path)
                if not one.keeps_branch:
                    trees.drop_branch(branch)
            except ShipmillError as exc:
                before = f"; removed before it: {', '.join(done)}" if done else ""
                raise ShipmillError(f"prune stopped at {one.path} ({branch}): {exc}{before}") from None
            done.append(one.path)
        inside.update((inner.path, one.path) for inner in one.inner)
        out.append(replace(one, verdict=gone))
    return [
        replace(one, verdict=gone, reason=f"inside worktree {inside[one.worktree.path]}")
        if one.worktree.path in inside
        else one
        for one in out
    ]


@dataclass(frozen=True, slots=True)
class TreeKept:
    """S-116-12: a session's worktree the gate kept, and why"""

    session: str
    path: Path
    why: str

    def line(self) -> str:
        return f"kept gate session {self.session[:8]}'s worktree {self.path}: {self.why}"


@dataclass(frozen=True, slots=True)
class TreesRun:
    """What a removal of the gate's sessions' worktrees did: the worktrees removed, by session,
    and those kept"""

    removed: tuple[tuple[str, Path], ...] = ()
    kept: tuple[TreeKept, ...] = ()

    def lines(self) -> list[str]:
        gone = [f"removed gate session {s[:8]}'s worktree {p}" for s, p in self.removed]
        return [*gone, *(k.line() for k in self.kept)]


def add_session(trees: Worktrees, session: str) -> Path:
    """S-116-10: the session's worktree, created detached at the commit the gate's checkout
    holds, the one the tick's refresh checked out; the gate's checkout itself isn't touched"""
    path = session_tree(trees.root, session)
    trees.add(path)
    return path


def remove_sessions(trees: Worktrees, sessions: Collection[str] | None, running: Collection[str]) -> TreesRun:
    """S-116-12: the worktrees of the gate's sessions under its checkout's .claude/worktrees,
    those of sessions when given, else every one (the prune step's retry), save a running
    session's: each removed once why_kept proves it clean and landed, else kept with why. A
    shipmill error on one keeps it with that error"""
    paths = trees.present()
    removed: list[tuple[str, Path]] = []
    kept: list[TreeKept] = []
    for path in paths:
        session = tree_session(path)
        if session is None or not trees.own(path) or session in running:
            continue
        if sessions is not None and session not in sessions:
            continue
        try:
            why = why_kept(trees.session(path, [p for p in paths if p != path]), trees.landing_branch)
            if why is None:
                trees.remove(path)
        except ShipmillError as exc:
            why = f"git refused: {first_line(exc)}"
        if why is None:
            removed.append((session, path))
        else:
            kept.append(TreeKept(session, path, why))
    return TreesRun(tuple(removed), tuple(kept))


def drop_session(trees: Worktrees, session: str, say: Say) -> None:
    """A launch's worktree whose session never started (its start failed, or another holder won
    its claims): removed by the rule S-116-12 removes any by, and kept with one line otherwise.
    A shipmill error is that line, so the launch's own outcome stands"""
    try:
        found = remove_sessions(trees, (session,), ())
    except ShipmillError as exc:
        say(f"shipmill: session {session[:8]}'s worktree wasn't checked: {first_line(exc)}")
        return
    for line in found.lines():
        say(f"shipmill: {line}")


def clear_sessions(
    trees: Worktrees, named: Collection[str], running: Callable[[], Collection[str]], pruned: bool, say: Say
) -> TreesRun | None:
    """S-116-12, after the tick's decision and its prune: the worktree of each session of named,
    those the gate's record gave a worktree at the tick's start, whose process is gone is removed as
    remove_sessions removes one, and on a tick whose prune ran (spec 045) every kept one is tried
    again; one line each. As the prune (D-56), a shipmill error is one line and fails nothing; None
    when nothing was tried. At max_sessions 1 there is no such worktree, and nothing more is read"""
    if not trees.any_session():
        return None
    try:
        alive = running()
        ended = {session for session in named if session not in alive}
        if not pruned and not ended:
            return None
        found = remove_sessions(trees, None if pruned else ended, alive)
    except ShipmillError as exc:
        say(f"shipmill: the tick stands, but its sessions' worktrees weren't checked: {first_line(exc)}")
        return None
    for line in found.lines():
        say(f"shipmill: {line}")
    return found
