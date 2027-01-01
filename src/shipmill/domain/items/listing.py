"""Spec 123, spec 126: the open items as the list read gives them, lifted from `item_list.py` (spec
166 build 8), so `store` keeps and serves a listing that `forge`'s list read makes without either
importing the other. `item_list.py` and `forge.item_list` import each name back.
"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.author import Author
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import NEEDS_DECISION, Labels
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.reference import ItemRef

DECISION_LABEL = NEEDS_DECISION  # github-issue-triage's needs-decision.md


class Source(StrEnum):
    """Where a wait of an issue is recorded (spec 126)"""

    RELATION = "relation"  # GitHub's blocked-by relation (W4)
    LINE = "line"  # a record of a wait no relation holds (S-160-23), as the item cache keeps it


@dataclass(frozen=True, slots=True)
class Blocker:
    """One wait of an issue: the blocker's repo (owner/name), number, whether it is closed, and
    when it closed, and the wait's source"""

    repo: str
    number: int
    closed: bool
    closed_at: dt.datetime | None
    source: Source = Source.RELATION

    @property
    def named(self) -> str:
        return f"{self.repo}#{self.number}"


@dataclass(frozen=True, slots=True)
class RecordedWaits:
    """D-242: the items an open issue's marks say it waits on and no relation holds (S-160-23), as the
    item cache keeps them, and the `updatedAt` they were read at: they say nothing of a later one"""

    updated: dt.datetime
    waits: tuple[ItemRef, ...]


@dataclass(frozen=True, slots=True)
class Listed:
    """One open issue or pull request as the list read gives it"""

    number: int
    kind: Kind  # S-153-2
    title: str
    updated: dt.datetime
    labels: Labels
    blockers: tuple[Blocker, ...] = ()
    head: str | None = None  # S-158-27: a pull request's headRefOid; None for an issue
    rollup: Rollup | None = None  # S-158-27: its head's check rollup state; None without checks
    branch: str | None = None  # S-161-4: a pull request's headRefName; None for an issue
    fork: bool = False  # S-161-4: its head branch is in another repo (isCrossRepository)
    opened: dt.datetime | None = None  # #3992: a pull request's createdAt; None for an issue
    conflicts: bool | None = None  # #3992: with its base; None while GitHub works it out, and for an issue
    author: Author | None = None  # #4016: who opened it; None for one shipmill filed since the list was read

    @property
    def asked(self) -> bool:
        """It carries the needs-decision label: it waits on the maintainer's answer"""
        return DECISION_LABEL in self.labels

    @property
    def waits_on(self) -> tuple[Blocker, ...]:
        """S-123-2: its blockers not closed"""
        return tuple(b for b in self.blockers if not b.closed)

    @property
    def recorded(self) -> bool:
        """A blocker of it comes from its own marks, which a comment or its body may move"""
        return any(b.source is Source.LINE for b in self.blockers)

    def freed(self, since: dt.datetime) -> bool:
        """S-123-4, S-126-12: a blocker of it, a relation's or a line's, closed at or after since"""
        return any(b.closed and b.closed_at is not None and b.closed_at >= since for b in self.blockers)


@dataclass(frozen=True, slots=True)
class Listing:
    """The open items by number, and the repository's default branch head with its check rollup
    as the same query read it (S-159-13; None when the answer held none)"""

    items: Mapping[int, Listed]
    default: BaseHead | None = None


@dataclass(frozen=True, slots=True)
class ListingRead:
    """A list read made through the item cache (spec 166, S-4): the listing this read gave, never one another
    process kept, and why the cache kept nothing of it, None when the keep ran"""

    listing: Listing
    unkept: str | None
