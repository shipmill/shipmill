"""What the gate asks of the machine it runs on, as protocols `host` implements (D-237), and the rules on
their answers. A protocol holds the calls a slice of spec 173 needs, and no more"""

import datetime as dt
from collections.abc import Callable, Collection, Sequence
from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.worktrees import Worktree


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


class Worktrees(Protocol):
    """The repository's worktrees, asked from one checkout of it"""

    @property
    def root(self) -> Path:
        """That checkout"""
        ...

    def landing_branch(self) -> str:
        """The branch releases land on (#694), read once"""
        ...

    def any_session(self) -> bool:
        """Whether the checkout's `.claude/worktrees` holds a session's worktree; git isn't asked"""
        ...

    def present(self) -> Sequence[Path]:
        """Every worktree whose directory is there, as git names it"""
        ...

    def own(self, path: Path) -> bool:
        """Whether the worktree at path lies right in the checkout's `.claude/worktrees`"""
        ...

    def session(self, path: Path, others: Collection[Path]) -> SessionTree:
        """What git says of the worktree at path, beside the others"""
        ...

    def add(self, path: Path) -> None:
        """A new worktree at path, detached at the commit the checkout holds"""
        ...

    def remove(self, path: Path) -> None:
        """Remove the worktree, never by force: git refuses one with changes"""
        ...

    def drop_branch(self, branch: str) -> None:
        """Delete the local branch, merged or not"""
        ...


class Checkout(Protocol):
    """The gate's checkout, which a tick keeps at the head of the branch releases land on"""

    @property
    def root(self) -> Path:
        """Its folder"""
        ...

    def landing_branch(self) -> str:
        """The branch releases land on (#694): the config's at origin's default branch, never the
        checkout's own (D-16, D-48), read once"""
        ...

    def track(self, branch: str) -> None:
        """origin's branch fetched, at most once a tick (D-158)"""
        ...

    def linked(self) -> bool:
        """Whether it is a linked worktree, and not the main working tree, a person's"""
        ...

    def changed(self) -> Sequence[str]:
        """Its tracked files with uncommitted changes"""
        ...

    def on(self) -> str | None:
        """The branch it is on, None when detached"""
        ...

    def added(self, branch: str) -> Collection[str]:
        """The paths origin's branch adds to its HEAD"""
        ...

    def untracked(self) -> Collection[str]:
        """Its untracked files but the ignored, which git overwrites; a nested repository as its folder"""
        ...

    def displace(self, files: Sequence[str], now: dt.datetime) -> Path:
        """Move files out of it into a new folder of its git dir, which is returned"""
        ...

    def set_aside(self, now: dt.datetime) -> Path:
        """Save its tracked changes, staged ones and deletions included, into a new folder of its git dir, which
        is returned, then restore its files to HEAD (D-251). It raises with nothing changed when the changes
        can't be saved whole"""
        ...

    def detach(self, branch: str) -> None:
        """Check out origin's branch, detached"""
        ...

    def main(self, branch: str) -> Main:
        """The local branch against origin's"""
        ...

    def worktrees(self) -> Sequence[Worktree]:
        """Every worktree of its repository, the main working tree first"""
        ...

    def clean(self, path: Path) -> bool:
        """Whether the worktree at path has no change, untracked files included"""
        ...

    def move(self, main: Main) -> None:
        """Move the local branch, checked out nowhere, from where it was read to origin's"""
        ...

    def forward(self, path: Path, branch: str) -> None:
        """Fast-forward the worktree at path, on the branch, to origin's; git refuses anything else"""
        ...
