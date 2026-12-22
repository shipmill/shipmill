"""The land window, `[land.window]` in .github/shipmill.toml (spec 056): the hours, in one
zone, when a pull request of a held class may merge, and the spacing between such merges.

`LandWindow`'s settings and parser are `policy.land_window`'s since spec 166 section 6 (O-5);
every name is imported back, so its importers keep working. The window's rule that names
`Code`, the held merges' read and `shipmill window`'s record stay here"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from shipmill import model
from shipmill.errors import ReleaseError
from shipmill.operations import Code
from shipmill.policy.land_window import _DAY as _DAY
from shipmill.policy.land_window import _ENTRY as _ENTRY
from shipmill.policy.land_window import _HORIZON_DAYS as _HORIZON_DAYS
from shipmill.policy.land_window import DEFAULT_QUEUED_LABEL as DEFAULT_QUEUED_LABEL
from shipmill.policy.land_window import SECTION as SECTION
from shipmill.policy.land_window import LandWindow as LandWindow
from shipmill.policy.land_window import Span as Span
from shipmill.policy.land_window import WindowState as WindowState
from shipmill.policy.land_window import _minutes as _minutes
from shipmill.policy.land_window import read as read

# merged pull requests read per held label and page, and the pages read at most, when
# last_held_merge looks for the newest merge (spec 056: bounded reads)
MERGED_PAGE = 50
MERGED_PAGES = 4


def at(window: LandWindow, last_held_merge: dt.datetime | None, now: dt.datetime) -> model.WindowNow:
    """S-159-8: the window as a reader sees it at its own clock, from the config and the
    `last_held_merge` a stored verdict holds, each time in the window's zone as `shipmill window
    --json` prints it; `model.queued` applies it"""
    state = window.state(now)
    zone = window.zone
    opens = None if state.opens is None else state.opens.astimezone(zone)
    return model.WindowNow(
        window.zone_name, state.open, opens, window.next_merge(last_held_merge, now).astimezone(zone)
    )


class Graphql(Protocol):
    """GitHub's GraphQL API for the repository, with $owner and $name set; GhCli is one,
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
    raise ReleaseError(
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


def _refuse(found: object) -> ReleaseError:
    return ReleaseError(f"gh api graphql printed {str(found)[:300]} for the merged held pull requests")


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
        raise ReleaseError(f"GitHub sent {text!r}, not a time") from None
    if when.tzinfo is None:
        raise ReleaseError(f"GitHub sent a time without a zone: {text!r}")
    return when


def record(window: LandWindow | None, now: dt.datetime, last: dt.datetime | None) -> dict[str, Any]:
    """`shipmill window --json`'s object; without the section only `configured: false`"""
    if window is None:
        return {"configured": False}
    state = window.state(now)

    def stamp(moment: dt.datetime | None) -> str | None:
        return None if moment is None else moment.astimezone(window.zone).isoformat(timespec="seconds")

    return {
        "configured": True,
        "timezone": window.zone_name,
        "open": state.open,
        "opens": stamp(state.opens),
        "closes": stamp(state.closes),
        "labels": list(window.labels),
        "bypass_labels": list(window.bypass_labels),
        "queued_label": window.queued_label,
        "spacing_minutes": window.spacing_minutes,
        "last_held_merge": stamp(last),
        "next_merge": stamp(window.next_merge(last, now)),
    }


# spec 056: the code of each land-window hold, `model.queued`'s lines as `pr_gate.py` refuses them
# and as `items show` applies the window to a stored verdict (spec 159), one map for both
HOLD_CODES = {model.Hold.CLOSED: Code.WINDOW_CLOSED, model.Hold.SPACING: Code.WINDOW_SPACING}
