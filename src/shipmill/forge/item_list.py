"""Spec 123: the open items' state in one list query.

One paged GraphQL query reads every open issue and pull request with its number, title,
`updatedAt` and labels, and an issue's GitHub-native blocked-by relations with each blocker's
repo, number, state and `closedAt` (S-123-1). It gives an item no holder, step kind or zone
(S-131-9): a `holder:`, `step:` or `zone:` label is one of its labels as any other.

The read asks for no body (D-242). A wait no relation holds is in an issue's marks (S-160-23: the
`item depends=` pair of shipmill's own body, or the App's waits-on comment), which the item cache
keeps: its caller passes them, and the items they name are read in one query per 100.

The walk reads this module too, so it imports neither the walk nor the gate.

Spec 166 (S-1, build 8) lifted it into `forge/` as it was; `item_list.py` imports each name back.
The listing's types (`Listing`, `Listed`, `Blocker`, `Source`) are `domain.items.listing`'s, which
`store` keeps and serves too, and pool's reference and fence patterns stay in `item_list.py`.
"""

import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.item_text import login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import DECISION_LABEL as DECISION_LABEL
from shipmill.domain.items.listing import Blocker, Listed, Listing, RecordedWaits, Source
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call, item_facts
from shipmill.forge.graphql_pages import advance
from shipmill.forge.whole_reads import NO_ACCESS, settled, to_end

PAGE = 100  # items of each kind a page asks for, and the items a body or state query reads
LABELS = 50  # an item's labels read, as the change check reads them
BLOCKERS = 20  # an issue's blocked-by relations a page reads; the rest are read for that issue (#3496)
AUTHOR = "author { __typename login } authorAssociation"  # #4016: whose title it is (D-16)
ISSUE_NODES = (
    f"number title updatedAt {AUTHOR} labels(first: {LABELS}) {{ nodes {{ name }} }}"
    f" blockedBy(first: {BLOCKERS}) {{ pageInfo {{ hasNextPage endCursor }}"
    " nodes { number state closedAt repository { nameWithOwner } } }"
)
# S-158-27: a pull request's head and its head's check rollup, which a push or a finished CI run
# moves while its updatedAt stays: the item cache's signal that its row is stale; S-161-4: its
# head branch and whether that is in another repo, which the start predicate's stack clause reads;
# #3992: when it was opened and whether it conflicts with its base, which moves with no updatedAt; no body (D-242)
PULL_NODES = (
    f"number title updatedAt {AUTHOR} labels(first: {LABELS}) {{ nodes {{ name }} }}"
    " headRefOid headRefName isCrossRepository createdAt mergeable"
    " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
)
CONNECTIONS = {
    "issues": ("issues(states: OPEN, first: {page}{after})", ISSUE_NODES),
    "pulls": ("pullRequests(states: OPEN, first: {page}{after})", PULL_NODES),
}

GraphQL = Callable[[str, Mapping[str, str]], dict[str, Any]]  # (query, variables) -> its data


def checkout_graphql(top: Path) -> GraphQL:
    """Spec 158: a GraphQL read through gh in the checkout, a transient failure run once more
    (gh_call); an answer with errors is the caller's to read, any other failure stops it"""

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        argv = ["gh", "api", "graphql", "-f", f"query={query}"]
        for name, value in variables.items():
            argv += ["-f", f"{name}={value}"]
        proc = gh_call.run(argv, top)
        try:
            answer: object = json.loads(proc.stdout)
        except ValueError:
            answer = None
        if isinstance(answer, dict) and (proc.returncode == 0 or answer.get("errors")):
            return answer
        said = (proc.stderr or proc.stdout).strip().splitlines()
        raise ShipmillError(f"gh api graphql exited {proc.returncode}: {said[-1] if said else 'no output'}")

    return graphql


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


def branch_head(repo: str, branch: str, graphql: GraphQL) -> BaseHead | None:
    """Spec 159, section 5: one read of a branch's head commit and its check rollup, for a pull
    request into a branch the list read doesn't read; None when GitHub has no such branch"""
    owner, _, name = repo.partition("/")
    head = DEFAULT_HEAD.replace("defaultBranchRef", "defaultBranchRef: ref(qualifiedName: $ref)", 1)
    asked = "query($owner: String!, $name: String!, $ref: String!) { repository(owner: $owner, name: $name) {"
    query = f"{asked} {head} }} }}"
    found = default_head(repository(graphql(query, {"owner": owner, "name": name, "ref": f"refs/heads/{branch}"})))
    return found if found is None or found.branch == branch else replace(found, branch=branch)


