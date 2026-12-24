"""Spec 163 (D-214), D-220 (7): the graph's filters, `items show --view`'s parts of the item graph,
each a pure function from the graph to a graph of the same shape that either format then prints.
Lifted beside `ItemGraph` from `present.py` (P-4), with the walk they share with the graph's text
trees, and `views.GraphView` renamed `ItemGraphFilter` (P-1), so "view" names one thing (spec
166 build 4); the trees themselves are the graph's view's, in `views/items_show.py` (P-3)"""

from collections.abc import Callable, Iterable, Mapping
from enum import StrEnum

from shipmill.domain.items.graph import Edge, EdgeType, ItemGraph
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef


class ItemGraphFilter(StrEnum):
    """S-163-1: the `--view` names of `items show N` and `items show G-n`, in this order; `tree`,
    the whole graph, is the default"""

    TREE = "tree"
    TAKE = "take"
    WAITS = "waits"
    WAITED_BY = "waited-by"
    MEMBERS = "members"


# -- spec 162 section 5: the walk from the root that the text's trees print and a filter keeps


def passes(graph: ItemGraph, ref: ItemRef) -> bool:
    """A tree goes on through the root and an open expanded node alone"""
    node = graph.nodes[ref]
    return ref == graph.root or (node.open is True and not node.truncated)


type TreeStep = Callable[[ItemGraph, ItemRef], list[tuple[Edge, ItemRef]]]


def walked(graph: ItemGraph, step: TreeStep, under: bool = False) -> list[tuple[int, Edge, ItemRef, str]]:
    """Section 5: one tree from the root along step, through open expanded nodes, as its lines'
    depth, edge, node and mark; a node seen before in the tree comes again with `(seen)` and
    nothing under it; with under, each member's closing pull requests come under it. The tree
    the graph's view prints and the part of the graph a filter keeps (spec 163)"""
    found: list[tuple[int, Edge, ItemRef, str]] = []
    seen = {graph.root}

    def visit(ref: ItemRef, depth: int) -> None:
        for edge, other in step(graph, ref):
            mark = "(cycle)" if edge.cycle else ""
            if other in seen:
                found.append((depth, edge, other, f"{mark} (seen)".strip()))
                continue
            seen.add(other)
            found.append((depth, edge, other, mark))
            if under:
                for closer in graph.edges:
                    if closer.type is EdgeType.CLOSES and closer.dst == other:
                        found.append((depth + 1, closer, closer.src, ""))
            if passes(graph, other) or member_project(graph, ref, other):
                visit(other, depth + 1)

    visit(graph.root, 1)
    return found


def ahead(graph: ItemGraph, ref: ItemRef) -> list[tuple[Edge, ItemRef]]:
    """The `waits on` tree's step: the blocking edges out of ref"""
    return [(e, e.dst) for e in graph.edges if e.src == ref and e.type.blocking]


def behind(graph: ItemGraph, ref: ItemRef) -> list[tuple[Edge, ItemRef]]:
    """The `waited by` tree's step: the blocking edges into ref"""
    return [(e, e.src) for e in graph.edges if e.dst == ref and e.type.blocking]


def members(graph: ItemGraph, ref: ItemRef) -> list[tuple[Edge, ItemRef]]:
    """The `members` tree's step: the `part_of` edges into ref; past a node that doesn't pass (a
    goal's closed plan), its open members labelled project alone"""
    found = [(e, e.src) for e in graph.edges if e.dst == ref and e.type is EdgeType.PART_OF]
    if ref == graph.root or passes(graph, ref):
        return found
    return [(e, r) for e, r in found if graph.nodes[r].open is True and "project" in graph.nodes[r].labels]


def member_project(graph: ItemGraph, parent: ItemRef, ref: ItemRef) -> bool:
    """Section 2's members walk, for a goal root: a closed plan of the goal passes to its open
    members labelled project"""
    return (
        graph.root.goal is not None
        and parent == graph.root
        and graph.nodes[ref].open is False
        and graph.nodes[ref].kind is Kind.ISSUE
    )


