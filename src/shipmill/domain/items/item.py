"""Spec 166 section 4: an item's facts as GitHub holds them (spec 158), its texts' native facts
(spec 160) and the open item's record (spec 094), lifted from `model.py`, which imports each back.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import ASK_HASH, COMMIT_OID, LOGIN, SHA, STAMP, moment
from shipmill.domain.items.holder import Condition, Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.step import Step
from shipmill.domain.marks.codec import AGENT_KIND, CommentRef, Malformed, Marker
from shipmill.domain.reference import ItemRef

# Spec 158: an item's facts as GitHub holds them, the read path that gives them, and `derive`, which
# turns them, the gate's own state and the clock into readings. Nothing here reads GitHub, git or
# the host: the item cache (`store.cache`, an adapter) implements `ItemSource` over SQLite


def _refs(value: object, what: str) -> None:
    if not isinstance(value, tuple) or not all(isinstance(r, ItemRef) for r in value):
        raise ShipmillError(f"{what} is a tuple of item references, got {value!r}")
    if len(set(value)) != len(value):
        raise ShipmillError(f"{what} names an item twice: {', '.join(map(str, value))}")


# Spec 160 section 6, D-199, D-206: nothing is migrated to the grammar. A text of shipmill's own
# whose agent marker has no visible line right above it, created and last edited before this
# cutoff, was written before spec 160's writers: a legacy text, holding no marker and no malformed
# line. The App-author half of the rule (where the App is set) is each read's own D-62 check,
# which already makes a text by anyone else a person's. The cutoff is the latest of 0.337.0's
# PyPI upload (13:49:11.968Z), #3055's merge (15:18:24Z), which stops an older shipmill in this
# repo, and the newest text of that shape a scan found by the App (15:11:37Z, by 0.336.0, #3054);
# from it on, a text of that shape is MARKER_MALFORMED. None reads every such text as legacy
# (`is_legacy`'s cutoff), as it did until this was set (D-204)
LEGACY_CUTOFF: dt.datetime | None = dt.datetime(2026, 12, 17, 15, 18, 24, tzinfo=dt.UTC)


def is_legacy(
    own: bool,
    marks: Sequence[Marker],
    at: dt.datetime,
    edited: dt.datetime | None,
    cutoff: dt.datetime | None = LEGACY_CUTOFF,
) -> bool:
    """S-160-29, S-160-36 (D-199, D-204): whether a text is a legacy text: shipmill's own, its
    agent marker read as no pair (no `agent` marker among its markers: the line has no visible
    line, or one that isn't its own), and created and last edited before ``cutoff``
    (`LEGACY_CUTOFF`; None, any time)"""
    old = cutoff is None or (edited or at) < cutoff
    return own and not any(m.kind == AGENT_KIND for m in marks) and old


@dataclass(frozen=True, slots=True)
class Remark:
    """S-160-18: one comment of an item as a read gave it, never its text: its native facts (its
    databaseId and lastEditedAt, None where the read didn't give them, its author and its time),
    whether it is shipmill's own (D-62: the agent marker on a line of its own, by the App where
    set), its markers and malformed lines as `marker_text.parse` read them, which only
    shipmill's own comment holds (S-160-6), and a hash of each `Asked for:` line of a
    needs-decision question of shipmill's own by a trusted author (S-171-46; empty on any other text). What a
    marker says is its kind's keys, read by each reader through `model.MARKS`; which comment counts
    stays the reader's rule (D-16)"""

    author: Author
    at: dt.datetime
    agent: bool = False
    id: int | None = None
    edited: dt.datetime | None = None
    marks: tuple[Marker, ...] = ()
    malformed: tuple[Malformed, ...] = ()
    asks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        moment(self.at, "a comment's time")
        if self.id is not None and (type(self.id) is not int or self.id < 1):
            raise ShipmillError(f"a comment's databaseId is a whole number from 1, got {self.id!r}")
        if self.edited is not None:
            moment(self.edited, "a comment's edited time")
        if not isinstance(self.agent, bool):
            raise ShipmillError(f"whether a comment is shipmill's own is true or false, got {self.agent!r}")
        if not isinstance(self.marks, tuple) or not all(isinstance(m, Marker) for m in self.marks):
            raise ShipmillError(f"a comment's marks are Markers, got {self.marks!r}")
        if not isinstance(self.malformed, tuple) or not all(isinstance(m, Malformed) for m in self.malformed):
            raise ShipmillError(f"a comment's malformed lines are Malformed, got {self.malformed!r}")
        if not self.agent and (self.marks or self.malformed):
            raise ShipmillError("a person's comment holds no marker (S-160-6)")
        if not isinstance(self.asks, tuple) or not all(
            isinstance(ask, str) and ASK_HASH.fullmatch(ask) for ask in self.asks
        ):
            raise ShipmillError(f"a question's asks are SHA-256 hashes, got {self.asks!r}")
        if self.asks and not self.agent:
            raise ShipmillError("a person's comment names no ask (S-160-18)")
        if self.legacy:  # D-199: a legacy text holds no marker and no malformed line, for every reader
            object.__setattr__(self, "marks", ())
            object.__setattr__(self, "malformed", ())
            object.__setattr__(self, "asks", ())

    @property
    def legacy(self) -> bool:
        """S-160-29 (D-199): whether the comment is a legacy text of shipmill's own (`is_legacy`)"""
        return is_legacy(self.agent, self.marks, self.at, self.edited)

    @property
    def opening(self) -> Marker | None:
        """The marker of the pair that opens the comment (`MarkSpot.head`), which says what the
        comment is; None for a person's comment, one no pair opens, or one whose opening pair is
        malformed"""
        return opening(self.marks)


def opening(marks: Sequence[Marker]) -> Marker | None:
    """The marker among a text's markers whose pair opened the text (`MarkSpot.head`), as
    `marker_text.opening`'s first pair; None when none did"""
    return next((m for m in marks if m.spot is not None and m.spot.head), None)


class MergeState(StrEnum):
    """A pull request's `mergeStateStatus`, as GitHub gives it"""

    BEHIND = "BEHIND"
    BLOCKED = "BLOCKED"
    CLEAN = "CLEAN"
    DIRTY = "DIRTY"
    DRAFT = "DRAFT"
    HAS_HOOKS = "HAS_HOOKS"
    UNKNOWN = "UNKNOWN"
    UNSTABLE = "UNSTABLE"


class Rollup(StrEnum):
    """The state of a pull request head's check rollup (`statusCheckRollup.state`)"""

    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    PENDING = "PENDING"
    ERROR = "ERROR"
    EXPECTED = "EXPECTED"


@dataclass(frozen=True, slots=True)
class PullFacts:
    """A pull request's own facts: its head commit (`headRefOid`), its base branch, whether it is
    a draft, its merge state, its head's check rollup (None when its head has no checks), and
    whether its head is in another repo, a fork (`isCrossRepository`, #2939)"""

    head: str
    base: str
    draft: bool
    merge: MergeState
    rollup: Rollup | None = None
    fork: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.head, str) or SHA.fullmatch(self.head) is None:
            raise ShipmillError(f"a pull request's head is a 40-digit commit sha, got {self.head!r}")
        if not isinstance(self.base, str) or not self.base:
            raise ShipmillError(f"a pull request's base is a branch name, got {self.base!r}")
        if not isinstance(self.fork, bool):
            raise ShipmillError(f"whether a pull request's head is a fork is true or false, got {self.fork!r}")


