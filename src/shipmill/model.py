"""Spec 146: the model layer's module (`docs/domain-inventory.md`, Layers). One declaration of who
holds an open item, of the open item's record, and of the rules that fill its holder and chain.

It reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing
from the modules that build the record from the repo's facts (`item_status`, `queue`). An issue
line's holder rule, `held_by`, stays in `triage_state.py`, which computes it for its JSON line;
the package reads its value as a `Holder` (S-094-4, #2485), as spec 127 reads the state table.

Spec 151: it declares a label's name and the labels an item carries, the one place a label's name
is compared, case-blind as GitHub compares it.

Spec 166 section 4: phase 4.0 splits it by concept into `domain/` (build 2: the codec, the grammar,
the references and the author; build 3: the item, its facts and changes, kind, label, holder,
state, step, link, the walk, the read path and the verdicts), and it imports each moved name back
as the same object, so no importer changes.
"""

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain.author import Association as Association
from shipmill.domain.author import Author as Author
from shipmill.domain.change import CHANGES as CHANGES
from shipmill.domain.change import Change as Change
from shipmill.domain.change import Commented as Commented
from shipmill.domain.change import CommentEdited as CommentEdited
from shipmill.domain.change import Created as Created
from shipmill.domain.change import Extract as Extract
from shipmill.domain.change import ItemClosed as ItemClosed
from shipmill.domain.change import Labelled as Labelled
from shipmill.domain.change import Linked as Linked
from shipmill.domain.change import Reopened as Reopened
from shipmill.domain.change import Unlinked as Unlinked
from shipmill.domain.change import apply_change as apply_change
from shipmill.domain.change import changed as changed
from shipmill.domain.change import created_facts as created_facts
from shipmill.domain.change import github_time as github_time
from shipmill.domain.codec import AGENT_KIND as AGENT_KIND
from shipmill.domain.codec import BODY as BODY
from shipmill.domain.codec import FILED_KIND as FILED_KIND
from shipmill.domain.codec import MARKS as MARKS
from shipmill.domain.codec import READ_KIND as READ_KIND
from shipmill.domain.codec import READ_VERSION as READ_VERSION
from shipmill.domain.codec import READINGS_KIND as READINGS_KIND
from shipmill.domain.codec import CommentRef as CommentRef
from shipmill.domain.codec import KeyRule as KeyRule
from shipmill.domain.codec import KeyType as KeyType
from shipmill.domain.codec import Malformed as Malformed
from shipmill.domain.codec import Marker as Marker
from shipmill.domain.codec import MarkKey as MarkKey
from shipmill.domain.codec import MarkKind as MarkKind
from shipmill.domain.codec import MarkScalar as MarkScalar
from shipmill.domain.codec import MarkSpot as MarkSpot
from shipmill.domain.codec import MarkValue as MarkValue
from shipmill.domain.codec import Token as Token
from shipmill.domain.codec import Writer as Writer
from shipmill.domain.grammar import COMMIT_OID as COMMIT_OID
from shipmill.domain.grammar import GOAL_ID as GOAL_ID
from shipmill.domain.grammar import LOGIN as LOGIN
from shipmill.domain.grammar import MENTIONED as MENTIONED
from shipmill.domain.grammar import NON_GOAL_ID as NON_GOAL_ID
from shipmill.domain.grammar import PERSON as PERSON
from shipmill.domain.grammar import REF as REF
from shipmill.domain.grammar import REPO as REPO
from shipmill.domain.grammar import SHA as SHA
from shipmill.domain.grammar import STAMP as STAMP
from shipmill.domain.grammar import UPGRADE_ID as UPGRADE_ID
from shipmill.domain.grammar import is_plain_repo as is_plain_repo
from shipmill.domain.grammar import moment as _moment
from shipmill.domain.grammar import plain_part as plain_part
from shipmill.domain.holder import GOAL_HOLDER as GOAL_HOLDER
from shipmill.domain.holder import HEAD_HOLDER as HEAD_HOLDER
from shipmill.domain.holder import LINES as LINES
from shipmill.domain.holder import PRECEDENCE as PRECEDENCE
from shipmill.domain.holder import WHO_HOLDER as WHO_HOLDER
from shipmill.domain.holder import Condition as Condition
from shipmill.domain.holder import Holder as Holder
from shipmill.domain.holder import Who as Who
from shipmill.domain.holder import carrier as carrier
from shipmill.domain.holder import own_holder as own_holder
from shipmill.domain.holder import placed as placed
from shipmill.domain.item import LEGACY_CUTOFF as LEGACY_CUTOFF
from shipmill.domain.item import PULL_CLOSES as PULL_CLOSES
from shipmill.domain.item import Closed as Closed
from shipmill.domain.item import CloseEvent as CloseEvent
from shipmill.domain.item import Item as Item
from shipmill.domain.item import ItemFacts as ItemFacts
from shipmill.domain.item import LinkedPull as LinkedPull
from shipmill.domain.item import MergeState as MergeState
from shipmill.domain.item import PullFacts as PullFacts
from shipmill.domain.item import PullLink as PullLink
from shipmill.domain.item import PullState as PullState
from shipmill.domain.item import Remark as Remark
from shipmill.domain.item import Rollup as Rollup
from shipmill.domain.item import TextFacts as TextFacts
from shipmill.domain.item import Waiter as Waiter
from shipmill.domain.item import is_legacy as is_legacy
from shipmill.domain.item import opening as opening
from shipmill.domain.kind import Kind as Kind
from shipmill.domain.label import LabelName as LabelName
from shipmill.domain.label import Labels as Labels
from shipmill.domain.link import LinkKind as LinkKind
from shipmill.domain.reference import GoalRef as GoalRef
from shipmill.domain.reference import ItemRef as ItemRef
from shipmill.domain.source import AS_IS as AS_IS
from shipmill.domain.source import ItemSource as ItemSource
from shipmill.domain.source import ItemWrites as ItemWrites
from shipmill.domain.source import Known as Known
from shipmill.domain.source import Unread as Unread
from shipmill.domain.state import HANDOFF_KIND as HANDOFF_KIND
from shipmill.domain.state import LEGACY as LEGACY
from shipmill.domain.state import MARKER_MALFORMED as MARKER_MALFORMED
from shipmill.domain.state import NOTE_LISTS as NOTE_LISTS
from shipmill.domain.state import PLAN_ROW as PLAN_ROW
from shipmill.domain.state import TRUSTED as TRUSTED
from shipmill.domain.state import UNREAD as UNREAD
from shipmill.domain.state import WAITING as WAITING
from shipmill.domain.state import Handed as Handed
from shipmill.domain.state import PullRow as PullRow
from shipmill.domain.state import Rules as Rules
from shipmill.domain.state import Triaged as Triaged
from shipmill.domain.state import bound as bound
from shipmill.domain.state import handed as handed
from shipmill.domain.state import legacy_rule as legacy_rule
from shipmill.domain.state import owed as owed
from shipmill.domain.state import plan_waits as plan_waits
from shipmill.domain.state import prose_rule as prose_rule
from shipmill.domain.state import read_marks as read_marks
from shipmill.domain.state import trusts as trusts
from shipmill.domain.state import unread as unread
from shipmill.domain.state import waiting_holder as waiting_holder
from shipmill.domain.step import Step as Step
from shipmill.domain.verdict import QUEUED as QUEUED
from shipmill.domain.verdict import VERDICT_KEY_SCHEMA as VERDICT_KEY_SCHEMA
from shipmill.domain.verdict import VERDICT_WORDS as VERDICT_WORDS
from shipmill.domain.verdict import BaseHead as BaseHead
from shipmill.domain.verdict import StoredRefusal as StoredRefusal
from shipmill.domain.verdict import StoredVerdict as StoredVerdict
from shipmill.domain.verdict import VerdictKey as VerdictKey
from shipmill.domain.verdict import VerdictStore as VerdictStore
from shipmill.domain.walk import DIRECT_CLAUSES as DIRECT_CLAUSES
from shipmill.domain.walk import ClauseHold as ClauseHold
from shipmill.domain.walk import Frees as Frees
from shipmill.domain.walk import GateRecord as GateRecord
from shipmill.domain.walk import Next as Next
from shipmill.domain.walk import Placement as Placement
from shipmill.domain.walk import Reading as Reading
from shipmill.domain.walk import Walk as Walk
from shipmill.domain.walk import WalkReading as WalkReading
from shipmill.domain.walk import chain as chain
from shipmill.domain.walk import derive as derive
from shipmill.domain.walk import lapsed as lapsed
from shipmill.domain.walk import links as links
from shipmill.domain.walk import next_of as next_of

