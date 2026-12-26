"""Spec 166 section 4: what a write of shipmill's own names, so the item cache follows it (spec
158 section 11, D-217), lifted from `model.py`, which imports each back.
"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN, moment
from shipmill.domain.items.item import PULL_CLOSES, Closed, CloseEvent, ItemFacts, Remark, TextFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.link import LinkKind
from shipmill.domain.marks.codec import READ_KIND, CommentRef, Malformed, Marker
from shipmill.domain.reference import ItemRef

# -- spec 158 section 11 (D-217): what a write of shipmill's own names, so the cache follows it --

# a comment's wait record: a pull request's wait (pull_depends), an issue's only while it carries text-wait
_WAITS_ON_KIND = "waits-on"


def _url(value: object, what: str) -> None:
    if not isinstance(value, str) or not value.startswith("https://"):
        raise ShipmillError(f"{what} is GitHub's https URL, got {value!r}")


def _ref(value: object, what: str) -> None:
    if not isinstance(value, ItemRef):
        raise ShipmillError(f"{what} is an ItemRef, got {value!r}")


@dataclass(frozen=True, slots=True)
class Commented:
    """S-158-32: a comment the write posted, from the text it sent and GitHub's answer to it: the
    comment's databaseId, its author as the answer gives them, the text, when it was created, and
    its URL"""

    ref: ItemRef
    id: int
    author: Author
    body: str
    at: dt.datetime
    url: str

    def __post_init__(self) -> None:
        _ref(self.ref, "a comment's item")
        if type(self.id) is not int or self.id < 1:
            raise ShipmillError(f"a comment's id is a whole number from 1, got {self.id!r}")
        if not isinstance(self.author, Author) or not isinstance(self.body, str):
            raise ShipmillError(f"a comment is a text by an Author, got {self.author!r}")
        moment(self.at, "a comment's time")
        _url(self.url, "a comment's URL")


@dataclass(frozen=True, slots=True)
class CommentEdited:
    """S-158-32: a comment the write rewrote, by its id: the new text, when GitHub says it was
    edited, and its URL"""

    ref: ItemRef
    id: int
    body: str
    edited: dt.datetime
    url: str

    def __post_init__(self) -> None:
        _ref(self.ref, "an edited comment's item")
        if type(self.id) is not int or self.id < 1:
            raise ShipmillError(f"a comment's id is a whole number from 1, got {self.id!r}")
        if not isinstance(self.body, str):
            raise ShipmillError(f"an edited comment's text is text, got {self.body!r}")
        moment(self.edited, "a comment's edited time")
        _url(self.url, "a comment's URL")


@dataclass(frozen=True, slots=True)
class Labelled:
    """S-158-32: labels the write added and removed, and the item's labels as GitHub's answer
    lists them; None where the write's answer gave none, its labels then the row's plus the added
    less the removed"""

    ref: ItemRef
    added: tuple[LabelName, ...] = ()
    removed: tuple[LabelName, ...] = ()
    labels: Labels | None = None

    def __post_init__(self) -> None:
        _ref(self.ref, "a labelled item")
        for what, names in (("added", self.added), ("removed", self.removed)):
            if not isinstance(names, tuple) or not all(isinstance(n, LabelName) for n in names):
                raise ShipmillError(f"the labels {what} are LabelNames, got {names!r}")
        if set(self.added) & set(self.removed):
            raise ShipmillError(f"{self.ref}: a label is added or removed, not both")
        if self.labels is not None and not isinstance(self.labels, Labels):
            raise ShipmillError(f"{self.ref}: GitHub's labels are Labels, got {self.labels!r}")

    def on(self, labels: Labels) -> Labels:
        """The item's labels once the write moved them from labels: GitHub's answer's, else these"""
        if self.labels is not None:
            return self.labels
        kept = [label for label in labels if label not in self.removed]
        return Labels((*kept, *(label for label in self.added if label not in kept)))