class PullState(StrEnum):
    """A pull request's `state`, as GitHub gives it"""

    OPEN = "OPEN"
    CLOSED = "CLOSED"
    MERGED = "MERGED"


class PullLink(StrEnum):
    """#2920: how a pull request of the repo names the issue it links to, as the triage read tells
    them apart (linked_prs): a closer or one linked by hand, or a part it builds alone"""

    WHOLE = "whole"  # GitHub's willCloseTarget, a closing reference GitHub links, or linked by hand
    PART = "part"  # its `item part_of=` pair or a person's `read part_of=` naming it, no closer


@dataclass(frozen=True, slots=True)
class LinkedPull:
    """#2920: one pull request of the issue's own repo its timeline links, by a cross-reference or
    by hand, never its text: its number, state, how it names the issue (None for a mention
    alone), whether its body's first line is `Spec for` naming the issue (spec 126), its author
    (the association the cross-reference gives, NONE for one linked by hand alone; None when the
    read gave none), whether it is a draft, its labels, and when it merged and closed, as GitHub
    gave them (None when unread). Whether its author is trusted is the reader's rule (D-16)"""

    number: int
    state: PullState
    link: PullLink | None = None
    spec: bool = False
    author: Author | None = None
    draft: bool = False
    labels: Labels = Labels()
    merged_at: str | None = None
    closed_at: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.number, int) or isinstance(self.number, bool) or self.number < 1:
            raise ShipmillError(f"a pull request's number is a positive integer, got {self.number!r}")
        if not isinstance(self.state, PullState):
            raise ShipmillError(f"#{self.number}: {self.state!r} is no pull request state")
        if self.link is not None and not isinstance(self.link, PullLink):
            raise ShipmillError(f"#{self.number}: {self.link!r} is no pull request link")
        if not isinstance(self.spec, bool) or not isinstance(self.draft, bool):
            raise ShipmillError(f"#{self.number}: whether it is a spec or a draft is true or false")
        if self.author is not None and not isinstance(self.author, Author):
            raise ShipmillError(f"#{self.number}: {self.author!r} is no author")
        _stamp(self.merged_at, f"#{self.number}'s merged_at")
        _stamp(self.closed_at, f"#{self.number}'s closed_at")


