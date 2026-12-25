"""What the gate asks of the machine it runs on, as protocols `host` implements (D-237), and the rules on
their answers. A protocol holds the calls a slice of spec 173 needs, and no more"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol


class SessionTree(Protocol):
    """What git says of one session's worktree, each read when it is asked"""

    def inside(self) -> Sequence[Path]:
        """The other worktrees that lie inside it, in order"""
        ...

    def changed(self) -> Sequence[str]:
        """Its uncommitted changes, untracked files included, one line each"""
        ...

    def head(self) -> str:
        """The commit it stands on"""
        ...

    def on_local_branch(self, commit: str) -> bool:
        """Whether a local branch contains the commit"""
        ...

    def on_origin(self, commit: str, branch: str) -> bool:
        """Whether origin's branch contains the commit"""
        ...


def why_kept(tree: SessionTree, default: Callable[[], str]) -> str | None:
    """S-116-12: why a session's worktree stays, None once it is proved clean and landed: no other
    worktree lies inside it, it has no uncommitted change, and its HEAD is contained in a local branch
    or in origin/<default>, with default() read only when no local branch holds it"""
    if inside := tree.inside():
        return f"holds worktree {inside[0]}"
    if changed := tree.changed():
        return f"uncommitted changes ({len(changed)} {'path' if len(changed) == 1 else 'paths'})"
    head = tree.head()
    if tree.on_local_branch(head):
        return None
    branch = default()
    if tree.on_origin(head, branch):
        return None
    return f"HEAD {head[:12]} is on no local branch and not in origin/{branch}"