@dataclass(frozen=True, slots=True)
class ItemClosed:
    """S-158-32: a close the write made, from GitHub's answer to it: when it closed and who
    closed it (each None where the write's answer gave none, as `gh issue close` gives none), and
    how (`model.Closed`, which names how a closed item closed; None where the answer gave none). A
    close with no time or no closer applies to no row and drops the kept listing (S-158-35)"""

    ref: ItemRef
    at: dt.datetime | None
    actor: str | None
    reason: Closed | None = None

    def __post_init__(self) -> None:
        _ref(self.ref, "a closed item")
        if self.at is not None:
            moment(self.at, "a close's time")
        if self.actor is not None and (not isinstance(self.actor, str) or LOGIN.fullmatch(self.actor) is None):
            raise ShipmillError(f"{self.actor!r} is no GitHub login")
        if self.reason is not None and not isinstance(self.reason, Closed):
            raise ShipmillError(f"how {self.ref} closed is a Closed, got {self.reason!r}")


@dataclass(frozen=True, slots=True)
class Reopened:
    """S-158-34: an item the write reopened; its row and its repo's kept listing are dropped"""

    ref: ItemRef

    def __post_init__(self) -> None:
        _ref(self.ref, "a reopened item")


@dataclass(frozen=True, slots=True)
class Rewritten:
    """An item whose body the write rewrote, or whose comment it deleted; its row is dropped and read
    again"""

    ref: ItemRef

    def __post_init__(self) -> None:
        _ref(self.ref, "a rewritten item")


@dataclass(frozen=True, slots=True)
class Created:
    """S-158-32: an item the write filed, from the text it sent and GitHub's answer: its kind,
    title, body, labels, assignees, author, when it was created and updated, and its URL; a fact
    the answer lacked is None, and its item then gets no row"""

    ref: ItemRef
    kind: Kind
    title: str
    url: str
    body: str | None = None
    labels: Labels = Labels()
    author: Author | None = None
    at: dt.datetime | None = None
    updated: dt.datetime | None = None
    assignees: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _ref(self.ref, "a created item")
        if not isinstance(self.kind, Kind) or not isinstance(self.title, str):
            raise ShipmillError(f"{self.ref}: a created item has a kind and a title")
        _url(self.url, f"{self.ref}'s URL")
        if self.body is not None and not isinstance(self.body, str):
            raise ShipmillError(f"{self.ref}'s body is text, got {self.body!r}")
        if not isinstance(self.labels, Labels):
            raise ShipmillError(f"{self.ref}'s labels are Labels, got {self.labels!r}")
        if self.author is not None and not isinstance(self.author, Author):
            raise ShipmillError(f"{self.ref}'s author is an Author, got {self.author!r}")
        for what, at in (("created", self.at), ("updated", self.updated)):
            if at is not None:
                moment(at, f"when {self.ref} was {what}")
        if not isinstance(self.assignees, tuple) or not all(
            isinstance(a, str) and LOGIN.fullmatch(a) is not None for a in self.assignees
        ):
            raise ShipmillError(f"{self.ref}: its assignees are GitHub logins, got {self.assignees!r}")


def _link(ref: object, other: object, kind: object) -> None:
    _ref(ref, "a linked item")
    _ref(other, "a linked item")
    if ref == other:
        raise ShipmillError(f"{ref} is linked to another item, not to itself")
    if not isinstance(kind, LinkKind) or kind is LinkKind.CLOSES:
        raise ShipmillError(f"a write links by waits_on, child or parent, got {kind!r}")


@dataclass(frozen=True, slots=True)
class Linked:
    """S-158-32: a relation the write made: `ref` waits on `other` (`LinkKind.WAITS_ON`, a
    blocked-by relation), or has it as its sub-issue (`CHILD`) or its parent (`PARENT`)"""

    ref: ItemRef
    other: ItemRef
    kind: LinkKind = LinkKind.WAITS_ON

    def __post_init__(self) -> None:
        _link(self.ref, self.other, self.kind)


@dataclass(frozen=True, slots=True)
class Unlinked:
    """S-158-32: a relation the write removed, as `Linked` names one"""

    ref: ItemRef
    other: ItemRef
    kind: LinkKind = LinkKind.WAITS_ON

    def __post_init__(self) -> None:
        _link(self.ref, self.other, self.kind)