# Spec 161, D-201, D-205: the parts of the answer `items show N` builds; spec 162 (D-213) made that
# answer the item graph (`ItemGraph`, below). It is the model's (D-195): the reader builds it, and
# the presenter and every caller see it. It knows nothing of output: how it prints is
# `shipmill.present`'s

type Record = Mapping[str, object]  # a record as another reader gives it, such as pr_gate.py's verdict


@dataclass(frozen=True, slots=True)
class KeptDirection:
    """S-161 section 8: a repo's goal rows and the blob SHA of each direction file they were read
    from, by path, as the cache keeps them, and when they were read"""

    shas: Mapping[str, str]
    goals: tuple[GoalFacts, ...]
    read_at: dt.datetime


@dataclass(frozen=True, slots=True)
class DirectionTree:
    """S-161 section 8: the default branch's commit and the blob SHA of each direction file in it
    (docs/product.md and the Markdown files under docs/product/), by path: one tree read"""

    commit: str
    shas: Mapping[str, str]


class DirectionReads(Protocol):
    """S-161-28: the direction's reads of GitHub: the tree's blob SHAs, and a file's text at a commit"""

    def tree(self, repo: str) -> DirectionTree: ...

    def text(self, repo: str, commit: str, path: str) -> str | None: ...


def _typed(owner: object, name: str, value: object, kinds: type | tuple[type, ...], optional: bool = False) -> None:
    """Spec 161 (review F-5): an answer's field holds its declared type, or None where it may"""
    if optional and value is None:
        return
    if isinstance(value, bool) and bool not in (kinds if isinstance(kinds, tuple) else (kinds,)):
        raise ValueError(f"{owner}: {name} is no {kinds}, got {value!r}")
    if not isinstance(value, kinds):
        raise ValueError(f"{owner}: {name} is {'None or ' if optional else ''}a {kinds}, got {value!r}")


