"""What `revert open` reads and writes on GitHub, beside the item hubs of `domain.items.hub`"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.gate.check_entries import CheckEntry
from shipmill.domain.gate.red_base import BlamedMerge
from shipmill.domain.items.change import Reopened
from shipmill.domain.items.hub import Comments, Threads
from shipmill.domain.items.pull_hub import PullWrites
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class RedHead:
    """A branch's head commit, and its checks that completed and failed"""

    sha: str
    failed: tuple[CheckEntry, ...]


@dataclass(frozen=True, slots=True)
class MergedPull:
    """A pull request to revert: whether it merged, into which branch, and as which commit"""

    number: int
    title: str
    body: str
    merged: bool
    base: str
    commit: str | None


@dataclass(frozen=True, slots=True)
class PlacedMerge:
    """A merge commit's place on the head's first-parent history, 0 the head, and whether it may be reverted"""

    index: int
    blamed: BlamedMerge


@dataclass(frozen=True, slots=True)
class CompletedIssue:
    """An issue that stands closed as completed, and since when"""

    number: int
    at: dt.datetime


class RevertHub(Threads, Comments, PullWrites, Protocol):
    @property
    def app(self) -> bool:
        """Whether the App writes here"""
        ...

    def bot(self) -> str | None:
        """The App's bot login"""
        ...

    def leaks(self, texts: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
        """Each leak in the texts, given as (field, text), as its field and its kind"""
        ...

    def push_leaks(self, refspec: str) -> tuple[tuple[str, str], ...]:
        """Each leak in the commits a push of refspec to origin would send, as `leaks` gives them"""
        ...

    def red_head(self, branch: str) -> RedHead: ...

    def repairing(self, failed: Sequence[CheckEntry]) -> tuple[int, ...]:
        """The open pull requests that repair one of the failed checks"""
        ...

    def merged_pull(self, number: int) -> MergedPull: ...

    def placed(self, head: str, commit: str) -> PlacedMerge | None:
        """The commit judged as `script base-red` judges a merge; None when it isn't among the newest on head's
        first-parent history"""
        ...

    def completed_issues(self, number: int) -> tuple[CompletedIssue, ...]:
        """The repo's issues the pull request closed, those still closed as completed"""
        ...

    def closed_pull_of(self, head: str) -> str | None:
        """The URL of a closed pull request of the repo's branch head; None without one"""
        ...

    def ensure_label(self, name: str) -> None:
        """Create the repo's label if it lacks it"""
        ...

    def reopen(self, ref: ItemRef) -> Reopened: ...
