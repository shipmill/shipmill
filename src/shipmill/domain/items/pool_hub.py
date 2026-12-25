"""What the pool commands ask of GitHub (spec 145): the reads of the open items and of the record, and
the writes of the record and of a take"""

from collections.abc import Mapping, Sequence
from typing import Protocol

from shipmill.domain.items.change import ItemClosed
from shipmill.domain.items.hub import Comments, Issues, ItemLabels, Threads
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import WorkReads
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.pool_item import Pool, PoolItem
from shipmill.domain.items.pool_record import PoolRecord
from shipmill.domain.items.relations import RelationHub
from shipmill.domain.reference import ItemRef


class PoolReads(Protocol):
    """The repos a command reads, the home first, each read counted"""

    def record(self) -> PoolRecord: ...

    def listings(self, record: PoolRecord) -> Mapping[str, Listing]:
        """The list read of each repo, by its name, the home's first"""
        ...

    def pool(self, record: PoolRecord) -> Pool:
        """The full read of every repo, the record issue left out"""
        ...

    def self_found(self, items: Sequence[PoolItem], bot: str) -> Mapping[ItemRef, ItemFacts]:
        """The facts the self-found rule reads of each of the home's items"""
        ...

    def work(self) -> WorkReads: ...

    @property
    def points(self) -> int:
        """The GraphQL points the reads cost"""
        ...

    @property
    def calls(self) -> int: ...


class PoolHub(Threads, Comments, Issues, ItemLabels, RelationHub, Protocol):
    """The writes, and who made one that is there. `rest_calls` counts the calls of the record's"""

    @property
    def rest_calls(self) -> int: ...

    def has_label(self, name: str) -> bool: ...

    def ensure_label(self, name: str) -> None: ...

    def closed(self, ref: ItemRef) -> ItemClosed | None:
        """The issue's close, with who closed it and why; None while it is open"""
        ...

    def linked_by(self, item: ItemRef, blocker: ItemRef) -> str | None:
        """The login that last made item wait on blocker by the relation; None when nobody is named"""
        ...
