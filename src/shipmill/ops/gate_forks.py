"""The fork's pull request that lands first into a base (D-218): `domain.gate.fork_first`'s rules over the
reads its caller hands in"""

from collections.abc import Callable
from typing import Any, Protocol

from shipmill.domain.gate.fork_first import DECISION_LABEL, First, Fork, lands_itself
from shipmill.domain.gate.merge_verdict import Gate
from shipmill.domain.items.label import Labels
from shipmill.ops.gate_thread import dig_repo


class Judged(Protocol):
    """A fork's own judgment, without the fork-first step"""

    @property
    def gate(self) -> Gate: ...

    @property
    def thread(self) -> dict[str, Any] | None: ...


type Judge = Callable[[int, dict[str, Any]], Judged]
"""A fork's own judgment from its number and the raw read of it"""


class ForkReads(Protocol):
    """What the step reads of GitHub (`forge.gate_forks.GateForks`)"""

    def open(self) -> list[int]:
        """The base's open pull requests from another repo, no drafts, by number"""
        ...

    def fork(self, number: int) -> tuple[Fork, dict[str, Any]]:
        """One of them, and the raw read its own judgment is made on"""
        ...

    def approved(self, number: int, head: str) -> bool:
        """Whether a maintainer approved its run at head"""
        ...

    def labels(self, number: int, url: str) -> Labels:
        """The labels of an issue it closes"""
        ...

    def waits(self, number: int, thread: dict[str, Any], repo: str) -> bool:
        """Whether an item it depends on is still open"""
        ...


def fork_first(reads: ForkReads, judge: Judge) -> First:
    """The lowest-numbered fork's pull request that holds its base, with its head; judge is asked only once
    the cheaper reads pass"""
    forks = reads.open()
    for number in forks:
        head = holding(number, reads, judge)
        if head is not None:
            return First(True, (number, head))
    return First(bool(forks))


def holding(number: int, reads: ForkReads, judge: Judge) -> str | None:
    """The fork's head when its pull request holds the base: it may by its own read, its run is approved, no
    issue it closes waits on its question (#1942), its own judgment lands it, its head holding the base's
    tip included, and no item it waits on is open (#3385); None otherwise"""
    fork, data = reads.fork(number)
    if not fork.may_hold or not reads.approved(number, fork.head):
        return None
    if any(DECISION_LABEL in reads.labels(number, url) for url in fork.closes):
        return None
    own = judge(number, data)
    if not lands_itself(own.gate) or own.thread is None:
        return None
    return None if reads.waits(number, own.thread, dig_repo(own.thread, number)) else fork.head
