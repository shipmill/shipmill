"""What an operation reads and writes of a pull request's reviews on GitHub, beside `hub.py`"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.grammar import SESSION_TRAILER
from shipmill.domain.items.change import Reviewed
from shipmill.domain.items.hub import Texts
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class PushedCommit:
    """A commit of a pull request: its SHA and its whole message"""

    sha: str
    message: str

    def sessions(self) -> frozenset[str]:
        """The sessions its message names on a `Shipmill-Session: <id>` line of its own, in lower case"""
        found = (SESSION_TRAILER.fullmatch(line.strip()) for line in self.message.splitlines())
        return frozenset(match[1].lower() for match in found if match)


@dataclass(frozen=True, slots=True)
class PullReview:
    """A review as GitHub lists it: its author's login, the commit it is on, its text and its URL"""

    login: str
    commit: str
    body: str
    url: str


class Reviews(Texts, Protocol):
    def bot(self) -> str | None:
        """The App's bot login, which writes here; None where no App does"""
        ...

    def head(self, number: int) -> str:
        """The pull request's current head, its full SHA"""
        ...

    def commits(self, number: int) -> Sequence[PushedCommit]: ...

    def reviews(self, number: int) -> Sequence[PullReview]:
        """Every review of the pull request, the oldest first"""
        ...

    def review(self, ref: ItemRef, head: str, body: str) -> Reviewed:
        """A review of the head that neither approves nor asks for changes"""
        ...
