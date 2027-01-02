"""Spec 162 sections 1 and 2 (D-213): the item graph, built from the facts in hand.

`edges_of` is the one place that knows where an edge comes from: the cache's rows (an item's
`links`: what it waits on, its parent and sub-issues, its project, the pull requests that close
it), the comments' marks, each build candidate's start record and the kept listing. No other
module builds an `Edge` (S-162-4). `graph` walks those edges from a root and gives one
`ItemGraph`: what the root waits on, what waits on it and its members, to `DEPTH`, each
node it reaches expanded with its readiness and conditions, read off its take (section 9), and its
ancestors, closers and the items a take names held truncated (section 2).

It reads nothing (S-162-8): no GitHub, no cache and no clock. The facts, the start records, the
listing, the clock's `now` and `take_of`, the function that gives an expanded node's take, are
its caller's, so it imports neither `start` (which reads claims) nor `item_list` (the list read),
and reads their records through the protocols below.
"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from typing import Protocol

from shipmill.domain import author as author_rules
from shipmill.domain.items import command_marks, label, label_registry, readings
from shipmill.domain.items.clause import HoldState
from shipmill.domain.items.clause import Kind as HoldKind
from shipmill.domain.items.goal import GoalFacts
from shipmill.domain.items.graph import (
    Detail,
    Edge,
    EdgeType,
    ItemCondition,
    ItemGraph,
    Node,
    Take,
    holder_of,
    ready_of,
)
from shipmill.domain.items.graph import conditions_of as conditions_of_take
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts, Remark
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.source import Unread
from shipmill.domain.marks import plan_marks
from shipmill.domain.reference import GoalRef, ItemRef

DEPTH = 20  # S-158-14, spec 162 section 2: the drill's bound, and the graph's depth cap

# a start record's hold kinds by value (S-130-11), each with the edge type it gives: a blocker
# `waits_on` (or `stack` on a stack base), the others their own
HOLD_TYPES = {kind.value: kind for kind in (EdgeType.SPEC, EdgeType.REVERT, EdgeType.VETO)}
HOLD_TYPES[HoldKind.BLOCKER.value] = EdgeType.WAITS_ON
OPEN = HoldState.OPEN.value

type Placed = tuple[str | None, Holder | None]  # a node's state and the holder its state names (section 9)
type Facts = ItemFacts | GoalFacts | Unread  # what the read path gave for one node


class HoldRecord(Protocol):
    """One hold of a start record, as `start.Hold` holds it"""

    @property
    def kind(self) -> str: ...
    @property
    def on(self) -> str: ...
    @property
    def state(self) -> str: ...
    @property
    def until(self) -> dt.datetime | None: ...
    @property
    def vetoed(self) -> str | None: ...
    @property
    def pr(self) -> int | None: ...


class StartRecord(Protocol):
    """A build candidate's start record, as `start.Start` holds it"""

    @property
    def holds(self) -> Sequence[HoldRecord]: ...


class ListedRow(Protocol):
    """One open item of a kept listing, as `item_list.Listed` holds it"""

    @property
    def kind(self) -> Kind: ...
    @property
    def labels(self) -> Labels: ...


class Listing(Protocol):
    """A repo's kept listing of its open items, as `item_list.Listing` holds it"""

    @property
    def items(self) -> Mapping[int, ListedRow]: ...


def plan_goal(facts: ItemFacts, bot_login: str | None) -> str | None:
    """S-161-30, section 8: the goal a plan names, as product intake counts a plan
    (`plan_answers.is_plan`): an issue labelled goal-plan whose body opens with the plan pair,
    `plan goal=G-n`, in a body of shipmill's own by an author who may write it (D-62,
    `readings.checked`, as `plan_answers.own_body` reads it since #3067): where the --bot-login names
    the App, the App's; else the --bot-login's or a D-16-trusted author's. None for any other: an
    unlabelled issue's pair, an accepted opportunity's relay (`answer=accept goal=G-n`), a plan
    opened with no pair, or a pair an outsider pasted with the agent line"""
    if label_registry.GOAL_PLAN not in facts.labels or facts.body is None:
        return None
    body = readings.checked(facts.body, author_rules.app_of(bot_login), readings.person_of(bot_login))
    opening = [m for m in body.marks if m.spot is not None and m.spot.head]
    if not opening or opening[0].kind != plan_marks.PLAN:
        return None
    goal = opening[0].values.get("goal")
    return goal.goal if isinstance(goal, GoalRef) else None