def _items(owner: object, name: str, value: object, kind: type) -> None:
    """A tuple field holds its declared items alone"""
    if not isinstance(value, tuple) or not all(isinstance(v, kind) and not isinstance(v, bool) for v in value):
        raise ValueError(f"{owner}: {name} is a tuple of {kind.__name__}, got {value!r}")


@dataclass(frozen=True, slots=True)
class GoalFacts:
    """S-161 section 8: a goal of kind goal of the repo's direction (spec 105), as product intake
    reads it (`intake.Goal`) from the default branch: its ref (`owner/name G-n`), its text, the
    `Met:` or `Dropped:` sentence that ended it (spec 106; None while open) and its horizon, `by`
    as written and whether a date horizon has passed (None for a release or no horizon)"""

    ref: ItemRef
    text: str
    end: str | None = None
    by: str | None = None
    past: bool | None = None

    def __post_init__(self) -> None:
        _typed("a goal", "ref", self.ref, ItemRef)
        if self.ref.goal is None:
            raise ValueError(f"{self.ref} is no goal: a goal's facts carry a goal's ref, owner/name G-n")
        _typed(self.ref, "text", self.text, str)
        for name in ("end", "by"):
            _typed(self.ref, name, getattr(self, name), str, optional=True)
        _typed(self.ref, "past", self.past, bool, optional=True)
        if self.end is not None and (
            "\n" in self.end
            or re.fullmatch(r"(?:Met: \d{4}-\d{2}-\d{2}|Dropped: \d{4}-\d{2}-\d{2}: \S.*)", self.end) is None
        ):
            raise ValueError(f"{self.ref}: a goal ends `Met: <date>` or `Dropped: <date>: <reason>`, got {self.end!r}")
        if self.past is not None and self.by is None:
            raise ValueError(f"{self.ref}: only a goal with a horizon has one that has passed")

    @property
    def state(self) -> str | None:
        """`met` or `dropped`, as `product show --json` gives it; None while the goal is open"""
        if self.end is None:
            return None
        return "met" if self.end.startswith("Met: ") else "dropped"