class Closed(StrEnum):
    """#2921: how a closed item closed, as GitHub gives it: an issue's `stateReason`, or whether
    a pull request merged"""

    COMPLETED = "COMPLETED"
    NOT_PLANNED = "NOT_PLANNED"
    DUPLICATE = "DUPLICATE"
    MERGED = "MERGED"
    UNMERGED = "UNMERGED"


PULL_CLOSES = frozenset({Closed.MERGED, Closed.UNMERGED})


@dataclass(frozen=True, slots=True)
class CloseEvent:
    """#2921: an item's last close as its timeline gives it, never a commit's message: when
    (None when the read gave no time), who closed it as login() spells it, and what closed it,
    a pull request by its number or a commit by its abbreviated id, or neither for a close by
    hand"""

    at: dt.datetime | None
    actor: str
    pull: int | None = None
    commit: str | None = None

    def __post_init__(self) -> None:
        if self.at is not None:
            moment(self.at, "a close's time")
        if not isinstance(self.actor, str) or LOGIN.fullmatch(self.actor) is None:
            raise ShipmillError(f"{self.actor!r} is no GitHub login")
        if self.pull is not None and (type(self.pull) is not int or self.pull < 1):
            raise ShipmillError(f"a closing pull request is a number, got {self.pull!r}")
        if self.commit is not None and (not isinstance(self.commit, str) or COMMIT_OID.fullmatch(self.commit) is None):
            raise ShipmillError(f"a closing commit is its object id, got {self.commit!r}")
        if self.pull is not None and self.commit is not None:
            raise ShipmillError("a close has one closer, a pull request or a commit")


def _stamp(value: object, what: str) -> None:
    if value is not None and (not isinstance(value, str) or STAMP.fullmatch(value) is None):
        raise ShipmillError(f"{what} is an ISO time in UTC as GitHub gives it, got {value!r}")


