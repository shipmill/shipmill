"""Spec 123: the open items' state in one list query.

One paged GraphQL query reads every open issue and pull request with its number, title,
`updatedAt` and labels, and an issue's GitHub-native blocked-by relations with each blocker's
repo, number, state and `closedAt` (S-123-1). It gives an item no holder, step kind or zone
(S-131-9): a `holder:`, `step:` or `zone:` label is one of its labels as any other.

Spec 126: the page reads no body. When a listed issue carries `text-wait`, a wait of it lives in
a record no relation holds (S-160-23: the `item depends=` pair of shipmill's own body, or the
App's waits-on comment on a person's issue), so those issues' bodies and comments are read, and
the items their records name, each in one query per 100 (S-126-10, S-126-11).

The walk reads this module too, so it imports neither the walk nor the gate.
"""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from shipmill import label_registry, model
from shipmill.errors import ReleaseError
from shipmill.model import Kind
from shipmill.state import triage

PAGE = 100  # items of each kind a page asks for, and the items a body or state query reads
TEXT_WAIT = label_registry.TEXT_WAIT  # spec 126: an issue with a record of a wait no relation holds
# A reference a text names, owner/name#N, an issue or pull request URL or a #N, and a ``` or ~~~
# fence: pool's duplicate check reads a body's prose with them (S-145-3)
REFERENCE = re.compile(
    r"(?:(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)|(?<![\w/])#)(?P<num>\d+)\b"
)
FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
LABELS = 50  # an item's labels read, as the change check reads them
BLOCKERS = 20  # an issue's blocked-by relations read
DECISION_LABEL = label_registry.NEEDS_DECISION  # github-issue-triage's needs-decision.md
ISSUE_NODES = (
    f"number title updatedAt labels(first: {LABELS}) {{ nodes {{ name }} }}"
    f" blockedBy(first: {BLOCKERS}) {{ nodes {{ number state closedAt repository {{ nameWithOwner }} }} }}"
)
# S-158-27: a pull request's head and its head's check rollup, which a push or a finished CI run
# moves while its updatedAt stays: the item cache's signal that its row is stale; S-161-4: its
# head branch and whether that is in another repo, which the start predicate's stack clause reads
PULL_NODES = (
    f"number title updatedAt labels(first: {LABELS}) {{ nodes {{ name }} }}"
    " headRefOid headRefName isCrossRepository"
    " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
)
CONNECTIONS = {
    "issues": ("issues(states: OPEN, first: {page}{after})", ISSUE_NODES),
    "pulls": ("pullRequests(states: OPEN, first: {page}{after})", PULL_NODES),
}

GraphQL = Callable[[str, Mapping[str, str]], dict[str, Any]]  # (query, variables) -> its data


class Source(StrEnum):
    """Where a wait of an issue is recorded (spec 126)"""

    RELATION = "relation"  # GitHub's blocked-by relation (W4)
    LINE = "line"  # a record of a wait no relation holds (S-160-23), marked by text-wait


@dataclass(frozen=True, slots=True)
class Blocker:
    """One wait of an issue: the blocker's repo (owner/name), number, whether it is closed, and
    when it closed, and the wait's source"""

    repo: str
    number: int
    closed: bool
    closed_at: dt.datetime | None
    source: Source = Source.RELATION

    @property
    def named(self) -> str:
        return f"{self.repo}#{self.number}"


@dataclass(frozen=True, slots=True)
class Listed:
    """One open issue or pull request as the list read gives it"""

    number: int
    kind: Kind  # S-153-2
    title: str
    updated: dt.datetime
    labels: model.Labels
    blockers: tuple[Blocker, ...] = ()
    head: str | None = None  # S-158-27: a pull request's headRefOid; None for an issue
    rollup: model.Rollup | None = None  # S-158-27: its head's check rollup state; None without checks
    branch: str | None = None  # S-161-4: a pull request's headRefName; None for an issue
    fork: bool = False  # S-161-4: its head branch is in another repo (isCrossRepository)

    @property
    def asked(self) -> bool:
        """It carries the needs-decision label: it waits on the maintainer's answer"""
        return DECISION_LABEL in self.labels

    @property
    def waits_on(self) -> tuple[Blocker, ...]:
        """S-123-2: its blockers not closed"""
        return tuple(b for b in self.blockers if not b.closed)

    @property
    def text_waits(self) -> bool:
        """Spec 126: an issue labelled text-wait, whose record of a wait names an item no relation
        records (S-160-23)"""
        return self.kind is Kind.ISSUE and TEXT_WAIT in self.labels

    def freed(self, since: dt.datetime) -> bool:
        """S-123-4, S-126-12: a blocker of it, a relation's or a line's, closed at or after since"""
        return any(b.closed and b.closed_at is not None and b.closed_at >= since for b in self.blockers)