@dataclass(frozen=True, slots=True)
class GoalState:
    """S-161 section 8: a goal's derived state, who holds it (None when nobody does) and what
    clears it, `model.goal_state`'s answer"""

    state: str
    holder: Holder | None
    needs: str

    def __post_init__(self) -> None:
        if self.state not in GOAL_STATES:
            raise ValueError(f"a goal's state is one of {sorted(GOAL_STATES)}, got {self.state!r}")
        _typed("a goal's state", "holder", self.holder, Holder, optional=True)
        _typed("a goal's state", "needs", self.needs, str)


GOAL_STATES = frozenset({"GOAL_MET", "GOAL_DROPPED", "GOAL_PLANNED", "GOAL_WRITTEN", "GOAL_OVERDUE"})


def goal_state(
    goal: GoalFacts, plans: Mapping[ItemRef, Node], projects: Mapping[ItemRef, Node], *, tagged: bool, reviewed: bool
) -> GoalState:
    """S-161-29, section 8, S-162-15: a goal's state from the cache alone. Met or dropped from the
    direction, held by none; planned while one of its projects is open, held by the projects (an
    agent builds them, `GOAL_HOLDER`); written otherwise, held by its newest open plan's holder, or
    by none with no open plan. A written or planned goal whose date horizon has passed, or whose
    release horizon is tagged (`tagged`), reads overdue, held by the agent, until a goal review by
    the App names that goal and horizon (`reviewed`). plans and projects are the goal's open plans
    and open projects, the graph's nodes by ref (spec 162 section 3)"""
    for name, found_nodes in (("plans", plans), ("projects", projects)):
        if not all(isinstance(r, ItemRef) and isinstance(n, Node) for r, n in found_nodes.items()):
            raise ValueError(f"{goal.ref}: a goal's {name} are the graph's Nodes by ItemRef")
    if goal.state is not None:
        return GoalState(f"GOAL_{goal.state.upper()}", None, goal.state)
    if projects:
        project = min(projects)
        found = GoalState("GOAL_PLANNED", GOAL_HOLDER["projects"], f"project {project.shown(goal.ref)} open")
    elif plans:
        ref = max(plans)
        plan = plans[ref]
        reads = plan.state if plan.state is not None else "no state"
        found = GoalState("GOAL_WRITTEN", plan.holder, f"plan {ref.shown(goal.ref)} reads {reads}")
    else:
        found = GoalState("GOAL_WRITTEN", None, "no open plan")
    due = goal.past is True or (goal.by is not None and goal.past is None and tagged)
    if not due or reviewed:
        return found
    when = f"past {goal.by}" if goal.past else f"release {goal.by} tagged"
    return GoalState("GOAL_OVERDUE", Holder.AGENT, f"{when}; {found.needs}")


@dataclass(frozen=True, slots=True)
class WindowNow:
    """Spec 056: the land window as one reader sees it at its clock: its zone, open or not, the
    next opening when closed, and when the spacing lets the next held merge through, each in the
    window's zone"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime


class Hold(StrEnum):
    """Why the land window holds a READY pull request"""

    CLOSED = "closed"  # S-056-4
    SPACING = "spacing"  # S-056-5


@dataclass(frozen=True, slots=True)
class QueuedLine:
    hold: Hold
    text: str


def queued(window: WindowNow, held: Sequence[str], now: dt.datetime) -> tuple[QueuedLine, ...]:
    """S-159-17, spec 056: the one window rule. The `queued:` line of a READY pull request with
    held labels at now, which makes it QUEUED: while the window is closed, and while it is open
    and the spacing's next held merge is later than now; none when nothing holds it, and it reads
    READY. `pr_gate.py`'s window step and every reader of a stored verdict apply it"""
    if not held:
        return ()
    if not window.open:
        opens = "doesn't open within a week" if window.opens is None else f"opens {window.opens:%Y-%m-%d %H:%M}"
        return (QueuedLine(Hold.CLOSED, f"held by the land window ({', '.join(held)}); {opens} {window.timezone}"),)
    if window.next_merge > now:
        spacing = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        return (QueuedLine(Hold.SPACING, spacing),)
    return ()


# -- Spec 162 (D-213): the item graph, `items show`'s one answer: nodes that carry the gate's take
# and typed, directed edges between them. `item_graph` builds it, and alone builds an `Edge`


