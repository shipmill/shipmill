"""A plain text write a session asks GitHub for: a comment, a new item, an edit, a close, a reopen or
a review, as `shipmill gh` was given it (spec 171 section 3), however it was spelled"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Created
from shipmill.domain.items.item import Closed
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName
from shipmill.domain.reference import ItemRef


class Act(StrEnum):
    COMMENT = "comment"
    CREATE = "create"
    EDIT = "edit"
    CLOSE = "close"
    REOPEN = "reopen"
    REVIEW = "review"
    OTHER = "other"  # any other call that sends a body, which is checked and never marked


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelMove:
    """The labels a write adds and removes. `whole`: the added are all the item keeps. `alone`: the
    write does nothing else. `unread`: the names stand in a file the call sends"""

    adds: tuple[LabelName, ...] = ()
    removes: tuple[LabelName, ...] = ()
    whole: bool = False
    alone: bool = False
    unread: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class TextWrite:
    """One write. `what` names the call in a refusal, and `targets` are the items as it names them.
    `on` holds those with a number and a repo, so it is shorter when one is a branch. `body` is the
    text given, None for none, and `record` the REST path of the text an edit replaces. `closes` is how
    the write closes its item, None when it doesn't. `decided` is the record that decided a new issue"""

    what: str
    act: Act
    kind: Kind
    repo: str | None
    targets: tuple[str, ...] = ()
    on: tuple[ItemRef, ...] = ()
    body: str | None = None
    record: str | None = None
    title: str = ""
    labels: LabelMove | None = None
    closes: Closed | None = None
    decided: int | None = None

    @property
    def edits_comment(self) -> bool:
        return self.record is not None and "/issues/comments/" in self.record.lower()

    @property
    def opens_pull(self) -> bool:
        return self.act is Act.CREATE and self.kind is Kind.PULL

    @property
    def operated(self) -> bool:
        """Whether one operation runs it whole: a review goes on by gh"""
        return self.act not in (Act.REVIEW, Act.OTHER)

    def one(self, reads: str) -> ItemRef:
        """The one item it names; refused, naming what is read of it first, when it names another count,
        a branch, or a number with no repo to place it in"""
        if len(self.on) == 1 and len(self.targets) == 1:
            return self.on[0]
        noun = "issue" if self.kind is Kind.ISSUE else "pull request"
        if len(self.targets) == 1 and self.targets[0].removeprefix("#").isdigit():
            raise ShipmillError(
                f"{self.what} is refused: shipmill gh reads {reads} first, and can't tell its repo here; name it "
                "with -R owner/name, or owner/name in the endpoint"
            )
        named = "names none" if not self.targets else f"names {' '.join(self.targets)}"
        raise ShipmillError(
            f"{self.what} {named}: shipmill gh reads {reads} first, and needs one {noun} by its number or URL; edit "
            "each on its own"
        )


@dataclass(frozen=True, slots=True)
class TextRecord:
    """The text an edit replaces, as read before it, the kind of item whose own body it is, None for a
    comment's, and the item it stands on, None where GitHub's answer names none"""

    body: str
    kind: Kind | None
    on: ItemRef | None


@dataclass(frozen=True, slots=True)
class Went:
    """gh's exit code for a write it was given, and the issue it filed when it printed one's URL"""

    code: int
    made: Created | None = None
