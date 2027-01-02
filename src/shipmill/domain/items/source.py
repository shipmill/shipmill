"""Spec 166 section 4: the read path of items' facts (spec 158's `ItemSource`), lifted from
`model.py`, which imports each back. `ops` reads an item's facts through it (D-220).
"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import moment
from shipmill.domain.items.change import Change
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class Known:
    """S-158-5: what the read path answers for one item: its facts and when they were read from
    GitHub, in UTC; and, #4040, when shipmill's own write last changed them since (`apply`, which
    keeps `read_at`), None for facts as GitHub gave them"""

    facts: ItemFacts
    read_at: dt.datetime
    written_at: dt.datetime | None = None

    def __post_init__(self) -> None:
        moment(self.read_at, f"{self.facts.ref}'s read_at")
        if self.written_at is not None:
            moment(self.written_at, f"{self.facts.ref}'s written_at")

    @property
    def changed_at(self) -> dt.datetime:
        """#4040: when the facts last changed, by a read or by shipmill's own write, whichever came later"""
        return self.read_at if self.written_at is None else max(self.read_at, self.written_at)


@dataclass(frozen=True, slots=True)
class Unread:
    """S-158-17: an item the read path couldn't read from GitHub, and why, in one line"""

    ref: ItemRef
    why: str

    def __post_init__(self) -> None:
        if not self.why or "\n" in self.why:
            raise ShipmillError(f"{self.ref}: why a read failed is one line")


# D-211, S-161-32: a read's age bound that takes what the cache keeps as it is, at any age: a row it
# has answers, a repo is never list-read for staleness, and only what it doesn't have is read
AS_IS = dt.timedelta.max


class ItemSource(Protocol):
    """S-158-5, S-158-24: the one way a package module asks for items' facts. `store.cache.Cache`
    implements it over SQLite; tests hand a fake. A reader takes an `ItemSource` and never imports
    `store.cache` or `sqlite3`"""

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        """Each ref's facts no older than max_age: a repo whose `listed_at` is older than list_age,
        which defaults to max_age (S-161-15), is list-read first (spec 158, section 2), a row read
        longer than max_age ago is missing, and a missing one is read from GitHub and written;
        max_age 0 reads every ref again. D-211: list_age `AS_IS` lists no repo, and max_age
        `AS_IS` serves a row of any age. An item GitHub couldn't give is `Unread`"""
        ...

    def listed_at(self, repo: str) -> dt.datetime | None:
        """The start, less the cursor's overlap, of that repo's last list read; None for none"""
        ...

    def forget(self, refs: Iterable[ItemRef]) -> None:
        """Drop the rows of these items, leaving a tombstone each, so the next read reads them"""
        ...


class ItemWrites(ItemSource, Protocol):
    """Spec 158 section 11: an `ItemSource` that follows shipmill's own writes, the one
    `operations.settle` takes; a reader that only reads (a triage read's facts) is no such source"""

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        """Spec 158 section 11 (S-158-32, S-158-35): follow shipmill's own writes, in one
        transaction: each item's row whose every change applies becomes `apply_change` over its
        facts, keeping its `read_at` and `updated_at` and leaving a tombstone; any other row of an
        item a change names is dropped as `forget` drops it, and the repo's kept listing follows
        the changes or is dropped. The items whose rows it updated or wrote; none for a source
        that can't write"""
        ...
