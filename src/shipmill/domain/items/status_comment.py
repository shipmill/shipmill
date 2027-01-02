"""An item's status comment: the one comment a session keeps its progress in, created once and edited
after, so nobody gets an email per step (spec 090)"""

import datetime as dt

from shipmill.domain.items.command_marks import STATUS_PAIR, is_status
from shipmill.domain.items.graph import EdgeType, ItemGraph
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks.agent_marker import carries, stripped
from shipmill.domain.reference import ItemRef

STILL_OPEN = "Still open, as shipmill read them when it wrote this comment:"


def status_text(text: str, now: dt.datetime) -> str:
    """The whole comment, but for the agent marker, which the writer adds"""
    when = now.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")
    return f"{STATUS_PAIR}\nUpdated {when} UTC\n\n{stripped(text).strip()}"


def own_status(thread: Thread) -> Post | None:
    """The writer's status comment on the item, the oldest where there are several. Anyone else's, or
    one without the agent marker, is a person's text (D-62)"""
    mine = (post for post in thread.posts if same_login(post.author.login, thread.viewer))
    return next((post for post in mine if is_status(post.body) and carries(post.body)), None)


def still_open(graph: ItemGraph) -> list[ItemRef]:
    """What holds the root: each open or unread item it waits on, then each of its members, once"""
    ends = [e.dst for e in graph.edges if e.src == graph.root and e.type.blocking]
    ends += [e.src for e in graph.edges if e.dst == graph.root and e.type is EdgeType.PART_OF]
    return [ref for ref in dict.fromkeys(ends) if graph.nodes[ref].open is not False]


def with_holds(text: str, graph: ItemGraph) -> str:
    """The text, and after it one line per item that still holds the root: its state, or why it can't
    be read, its holder in a code span, which mentions nobody, and what it needs: what each of its
    conditions says is missing (spec 162 section 9)"""
    lines = []
    for ref in still_open(graph):
        node = graph.nodes[ref]
        state = str(node.state) if node.unread is None else f"unread: {_on_one_line(node.unread)}"
        holder = "none" if node.holder is None else node.holder.value
        needs = "; ".join(_on_one_line(c.missing) for c in node.conditions) or "nothing named"
        lines.append(f"- {ref.shown(graph.root)}: {state}, holder `{holder}`, needs {needs}")
    return "\n".join([text.rstrip(), "", STILL_OPEN, *lines]) if lines else text


def _on_one_line(text: str) -> str:
    """Text an outsider may have written, with no line break or invisible character"""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())
