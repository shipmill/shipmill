"""What an operation reaches GitHub through (O-4): one small protocol per thing GitHub can do, each
over the base `Hub`. An operation names the ones it needs by joining them in a protocol of its own,
and no family declares a call that stands here. A call on something else than an item's text and
labels, such as opening a pull request, stands in a module of its own beside this one.

Each write returns the `Change` it made. One that went through, or may have, and has no answer to
read raises `Unsettled`"""

from collections.abc import Sequence
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Commented, CommentEdited, Created, ItemClosed, Labelled
from shipmill.domain.items.item import Closed
from shipmill.domain.items.thread import Thread
from shipmill.domain.reference import ItemRef


class Unsettled(ShipmillError):
    """A write on `ref`, None for one that makes an item, whose answer can't be read: it landed, or
    with `landed` False it may have. It is never safe to read as a write that wasn't made"""

    def __init__(self, ref: ItemRef | None, message: str, *, landed: bool) -> None:
        look = "the repo's newest items" if ref is None else "the item"
        super().__init__(message, f"read {look} before running it again")
        self.ref = ref
        self.landed = landed


class Hub(Protocol):
    """What every write's hub declares: the repo it writes to"""

    @property
    def repo(self) -> str:
        """The repo the hub writes to, owner/name"""
        ...


class Threads(Hub, Protocol):
    def thread(self, number: int) -> Thread:
        """The issue or pull request with every comment, read as the identity that writes"""
        ...


class Texts(Hub, Protocol):
    def vet(self, body: str) -> None:
        """Refuse a text no write would send: one over GitHub's size, or one the leak check stops. An
        operation asks before its first write, on a dry run too"""
        ...


class Comments(Texts, Protocol):
    """A body is given without the agent marker, which the writer adds, and is vetted if it wasn't"""

    def comment(self, ref: ItemRef, body: str) -> Commented: ...

    def edit_comment(self, ref: ItemRef, comment: int, body: str) -> CommentEdited: ...


class ItemLabels(Hub, Protocol):
    def add_label(self, thread: Thread, label: str) -> Labelled: ...

    def remove_label(self, thread: Thread, label: str) -> Labelled: ...


class Issues(Texts, Protocol):
    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> Created: ...

    def close_issue(self, ref: ItemRef, reason: Closed) -> ItemClosed: ...