class EdgeType(StrEnum):
    """S-162-1: an edge's type, in this order: six that block (`src` waits on `dst`), then
    membership (`src` is part of `dst`) and closing (`src`, a pull request, closes `dst`)"""

    WAITS_ON = "waits_on"
    STACK = "stack"
    SPEC = "spec"
    HOLD = "hold"
    REVERT = "revert"
    VETO = "veto"
    PART_OF = "part_of"
    CLOSES = "closes"

    @property
    def blocking(self) -> bool:
        """The six that hold their `src` until their `dst` moves; `part_of` and `closes` don't"""
        return self not in (EdgeType.PART_OF, EdgeType.CLOSES)

    @property
    def order(self) -> int:
        """Its place in the declared order, by which a graph's edges are sorted"""
        return tuple(EdgeType).index(self)


@dataclass(frozen=True, slots=True)
class Edge:
    """S-162-1, spec 162 section 1: one typed, directed relation between two items: `src` waits
    on, is part of, or closes `dst`. `clears` is set only on the edge that holds its node's take
    (section 4), and `cycle` only on the edge that closes a cycle (section 2)"""

    src: ItemRef
    dst: ItemRef
    type: EdgeType
    clears: str | None = None
    cycle: bool = False

    def __post_init__(self) -> None:
        _typed("an edge", "src", self.src, ItemRef)
        _typed("an edge", "dst", self.dst, ItemRef)
        _typed(self.src, "type", self.type, EdgeType)
        _typed(self.src, "clears", self.clears, str, optional=True)
        if type(self.cycle) is not bool:
            raise ValueError(f"{self.src}: an edge's cycle is true or false, got {self.cycle!r}")
        if self.src == self.dst:
            raise ValueError(f"{self.src}: an edge joins two items, never an item to itself")

    @property
    def key(self) -> tuple[int, tuple[str, int, int], tuple[str, int, int]]:
        """S-162-2: a graph's edges sort by type, then `src`, then `dst`"""
        return self.type.order, self.src.order, self.dst.order


class Answer(StrEnum):
    """Spec 162 section 3: whether the gate takes an item; `unknown` reads as no"""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class Action(StrEnum):
    """Spec 162 section 3: what the gate would do with an item it takes"""

    BUILD = "build"
    REVIEW = "review"
    LAND = "land"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Because:
    """Spec 162 section 3: one reason a take is not yes: its clause, the item it is on (None for
    a clause with no item), why, what clears it and who holds that step"""

    clause: str
    on: ItemRef | None
    reason: str
    clears: str
    who: Holder

    def __post_init__(self) -> None:
        for name in ("clause", "reason", "clears"):
            _typed("a because", name, getattr(self, name), str)
        _typed("a because", "on", self.on, ItemRef, optional=True)
        _typed("a because", "who", self.who, Holder)


@dataclass(frozen=True, slots=True)
class Take:
    """Spec 162 section 3: will the gate take this node: its answer, its action, when it changes
    on its own (None when nothing does) and why it is not yes, empty for yes alone"""

    answer: Answer
    action: Action
    when: dt.datetime | None
    because: tuple[Because, ...]

    def __post_init__(self) -> None:
        _typed("a take", "answer", self.answer, Answer)
        _typed("a take", "action", self.action, Action)
        if self.when is not None:
            _moment(self.when, "a take's when")
        _items("a take", "because", self.because, Because)
        if (self.answer is Answer.YES) == bool(self.because):
            raise ValueError("a take's because is empty for yes and holds at least one entry otherwise")


@dataclass(frozen=True, slots=True)
class Node:
    """Spec 162 section 1: one item of the graph. An unread one carries why, and no open, state or
    holder; a truncated one carries no take and is followed no further (section 2). `labels` are
    its cache row's, sorted (S-162-24); `needs` the `clears` of its take's `because`, in order"""

    kind: Kind | None
    title: str | None
    labels: tuple[str, ...]
    open: bool | None
    state: str | None
    holder: Holder | None
    needs: tuple[str, ...]
    take: Take | None
    truncated: bool
    unread: str | None = None

    def __post_init__(self) -> None:
        _typed("a node", "kind", self.kind, Kind, optional=True)
        for name in ("title", "state", "unread"):
            _typed("a node", name, getattr(self, name), str, optional=True)
        _typed("a node", "open", self.open, bool, optional=True)
        _typed("a node", "holder", self.holder, Holder, optional=True)
        _typed("a node", "take", self.take, Take, optional=True)
        _typed("a node", "truncated", self.truncated, bool)
        _items("a node", "labels", self.labels, str)
        _items("a node", "needs", self.needs, str)
        if self.labels != tuple(sorted(self.labels)):
            raise ValueError(f"a node's labels are sorted, got {self.labels!r}")
        if self.unread is not None and (
            self.open is not None or self.state is not None or self.holder is not None or self.labels
        ):
            raise ValueError("an unread node carries why, and no open, state, holder or labels")
        if self.unread is None and (self.kind is None or self.open is None):
            raise ValueError("a node read carries its kind and whether it is open")
        if self.kind is Kind.GOAL and self.labels:
            raise ValueError("a goal carries no labels")


