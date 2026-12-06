"""Spec 123: the open items' state in one list query.

One paged GraphQL query reads every open issue and pull request with its number, title,
`updatedAt` and labels, and an issue's GitHub-native blocked-by relations with each blocker's
repo, number, state and `closedAt` (S-123-1). Each item's state is read from its labels alone:
its holder, step kind and zone are its one `holder:`, `step:` and `zone:` label, and an item
with none or several of a group has none of it (S-123-2).

The walk reads this module too, so it imports neither the walk nor the gate.
"""

import datetime as dt
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.errors import ReleaseError
from shipmill.label_reconcile import HOLDER, STEP, ZONE

PAGE = 100  # items of each kind a page asks for
LABELS = 50  # an item's labels read, as the change check reads them
BLOCKERS = 20  # an issue's blocked-by relations read
DECISION_LABEL = "needs-decision"  # github-issue-triage's needs-decision.md
ISSUE_NODES = (
    f"number title updatedAt labels(first: {LABELS}) {{ nodes {{ name }} }}"
    f" blockedBy(first: {BLOCKERS}) {{ nodes {{ number state closedAt repository {{ nameWithOwner }} }} }}"
)
PULL_NODES = f"number title updatedAt labels(first: {LABELS}) {{ nodes {{ name }} }}"
CONNECTIONS = {
    "issues": ("issues(states: OPEN, first: {page}{after})", ISSUE_NODES),
    "pulls": ("pullRequests(states: OPEN, first: {page}{after})", PULL_NODES),
}

GraphQL = Callable[[str, Mapping[str, str]], dict[str, Any]]  # (query, variables) -> its data


@dataclass(frozen=True, slots=True)
class Blocker:
    """One blocked-by relation of an issue: the blocker's repo (owner/name), number, whether it
    is closed, and when it closed"""

    repo: str
    number: int
    closed: bool
    closed_at: dt.datetime | None

    @property
    def named(self) -> str:
        return f"{self.repo}#{self.number}"


@dataclass(frozen=True, slots=True)
class Listed:
    """One open issue or pull request as the list read gives it"""

    number: int
    pull: bool
    title: str
    updated: dt.datetime
    labels: frozenset[str]
    blockers: tuple[Blocker, ...] = ()

    def _one(self, prefix: str) -> str | None:
        found = [name.removeprefix(prefix) for name in self.labels if name.startswith(prefix)]
        return found[0] if len(found) == 1 else None

    @property
    def holder(self) -> str | None:
        """S-123-2: the value of its one `holder:` label; None with none or several"""
        return self._one(HOLDER)

    @property
    def step(self) -> str | None:
        return self._one(STEP)

    @property
    def zone(self) -> str | None:
        return self._one(ZONE)

    @property
    def asked(self) -> bool:
        """It carries the needs-decision label: it waits on the maintainer's answer"""
        return DECISION_LABEL in self.labels

    @property
    def waits_on(self) -> tuple[Blocker, ...]:
        """S-123-2: its blockers not closed"""
        return tuple(b for b in self.blockers if not b.closed)

    def freed(self, since: dt.datetime) -> bool:
        """S-123-4: a blocker of it closed at or after since"""
        return any(b.closed and b.closed_at is not None and b.closed_at >= since for b in self.blockers)


@dataclass(frozen=True, slots=True)
class Listing:
    """The open items by number"""

    items: Mapping[int, Listed]


def connection(name: str, after: str | None) -> str:
    head, nodes = CONNECTIONS[name]
    cursor = "" if after is None else f", after: {json.dumps(after)}"
    return (
        f"{name}: {head.format(page=PAGE, after=cursor)} {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {nodes} }} }}"
    )


def query(after: Mapping[str, str | None]) -> str:
    """S-123-1: one page of the connections named, each from its cursor"""
    pages = " ".join(connection(name, cursor) for name, cursor in after.items())
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {pages} }} }}"


def refused(what: str, found: object) -> ReleaseError:
    return ReleaseError(f"the open items' list can't be read: {what}, got {json.dumps(found)[:200]}")


def moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise refused(f"{what} must be a timestamp", value)
    try:
        found = dt.datetime.fromisoformat(value)
    except ValueError:
        raise refused(f"{what} must be a timestamp", value) from None
    if found.tzinfo is None:
        raise refused(f"{what} has no time zone", value)
    return found


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def names(node: Mapping[str, Any]) -> frozenset[str]:
    labels = node.get("labels")
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(nodes, list) or not all(isinstance(n, dict) and isinstance(n.get("name"), str) for n in nodes):
        raise refused("an item's labels must be a list of names", node)
    return frozenset(n["name"] for n in nodes)


def blocker(node: object) -> Blocker:
    if not isinstance(node, dict) or not whole(node.get("number")) or node.get("state") not in ("OPEN", "CLOSED"):
        raise refused("a blocker needs a number and a state of OPEN or CLOSED", node)
    repo = node.get("repository")
    owned = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    if not isinstance(owned, str) or owned.count("/") != 1:
        raise refused("a blocker needs its repository's nameWithOwner", node)
    closed = node["state"] == "CLOSED"
    at = node.get("closedAt")
    closed_at = None if at is None else moment(at, "a blocker's closedAt")
    if closed and closed_at is None:
        raise refused("a closed blocker needs its closedAt", node)
    return Blocker(owned, node["number"], closed, closed_at)


def listed(node: object, pull: bool) -> Listed:
    """S-123-1: one node of a page; any other shape is refused"""
    if not isinstance(node, dict) or not whole(node.get("number")) or not isinstance(node.get("title"), str):
        raise refused("an item needs a number and a title", node)
    blockers: tuple[Blocker, ...] = ()
    if not pull:
        related = node.get("blockedBy")
        nodes = related.get("nodes") if isinstance(related, dict) else None
        if not isinstance(nodes, list):
            raise refused("an issue's blockedBy must hold a list of nodes", node)
        blockers = tuple(blocker(n) for n in nodes)
    return Listed(
        node["number"], pull, node["title"], moment(node.get("updatedAt"), "updatedAt"), names(node), blockers
    )


def page_of(data: Mapping[str, Any], name: str) -> tuple[list[object], dict[str, Any]]:
    found = data.get(name)
    nodes = found.get("nodes") if isinstance(found, dict) else None
    info = found.get("pageInfo") if isinstance(found, dict) else None
    if not isinstance(nodes, list) or not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool):
        raise refused(f"{name} must hold nodes and pageInfo", found)
    if info["hasNextPage"] and not isinstance(info.get("endCursor"), str):
        raise refused(f"{name}'s next page needs an endCursor", info)
    return nodes, info


def repository(answer: Mapping[str, Any]) -> dict[str, Any]:
    data = answer.get("data")
    repo = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repo, dict):
        raise refused("the answer holds no repository", answer)
    return repo


def read(repo: str, graphql: GraphQL) -> Listing:
    """S-123-1: every open issue and pull request, paged, the connections that have more asked
    for again until neither has"""
    owner, _, name = repo.partition("/")
    variables = {"owner": owner, "name": name}
    after: dict[str, str | None] = {"issues": None, "pulls": None}
    found: dict[int, Listed] = {}
    while after:
        data = repository(graphql(query(after), variables))
        more: dict[str, str | None] = {}
        for connection_name in after:
            nodes, info = page_of(data, connection_name)
            for node in nodes:
                item = listed(node, connection_name == "pulls")
                found[item.number] = item
            if info["hasNextPage"]:
                more[connection_name] = info["endCursor"]
        after = more
    return Listing(found)
