"""Spec 161, D-201, refined by D-213 for the graph (spec 162 section 5): the renderer of the read
commands' answers. `json_of` is generic and knows no field: it serializes every field of an
answer, named as the answer names it, nothing added, dropped or renamed. `graph_text` prints a
`model.ItemGraph` as text: it knows the graph's shape (its nodes, edges and take), which a tree
of it needs, and no view (spec 163).

Spec 163 (D-214): the views, `view_<name>` for each `ItemGraphFilter`, each a pure function from
the graph to a graph of the same shape that either format then prints. They and the walk they
share with `graph_text`'s trees moved into `domain.graph_filter` (spec 166 build 4, P-4); this
module imports each name back, so a view's tree prints as the whole graph's.

It reads nothing: no GitHub, no cache, no clock (S-161-16). A command builds its answer, picks
its format with `chosen` and prints `render`'s string.
"""

import dataclasses
import json
import re
from collections.abc import Iterable, Mapping
from enum import Enum, StrEnum

from shipmill.domain.graph_filter import NAMED_BY as NAMED_BY
from shipmill.domain.graph_filter import TreeStep as Step
from shipmill.domain.graph_filter import ahead as ahead
from shipmill.domain.graph_filter import behind as behind
from shipmill.domain.graph_filter import kept as kept
from shipmill.domain.graph_filter import member_project as member_project
from shipmill.domain.graph_filter import members as members
from shipmill.domain.graph_filter import named_edge as named_edge
from shipmill.domain.graph_filter import passes as passes
from shipmill.domain.graph_filter import view_members as view_members
from shipmill.domain.graph_filter import view_take as view_take
from shipmill.domain.graph_filter import view_tree as view_tree
from shipmill.domain.graph_filter import view_waited_by as view_waited_by
from shipmill.domain.graph_filter import view_waits as view_waits
from shipmill.domain.graph_filter import walked as walked
from shipmill.model import EdgeType, ItemGraph, ItemRef, Kind, Node, Take


class Format(StrEnum):
    """S-161-22: how a read command prints its answer"""

    JSON = "json"
    TEXT = "text"


def chosen(*, as_json: bool, as_text: bool, tty: bool) -> Format:
    """S-161-22: `--json` or `--text` when given, else JSON when stdout is not a terminal (an
    agent, a script, a pipe) and text when it is. The CLI refuses the two flags together"""
    if as_json and as_text:
        raise ValueError("--json and --text are refused together")
    if as_json:
        return Format.JSON
    if as_text:
        return Format.TEXT
    return Format.TEXT if tty else Format.JSON