# -- spec 163 (D-214): the filters, each a pure function from the graph to a graph of the same shape


def kept(graph: ItemGraph, edges: Iterable[Edge], refs: Iterable[ItemRef] = ()) -> ItemGraph:
    """Spec 163 section 1: the graph with the same root, `as_of` and `detail`, the given
    edges and their ends, the root and refs as nodes, each node and edge whole and in the whole
    graph's order"""
    keys = {e.key for e in edges}
    ends = {graph.root, *refs, *(r for e in graph.edges if e.key in keys for r in (e.src, e.dst))}
    return ItemGraph(
        graph.root,
        graph.as_of,
        {r: n for r, n in graph.nodes.items() if r in ends},
        tuple(e for e in graph.edges if e.key in keys),
        graph.detail,
    )


def view_tree(graph: ItemGraph) -> ItemGraph:
    """S-163-2: the whole graph, all four questions"""
    return graph


# spec 162 section 4: the edge a take's entry names, by its clause: out of the node, a blocking
# clause's own type (a blocker's `waits_on`, or `stack` on a stack base), an unread relation's
# (`waits_on`, or `part_of` for an unread parent); then into it, `part_of` from a sub-issue and
# `closes` from a pull request in progress
NAMED_BY: Mapping[str, tuple[EdgeType, ...]] = {
    "blocker": (EdgeType.WAITS_ON, EdgeType.STACK),
    "stack": (EdgeType.STACK, EdgeType.WAITS_ON),
    "spec": (EdgeType.SPEC,),
    "hold": (EdgeType.HOLD,),
    "revert": (EdgeType.REVERT,),
    "veto": (EdgeType.VETO,),
    "unread": (EdgeType.WAITS_ON, EdgeType.PART_OF),
}


def named_edge(graph: ItemGraph, clause: str, on: ItemRef) -> Edge | None:
    """The one edge between the root and on that the root's take entry of clause names; None
    when the graph has none of them"""
    out = {e.type: e for e in graph.edges if e.src == graph.root and e.dst == on}
    into = {e.type: e for e in graph.edges if e.src == on and e.dst == graph.root}
    for kind in NAMED_BY.get(clause, ()):
        if kind in out:
            return out[kind]
    for kind in (EdgeType.PART_OF, EdgeType.CLOSES):
        if kind in into:
            return into[kind]
    return None


def view_take(graph: ItemGraph) -> ItemGraph:
    """S-163-2, question 1: the root and, for each `because` entry of its take whose `on` is set,
    that node and the edge spec 162 section 4 names for it; an entry with `on` null keeps nothing"""
    take = graph.nodes[graph.root].take
    named = [] if take is None else [b for b in take.because if b.on is not None and b.on in graph.nodes]
    refs = [b.on for b in named if b.on is not None]
    edges = [e for b in named if b.on is not None and (e := named_edge(graph, b.clause, b.on)) is not None]
    return kept(graph, edges, refs)


def view_waits(graph: ItemGraph) -> ItemGraph:
    """S-163-2, question 3: the blocking edges reachable forward from the root, and their nodes"""
    return kept(graph, (e for _, e, _, _ in walked(graph, ahead)))


def view_waited_by(graph: ItemGraph) -> ItemGraph:
    """S-163-2, question 2: the blocking edges reachable backward into the root, and their nodes"""
    return kept(graph, (e for _, e, _, _ in walked(graph, behind)))


def view_members(graph: ItemGraph) -> ItemGraph:
    """S-163-2, question 4: the `part_of` edges reachable backward into the root, their nodes, and
    the `closes` edges into the root and into each member, with the pull requests that close them"""
    joined = [e for _, e, _, _ in walked(graph, members) if e.type is EdgeType.PART_OF]
    closed = {graph.root, *(e.src for e in joined)}
    return kept(graph, [*joined, *(e for e in graph.edges if e.type is EdgeType.CLOSES and e.dst in closed)])