def trusted(remark: Remark, bot_login: str | None) -> bool:
    """D-16, as `item_rules.holds_facts` counts a comment's holds: an OWNER, MEMBER or COLLABORATOR,
    or the sessions' own bot, or a person with write access (D-223)"""
    if bot_login is not None and remark.author.login.casefold() == bot_login.casefold():
        return True
    return author_rules.trusted(remark.author.association, remark.author.login, remark.author.bot)


def held_by_comments(facts: ItemFacts, bot_login: str | None) -> tuple[ItemRef, ...]:
    """The items an item's trusted comments hold it on, from their marks alone (D-198): a waits-on
    marker of shipmill's own and a trusted reading's `holds` (`command_marks.remark_holds`)"""
    found = command_marks.remark_holds(facts.comments, bot_login)
    return tuple(
        dict.fromkeys(r for i, refs in sorted(found.items()) if trusted(facts.comments[i], bot_login) for r in refs)
    )


def edges_of(
    facts: Mapping[ItemRef, ItemFacts],
    starts: Mapping[ItemRef, StartRecord],
    listings: Mapping[str, Listing],
    now: dt.datetime,
    *,
    stacks: Mapping[ItemRef, Collection[str]] | None = None,
    bot_login: str | None = None,
) -> tuple[Edge, ...]:
    """S-162-3, spec 162 section 1: one edge per source row, of its type and direction, sorted:

    - `waits_on`: each item an item's links wait on (a blocked-by relation, an `item depends=`
      pair), each item its trusted comments hold it on, and each open `blocker` hold of its start
      record; never one of its own sub-issues, which is `part_of` alone, and never a stack base
    - `stack`: an open `blocker` hold the candidate's stack bases name (`stacks`, each candidate's
      `start.stack_bases` by their `on`), to the base's pull request
    - `spec`, `revert`: an open hold of that kind; `veto`: a veto hold whose veto stands or whose
      window is open at now; a closed or merged hold, and a window passed with no veto, none
    - `hold`: from each build candidate (an item with a start record) to each open
      `shipmill-hold` issue of its repo's kept listing (D-15, D-207)
    - `part_of`: a sub-issue to its parent, an item to its project, and a `goal-plan` plan whose
      plan pair names `G-n` to that goal (`plan_goal`)
    - `closes`: a pull request that closes an issue to that issue"""
    found: dict[tuple[ItemRef, ItemRef, EdgeType], Edge] = {}

    def add(src: ItemRef, dst: ItemRef, kind: EdgeType) -> None:
        if src != dst:
            found.setdefault((src, dst, kind), Edge(src, dst, kind))

    parents: dict[ItemRef, set[ItemRef]] = {}
    for ref, row in facts.items():
        if row.parent is not None:
            parents.setdefault(row.parent, set()).add(ref)
        parents.setdefault(ref, set()).update(row.children)
    stacked = {r: {on.casefold() for on in ons} for r, ons in (stacks or {}).items()}
    bases = {
        r: {ItemRef.parse(h.on) for h in starts[r].holds if h.on.casefold() in ons}
        for r, ons in stacked.items()
        if r in starts
    }
    for ref in sorted(facts):
        row = facts[ref]
        skip = parents.get(ref, set()) | bases.get(ref, set())
        for dst in (*row.waits_on, *held_by_comments(row, bot_login)):
            if dst not in skip:
                add(ref, dst, EdgeType.WAITS_ON)
        if row.parent is not None:
            add(ref, row.parent, EdgeType.PART_OF)
        for child in row.children:
            add(child, ref, EdgeType.PART_OF)
        if row.project is not None:
            add(ref, row.project, EdgeType.PART_OF)
        goal = plan_goal(row, bot_login) if row.kind is Kind.ISSUE else None
        if goal is not None:
            add(ref, ItemRef(ref.repo, goal=goal), EdgeType.PART_OF)
        for pull in row.closes:
            add(pull, ref, EdgeType.CLOSES)
    shelf = {repo.casefold(): listing for repo, listing in listings.items()}
    for ref in sorted(starts):
        members = parents.get(ref, set())
        ons = stacked.get(ref, set())
        for hold in starts[ref].holds:
            on, kind = ItemRef.parse(hold.on), HOLD_TYPES.get(str(hold.kind))
            if kind is EdgeType.WAITS_ON and hold.state == OPEN:
                if hold.on.casefold() in ons and hold.pr is not None:
                    add(ref, ItemRef(on.repo, hold.pr), EdgeType.STACK)
                elif on not in members:
                    add(ref, on, EdgeType.WAITS_ON)
            elif kind is EdgeType.VETO:  # S-130-5: a standing veto, or a window still open at now
                if hold.vetoed is not None or (hold.until is not None and now < hold.until):
                    add(ref, on, kind)
            elif kind is not None and kind is not EdgeType.WAITS_ON and hold.state == OPEN:
                add(ref, on, kind)
        listing = shelf.get(ref.repo.casefold())
        for number, item in sorted(listing.items.items()) if listing is not None else ():
            if item.kind is Kind.ISSUE and label.HOLD in item.labels:
                add(ref, ItemRef(ref.repo, number), EdgeType.HOLD)
    return tuple(sorted(found.values(), key=lambda e: e.key))


