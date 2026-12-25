"""What git says of a gate session's worktree, for the rule that keeps or removes it
(`domain.gate.host.why_kept`, spec 116). Lifted from `store/launches.py` (spec 173)"""

from collections.abc import Callable, Collection
from pathlib import Path

from shipmill.domain.gate.host import why_kept
from shipmill.host.git import Git


class GitSessionTree:
    """`domain.gate.host.SessionTree` over git: the worktree at path, beside the checkout's others"""

    def __init__(self, git: Git, path: Path, trees: Collection[Path]) -> None:
        self._git = git
        self._path = path
        self._trees = trees
        self._tree = Git(path)

    def inside(self) -> list[Path]:
        return sorted(t for t in self._trees if self._path.resolve() in t.resolve().parents)

    def changed(self) -> list[str]:
        return self._tree.run("status", "--porcelain", "--untracked-files=all").splitlines()

    def head(self) -> str:
        return self._tree.run("rev-parse", "--verify", "HEAD^{commit}").strip()

    def on_local_branch(self, commit: str) -> bool:
        return self._held(commit, "refs/heads")

    def on_origin(self, commit: str, branch: str) -> bool:
        # inside a ref pattern only, never an argument git could read as an option (#889)
        return self._held(commit, f"refs/remotes/origin/{branch}")

    def _held(self, commit: str, refs: str) -> bool:
        return bool(self._git.run("for-each-ref", "--count=1", "--contains", commit, refs).strip())


def tree_kept(git: Git, path: Path, trees: Collection[Path], default: Callable[[], str]) -> str | None:
    """S-116-12: why the session's worktree at path stays among trees, None once it may go"""
    return why_kept(GitSessionTree(git, path, trees), default)
