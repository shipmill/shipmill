"""The gate's own checkout: the branch releases land on, here against GitHub's, the branch a refresh
detached it from, the untracked files a checkout of a new head would overwrite (#956), and where what the
gate moves out of its way is kept"""

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

DISPLACED = "shipmill-displaced"  # in the private git dir of the gate's linked worktree, a folder per tick
EDITS = "-edits"  # ends the name of a folder that holds tracked changes (D-251)


@dataclass(frozen=True, slots=True)
class Main:
    """The branch releases land on (the config's `branch`, else GitHub's default branch, #694)
    here and on GitHub; local is None without a local branch, and checked_out says whether the
    checkout is on it"""

    branch: str
    local: str | None
    remote: str
    ahead: int
    behind: int
    checked_out: bool


@dataclass(frozen=True, slots=True)
class Detached:
    """A --refresh tick found the gate's linked worktree on a branch, left there by a session,
    and detached it (#247); the branch and its commits stay"""

    path: Path
    branch: str

    def line(self) -> str:
        return f"detached {self.path} from {self.branch}"

    def record(self) -> dict[str, str]:
        return {"path": str(self.path), "branch": self.branch}


def in_the_way(added: Collection[str], untracked: Collection[str]) -> list[str]:
    """The untracked files a checkout refuses to overwrite (#956), given the paths it adds to HEAD's
    tree: at an added path, under one it adds as a file, or a file where it adds a directory"""

    def parents(path: str) -> set[str]:
        parts = path.split("/")
        return {"/".join(parts[:i]) for i in range(1, len(parts))}

    new = set(added)
    dirs = set().union(*map(parents, new))
    return sorted(p for p in untracked if p in new or p in dirs or not new.isdisjoint(parents(p)))