@dataclass(frozen=True, slots=True)
class Reviewed:
    """A review the write posted on a pull request, and its URL. No fact of the item's row is a review,
    so the row stays"""

    ref: ItemRef
    url: str

    def __post_init__(self) -> None:
        _ref(self.ref, "a reviewed item")
        _url(self.url, "a review's URL")


# S-158-32: one typed value per kind of write a change names (spec 158 section 11's table)
type Change = (
    Commented | CommentEdited | Labelled | ItemClosed | Reopened | Rewritten | Created | Linked | Unlinked | Reviewed
)
CHANGES: tuple[type, ...] = (
    Commented,
    CommentEdited,
    Labelled,
    ItemClosed,
    Reopened,
    Rewritten,
    Created,
    Linked,
    Unlinked,
    Reviewed,
)

# What a read extracts from a text of an item (`item_facts.text_marks` with the reader's
# --bot-login, `store.codec.EXTRACTION`): whether it is shipmill's own, its markers, its malformed
# lines and the asks its question names, from its item, its text, its author and when it was written
type Extracted = tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]]
type Extract = Callable[[ItemRef, str, Author, dt.datetime], Extracted]


def changed(change: Change) -> tuple[ItemRef, ...]:
    """The items whose rows a change moves: a link's two, any other change's one"""
    if isinstance(change, (Linked, Unlinked)):
        return (change.ref, change.other)
    return (change.ref,)


def github_time(at: dt.datetime) -> str:
    """A time as GitHub spells it in a read, `2026-12-20T13:34:09Z`"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _waits_record(facts: ItemFacts, marks: Sequence[Marker], text_wait: LabelName) -> bool:
    """Whether a comment's markers record what a full read takes the item's waits_on from: a
    reading of its body, whose `depends=` the read binds (body_depends), and a waits-on pair on a
    pull request (pull_depends) or on an issue carrying text-wait (item_depends)"""
    if any(m.kind == READ_KIND and m.values.get("of") == CommentRef(None) for m in marks):
        return True
    waits = facts.kind is Kind.PULL or text_wait in facts.labels
    return waits and any(m.kind == _WAITS_ON_KIND for m in marks)


def apply_change(facts: ItemFacts, change: Change, extract: Extract, text_wait: LabelName) -> ItemFacts | None:
    """S-158-32: an item's facts once one write of shipmill's own moved them, a pure function of
    the facts, the change and what a read extracts from a text; None where the change can't be
    applied to them, so the row is dropped and read again (S-158-34): a comment edit of a comment
    the facts don't hold, a comment they hold already or one older than their newest (a read
    after the write, or a later write's settle, came first), a close with no time, a reopen, a
    create (its item has no facts yet), a change of a wait's records (a reading of the body, a
    pull request's waits-on comment, an issue's while it carries text-wait, or the text-wait
    label, which moves what records the wait), and a relation the facts can't take"""
    if facts.ref not in changed(change):
        raise ShipmillError(f"a change of {change.ref} applies to its own item's facts, not {facts.ref}'s")
    if isinstance(change, Commented):
        if any(c.id == change.id or c.at > change.at for c in facts.comments):
            return None  # a read after the write holds it already, or a later write's settle ran first
        own, marks, malformed, asks = extract(change.ref, change.body, change.author, change.at)
        if _waits_record(facts, marks, text_wait):
            return None
        remark = Remark(change.author, change.at, own, change.id, None, marks, malformed, asks)
        return _replaced(facts, comments=(*facts.comments, remark))
    if isinstance(change, CommentEdited):
        at = next((i for i, c in enumerate(facts.comments) if c.id == change.id), None)
        if at is None:
            return None
        old = facts.comments[at]
        own, marks, malformed, asks = extract(change.ref, change.body, old.author, old.at)
        if _waits_record(facts, marks, text_wait) or _waits_record(facts, old.marks, text_wait):
            return None
        remark = Remark(old.author, old.at, own, old.id, change.edited, marks, malformed, asks)
        return _replaced(facts, comments=(*facts.comments[:at], remark, *facts.comments[at + 1 :]))
    if isinstance(change, Labelled):
        if text_wait in Labels((*change.added, *change.removed)):
            return None
        return _replaced(facts, labels=change.on(facts.labels))
    if isinstance(change, ItemClosed):
        if change.at is None or change.actor is None or not facts.open:
            return None
        if change.reason is not None and (change.reason in PULL_CLOSES) != (facts.kind is Kind.PULL):
            return None
        close = CloseEvent(change.at, change.actor)
        return _replaced(facts, open=False, closed_at=github_time(change.at), close=close, closed_as=change.reason)
    if isinstance(change, (Reopened, Rewritten, Created)):
        return None
    if isinstance(change, Reviewed):
        return facts
    return _relation(facts, change, text_wait)