@dataclass(frozen=True, slots=True)
class Listing:
    """The open items by number, and the repository's default branch head with its check rollup
    as the same query read it (S-159-13; None when the answer held none)"""

    items: Mapping[int, Listed]
    default: model.BaseHead | None = None


# S-159-13: the default branch's head commit and its check rollup, read in the list's own query
DEFAULT_HEAD = "defaultBranchRef { name target { ... on Commit { oid statusCheckRollup { state } } } }"


def connection(name: str, after: str | None) -> str:
    head, nodes = CONNECTIONS[name]
    cursor = "" if after is None else f", after: {json.dumps(after)}"
    return (
        f"{name}: {head.format(page=PAGE, after=cursor)} {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {nodes} }} }}"
    )


def query(after: Mapping[str, str | None]) -> str:
    """S-123-1: one page of the connections named, each from its cursor"""
    pages = " ".join(connection(name, cursor) for name, cursor in after.items())
    head = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
    return f"{head} {DEFAULT_HEAD} {pages} }} }}"


def branch_head(repo: str, branch: str, graphql: GraphQL) -> model.BaseHead | None:
    """Spec 159, section 5: one read of a branch's head commit and its check rollup, for a pull
    request into a branch the list read doesn't read; None when GitHub has no such branch"""
    owner, _, name = repo.partition("/")
    head = DEFAULT_HEAD.replace("defaultBranchRef", "defaultBranchRef: ref(qualifiedName: $ref)", 1)
    asked = "query($owner: String!, $name: String!, $ref: String!) { repository(owner: $owner, name: $name) {"
    query = f"{asked} {head} }} }}"
    found = default_head(repository(graphql(query, {"owner": owner, "name": name, "ref": f"refs/heads/{branch}"})))
    return found if found is None or found.branch == branch else replace(found, branch=branch)


def default_head(repo: Mapping[str, Any]) -> model.BaseHead | None:
    """S-159-13: the default branch's head and its rollup state from a page's repository; None
    when the answer holds no default branch or no commit, and any other shape is refused"""
    ref = repo.get("defaultBranchRef")
    if ref is None:
        return None
    target = ref.get("target") if isinstance(ref, dict) else None
    name = ref.get("name") if isinstance(ref, dict) else None
    if not isinstance(name, str) or not name or (target is not None and not isinstance(target, dict)):
        raise refused("the default branch needs its name and head", ref)
    oid = None if target is None else target.get("oid")
    if oid is None:
        return None
    rollup = target.get("statusCheckRollup") if isinstance(target, dict) else None
    state = rollup.get("state") if isinstance(rollup, dict) else None
    known = rollup is None or (isinstance(state, str) and state in {r.value for r in model.Rollup})
    if not isinstance(oid, str) or model.SHA.fullmatch(oid) is None or not known:
        raise refused("the default branch's head needs its commit and a known rollup state", ref)
    return model.BaseHead(name, oid, model.Rollup(state) if isinstance(state, str) else None)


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


def names(node: Mapping[str, Any]) -> model.Labels:
    labels = node.get("labels")
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(nodes, list) or not all(isinstance(n, dict) and isinstance(n.get("name"), str) for n in nodes):
        raise refused("an item's labels must be a list of names", node)
    return model.Labels.of(n["name"] for n in nodes)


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