def is_open(found: Facts | None) -> bool:
    """Whether a node is read and open: an issue or pull request open, a goal neither met nor
    dropped; an unread one is neither open nor closed, and a walk passes it no more than a closed"""
    if isinstance(found, ItemFacts):
        return found.open
    return isinstance(found, GoalFacts) and found.state is None


GITHUB = "https://github.com"


def url_of(ref: ItemRef, kind: Kind | None) -> str | None:
    """Spec 162 section 9: an item's page on GitHub, `/pull/N` for a pull request and `/issues/N`
    otherwise (GitHub sends an issue's page of a pull request on to it); None for a goal"""
    if ref.goal is not None:
        return None
    return f"{GITHUB}/{ref.repo}/{'pull' if kind is Kind.PULL else 'issues'}/{ref.number}"


@dataclasses.dataclass(frozen=True, slots=True)
class Shown:
    """Spec 162 section 9: what an expanded node shows of its take: its holder worked out from its
    conditions, whether it is ready, and its conditions"""

    holder: Holder | None
    ready: bool
    conditions: tuple[ItemCondition, ...]


def node_of(ref: ItemRef, found: Facts | None, shown: Shown | None, placed: Placed) -> Node:
    """One node from what the read path gave for it: its kind, title, url, sorted labels and
    whether it is open, its state, and for an expanded node (shown) its holder, `ready` and
    conditions, else the holder its state names (section 9); an item it couldn't read, or one not
    among the facts in hand, unread with why"""
    truncated = shown is None
    ready = None if shown is None else shown.ready
    conditions = () if shown is None else shown.conditions
    if found is None or isinstance(found, Unread):
        why = "not among the facts in hand" if found is None else found.why
        kind = Kind.GOAL if ref.goal is not None else None
        return Node(kind, None, url_of(ref, kind), (), None, None, None, ready, conditions, truncated, why)
    state, own = placed
    opened = is_open(found)
    holder = own if shown is None else shown.holder
    holder = holder if opened else None
    if isinstance(found, GoalFacts):
        return Node(Kind.GOAL, found.text, None, (), opened, state, holder, ready, conditions, truncated)
    labels = tuple(sorted(found.labels.names))
    url = url_of(ref, found.kind)
    return Node(found.kind, found.title, url, labels, found.open, state, holder, ready, conditions, truncated)


def cycles(edges: Sequence[Edge], refs: Sequence[ItemRef], root: ItemRef) -> set[tuple[object, ...]]:
    """Section 2: the back edges a depth-first search finds, per family (the blocking edges, then
    the `part_of` edges): from the root along the family's edges in their sorted order, then from
    each node not yet visited, in `ItemRef` order"""
    found: set[tuple[object, ...]] = set()
    for family in (lambda e: e.type.blocking, lambda e: e.type is EdgeType.PART_OF):
        out: dict[ItemRef, list[Edge]] = {}
        for edge in edges:
            if family(edge):
                out.setdefault(edge.src, []).append(edge)
        state: dict[ItemRef, bool] = {}  # True while on the search's path, False once left
        for start in (root, *refs):
            if start in state:
                continue
            state[start] = True
            path = [(start, iter(out.get(start, ())))]
            while path:
                ref, ahead = path[-1]
                step = next(ahead, None)
                if step is None:
                    state[ref] = False
                    path.pop()
                elif state.get(step.dst) is True:
                    found.add(step.key)
                elif step.dst not in state:
                    state[step.dst] = True
                    path.append((step.dst, iter(out.get(step.dst, ()))))
    return found


