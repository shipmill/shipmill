"""Spec 162 (D-213): the item graph, `items show`'s one answer: nodes that carry the gate's take and
typed, directed edges between them. `graph_build` builds it, and alone builds an `Edge`. Lifted
from `model.py` (spec 166 build 4), which imports each name back.

Spec 161, D-201, D-205: it is the domain's (D-195): the reader builds it, and the presenter and
every caller see it. It knows nothing of output: how it prints is `shipmill.present`'s"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.grammar import moment
from shipmill.domain.items.fields import items, typed
from shipmill.domain.items.goal import GoalFacts
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.walk import Walk
from shipmill.domain.reference import ItemRef

type Record = Mapping[str, object]  # a record as another reader gives it, such as pr_gate.py's verdict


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
        typed("an edge", "src", self.src, ItemRef)
        typed("an edge", "dst", self.dst, ItemRef)
        typed(self.src, "type", self.type, EdgeType)
        typed(self.src, "clears", self.clears, str, optional=True)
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
            typed("a because", name, getattr(self, name), str)
        typed("a because", "on", self.on, ItemRef, optional=True)
        typed("a because", "who", self.who, Holder)


@dataclass(frozen=True, slots=True)
class Take:
    """Spec 162 section 3: will the gate take this node: its answer, its action, when it changes
    on its own (None when nothing does) and why it is not yes, empty for yes alone"""

    answer: Answer
    action: Action
    when: dt.datetime | None
    because: tuple[Because, ...]

    def __post_init__(self) -> None:
        typed("a take", "answer", self.answer, Answer)
        typed("a take", "action", self.action, Action)
        if self.when is not None:
            moment(self.when, "a take's when")
        items("a take", "because", self.because, Because)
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
        typed("a node", "kind", self.kind, Kind, optional=True)
        for name in ("title", "state", "unread"):
            typed("a node", name, getattr(self, name), str, optional=True)
        typed("a node", "open", self.open, bool, optional=True)
        typed("a node", "holder", self.holder, Holder, optional=True)
        typed("a node", "take", self.take, Take, optional=True)
        typed("a node", "truncated", self.truncated, bool)
        items("a node", "labels", self.labels, str)
        items("a node", "needs", self.needs, str)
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
        typed("a detail", "own", self.own, Holder, optional=True)
        for name in ("step", "reason", "session", "walk_error", "verdict_error", "by"):
            typed("a detail", name, getattr(self, name), str, optional=True)
        typed("a detail", "walk", self.walk, Walk, optional=True)
        typed("a detail", "tier", self.tier, int, optional=True)
        typed("a detail", "verdict", self.verdict, Mapping, optional=True)
        typed("a detail", "facts", self.facts, (Mapping, GoalFacts), optional=True)
        items("a detail", "unknown", self.unknown, str)
        if self.until is not None:
            moment(self.until, "a detail's until")


@dataclass(frozen=True, slots=True)
class ItemGraph:
    """S-162-2, D-213: `items show`'s answer: the root's ref, the clock it was derived at, its
    nodes keyed by ref in `ItemRef` order, its edges in `EdgeType` order then `src` then `dst`,
    and the root's detail (D-216: no cache ages). It refuses a graph whose parts don't fit: section 4's
    invariants of `needs` and `clears` are `graph_build.graph`'s, since a view may drop a node a
    take names"""

    root: ItemRef
    as_of: dt.datetime
    nodes: Mapping[ItemRef, Node]
    edges: tuple[Edge, ...]
    detail: Detail

    def __post_init__(self) -> None:
        typed("a graph", "root", self.root, ItemRef)
        moment(self.as_of, f"{self.root}'s graph's as_of")
        typed(self.root, "nodes", self.nodes, Mapping)
        items(self.root, "edges", self.edges, Edge)
        typed(self.root, "detail", self.detail, Detail)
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
