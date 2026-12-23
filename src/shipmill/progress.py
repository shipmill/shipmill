"""Spec 147: `shipmill progress` writes an item's one status comment (spec 090) as an operation
of spec 143's shape: every rule checked before any write, a `Done` or a `Refused` with coded
refusals, and `--json` printing its one object.

The write itself goes through `shipmill gh issue comment <n> --status`, the route spec 090 built:
its `status_write` checks the text (`status_refusals`), finds the writer's status comment, and
creates or edits it, so the operation and the adapter check every rule once, in one place. A
dry run checks the same rules and the leak check, reads the item's comments, and prints the body
it would write."""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill.app_gh import own_status, status_body, status_refusals
from shipmill.model import Commented, CommentEdited, EdgeType, ItemGraph, ItemRef
from shipmill.operations import Done, Refusal, collect
from shipmill.present import escaped, shown


@dataclass(frozen=True, slots=True)
class ProgressRequest:
    number: int
    text: str
    dry_run: bool = False


# spec 161 section 10 (D-217): the line `progress N --holds` writes before the still-open list.
# It and the list's text stay here, in the old tree, out of the generic renderer, until 4.2 moves
# them into the operation (spec 166 section 9, P-5)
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


def with_holds(request: ProgressRequest, holds: str) -> ProgressRequest:
    """Spec 161 section 10 (D-217): `--holds` appends the still-open list read live at the write
    (`holds_text`) to the agent's text, after a blank line; with none open, the text as given"""
    return request if not holds else replace(request, text=f"{request.text.rstrip()}\n\n{holds}")


class ProgressHub(Protocol):
    @property
    def repo(self) -> str:
        """The item's repo, owner/name, that the operation names in `Done.touched`"""
        ...

    def write(self, number: int, text: str) -> Commented | CommentEdited:
        """Write the item's status comment through `shipmill gh ... --status`, whose create or
        edit runs `gh api`: the comment created, or the edit, as GitHub's answer gives it (spec 158
        section 11), its URL among it"""
        ...

    def viewer(self) -> str:
        """The login shipmill gh writes as"""
        ...

    def vet(self, number: int, body: str) -> list[Refusal]:
        """The leak check `shipmill gh` would run on body, as LEAK (D-94)"""
        ...

    def comments(self, number: int) -> Sequence[tuple[int, str, str]]:
        """The item's comments, oldest first, as (id, author's login, body)"""
        ...


def run(
    request: ProgressRequest,
    hub: ProgressHub,
    say: Callable[[str], None],
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Done:
    """Write the status comment and print its URL; with --dry-run, print the body it would
    write. A refusal raises `Refused` before any write"""
    if request.dry_run:
        collect(*status_refusals(f"shipmill progress {request.number}", request.text))
        body = status_body(request.text, now())
        collect(*hub.vet(request.number, body))
        login = hub.viewer()
        logins = {login, login if login.endswith("[bot]") else f"{login}[bot]"}  # GraphQL's viewer or REST's login
        comments = hub.comments(request.number)
        created = all(own_status(comments, one) is None for one in logins)
        say(body)
        return Done(None, True, False, (body,), (("created", created),), touched=())
    wrote = hub.write(request.number, request.text)
    say(wrote.url)
    created = isinstance(wrote, Commented)
    return Done(
        wrote.url,
        False,
        False,
        extra=(("created", created),),
        touched=(ItemRef(hub.repo, request.number),),
        wrote=(wrote,),
    )