def listed(node: object, kind: Kind) -> Listed:
    """S-123-1: one node of a page; any other shape is refused"""
    if not isinstance(node, dict) or not whole(node.get("number")) or not isinstance(node.get("title"), str):
        raise refused("an item needs a number and a title", node)
    blockers: tuple[Blocker, ...] = ()
    if kind is Kind.ISSUE:
        related = node.get("blockedBy")
        nodes = related.get("nodes") if isinstance(related, dict) else None
        if not isinstance(nodes, list):
            raise refused("an issue's blockedBy must hold a list of nodes", node)
        blockers = tuple(blocker(n) for n in nodes)
    head, rollup = pull_head(node) if kind is Kind.PULL else (None, None)
    branch, fork = pull_branch(node) if kind is Kind.PULL else (None, False)
    return Listed(
        node["number"],
        kind,
        node["title"],
        moment(node.get("updatedAt"), "updatedAt"),
        names(node),
        blockers,
        head,
        rollup,
        branch,
        fork,
    )


def pull_branch(node: Mapping[str, Any]) -> tuple[str, bool]:
    """S-161-4: a pull request's headRefName and isCrossRepository; any other shape is refused"""
    branch, fork = node.get("headRefName"), node.get("isCrossRepository")
    if not isinstance(branch, str) or not branch or not isinstance(fork, bool):
        raise refused("a pull request needs its headRefName and isCrossRepository", node)
    return branch, fork


def pull_head(node: Mapping[str, Any]) -> tuple[str, model.Rollup | None]:
    """S-158-27: a pull request's headRefOid and its head commit's check rollup state, None when
    the head has no checks; any other shape is refused"""
    head = node.get("headRefOid")
    if not isinstance(head, str) or model.SHA.fullmatch(head) is None:
        raise refused("a pull request needs its headRefOid", node)
    commits = node.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, dict) else None
    if not isinstance(nodes, list) or len(nodes) > 1:
        raise refused("a pull request's commits must hold its head commit", node)
    commit = nodes[0].get("commit") if nodes and isinstance(nodes[0], dict) else None
    rollup = commit.get("statusCheckRollup") if isinstance(commit, dict) else None
    if rollup is None:
        return head, None
    state = rollup.get("state") if isinstance(rollup, dict) else None
    if state not in {r.value for r in model.Rollup}:
        raise refused("a pull request's check rollup needs a known state", node)
    return head, model.Rollup(state)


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


def resources(refs: Sequence[tuple[str, int]], fields: str) -> str:
    """One query for these items, each read by its URL, so GitHub answers one it can't resolve
    (gone, or a repo the token can't read) with null alone, where an issueOrPullRequest() it
    can't resolve fails the whole query (walk.py's waited_query)"""
    aliases = " ".join(
        f"r{i}: resource(url: {json.dumps(f'https://github.com/{r}/issues/{n}')}) {{ {fields} }}"
        for i, (r, n) in enumerate(refs)
    )
    return f"query {{ {aliases} }}"


def resolved(refs: Sequence[tuple[str, int]], fields: str, graphql: GraphQL) -> dict[tuple[str, int], dict[str, Any]]:
    """Each item of refs GitHub resolved, one query per PAGE of them; one it answers null for is
    left out, and any other shape is refused"""
    found: dict[tuple[str, int], dict[str, Any]] = {}
    for start in range(0, len(refs), PAGE):
        chunk = refs[start : start + PAGE]
        answer = graphql(resources(chunk, fields), {})
        data = answer.get("data")
        if not isinstance(data, dict):
            raise refused("the answer holds no data", answer)
        for i, ref in enumerate(chunk):
            node = data.get(f"r{i}")
            if node is None:
                continue
            if not isinstance(node, dict):
                raise refused(f"{ref[0]}#{ref[1]} must read as an object", node)
            found[ref] = node
    return found


# S-160-23: what item_depends reads of an issue: its body and its author, and its comments
ISSUE_RECORDS = "... on Issue { " + triage.PULL_DEPENDS + " }"
ITEM_STATE = "... on Issue { state closedAt } ... on PullRequest { state closedAt }"


