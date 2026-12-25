"""An item with every text on it and the times a reading binds to, as `readings` reads it"""

from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items import readings
from shipmill.domain.items.hub import Hub
from shipmill.domain.items.item import TextFacts
from shipmill.domain.items.state import Handed, handed
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class ItemTexts:
    """An issue's or a pull request's body, then its comments, oldest first. `assignees` is empty
    for a pull request. `app` is the App's bot login; where no App is set, `person` is the login
    shipmill writes as (D-16)"""

    ref: ItemRef
    texts: tuple[readings.Text, ...]
    assignees: tuple[str, ...] = ()
    app: str | None = None
    person: str | None = None

    @property
    def facts(self) -> tuple[TextFacts, ...]:
        return readings.facts(self.texts, self.ref.repo, self.app, self.person)

    @property
    def handed(self) -> Handed | None:
        return handed(self.facts, self.assignees)


class TextReads(Hub, Protocol):
    def texts(self, number: int) -> ItemTexts:
        """The item with every comment, as the identity that writes reads it"""
        ...
