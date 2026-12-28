"""The last held merge (spec 056): the newest merge of a pull request the land window holds, which
`[land.window] spacing_minutes` counts from. `shipmill window` and the gate's change check read it"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError

MERGED_PAGE = 50
"""The merged pull requests read per held label and page"""
MERGED_PAGES = 4
"""The pages read at most (spec 056: bounded reads)"""


class Graphql(Protocol):
    """GitHub's GraphQL API for the repository, with $owner and $name set; `RepoGh` is one,
    tests pass a fake"""

    def graphql(self, query: str) -> Any: ...


def last_held_merge(github: Graphql, labels: Sequence[str]) -> dt.datetime | None:
    """The newest merge into the default branch of a pull request carrying one of labels;
    None when there is none. Each label's merged pull requests are read newest-updated first,
    a page each, and a label's next page only while its last one was updated after the
    newest merge found: a merge can't come after the update it made, so nothing older can
    be newer. MERGED_PAGES rounds at most; one that still can't tell is refused"""
    aliases = {f"l{i}": label for i, label in enumerate(labels)}
    after: dict[str, str | None] = dict.fromkeys(aliases)
    newest: dt.datetime | None = None
    default: str | None = None
    for _ in range(MERGED_PAGES):
        found = github.graphql(_query({a: (aliases[a], after[a]) for a in after}))
        repository = _repository(found)
        if default is None:
            default = _default_branch(repository)
        oldest: dict[str, dt.datetime] = {}
        pages: dict[str, str] = {}
        for alias in after:
            nodes, cursor = _page(repository, alias)
            for node in nodes:
                if node["baseRefName"] == default and (newest is None or node["mergedAt"] > newest):
                    newest = node["mergedAt"]
            if cursor is not None and nodes:
                oldest[alias], pages[alias] = nodes[-1]["updatedAt"], cursor
        after = {a: pages[a] for a in pages if newest is None or oldest[a] > newest}
        if not after:
            return newest
    raise ShipmillError(
        f"can't tell the last held merge from the newest {MERGED_PAGE * MERGED_PAGES} merged pull requests of"
        f" {list(labels)}: too many were updated after it; try again later"
    )


def _query(wanted: Mapping[str, tuple[str, str | None]]) -> str:
    pages = " ".join(
        f"{alias}: pullRequests(states: MERGED, labels: [{json.dumps(label)}], first: {MERGED_PAGE}"
        f"{'' if cursor is None else f', after: {json.dumps(cursor)}'}"
        ", orderBy: {field: UPDATED_AT, direction: DESC}) "
        "{ pageInfo { hasNextPage endCursor } nodes { mergedAt updatedAt baseRefName } }"
        for alias, (label, cursor) in wanted.items()
    )
    return (
        "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name)"
        f" {{ defaultBranchRef {{ name }} {pages} }} }}"
    )


def _refuse(found: object) -> ShipmillError:
    return ShipmillError(f"gh api graphql printed {str(found)[:300]} for the merged held pull requests")


def _repository(found: Any) -> dict[str, Any]:
    if not isinstance(found, dict) or found.get("errors"):
        raise _refuse(found)
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict):
        raise _refuse(found)
    return repository


def _default_branch(repository: dict[str, Any]) -> str:
    ref = repository.get("defaultBranchRef")
    if not isinstance(ref, dict) or not isinstance(ref.get("name"), str) or not ref["name"]:
        raise _refuse(repository)
    return str(ref["name"])


def _page(repository: dict[str, Any], alias: str) -> tuple[list[dict[str, Any]], str | None]:
    """A label's nodes, each with mergedAt and updatedAt as times, and the cursor of its next
    page, None on the last"""
    connection = repository.get(alias)
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
        raise _refuse(repository)
    info = connection.get("pageInfo")
    if not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool):
        raise _refuse(connection)
    nodes = []
    for node in connection["nodes"]:
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("mergedAt"), str)
            or not isinstance(node.get("updatedAt"), str)
            or not isinstance(node.get("baseRefName"), str)
        ):
            raise _refuse(node)
        nodes.append(node | {"mergedAt": _time(node["mergedAt"]), "updatedAt": _time(node["updatedAt"])})
    cursor = info.get("endCursor")
    if info["hasNextPage"] and not isinstance(cursor, str):
        raise _refuse(connection)
    return nodes, cursor if info["hasNextPage"] else None


def _time(text: str) -> dt.datetime:
    try:
        when = dt.datetime.fromisoformat(text)
    except ValueError:
        raise ShipmillError(f"GitHub sent {text!r}, not a time") from None
    if when.tzinfo is None:
        raise ShipmillError(f"GitHub sent a time without a zone: {text!r}")
    return when