def default_head(repo: Mapping[str, Any]) -> BaseHead | None:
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
    known = rollup is None or (isinstance(state, str) and state in {r.value for r in Rollup})
    if not isinstance(oid, str) or SHA.fullmatch(oid) is None or not known:
        raise refused("the default branch's head needs its commit and a known rollup state", ref)
    return BaseHead(name, oid, Rollup(state) if isinstance(state, str) else None)


def refused(what: str, found: object) -> ShipmillError:
    """An item is named by its number alone: its title and branch are anybody's text, and status prints this (D-16)"""
    if isinstance(found, dict) and "title" in found:
        number = found.get("number")
        return ShipmillError(
            f"the open items' list can't be read: {what}, in {f'#{number}' if whole(number) else 'one'}"
        )
    return ShipmillError(f"the open items' list can't be read: {what}, got {json.dumps(found)[:200]}")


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


def names(node: Mapping[str, Any]) -> Labels:
    labels = node.get("labels")
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(nodes, list) or not all(isinstance(n, dict) and isinstance(n.get("name"), str) for n in nodes):
        raise refused("an item's labels must be a list of names", node)
    return Labels.of(n["name"] for n in nodes)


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
    opened, conflicts = pull_health(node) if kind is Kind.PULL else (None, None)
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
        opened,
        conflicts,
        author_of(node),
    )


def author_of(node: Mapping[str, Any]) -> Author:
    """#4016: who opened an item, `ghost` for a deleted account, which GitHub gives as null; any other shape is
    refused"""
    author, association = node.get("author"), node.get("authorAssociation")
    known = author is None or (isinstance(author, dict) and isinstance(author.get("login"), str))
    if "author" not in node or not known or association not in {a.value for a in Association}:
        raise refused("an item needs its author and a known authorAssociation", node)
    bot = author is not None and author.get("__typename") == "Bot"
    return Author(login(author), Association(association), bot)


CONFLICTS: Mapping[str, bool | None] = {"MERGEABLE": False, "CONFLICTING": True, "UNKNOWN": None}


def pull_health(node: Mapping[str, Any]) -> tuple[dt.datetime, bool | None]:
    """#3992: when a pull request was opened, and whether it conflicts with its base, None while GitHub works it
    out; any other shape is refused"""
    mergeable = node.get("mergeable")
    if not isinstance(mergeable, str) or mergeable not in CONFLICTS:
        raise refused("a pull request needs a known mergeable", node)
    return moment(node.get("createdAt"), "createdAt"), CONFLICTS[mergeable]


def pull_branch(node: Mapping[str, Any]) -> tuple[str, bool]:
    """S-161-4: a pull request's headRefName and isCrossRepository; any other shape is refused"""
    branch, fork = node.get("headRefName"), node.get("isCrossRepository")
    if not isinstance(branch, str) or not branch or not isinstance(fork, bool):
        raise refused("a pull request needs its headRefName and isCrossRepository", node)
    return branch, fork


def pull_head(node: Mapping[str, Any]) -> tuple[str, Rollup | None]:
    """S-158-27: a pull request's headRefOid and its head commit's check rollup state, None when
    the head has no checks; any other shape is refused"""
    head = node.get("headRefOid")
    if not isinstance(head, str) or SHA.fullmatch(head) is None:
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
    if state not in {r.value for r in Rollup}:
        raise refused("a pull request's check rollup needs a known state", node)
    return head, Rollup(state)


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
    """Each item of refs GitHub resolved, one query per PAGE of them; one it answers null for, or
    that the token may not read, is left out, and any other shape or error fails the read (#3496)"""
    found: dict[tuple[str, int], dict[str, Any]] = {}
    for start in range(0, len(refs), PAGE):
        chunk = refs[start : start + PAGE]
        asked = {f"r{i}" for i in range(len(chunk))}
        answer = graphql(resources(chunk, fields), {})
        data = settled(answer, asked.__contains__, "the items recorded waits name", NO_ACCESS)
        for i, ref in enumerate(chunk):
            node = data.get(f"r{i}")
            if node is None:
                continue
            if not isinstance(node, dict):
                raise refused(f"{ref[0]}#{ref[1]} must read as an object", node)
            found[ref] = node
    return found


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


