"""v2's output model (spec 166 section 9, `docs/v2-architecture.md` section 2's output rule): one
`View(model, text=(...))` per result type, naming the fields its text shows, one labelled line per
field, which the generic renderer `present` prints knowing no field (P-1). A result type with no
view is a test failure.

The graph's view, `GRAPH`, declares a text exception beside section 2's three (P-3, the choice in
section 11.1, D-220 (7)): the graph prints as the trees of its edges from the root (D-213,
D-214), lifted here from `present.py`. Its lines are the graph's words as they are; `present`
escapes each line's control characters as it prints it, as it escapes a field's text.

The names of `items show --view`'s graph filters are `domain.graph_filter.ItemGraphFilter`, beside
`ItemGraph`, so "view" names one thing; this module declares none"""

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain.graph import EdgeType, ItemGraph, Node, Take
from shipmill.domain.graph_filter import TreeStep, ahead, behind, members, walked
from shipmill.domain.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import Done
from shipmill.ops.result import Result

type Lines[T] = Callable[[T, tuple[str, ...]], list[str]]
"""A text exception: the result and the tree headings the reader asked for, to its text's lines,
each without its line end and unescaped"""


@dataclass(frozen=True)
class View[T]:
    """What a person reads of a result type: `text`, the fields its text shows, one labelled line
    each in this order; or, for a view declaring a text exception, its `exception`'s lines, which
    read the fields `text` names"""

    model: type[T]
    text: tuple[str, ...]
    exception: Lines[T] | None = None

    def __post_init__(self) -> None:
        if not dataclasses.is_dataclass(self.model):
            raise TypeError(f"a view's model is a result type, a dataclass, not {self.model!r}")
        names = [f.name for f in dataclasses.fields(self.model)]
        if not self.text or len(set(self.text)) != len(self.text):
            raise TypeError(f"{self.model.__name__}'s view names each field its text shows once, not {self.text!r}")
        unknown = [name for name in self.text if name not in names]
        if unknown:
            raise TypeError(f"{self.model.__name__}'s view names {unknown}, which are none of its fields {names}")

    @staticmethod
    def of(answer: object) -> View[Any]:
        """The view of answer's own type; a TypeError naming the type when it has none"""
        found = VIEWS.get(type(answer))
        if found is None:
            raise TypeError(f"a {type(answer).__name__} has no view: views.py declares one per result type")
        return found


# -- spec 162 section 5: the graph as text, the graph view's declared exception (P-3)


def none_or(value: str | None) -> str:
    """A word that may be null: itself, or `none`"""
    return "none" if value is None else value


def taken(node: Node) -> str:
    """`take=<answer>/<action>`, or `take=-` for a truncated node"""
    return "take=-" if node.take is None else f"take={node.take.answer.value}/{node.take.action.value}"


def status(node: Node) -> list[str]:
    """#3177: a node's state and holder words on a text line: `closed` alone for a closed node,
    where both are null; a pull request's null state left out, as its take says where it stands;
    else its state and its holder, `none` for null"""
    if node.open is False:
        return ["closed"]
    state = [] if node.state is None and node.kind is Kind.PULL else [none_or(node.state)]
    return [*state, none_or(None if node.holder is None else node.holder.value)]


def tree_line(graph: ItemGraph, edge_type: EdgeType, ref: ItemRef, depth: int, clears: str | None, mark: str) -> str:
    """Section 5: one tree line, two spaces per depth: the edge's type, the node's ref (`#N` in the
    root's repo), its state, holder and take, the edge's clears, its needs and labels when not
    empty, then truncated, cycle, unread or seen, then its title"""
    node = graph.nodes[ref]
    words = [edge_type.value, ref.shown(graph.root), *status(node), taken(node)]
    if clears is not None:
        words.append(clears)
    if node.needs:
        words.append("needs=" + "; ".join(node.needs))
    if node.labels:
        words.append("[" + ", ".join(node.labels) + "]")
    if node.truncated:
        words.append("(truncated)")
    if mark:
        words.append(mark)
    if node.unread is not None:
        words.append(f"(unread: {node.unread})")
    if node.title is not None:
        words.append(node.title)
    return "  " * depth + " ".join(words)


def tree(graph: ItemGraph, step: TreeStep, under: bool = False) -> list[str]:
    """Section 5: the tree's lines, two spaces per depth"""
    return [tree_line(graph, e.type, ref, depth, e.clears, mark) for depth, e, ref, mark in walked(graph, step, under)]


def graph_lines(graph: ItemGraph, asked: tuple[str, ...] = ()) -> list[str]:
    """S-162-18, spec 162 section 5: the root's line, its take line and one line per `because`
    entry; the `waits on`, `members` and `waited by` trees under their headings; the `part of`,
    `closed by`, `closes` (a pull request root) and `by` (a goal root) lines, each left out when
    empty, but a tree heading the reader asked for (asked, such as `members` for the members
    view), which reads `<heading>: none` when empty (#3177). No cache line (D-216). It reads the
    graph alone"""
    root = graph.nodes[graph.root]
    title = "" if root.title is None else f" {root.title}"
    kind = "none" if root.kind is None else root.kind.value
    printed = [" ".join([str(graph.root), kind, *status(root), taken(root)]) + title]
    if root.take is not None:
        printed += take_lines(root.take, graph.root)
    for heading, step, under in (("waits on", ahead, False), ("members", members, True), ("waited by", behind, False)):
        lines = tree(graph, step, under)
        if lines:
            printed += [f"{heading}:", *lines]
        elif heading in asked:
            printed.append(f"{heading}: none")
    ancestors: list[ItemRef] = []
    level = [graph.root]
    while level:
        level = sorted(
            {e.dst for r in level for e in graph.edges if e.src == r and e.type is EdgeType.PART_OF}
            - {graph.root, *ancestors}
        )
        ancestors += level
    named = (
        ("part of", ancestors),
        ("closed by", [e.src for e in graph.edges if e.type is EdgeType.CLOSES and e.dst == graph.root]),
        ("closes", [e.dst for e in graph.edges if e.type is EdgeType.CLOSES and e.src == graph.root]),
    )
    for heading, refs in named:
        if refs:
            printed.append(f"{heading}: " + ", ".join(r.shown(graph.root) for r in refs))
    if graph.root.goal is not None and graph.detail.by is not None:
        printed.append(f"by: {graph.detail.by}")
    return printed


def take_lines(take: Take, root: ItemRef) -> list[str]:
    """S-162-18: a take's line and one line per `because` entry (its clause, the item it is on,
    why, what clears it and who), as the graph's text prints the root's; `claim N --build` prints
    a take that holds it the same way (S-161-37), through `present.printed`"""
    when = "" if take.when is None else f" when={take.when.isoformat()}"
    printed = [f"take: {take.answer.value} {take.action.value}{when}"]
    for b in take.because:
        on = "" if b.on is None else f" {b.on.shown(root)}"
        printed.append(f"  {b.clause}{on}: {b.reason}; clears {b.clears}; who {b.who.value}")
    return printed


# -- one view per result type

GRAPH = View(ItemGraph, text=("root", "nodes", "edges", "detail"), exception=graph_lines)
"""`items show`'s answer: the trees of the graph's edges, a declared text exception (P-3)"""

RESULT = View(Result, text=("command", "refusals"))
"""v2's base result (O-1): its command and the refusals that stopped it"""

DONE = View(Done, text=("touched", "wrote"))
"""An operation's result (O-3): what it wrote on and its writes"""

VIEWS: Mapping[type, View[Any]] = {view.model: view for view in (GRAPH, RESULT, DONE)}
"""Each result type's one view"""
