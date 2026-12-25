"""#3496: how a GraphQL read keeps from stopping short without saying so. One pager: a connection is read
to its end, or until its caller has what it needs of an ordered list, or the read fails. One rule for an
answer with errors: an item GitHub says it can't find is gone, and any other error fails the read, so a
server error is never read as a deletion.

The older pagers of `forge` (`graphql_pages.pages`, `intake_runs.paged`, `item_facts.complete_thread` and
those of the triage and measure reads) move here when their module is next touched.
"""

import json
from collections.abc import Callable, Collection, Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.forge.graphql_pages import advance

type More = Callable[[str], object]
"""Reads the connection's page at a cursor"""
type Enough = Callable[[list[Any]], bool]
"""Whether a page's nodes show that the rest of an ordered list isn't needed"""
type Asked = Callable[[str], object]
"""Whether an alias is one the query asked for an item by, as a pattern's fullmatch or a set's contains says"""

NOT_FOUND = frozenset({"NOT_FOUND"})
"""The error GitHub gives for an item that is deleted, or moved"""
NO_ACCESS = frozenset({"NOT_FOUND", "FORBIDDEN"})
"""Those of an item in a repository the token may not read, too: for a read that takes a missing
answer as the careful one"""


def page_of(connection: object, what: str, more: str) -> tuple[list[Any], dict[str, Any]]:
    """A connection's nodes and pageInfo, whose ``more`` says whether another page is left"""
    nodes = connection.get("nodes") if isinstance(connection, dict) else None
    info = connection.get("pageInfo") if isinstance(connection, dict) else None
    if not isinstance(nodes, list) or not isinstance(info, dict) or not isinstance(info.get(more), bool):
        raise ShipmillError(f"GitHub answered no page of {what}: {json.dumps(connection)[:200]}")
    return nodes, info


def to_end(first: object, more: More, what: str, *, back: bool = False, enough: Enough | None = None) -> list[Any]:
    """Every node of a connection in its order, from its first page on, the last one read first with
    ``back``; the pages after one ``enough`` accepts are left unread. A page with no nodes or pageInfo,
    and a cursor that is missing or doesn't move on, fail the read"""
    flag, end = ("hasPreviousPage", "startCursor") if back else ("hasNextPage", "endCursor")
    seen: set[str] = set()
    nodes, info = page_of(first, what, flag)
    found = list(nodes)
    while info[flag] and not (enough is not None and enough(nodes)):
        nodes, info = page_of(more(advance(info.get(end), seen, what)), what, flag)
        found = [*nodes, *found] if back else [*found, *nodes]
    return found


def gone(error: object, asked: Asked, under: tuple[str, ...] = (), kinds: Collection[str] = NOT_FOUND) -> bool:
    """Whether an error only says that one item, asked for by an alias directly under ``under``, isn't there"""
    path = error.get("path") if isinstance(error, dict) else None
    if not isinstance(error, dict) or not isinstance(path, list) or not path or error.get("type") not in kinds:
        return False
    return path[:-1] == list(under) and isinstance(path[-1], str) and bool(asked(path[-1]))


def gone_only(answer: object, asked: Asked, under: tuple[str, ...] = ()) -> bool:
    """Whether an answer has errors, and each is one ``gone`` reads"""
    errors = answer.get("errors") if isinstance(answer, dict) else None
    return isinstance(errors, list) and bool(errors) and all(gone(e, asked, under) for e in errors)


def settled(answer: Mapping[str, Any], asked: Asked, what: str, kinds: Collection[str] = NOT_FOUND) -> dict[str, Any]:
    """The data of an answer that asked for items by alias, a gone one null; any other error, and an
    answer with no data, fails the read"""
    errors = answer.get("errors") or []
    real = [e for e in errors if not gone(e, asked, kinds=kinds)] if isinstance(errors, list) else [errors]
    if real:
        raise ShipmillError(f"{what} can't be read: {json.dumps(real)[:200]}")
    data = answer.get("data")
    if not isinstance(data, dict):
        raise ShipmillError(f"{what} can't be read: GitHub answered no data")
    return data