@dataclass(frozen=True, slots=True)
class Detail:
    """Spec 162 section 1: the root's own fields that are no relation, carried over from spec
    161's answer: an issue's or a pull request's walk reading, step, verdict and markers, a goal's
    horizon (`by`), and the facts of each"""

    own: Holder | None = None
    step: str | None = None
    walk: Walk | None = None
    reason: str | None = None
    until: dt.datetime | None = None
    session: str | None = None
    walk_error: str | None = None
    tier: int | None = None
    verdict: Record | None = None
    verdict_error: str | None = None
    unknown: tuple[str, ...] = ()
    by: str | None = None
    facts: Record | GoalFacts | None = None

    def __post_init__(self) -> None:
        _typed("a detail", "own", self.own, Holder, optional=True)
        for name in ("step", "reason", "session", "walk_error", "verdict_error", "by"):
            _typed("a detail", name, getattr(self, name), str, optional=True)
        _typed("a detail", "walk", self.walk, Walk, optional=True)
        _typed("a detail", "tier", self.tier, int, optional=True)
        _typed("a detail", "verdict", self.verdict, Mapping, optional=True)
        _typed("a detail", "facts", self.facts, (Mapping, GoalFacts), optional=True)
        _items("a detail", "unknown", self.unknown, str)
        if self.until is not None:
            _moment(self.until, "a detail's until")


@dataclass(frozen=True, slots=True)
class ItemGraph:
    """S-162-2, D-213: `items show`'s answer: the root's ref, the clock it was derived at, its
    nodes keyed by ref in `ItemRef` order, its edges in `EdgeType` order then `src` then `dst`,
    and the root's detail (D-216: no cache ages). It refuses a graph whose parts don't fit: section 4's
    invariants of `needs` and `clears` are `item_graph.graph`'s, since a view may drop a node a
    take names"""

    root: ItemRef
    as_of: dt.datetime
    nodes: Mapping[ItemRef, Node]
    edges: tuple[Edge, ...]
    detail: Detail

    def __post_init__(self) -> None:
        _typed("a graph", "root", self.root, ItemRef)
        _moment(self.as_of, f"{self.root}'s graph's as_of")
        _typed(self.root, "nodes", self.nodes, Mapping)
        _items(self.root, "edges", self.edges, Edge)
        _typed(self.root, "detail", self.detail, Detail)
        refs = tuple(self.nodes)
        if not all(isinstance(r, ItemRef) for r in refs) or not all(isinstance(n, Node) for n in self.nodes.values()):
            raise ValueError(f"{self.root}: a graph's nodes are Nodes keyed by ItemRef")
        if self.root not in self.nodes:
            raise ValueError(f"{self.root}: a graph's root is one of its nodes")
        if any(a >= b for a, b in zip(refs, refs[1:], strict=False)):
            raise ValueError(f"{self.root}: a graph's nodes are in ItemRef order")
        for edge in self.edges:
            if edge.src not in self.nodes or edge.dst not in self.nodes:
                raise ValueError(f"{self.root}: the edge {edge.src} -> {edge.dst} ends at an item that is no node")
        keys = [e.key for e in self.edges]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{self.root}: a graph holds one edge of a type from one item to another")
        if keys != sorted(keys):
            raise ValueError(f"{self.root}: a graph's edges are in EdgeType order, then src, then dst")
        for ref, node in self.nodes.items():
            if node.truncated and node.take is not None:
                raise ValueError(f"{ref}: a truncated node carries no take")
            if not node.truncated and node.take is None:
                raise ValueError(f"{ref}: an expanded node carries its take")