@dataclass(frozen=True, slots=True)
class ItemFacts:
    """S-158-1, S-158-2: one item's facts as GitHub holds them, and nothing derived: no state,
    holder, chain, walk reading, verdict, trust or due time, and never a body's or a comment's
    text. Its relation fields (`waits_on`, `parent`, `children`, `closes`) are the item's links,
    whatever form filled them (S-158-25). `updated_at` and `closed_at` are as GitHub gave them;
    a reading that read no more than an item's number and kind leaves the rest empty"""

    ref: ItemRef
    kind: Kind
    open: bool = True
    title: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None
    project: ItemRef | None = None  # the project or opportunity it belongs to
    waits_on: tuple[ItemRef, ...] = ()  # S-153-4
    blocked_by: tuple[ItemRef, ...] = ()  # #2921: of waits_on, the forge's blocked-by relations
    parent: ItemRef | None = None
    children: tuple[ItemRef, ...] = ()
    closes: tuple[ItemRef, ...] = ()  # an issue's: the pull requests that close it
    labels: Labels = Labels()
    author: Author | None = None
    comments: tuple[Remark, ...] = ()  # oldest first, as the read gives them
    pull: PullFacts | None = None  # a pull request's alone
    pulls: tuple[LinkedPull, ...] = ()  # #2920: an issue's: the pull requests of its repo its timeline links
    assignees: tuple[str, ...] = ()  # #2922: the logins it is assigned to, as GitHub gives them
    milestone: str | None = None  # #2922: its milestone's title (spec 022)
    closed_as: Closed | None = None  # #2921: how it closed; None while open or when the read gave none
    close: CloseEvent | None = None  # #2921: a closed item's last close, when the read gave it
    child_count: int | None = None  # #2921: how many sub-issues the forge counts, when the read gave it
    body: TextFacts | None = None  # spec 160 part 3: its body's native facts and markers; None unread
    # S-165-5: an issue's: the logins of the `+1` reactions on its body, as GitHub gives them; empty
    # where the read asked none (the triage read asks them only of its self-found candidates)
    accepted_by: tuple[str, ...] = ()
    # S-165-4: an issue's: the open issues the forge's blocked-by relation says wait on it, as read
    blocking: tuple[ItemRef, ...] = ()

    def __post_init__(self) -> None:
        if self.body is not None and (not isinstance(self.body, TextFacts) or self.body.of.id is not None):
            raise ShipmillError(f"{self.ref}'s body is the TextFacts of its body, got {self.body!r}")
        if not isinstance(self.ref, ItemRef):
            raise ShipmillError(f"an item's facts are keyed by its ItemRef, got {self.ref!r}")
        if not isinstance(self.kind, Kind):
            raise ShipmillError(f"{self.ref}: {self.kind!r} is no item kind")
        _stamp(self.updated_at, f"{self.ref}'s updated_at")
        _stamp(self.closed_at, f"{self.ref}'s closed_at")
        if self.open and self.closed_at is not None:
            raise ShipmillError(f"{self.ref}: an open item has no closed_at")
        for what, refs in (("waits_on", self.waits_on), ("children", self.children), ("closes", self.closes)):
            _refs(refs, f"{self.ref}'s {what}")
            if self.ref in refs:
                raise ShipmillError(f"{self.ref}'s {what} names the item itself")
        if self.parent is not None and (not isinstance(self.parent, ItemRef) or self.parent == self.ref):
            raise ShipmillError(f"{self.ref}'s parent is another item's ItemRef, got {self.parent!r}")
        if self.pull is not None and self.kind is not Kind.PULL:
            raise ShipmillError(f"{self.ref}: only a pull request has a head")
        if self.kind is Kind.PULL and (self.closes or self.children):
            raise ShipmillError(f"{self.ref}: a pull request has no sub-issues and no closers")
        _refs(self.blocked_by, f"{self.ref}'s blocked_by")
        if not set(self.blocked_by) <= set(self.waits_on):
            raise ShipmillError(f"{self.ref}: a blocked-by relation's item is not in waits_on")
        if self.pulls and self.kind is not Kind.ISSUE:
            raise ShipmillError(f"{self.ref}: only an issue links pull requests")
        numbers = [p.number for p in self.pulls if isinstance(p, LinkedPull)]
        if len(numbers) != len(self.pulls) or len(set(numbers)) != len(numbers):
            raise ShipmillError(f"{self.ref}: its linked pull requests are LinkedPulls, each once")
        if not isinstance(self.assignees, tuple) or not all(
            isinstance(a, str) and LOGIN.fullmatch(a) is not None for a in self.assignees
        ):
            raise ShipmillError(f"{self.ref}: its assignees are GitHub logins, got {self.assignees!r}")
        if self.milestone is not None and (not isinstance(self.milestone, str) or not self.milestone):
            raise ShipmillError(f"{self.ref}: its milestone is a title, got {self.milestone!r}")
        if self.closed_as is not None:
            if not isinstance(self.closed_as, Closed) or self.open:
                raise ShipmillError(f"{self.ref}: how it closed is said of a closed item, got {self.closed_as!r}")
            if (self.closed_as in PULL_CLOSES) != (self.kind is Kind.PULL):
                raise ShipmillError(f"{self.ref}: a {self.kind.value} doesn't close as {self.closed_as.value}")
        if self.close is not None and (not isinstance(self.close, CloseEvent) or self.open):
            raise ShipmillError(f"{self.ref}: a close is said of a closed item, got {self.close!r}")
        if self.child_count is not None and (type(self.child_count) is not int or self.child_count < 0):
            raise ShipmillError(f"{self.ref}: a sub-issue count is a whole number, got {self.child_count!r}")
        if not isinstance(self.accepted_by, tuple) or not all(
            isinstance(a, str) and LOGIN.fullmatch(a) is not None for a in self.accepted_by
        ):
            raise ShipmillError(f"{self.ref}: a +1's logins on its body are GitHub logins, got {self.accepted_by!r}")
        _refs(self.blocking, f"{self.ref}'s blocking")
        if self.ref in self.blocking:
            raise ShipmillError(f"{self.ref}'s blocking names the item itself")
        if (self.accepted_by or self.blocking) and self.kind is not Kind.ISSUE:
            raise ShipmillError(f"{self.ref}: only an issue's facts hold a +1's logins or what it blocks")

    @property
    def number(self) -> int:
        return self.ref.number

    @property
    def since(self) -> str | None:
        """Its last activity, ISO in UTC: an issue's updated, a pull request's updatedAt"""
        return self.updated_at