type Holders = Mapping[ItemRef, Holder | None]
type TakeOf = Callable[[ItemRef, Holders], Take]
type ConditionsOf = Callable[[ItemRef, Take], tuple[ItemCondition, ...]]


class Resolved(Mapping[ItemRef, Holder | None]):
    """Section 9: the holders a node's take reads for the items its entries are on, each worked
    out when asked (`holder`), so the holders are worked out from the ends of the blocking edges
    inward; an item reached over an edge that closes a cycle reads the holder its state names"""

    def __init__(
        self,
        ref: ItemRef,
        holder: Callable[[ItemRef], Holder | None],
        state: Callable[[ItemRef], Holder | None],
        cycled: Collection[tuple[ItemRef, ItemRef]],
    ) -> None:
        self._ref = ref
        self._holder = holder
        self._state = state
        self._cycled = cycled

    def __getitem__(self, on: ItemRef) -> Holder | None:
        return self._state(on) if (self._ref, on) in self._cycled else self._holder(on)

    def __iter__(self) -> Iterator[ItemRef]:
        return iter(())  # it lists no item ahead: each is worked out only when asked

    def __len__(self) -> int:
        return 0

    def __bool__(self) -> bool:
        return True  # it answers every item asked, though it lists none


def graph(
    facts: Mapping[ItemRef, Facts],
    edges: Iterable[Edge],
    root: ItemRef,
    take_of: TakeOf,
    *,
    as_of: dt.datetime,
    detail: Detail | None = None,
    placed: Mapping[ItemRef, Placed] | None = None,
    conditions_of: ConditionsOf | None = None,
) -> ItemGraph:
    """S-162-5 to S-162-8, spec 162 section 2: root's graph from what it is given, reading nothing
    (`built`'s graph)"""
    return built(facts, edges, root, take_of, as_of=as_of, detail=detail, placed=placed, conditions_of=conditions_of)[0]


