"""What `spec open` and `spec adopt` reach GitHub through, beside the item hubs of `domain.items.hub`"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items.change import Rewritten
from shipmill.domain.items.hub import Comments, Threads
from shipmill.domain.items.pull_hub import PullWrites
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class SpecPull:
    """A pull request as `spec adopt` reads it: its author's login, its body, whether it is open, its head
    commit, and the branch it merges into"""

    author: str
    body: str
    open: bool
    head: str
    base: str


class SpecWrites(Threads, Comments, PullWrites, Protocol):
    def leaks(self, texts: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
        """Each leak in the texts, given as (field, text), as its field and its kind"""
        ...

    def push_leaks(self, refspec: str) -> tuple[tuple[str, str], ...]:
        """Each leak in the commits a push of refspec to origin would send, as `leaks` gives them"""
        ...


class SpecPulls(Threads, Protocol):
    def bot(self) -> str | None:
        """The App's bot login, which writes here; None where no App does"""
        ...

    def pull(self, number: int) -> SpecPull: ...

    def rewrite_pull(self, ref: ItemRef, body: str) -> Rewritten:
        """Set the pull request's body"""
        ...
