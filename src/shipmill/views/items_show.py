"""The item graph's view (spec 166 section 9), `items show`'s: a declared text exception (P-3,
D-220 (7)). The graph prints as the trees of its edges from the root (D-213, D-214). Its lines are
the graph's words as they are; `present` escapes each line's control characters as it prints it,
as it escapes a field's text.

The names of `items show --view`'s graph filters are `domain.items.graph_filter.ItemGraphFilter`, beside
`ItemGraph`, so "view" names one thing; this module declares none"""

from shipmill.commands.items_show import ItemsShown, MembersShown
from shipmill.domain.items.graph import EdgeType, ItemGraph, Node, Take
from shipmill.domain.items.graph_filter import TreeStep, ahead, behind, members, walked
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.views.base import View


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


def shown_lines(shown: ItemsShown, asked: tuple[str, ...] = ()) -> list[str]:
    return graph_lines(shown.graph(), asked)


def members_lines(shown: MembersShown, asked: tuple[str, ...] = ()) -> list[str]:
    """`--view members` asks for the members tree, so an empty one is said (#3177)"""
    return graph_lines(shown.graph(), ("members", *asked))


FIELDS = ("root", "nodes", "edges", "detail")

GRAPH = View(ItemsShown, text=FIELDS, exception=shown_lines)
"""`items show`'s answer: the trees of the graph's edges, a declared text exception (P-3)"""

MEMBERS = View(MembersShown, text=FIELDS, exception=members_lines)

VIEWS = (GRAPH, MEMBERS)