@dataclass(frozen=True, slots=True)
class TextFacts:
    """S-160-11: one body or comment of an item as the prose rule reads it, never its text:
    which text it is (`of`), its author, `createdAt`, `lastEditedAt` (None when never edited),
    whether it is shipmill's own (D-62), and its markers and malformed lines, which only
    shipmill's own text holds"""

    of: CommentRef
    author: Author
    at: dt.datetime
    edited: dt.datetime | None = None
    own: bool = False
    marks: tuple[Marker, ...] = ()
    malformed: tuple[Malformed, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.of, CommentRef) or not isinstance(self.author, Author):
            raise ShipmillError(f"a text is a CommentRef by an Author, got {self.of!r} by {self.author!r}")
        moment(self.at, f"{self.of}'s time")
        if self.edited is not None:
            moment(self.edited, f"{self.of}'s edited time")
        if not isinstance(self.own, bool):
            raise ShipmillError(f"whether {self.of} is shipmill's own is true or false, got {self.own!r}")
        if not all(isinstance(m, Marker) for m in self.marks) or not all(
            isinstance(m, Malformed) for m in self.malformed
        ):
            raise ShipmillError(f"{self.of}'s marks are Markers and its malformed lines Malformed")
        if not self.own and (self.marks or self.malformed):
            raise ShipmillError(f"{self.of} is a person's prose, which holds no marker (S-160-6)")
        if self.legacy:  # D-199: a legacy text holds no marker and no malformed line, for every reader
            object.__setattr__(self, "marks", ())
            object.__setattr__(self, "malformed", ())

    @property
    def legacy(self) -> bool:
        """S-160-29 (D-199): whether the text is a legacy text of shipmill's own (`is_legacy`)"""
        return is_legacy(self.own, self.marks, self.at, self.edited)

    @property
    def stamp(self) -> dt.datetime:
        """S-160-12: the time a reading binds to: its last edit, else its creation, to the second"""
        return (self.edited or self.at).replace(microsecond=0)

    @property
    def named(self) -> str:
        """The text as a note names it: `@alice's comment of 2026-12-15`"""
        return f"@{self.author.login}'s {self.of.shown} of {self.stamp.date().isoformat()}"


@dataclass(frozen=True, slots=True)
class Waiter:
    """S-088-14: an open issue that waits on the item, its bucket, and the open items it waits on;
    S-104-7: its title from a read already made, None without one"""

    ref: ItemRef
    bucket: str
    waits_on: tuple[ItemRef, ...]
    title: str | None = None

    def record(self) -> dict[str, object]:
        return {
            "ref": str(self.ref),
            "bucket": self.bucket,
            "waits_on": [str(r) for r in self.waits_on],
            "title": self.title,
        }


@dataclass(frozen=True, slots=True)
class Item:
    """S-094-1: one open item's record: its line, the link it took it from, what waits on it,
    and the condition that places it. S-158-30: it holds its facts as GitHub holds them,
    `facts` (its number, kind, title, what it waits on, its umbrella, its last activity), and
    declares none of their fields: it adds only what is derived from them"""

    facts: ItemFacts
    holder: Holder
    via: int | None
    accept: str | None
    why: str
    clears: str
    step: Step | None  # S-117-3: the step kind of the condition that places it
    conditions: tuple[Condition, ...]
    blocks: tuple[Waiter, ...] = ()
    answer_by: str | None = None  # S-094-17: an open goal plan's answer date, its PLAN_STATE row's or derive's
    # S-149-1: the fields the walk reads, from the reads the listing makes; None without one
    state: str | None = None  # triage_state.py's state of an issue; None for a pull request
    note: str | None = None  # that state's note, or for a pull request its watch row's
    row: str | None = None  # the watch row that names it (spec 141)
    tier: int | None = None  # that row's walk tier; None for a row no tier hands

    @property
    def number(self) -> int:
        """Its facts' number, as `Reading.number` reads it: no field of its own"""
        return self.facts.ref.number

    @property
    def kind(self) -> Kind:
        """Its facts' kind: no field of its own"""
        return self.facts.kind

    def placing(self) -> dict[str, object]:
        """S-094-8, S-094-16, S-094-17: the keys --item adds to its explanation, the same as
        the summary's; its blocks come from its own walk (S-088-14)"""
        return {
            "holder": self.holder.value,
            "via": self.via,
            "accept": self.accept,
            "why": self.why,
            "clears": self.clears,
            "step_kind": None if self.step is None else self.step.value,
            "waits_on": [str(r) for r in self.facts.waits_on],
            "parent": None if self.facts.parent is None else str(self.facts.parent),
            "answer_by": self.answer_by,
        }

    def record(self) -> dict[str, object]:
        return {
            "number": self.number,
            "kind": self.kind.value,
            **self.placing(),
            "blocks": [w.record() for w in self.blocks],
            "conditions": [c.record() for c in self.conditions],
        }