def line_blocker(ref: tuple[str, int], node: dict[str, Any] | None) -> Blocker:
    """S-126-11: a record's wait on ref with its state and closedAt; one GitHub answered null for
    never reads closed"""
    if node is None:
        return Blocker(ref[0], ref[1], False, None, Source.LINE)
    state = node.get("state")
    if state not in ("OPEN", "CLOSED", "MERGED"):
        raise refused(f"{ref[0]}#{ref[1]} needs a state of OPEN, CLOSED or MERGED", node)
    at = node.get("closedAt")
    closed_at = None if at is None else moment(at, f"{ref[0]}#{ref[1]}'s closedAt")
    closed = state != "OPEN"
    if closed and closed_at is None:
        raise refused(f"{ref[0]}#{ref[1]} is closed with no closedAt", node)
    return Blocker(ref[0], ref[1], closed, closed_at, Source.LINE)


def with_lines(repo: str, items: Sequence[Listed], graphql: GraphQL, bot_login: str | None = None) -> dict[int, Listed]:
    """S-126-11, S-160-23: items, each issue labelled text-wait, with a `line` Blocker for each
    item it depends on that no relation of it records, as triage's item_depends reads it with the
    same bot_login (the `item depends=` pair of shipmill's own body, a person's reading's
    depends=, the App's waits-on comments; a `Depends on` line none, nor a person's pasted pair,
    D-62): their bodies and comments in one query per PAGE, then the items they name in one query
    per PAGE. An issue GitHub answers null for keeps its relations alone"""
    owner, _, name = repo.partition("/")
    nodes = resolved([(repo, i.number) for i in items], ISSUE_RECORDS, graphql)
    waits: dict[int, list[tuple[str, int]]] = {}
    for (_, number), node in nodes.items():
        if not isinstance(node.get("body"), str) or not isinstance(node.get("comments"), dict):
            raise refused(f"{repo}#{number} needs its body and its comments", node)
        triage.complete_thread(node, (owner, name), graphql)  # #2960: its older comments
        waits[number] = [(f"{o}/{n}", k) for o, n, k in triage.item_depends(node, (owner, name), bot_login)]
    targets: dict[tuple[str, int], tuple[str, int]] = {}
    unrecorded: dict[int, list[tuple[str, int]]] = {}
    for item in items:
        recorded = {(b.repo.casefold(), b.number) for b in item.blockers if b.source is Source.RELATION}
        named = waits.get(item.number, [])
        unrecorded[item.number] = [ref for ref in named if (ref[0].casefold(), ref[1]) not in recorded]
        for ref in unrecorded[item.number]:
            targets.setdefault((ref[0].casefold(), ref[1]), ref)
    states = resolved(list(targets.values()), ITEM_STATE, graphql) if targets else {}
    found: dict[int, Listed] = {}
    for item in items:
        lines = tuple(
            line_blocker(ref, states.get(targets[(ref[0].casefold(), ref[1])])) for ref in unrecorded[item.number]
        )
        found[item.number] = replace(item, blockers=(*item.blockers, *lines))
    return found


def read(repo: str, graphql: GraphQL, bot_login: str | None = None) -> Listing:
    """S-123-1: every open issue and pull request, paged, the connections that have more asked
    for again until neither has; S-126-10, S-126-11: then, only when a listed issue is labelled
    text-wait, the waits those issues' records hold (S-160-23), read with the --bot-login the
    triage read takes (D-62), so the two count the same texts as shipmill's own"""
    owner, _, name = repo.partition("/")
    variables = {"owner": owner, "name": name}
    after: dict[str, str | None] = {"issues": None, "pulls": None}
    found: dict[int, Listed] = {}
    head: model.BaseHead | None = None
    first = True
    while after:
        data = repository(graphql(query(after), variables))
        if first:  # S-159-13: the default branch's head as the first page read it
            head, first = default_head(data), False
        more: dict[str, str | None] = {}
        for connection_name in after:
            nodes, info = page_of(data, connection_name)
            for node in nodes:
                item = listed(node, Kind.PULL if connection_name == "pulls" else Kind.ISSUE)
                found[item.number] = item
            if info["hasNextPage"]:
                more[connection_name] = info["endCursor"]
        after = more
    labelled = [found[n] for n in sorted(found) if found[n].text_waits]
    if labelled:
        found |= with_lines(repo, labelled, graphql, bot_login)
    return Listing(found, head)