def with_recorded(
    repo: str, items: Mapping[int, Listed], recorded: Mapping[int, RecordedWaits], graphql: GraphQL
) -> dict[int, Listed]:
    """S-126-11, S-160-23, D-242: the issues of items whose marks record a wait no relation of theirs
    holds, each with a `line` Blocker for it. One written on since its marks were read keeps its
    relations alone. An item open on this list is open; any other's state is read, in one query per PAGE"""
    here = repo.casefold()
    waits: dict[int, list[ItemRef]] = {}
    for number, known in recorded.items():
        item = items.get(number)
        if item is None or item.kind is not Kind.ISSUE or item.updated != known.updated:
            continue
        related = {ItemRef(b.repo, b.number) for b in item.blockers}
        if left := [ref for ref in known.waits if ref not in related]:
            waits[number] = left

    def listed_open(ref: ItemRef) -> bool:
        return ref.repo.casefold() == here and ref.number in items

    asked = dict.fromkeys(ref for refs in waits.values() for ref in refs if not listed_open(ref))
    # one the token may not read never reads closed, so its wait stands: no reason to fail the list
    states = resolved([(ref.repo, ref.number) for ref in asked], ITEM_STATE, graphql)
    blockers = {ref: line_blocker((ref.repo, ref.number), states.get((ref.repo, ref.number))) for ref in asked}
    return {
        n: replace(
            items[n],
            blockers=(
                *items[n].blockers,
                *(blockers.get(r) or Blocker(r.repo, r.number, False, None, Source.LINE) for r in refs),
            ),
        )
        for n, refs in waits.items()
    }


def with_blockers(node: object, repo: tuple[str, str], graphql: GraphQL) -> object:
    """#3496: an issue's node with every blocked-by relation, the ones past its first page read for it"""
    if not isinstance(node, dict) or not whole(node.get("number")) or not isinstance(node.get("blockedBy"), dict):
        return node  # listed refuses it
    number = int(node["number"])

    def later(cursor: str) -> object:
        query = item_facts.later_page(number, "blockedBy", cursor)
        answer = graphql(query, {"owner": repo[0], "name": repo[1]})
        if answer.get("errors"):
            raise refused(f"the blockers of #{number}", answer["errors"])
        issue = repository(answer).get("issue")
        return issue.get("blockedBy") if isinstance(issue, dict) else None

    return {**node, "blockedBy": {"nodes": to_end(node.get("blockedBy"), later, f"blockers of #{number}")}}


def read(repo: str, graphql: GraphQL, recorded: Mapping[int, RecordedWaits] | None = None) -> Listing:
    """S-123-1: every open issue and pull request, paged, the connections that have more asked
    for again until neither has; S-126-10, S-126-11: then, only when recorded, the waits the item
    cache keeps from the open issues' marks, names a wait no relation holds, the items it waits on"""
    owner, _, name = repo.partition("/")
    variables = {"owner": owner, "name": name}
    after: dict[str, str | None] = {"issues": None, "pulls": None}
    seen: dict[str, set[str]] = {connection_name: set() for connection_name in after}
    found: dict[int, Listed] = {}
    head: BaseHead | None = None
    first = True
    while after:
        data = repository(graphql(query(after), variables))
        if first:  # S-159-13: the default branch's head as the first page read it
            head, first = default_head(data), False
        more: dict[str, str | None] = {}
        for connection_name in after:
            nodes, info = page_of(data, connection_name)
            for node in nodes:
                if connection_name == "pulls":
                    item = listed(node, Kind.PULL)
                else:
                    item = listed(with_blockers(node, (owner, name), graphql), Kind.ISSUE)
                found[item.number] = item
            if info["hasNextPage"]:
                more[connection_name] = advance(info["endCursor"], seen[connection_name], f"open {connection_name}")
        after = more
    found |= with_recorded(repo, found, recorded or {}, graphql)
    return Listing(found, head)
