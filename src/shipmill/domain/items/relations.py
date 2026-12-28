"""What an operation that links items reaches GitHub through: an item with what records its waits,
the native relations (blocked by, sub-issue), and the cycle a link would close"""

from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Commented, Linked, Rewritten, Unlinked
from shipmill.domain.items.hub import Issues, Texts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.link import LinkKind
from shipmill.domain.reference import ItemRef


class RelationFailed(ShipmillError):
    """The forge refused to read or write a native relation; its first error line. `unread` holds the
    items the writing token may not read, where that is why"""

    def __init__(self, message: str, unread: tuple[ItemRef, ...] = ()) -> None:
        super().__init__(message)
        self.unread = unread


class ItemUnread(ShipmillError):
    """The token that reads an item sees none there, or may not read it"""


@dataclass(frozen=True, slots=True)
class OwnWait:
    """A comment of shipmill's own that a `waits-on` pair opens. One that doesn't hold is a turn"""

    item: ItemRef
    comment: int
    holds: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Linkable:
    """An issue or a pull request as a link reads it. `ref` is spelled as GitHub spells it, `node` its
    GraphQL id. `own` says its body is shipmill's own, `pair` the items that body's `item depends=` pair
    names, and `plan` that it is a goal's plan. `depends` is what it waits on beyond its relations, and
    `waits` shipmill's own waits-on comments, oldest first. `newest` is the body of its last comment"""

    ref: ItemRef
    node: str
    kind: Kind
    open: bool
    private: bool
    body: str
    own: bool = False
    plan: bool = False
    pair: tuple[ItemRef, ...] = ()
    depends: tuple[ItemRef, ...] = ()
    waits: tuple[OwnWait, ...] = ()
    newest: str | None = None

    @property
    def wait(self) -> ItemRef | None:
        """The item a pull request's newest pair holds it on"""
        return self.waits[-1].item if self.waits and self.waits[-1].holds else None


class RelationHub(Texts, Protocol):
    """The relations of any repo the caller's tokens reach, and the records that stand in for one.
    `kind` is `WAITS_ON`, by which one waits on the other, or `CHILD`, by which the other is one's
    sub-issue. A relation the forge refuses raises `RelationFailed`"""

    def item(self, ref: ItemRef, *, as_writer: bool = False) -> Linkable:
        """The item and its whole thread, read with the token that writes where as_writer says so;
        `ItemUnread` when the token that reads it sees none"""
        ...

    def related(self, one: Linkable, other: Linkable, kind: LinkKind) -> bool: ...

    def loop(self, one: Linkable, other: Linkable) -> tuple[ItemRef, ...] | None:
        """The cycle that linking one to other closes, from one back to one; None when it closes none"""
        ...

    def relate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Linked: ...

    def unrelate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Unlinked: ...

    def comment(self, ref: ItemRef, body: str) -> Commented: ...

    def rewrite(self, ref: ItemRef, body: str) -> Rewritten:
        """Set an issue's body"""
        ...

    def delete_comment(self, ref: ItemRef, comment: int) -> Rewritten: ...


class CheckHub(RelationHub, Issues, Protocol):
    """The relations, and the check issues filed beside them"""

    def viewer(self) -> str: ...

    def unlinked(self, title: str, body: str) -> ItemRef | None:
        """The open issue the writing login filed with this title and body that has no parent, looked for
        among its newest; None when there is none"""
        ...
