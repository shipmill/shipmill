"""What a move on a plan, a project or an opportunity asks of GitHub beside the item's own thread and
labels: the repo's labels, a body's last edit, and the open steps of people under an issue"""

import datetime as dt
from typing import Protocol

from shipmill.domain.items.hub import Hub
from shipmill.domain.reference import ItemRef


class MoveReads(Hub, Protocol):
    def ensure_label(self, name: str) -> None:
        """Make the label with its registry look, one that is there by then counting as made"""
        ...

    def has_label(self, name: str) -> bool:
        """Whether the repo has the label, in any case"""
        ...

    def edited(self, ref: ItemRef) -> dt.datetime | None:
        """When the issue's body was last edited; None for never"""
        ...

    def person_items(self, ref: ItemRef) -> tuple[ItemRef, ...]:
        """The issue's open sub-issues that are a person's step (`role:<name>` or `human`)"""
        ...