def built(
    facts: Mapping[ItemRef, Facts],
    edges: Iterable[Edge],
    root: ItemRef,
    take_of: TakeOf,
    *,
    as_of: dt.datetime,
    detail: Detail | None = None,
    placed: Mapping[ItemRef, Placed] | None = None,
    conditions_of: ConditionsOf | None = None,
) -> tuple[ItemGraph, Mapping[ItemRef, Take]]:
    """S-162-5 to S-162-8, spec 162 section 2: root's graph from what it is given, reading nothing,
    and each expanded node's take.

    Three walks from the root, each along its own types and only through open nodes, visit a
    node once: waits (blocking edges forward), waited by (blocking edges backward) and members
    (`part_of` edges backward; for a goal root, a closed plan passes to its open members labelled
    `project`). A node is at the depth of the walk that first reached it; one below `DEPTH` is
    expanded (`take_of` gives its take), and one at the cap is truncated and followed no further.
    Truncated too: the root's ancestors (`part_of` forward), the pull requests that close the
    root or an expanded member (and for a pull request root the issues it closes), and each item
    an expanded node's take names that no walk reached. The graph holds every given edge between
    two of its nodes, `cycle` set on each back edge (`cycles`), all in their sorted orders.

    Section 9 (#4046): placed gives each node's state and the holder its state names; an expanded
    node shows `ready` and its conditions (conditions_of, by default its take's entries less the
    gate's queue's) and its holder is the `who` of its first condition in S-094-5's order. take_of
    reads the holders of the items its entries are on, worked out by this same rule from the ends
    of the blocking edges inward, an edge that closes a cycle reading its end's state holder"""
    placed = placed or {}
    kept: dict[tuple[object, ...], Edge] = {}
    for edge in edges:
        kept.setdefault(edge.key, edge)
    ordered = sorted(kept.values(), key=lambda e: e.key)
    ahead: dict[ItemRef, list[Edge]] = {}
    behind: dict[ItemRef, list[Edge]] = {}
    for edge in ordered:
        ahead.setdefault(edge.src, []).append(edge)
        behind.setdefault(edge.dst, []).append(edge)

    def passes(ref: ItemRef) -> bool:
        return ref == root or is_open(facts.get(ref))

    def waits(ref: ItemRef) -> list[ItemRef]:
        return [e.dst for e in ahead.get(ref, ()) if e.type.blocking] if passes(ref) else []

    def waited(ref: ItemRef) -> list[ItemRef]:
        return [e.src for e in behind.get(ref, ()) if e.type.blocking] if passes(ref) else []

    def members(ref: ItemRef) -> list[ItemRef]:
        found = [e.src for e in behind.get(ref, ()) if e.type is EdgeType.PART_OF]
        if passes(ref):
            return found
        plan = facts.get(ref)
        if root.goal is None or not isinstance(plan, ItemFacts):
            return []
        if not any(e.dst == root and e.type is EdgeType.PART_OF for e in ahead.get(ref, ())):
            return []
        return [r for r in found if is_open(m := facts.get(r)) and label_registry.PROJECT in labels_of(m)]

    depth: dict[ItemRef, int] = {root: 0}
    reached: list[set[ItemRef]] = []
    for step in (waits, waited, members):
        seen, level, at = {root}, [root], 0
        while level:
            at += 1
            following: list[ItemRef] = []
            for ref in level:
                if depth[ref] >= DEPTH:
                    continue
                for other in step(ref):
                    if other not in seen:
                        seen.add(other)
                        depth.setdefault(other, at)
                        following.append(other)
            level = following
        reached.append(seen)
    expanded = sorted(r for r, d in depth.items() if d < DEPTH)
    held = set(depth)

    def bring(ref: ItemRef) -> None:
        held.add(ref)

    level = [root]
    for _ in range(DEPTH):  # ancestors: part_of forward from the root, one node each
        level = [e.dst for r in level for e in ahead.get(r, ()) if e.type is EdgeType.PART_OF and e.dst not in held]
        for ref in level:
            bring(ref)
    for ref in sorted({root, *(r for r in reached[2] if depth[r] < DEPTH)}):  # closers
        for edge in behind.get(ref, ()):
            if edge.type is EdgeType.CLOSES:
                bring(edge.src)
    root_facts = facts.get(root)
    if isinstance(root_facts, ItemFacts) and root_facts.kind is Kind.PULL:
        for edge in ahead.get(root, ()):
            if edge.type is EdgeType.CLOSES:
                bring(edge.dst)
    # the items a take names don't hang on the holders it reads, so a first pass with none names them
    for ref in expanded:
        for because in take_of(ref, {}).because:
            if because.on is not None:
                bring(because.on)
    refs = sorted(held)
    inside = [e for e in ordered if e.src in held and e.dst in held]
    closing = cycles(inside, refs, root)
    cycled = {(e.src, e.dst) for e in inside if e.key in closing and e.type.blocking}
    wanted = set(expanded)
    say = conditions_of or (lambda ref, take: conditions_of_take(take, is_open(facts.get(ref))))

    def state_holder(ref: ItemRef) -> Holder | None:
        return placed.get(ref, (None, None))[1] if is_open(facts.get(ref)) else None

    takes: dict[ItemRef, Take] = {}
    shown: dict[ItemRef, Shown] = {}
    working: set[ItemRef] = set()

    def holder(ref: ItemRef) -> Holder | None:
        if ref in shown:
            return shown[ref].holder
        if ref not in wanted or ref in working:  # a truncated node, or a loop the cycle flags missed
            return state_holder(ref)
        working.add(ref)
        take = take_of(ref, Resolved(ref, holder, state_holder, cycled))
        working.discard(ref)
        opened = is_open(facts.get(ref))
        conditions = say(ref, take)
        takes[ref] = take
        shown[ref] = Shown(
            holder_of(conditions, state_holder(ref), opened), ready_of(take, opened, conditions), conditions
        )
        return shown[ref].holder

    for ref in expanded:
        holder(ref)
    nodes = {r: node_of(r, facts.get(r), shown.get(r), placed.get(r, (None, None))) for r in refs}
    edged = tuple(dataclasses.replace(e, cycle=e.key in closing) for e in inside)
    return ItemGraph(root, as_of, nodes, edged, detail if detail is not None else Detail()), takes


def labels_of(found: Facts | None) -> Labels:
    """An item's labels as its row holds them; none for a goal or an unread item"""
    return found.labels if isinstance(found, ItemFacts) else Labels()
