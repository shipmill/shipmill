"""What a claim is read and written through: git commits and refs, and nothing of an item, so a claim
notifies nobody"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError


class RefNotMoved(ShipmillError):
    """GitHub moved or deleted no ref, or gave no answer. Its refusal has no type, so the caller reads the
    ref back to tell which"""


@dataclass(frozen=True, slots=True)
class RefTip:
    """A ref by its full name and the commit it points to"""

    ref: str
    sha: str


class ClaimsHub(Protocol):
    def matching_refs(self, prefix: str) -> list[RefTip]: ...

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        """Each commit's message; an object that is no commit is left out"""
        ...

    def create_commit(self, message: str, parents: Sequence[str]) -> str: ...

    def create_ref(self, ref: str, sha: str) -> bool:
        """False when the ref exists; `RefNotMoved` when it may have been created"""
        ...

    def update_ref(self, ref: str, before: str, after: str) -> None:
        """Moves the ref only while it points to before; `RefNotMoved` otherwise"""
        ...

    def ref_tip(self, ref: str) -> str | None:
        """Where the ref points now, read as the writer; None when there is no such ref"""
        ...

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        """Deletes every ref while each is at its tip, or none; `RefNotMoved` otherwise"""
        ...
