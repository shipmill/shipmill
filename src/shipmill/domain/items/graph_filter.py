"""Spec 163 (D-214), D-220 (7): the graph's filters, `items show --view`'s parts of the item graph,
each a pure function from the graph to a graph of the same shape that either format then prints.
Lifted beside `ItemGraph` from `present.py` (P-4), with the walk they share with the graph's text
trees, and `views.GraphView` renamed `ItemGraphFilter` (P-1), so "view" names one thing (spec
166 build 4); the trees themselves are the graph's view's, in `views/items_show.py` (P-3)"""

from collections.abc import Callable, Iterable
from enum import StrEnum

from shipmill.domain.items.graph import Edge, EdgeType, ItemGraph
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef


class ItemGraphFilter(StrEnum):
    """S-163-1, S-163-4 (#4046): the `--view` names of `items show N` and `items show G-n`, in this
    order; `item`, the root and its direct links, is the default, and `tree` the whole graph"""

    ITEM = "item"
    TREE = "tree"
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


def view_item(graph: ItemGraph) -> ItemGraph:
    """S-163-5 (#4046): the item and its direct links: the root, every edge with the root at one
    end, of any type and in either direction, and the node at each such edge's other end"""
    return kept(graph, (e for e in graph.edges if graph.root in (e.src, e.dst)))


def view_tree(graph: ItemGraph) -> ItemGraph:
    """S-163-2: the whole graph"""
    return graph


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