def plain(value: object) -> object:
    """A field's value as JSON holds it: an enum its value, a moment or a date its ISO text, a
    value the model spells as text (its class defines `__str__`, as an item's ref) that text, any
    other dataclass its fields, a mapping an object, a sequence a list"""
    if isinstance(value, Enum):
        return plain(value.value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if "__str__" in type(value).__dict__:
            return str(value)
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        found = {key_of(k): plain(v) for k, v in value.items()}
        if len(found) != len(value):
            raise TypeError("an answer's mapping prints each key as its own text, so no two keys print as one")
        return found
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    raise TypeError(f"an answer's field holds a {type(value).__name__}, which has no JSON form")


def key_of(key: object) -> str:
    """S-162-2: a mapping's key as JSON holds it: text as it is, and a value the model spells as
    text (an item's ref, so a graph's `nodes` print keyed `owner/name#N`) that text; any other key
    is refused"""
    if isinstance(key, str):
        return key
    if dataclasses.is_dataclass(key) and not isinstance(key, type) and "__str__" in type(key).__dict__:
        return str(key)
    raise TypeError(f"an answer's mapping is keyed by text, or a value spelled as text, not a {type(key).__name__}")


def json_of(answer: object) -> dict[str, object]:
    """S-161-19: every field of the answer, in its order, named as the answer names it"""
    found = plain(answer)
    if not isinstance(found, dict) or "__str__" in type(answer).__dict__:
        raise TypeError(f"a {type(answer).__name__} is no answer: an answer is a dataclass of fields")
    return found


# a control character in a text an outsider wrote (a title, a reason) would start a new line or
# move the terminal's cursor, a bidirectional control would reorder what follows it on the line,
# a line or paragraph separator would break it and a zero-width character would hide in it: each
# prints escaped, as JSON escapes it
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
SHORT = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def escaped(text: str) -> str:
    """Text on one line: each control character as its JSON escape (`\\n`, `\\u001b`)"""
    return CONTROL.sub(lambda m: SHORT.get(m.group(), f"\\u{ord(m.group()):04x}"), text)


def shown(value: object) -> str:
    """One field's JSON value on a text line: text as it is, its control characters escaped;
    `none` for null or an empty list; a list of scalars joined by `, ` when no item holds a
    comma, so the list reads one way; anything else its compact JSON"""
    if value is None:
        return "none"
    if isinstance(value, str):
        return escaped(value)
    if isinstance(value, list) and all(v is None or isinstance(v, (str, int, float, bool)) for v in value):
        if not value:
            return "none"
        if not any(isinstance(v, str) and "," in v for v in value):
            return ", ".join(shown(v) for v in value)
    return json.dumps(value, separators=(", ", ": "))


# -- spec 162 section 5: the graph as text


def taken(node: Node) -> str:
    """`take=<answer>/<action>`, or `take=-` for a truncated node"""
    return "take=-" if node.take is None else f"take={node.take.answer.value}/{node.take.action.value}"


def status(node: Node) -> list[str]:
    """#3177: a node's state and holder words on a text line: `closed` alone for a closed node,
    where both are null; a pull request's null state left out, as its take says where it stands;
    else its state and its holder, `none` for null"""
    if node.open is False:
        return ["closed"]
    state = [] if node.state is None and node.kind is Kind.PULL else [shown(node.state)]
    return [*state, shown(plain(node.holder))]


def tree_line(graph: ItemGraph, edge_type: EdgeType, ref: ItemRef, depth: int, clears: str | None, mark: str) -> str:
    """Section 5: one tree line, two spaces per depth: the edge's type, the node's ref (`#N` in the
    root's repo), its state, holder and take, the edge's clears, its needs and labels when not
    empty, then truncated, cycle, unread or seen, then its title"""
    node = graph.nodes[ref]
    words = [edge_type.value, ref.shown(graph.root), *status(node), taken(node)]
    if clears is not None:
        words.append(escaped(clears))
    if node.needs:
        words.append("needs=" + "; ".join(escaped(n) for n in node.needs))
    if node.labels:
        words.append("[" + ", ".join(escaped(label) for label in node.labels) + "]")
    if node.truncated:
        words.append("(truncated)")
    if mark:
        words.append(mark)
    if node.unread is not None:
        words.append(f"(unread: {escaped(node.unread)})")
    if node.title is not None:
        words.append(escaped(node.title))
    return "  " * depth + " ".join(words) + "\n"


def tree(graph: ItemGraph, step: Step, under: bool = False) -> list[str]:
    """Section 5: the tree's lines, two spaces per depth"""
    return [tree_line(graph, e.type, ref, depth, e.clears, mark) for depth, e, ref, mark in walked(graph, step, under)]


def graph_text(graph: ItemGraph, asked: Iterable[str] = ()) -> str:
    """S-162-18, spec 162 section 5: the root's line, its take line and one line per `because`
    entry; the `waits on`, `members` and `waited by` trees under their headings; the `part of`,
    `closed by`, `closes` (a pull request root) and `by` (a goal root) lines, each left out when
    empty, but a tree heading the reader asked for (asked, such as `members` for the members
    view), which reads `<heading>: none` when empty (#3177). No cache line (D-216). It reads the
    graph alone"""
    root = graph.nodes[graph.root]
    title = "" if root.title is None else f" {escaped(root.title)}"
    kind = "none" if root.kind is None else root.kind.value
    head = " ".join([str(graph.root), kind, *status(root), taken(root)]) + f"{title}\n"
    printed = [head]
    if root.take is not None:
        printed += take_lines(root.take, graph.root)
    for heading, step, under in (("waits on", ahead, False), ("members", members, True), ("waited by", behind, False)):
        lines = tree(graph, step, under)
        if lines:
            printed += [f"{heading}:\n", *lines]
        elif heading in asked:
            printed.append(f"{heading}: none\n")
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
            printed.append(f"{heading}: " + ", ".join(r.shown(graph.root) for r in refs) + "\n")
    if graph.root.goal is not None and graph.detail.by is not None:
        printed.append(f"by: {escaped(graph.detail.by)}\n")
    return "".join(printed)


def take_lines(take: Take, root: ItemRef) -> list[str]:
    """S-162-18: a take's line and one line per `because` entry (its clause, the item it is on,
    why, what clears it and who), as the graph's text prints the root's; `claim N --build` prints
    a take that holds it the same way (S-161-37)"""
    when = "" if take.when is None else f" when={take.when.isoformat()}"
    printed = [f"take: {take.answer.value} {take.action.value}{when}\n"]
    for b in take.because:
        on = "" if b.on is None else f" {b.on.shown(root)}"
        reason, clears = escaped(b.reason), escaped(b.clears)
        printed.append(f"  {escaped(b.clause)}{on}: {reason}; clears {clears}; who {b.who.value}\n")
    return printed


# spec 161 section 10 (D-217): the line `progress N --holds` writes before the still-open list
STILL_OPEN = "Still open, as shipmill read them when it wrote this comment:"


def still_open(graph: ItemGraph) -> list[ItemRef]:
    """Spec 161 section 10: each open or unread node at the end of a blocking edge out of the
    root, then each direct member of the root over `part_of`, once each, in the graph's order"""
    ends = [e.dst for e in graph.edges if e.src == graph.root and e.type.blocking]
    ends += [e.src for e in graph.edges if e.dst == graph.root and e.type is EdgeType.PART_OF]
    return [r for r in dict.fromkeys(ends) if r in graph.nodes and graph.nodes[r].open is not False]


def holds_text(graph: ItemGraph) -> str:
    """Spec 161 section 10: the still-open list `progress N --holds` appends to a status
    comment: `STILL_OPEN` and one line per node `still_open` names, with its state (`unread` and
    why for a node that couldn't be read), its holder in a code span, so a login never mentions
    anyone (D-61), and its needs; empty when none is open"""
    found = still_open(graph)
    if not found:
        return ""
    lines = [STILL_OPEN]
    for ref in found:
        node = graph.nodes[ref]
        state = f"unread: {escaped(node.unread)}" if node.unread is not None else shown(node.state)
        holder = "none" if node.holder is None else node.holder.value
        needs = "; ".join(escaped(n) for n in node.needs) or "nothing named"
        lines.append(f"- {ref.shown(graph.root)}: {state}, holder `{holder}`, needs {needs}")
    return "\n".join(lines)


def render(answer: object, how: Format, asked: Iterable[str] = ()) -> str:
    """The answer as the command prints it: its JSON on one line, or a graph's text, asked naming
    the tree headings the text prints even when empty"""
    if how is Format.JSON:
        return json.dumps(json_of(answer), allow_nan=False) + "\n"
    if not isinstance(answer, ItemGraph):
        raise TypeError(f"text prints an item graph, not a {type(answer).__name__}")
    return graph_text(answer, asked)