def _relation(facts: ItemFacts, change: Linked | Unlinked, text_wait: LabelName) -> ItemFacts | None:
    """A link's or an unlink's facts on either of its items (`apply_change`)"""
    linked = isinstance(change, Linked)
    if change.kind is LinkKind.WAITS_ON:
        if facts.ref == change.other:
            return facts  # a blocked-by relation is a fact of the waiting item alone
        if facts.kind is not Kind.ISSUE or text_wait in facts.labels:
            return None  # a pull request's wait is a comment, and text-wait moves what records a wait
        recorded = facts.body is not None and any(
            change.other in _refs_of(m.values.get("depends")) for m in facts.body.marks
        )
        if not linked and recorded:
            return None  # unlink takes the item off its body's depends pair too
        lines = tuple(r for r in facts.waits_on if r not in facts.blocked_by)
        if linked:
            blocked = tuple(dict.fromkeys((*facts.blocked_by, change.other)))
        else:
            blocked = tuple(r for r in facts.blocked_by if r != change.other)
        return _replaced(facts, blocked_by=blocked, waits_on=tuple(dict.fromkeys((*blocked, *lines))))
    parent, child = (change.ref, change.other) if change.kind is LinkKind.CHILD else (change.other, change.ref)
    if facts.ref == parent:
        if facts.kind is not Kind.ISSUE:
            return None
        has = child in facts.children
        if linked == has:
            return facts
        children = (*facts.children, child) if linked else tuple(r for r in facts.children if r != child)
        count = None if facts.child_count is None else facts.child_count + (1 if linked else -1)
        return _replaced(facts, children=children, child_count=count)
    if linked:
        return (
            facts if facts.parent == parent else (None if facts.parent is not None else _replaced(facts, parent=parent))
        )
    return _replaced(facts, parent=None) if facts.parent == parent else facts


def _refs_of(value: object) -> tuple[ItemRef, ...]:
    """The refs a marker key's value names: one, several, or none"""
    if isinstance(value, ItemRef):
        return (value,)
    if isinstance(value, tuple):
        return tuple(v for v in value if isinstance(v, ItemRef))
    return ()


def created_facts(change: Created, extract: Extract) -> ItemFacts | None:
    """S-158-32: the facts a full read extracts of an issue right after the write filed it, from
    the change alone: none where GitHub's answer lacked one of them (its body, author or times),
    for a pull request, and for a body that records a wait (`depends`), which a read follows"""
    if change.kind is not Kind.ISSUE or change.body is None or change.author is None or change.at is None:
        return None
    if change.updated is None:
        return None
    own, marks, malformed, _ = extract(change.ref, change.body, change.author, change.at)
    if any("depends" in m.values for m in marks):
        return None
    body = TextFacts(CommentRef(None), change.author, change.at, None, own, marks, malformed)
    return ItemFacts(
        change.ref,
        Kind.ISSUE,
        title=change.title,
        updated_at=github_time(change.updated),
        labels=change.labels,
        author=change.author,
        assignees=change.assignees,
        child_count=0,
        body=body,
    )


def _replaced(facts: ItemFacts, **moved: object) -> ItemFacts:
    """facts with the fields moved, checked again as a new ItemFacts"""
    return dataclasses.replace(facts, **moved)  # type: ignore[arg-type]
