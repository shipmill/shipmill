"""What an operation opens a pull request through, beside the item hubs of `domain.items.hub`"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items.change import Created, Labelled
from shipmill.domain.items.hub import Hub
from shipmill.domain.items.label import Labels
from shipmill.domain.marks.agent_marker import decided_by, unmarked
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True, kw_only=True)
class PullDraft:
    """A pull request to open: its body without the agent marker, which the writer adds, and its head,
    a branch of the repo or `owner:branch` of a fork"""

    title: str
    body: str
    head: str
    base: str
    labels: tuple[str, ...] = ()
    draft: bool = False


@dataclass(frozen=True, slots=True)
class HeadPull:
    """The open pull request of a head and a base, as GitHub has it"""

    ref: ItemRef
    url: str
    title: str
    body: str
    labels: Labels

    def says(self, draft: PullDraft) -> bool:
        """Whether an earlier run opened it from this draft: the same title and text, less what the
        writer adds, the marker, the call pair and the line naming who decided it"""
        held, text = _text(self.body), _text(draft.body)
        rest = held.removeprefix(text).strip()
        added = not rest or rest == decided_by(rest.partition("`@")[2].partition("`")[0])
        return self.title.strip() == draft.title.strip() and held.startswith(text) and added


def _text(body: str) -> str:
    return "\n".join(unmarked(body).splitlines()).strip()


class PullWrites(Hub, Protocol):
    def open_pull_of(self, head: str, base: str) -> HeadPull | None:
        """The open pull request that merges head into base; None when there is none"""
        ...

    def vet_pull(self, draft: PullDraft) -> None:
        """Refuse a title or a body no write would send: one too long, or one the leak check stops"""
        ...

    def create_pull(self, draft: PullDraft) -> Created: ...

    def label_pull(self, ref: ItemRef, labels: Sequence[str]) -> Labelled: ...
