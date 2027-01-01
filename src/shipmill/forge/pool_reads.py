"""A pool review's reads of GitHub (spec 145): every open item of a repository, its record issue with
every comment, and what the self-found candidates block (spec 165)"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from shipmill.domain.author import app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import POOL_REVIEW
from shipmill.domain.items.pool_item import PoolComment, PoolItem
from shipmill.domain.items.pool_proposal import Fingerprint, ProposalId, ref_of, refused, stamp
from shipmill.domain.items.pool_record import (
    Happened,
    PoolRecord,
    PoolRun,
    decline_of,
    events_of,
    held_of,
    proposals_of,
)
from shipmill.domain.items.triage_text import decision_notes
from shipmill.domain.marks import pool_marks
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts, item_list, triage_reads
from shipmill.forge.item_list import GraphQL

PAGE = 100  # items per page: about 3 points for a page of issues, 2 for one of pull requests
LIMIT = 4000  # open items a run reads per repository, the most recently updated first
LABELS = 50
BLOCKERS = 20
CLOSERS = 10
# an issue's newest comments a page of issues brings, kept small so a page of PAGE issues stays
# light (#3110); the fetch pages a longer thread back, so no comment is left out (#3041)
COMMENTS = 10
AUTHOR = "author { login __typename }"
ISSUE_FIELDS = (
    f"number title body createdAt updatedAt lastEditedAt {AUTHOR} labels(first: {LABELS}) {{ nodes {{ name }} }}"
    " parent { number repository { nameWithOwner } }"
    f" blockedBy(first: {BLOCKERS}) {{ nodes {{ number state closedAt repository {{ nameWithOwner }} }} }}"
    # its newest comments, where its verdict and hold sentences are, with where older ones start:
    # the fetch pages a longer thread back (#3041), so a verdict or hold out of the window still counts
    f" comments(last: {COMMENTS}) {{ {item_facts.WINDOW_INFO} nodes {{ {item_facts.COMMENT} }} }}"
)
PULL_FIELDS = (
    f"number title body createdAt updatedAt headRefOid {AUTHOR} authorAssociation"
    f" labels(first: {LABELS}) {{ nodes {{ name }} }}"
    f" closingIssuesReferences(first: {CLOSERS}) {{ nodes {{ number repository {{ nameWithOwner }} }} }}"
)
FULL = (
    "query($owner: String!, $name: String!{cursor}) {{ repository(owner: $owner, name: $name) {{"
    " {connection}(states: OPEN, first: {page}{after}, orderBy: {{field: UPDATED_AT, direction: DESC}})"
    " {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {fields} }} }} }} }}"
)


def full_query(connection: str, fields: str, after: str | None, page: int) -> str:
    cursor, at = ("", "") if after is None else (", $after: String!", ", after: $after")
    return FULL.format(cursor=cursor, connection=connection, page=page, after=at, fields=fields)


def author(node: object) -> str:
    if not isinstance(node, dict):
        return "ghost"
    login = node.get("login")
    if not isinstance(login, str) or not login:
        return "ghost"
    return login + "[bot]" if node.get("__typename") == "Bot" and not login.endswith("[bot]") else login


def comment_node(comment: PoolComment) -> dict[str, Any]:
    """A comment as the node rules read one from GraphQL: its author's login, association, body and
    time, as the full read kept them"""
    return {
        "author": {"login": comment.login},
        "authorAssociation": comment.association,
        "body": comment.body,
        "createdAt": comment.created,
    }


def _nodes(node: Mapping[str, Any], name: str) -> list[Any]:
    found = node.get(name)
    nodes = found.get("nodes") if isinstance(found, dict) else None
    if not isinstance(nodes, list):
        raise refused(f"{name} must hold a list of nodes", node)
    return nodes


def _ref(node: object) -> ItemRef:
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("a linked item needs its number", node)
    repo = node.get("repository")
    owned = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    if not isinstance(owned, str):
        raise refused("a linked item needs its repository", node)
    return ref_of(owned, node["number"])


def _text(node: Mapping[str, Any], key: str) -> str:
    value = node.get(key)
    if value is None and key == "body":
        return ""
    if not isinstance(value, str):
        raise refused(f"an item's {key} must be text", node)
    return value


def item_of(node: object, repo: str, kind: Kind) -> PoolItem:
    """One node of a full page; any other shape is refused"""
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("an item needs its number", node)
    edited = node.get("lastEditedAt")
    if edited is not None and not isinstance(edited, str):
        raise refused("lastEditedAt must be a timestamp or null", node)
    common = (
        ref_of(repo, node["number"]),
        kind,
        _text(node, "title"),
        _text(node, "body"),
        item_list.moment(node.get("createdAt"), "createdAt"),
        item_list.moment(node.get("updatedAt"), "updatedAt"),
        edited,
        item_list.names(node),
    )
    if kind is Kind.PULL:
        head = node.get("headRefOid")
        if not isinstance(head, str):
            raise refused("a pull request needs its headRefOid", node)
        closes = tuple(_ref(n) for n in _nodes(node, "closingIssuesReferences"))
        return PoolItem(
            *common,
            head=head,
            closes=closes,
            author=author(node.get("author")),
            association=str(node.get("authorAssociation") or "NONE"),
        )
    parent = node.get("parent")
    blockers = tuple(_ref(n) for n in _nodes(node, "blockedBy") if isinstance(n, dict) and n.get("state") == "OPEN")
    said = []
    for c in _nodes(node, "comments"):
        if not isinstance(c, dict) or not isinstance(c.get("createdAt"), str):
            raise refused("a comment needs its createdAt", c)
        said.append(
            PoolComment(
                author(c.get("author")),
                str(c.get("authorAssociation") or "NONE"),
                str(c.get("body") or ""),
                c["createdAt"],
            )
        )
    return PoolItem(
        *common,
        parent=None if parent is None else _ref(parent),
        blockers=blockers,
        comments=tuple(said),
        author=author(node.get("author")),
    )


def _page(answer: Mapping[str, Any], connection: str) -> tuple[list[object], str | None]:
    nodes, info = item_list.page_of(item_list.repository(answer), connection)
    return nodes, info["endCursor"] if info["hasNextPage"] else None


def read_full(repo: str, graphql: GraphQL, limit: int = LIMIT) -> tuple[list[PoolItem], bool]:
    """S-145-14: a repository's open issues and open pull requests, the most recently updated of
    both kinds first, in pages of PAGE, at most limit items in all; and whether more were left,
    which only a page that has a next one, or a read item past the cap, says"""
    owner, _, name = repo.partition("/")
    kinds = (_Stream("issues", ISSUE_FIELDS, Kind.ISSUE), _Stream("pullRequests", PULL_FIELDS, Kind.PULL))
    found: list[PoolItem] = []
    while len(found) < limit:
        for kind in kinds:
            if not kind.waiting and kind.more:
                kind.fetch(repo, owner, name, graphql, min(PAGE, limit - len(found)))
        heads = [k for k in kinds if k.waiting]
        if not heads:
            return found, False
        newest = max(heads, key=lambda k: (k.waiting[0].updated, k.kind is Kind.ISSUE))  # an issue first on a tie
        found.append(newest.waiting.pop(0))
    return found, any(k.waiting or k.more for k in kinds)


@dataclass(slots=True)
class _Stream:
    """One kind of open item as the full read pages through it, the most recently updated first:
    the items read and not yet taken, and the cursor of the next page; more until a page has none"""

    connection: str
    fields: str
    kind: Kind
    waiting: list[PoolItem] = field(default_factory=list)
    after: str | None = None
    more: bool = True

    def fetch(self, repo: str, owner: str, name: str, graphql: GraphQL, page: int) -> None:
        variables = {"owner": owner, "name": name} | ({} if self.after is None else {"after": self.after})
        answer = graphql(full_query(self.connection, self.fields, self.after, page), variables)
        nodes, self.after = _page(answer, self.connection)
        self.more = self.after is not None
        if self.kind is Kind.ISSUE:
            for n in nodes:
                if isinstance(n, dict):
                    item_facts.complete_thread(n, (owner, name), graphql)  # #3041: its older comments
        self.waiting += (item_of(n, repo, self.kind) for n in nodes)


_COMMENTS = (
    "pageInfo { hasPreviousPage startCursor }"
    f" nodes {{ databaseId {AUTHOR} editor {{ login __typename }} authorAssociation body createdAt }}"
)
RECORD_COMMENTS = 100  # a page of the record's comments, read newest first back to its first (S-145-12)
CLOSED_RECORDS = 10  # closed records read for their declines, the newest first


def _records(states: str, first: int, direction: str) -> str:
    return (
        f'issues(states: {states}, labels: ["{POOL_REVIEW}"], first: {first},'
        f" orderBy: {{field: CREATED_AT, direction: {direction}}}) {{ nodes {{ number author {{ login __typename }}"
        " editor { login __typename } body"
        f" comments(last: {RECORD_COMMENTS}) {{ {_COMMENTS} }} }} }}"
    )


RECORD_QUERY = (
    "query($owner: String!, $name: String!) { viewer { login } repository(owner: $owner, name: $name) {"
    f" {_records('OPEN', 10, 'ASC')} closed: {_records('CLOSED', CLOSED_RECORDS, 'DESC')} }} }}"
)


def older_comments_query(number: int) -> str:
    """The page of the record's comments before a cursor; the number inline, as `gh api graphql
    -f` sends every variable as a string"""
    return (
        "query($owner: String!, $name: String!, $before: String!) { repository(owner: $owner, name: $name) {"
        f" issue(number: {number}) {{ comments(last: {RECORD_COMMENTS}, before: $before) {{ {_COMMENTS} }} }} }} }}"
    )


def _comments(repo: str, graphql: GraphQL, node: Mapping[str, Any]) -> list[Any]:
    """Every comment of the record issue, oldest first: the newest page came with the record,
    the older ones are read page by page, so no decline note or undone line is forgotten"""
    owner, _, name = repo.partition("/")
    connection = node.get("comments")
    found: list[Any] = []
    while True:
        if not isinstance(connection, dict) or not isinstance(connection.get("pageInfo"), dict):
            raise refused("the record's comments need their nodes and pageInfo", connection)
        found = [*_nodes({"comments": connection}, "comments"), *found]
        info = connection["pageInfo"]
        if not info.get("hasPreviousPage"):
            return found
        cursor = info.get("startCursor")
        if not isinstance(cursor, str) or not cursor:
            raise refused("a record comments page with an older one needs its startCursor", info)
        answer = graphql(older_comments_query(node["number"]), {"owner": owner, "name": name, "before": cursor})
        issue = item_list.repository(answer).get("issue")
        connection = issue.get("comments") if isinstance(issue, dict) else None


def read_record(repo: str, graphql: GraphQL) -> PoolRecord:
    """The record issue and the login the App writes as, in one query: the oldest open issue
    labelled shipmill-pool-review whose body opens with the `pool-review` pair and whose author is
    the App. A record in a legacy spelling is unread (D-199), so the first run after it opens a
    second record beside it, once (spec 160, D3). A record someone closed holds no open proposal and
    no run, and its declines and events count still (#2776)"""
    owner, _, name = repo.partition("/")
    answer = graphql(RECORD_QUERY, {"owner": owner, "name": name})
    data = answer.get("data")
    viewer = data.get("viewer") if isinstance(data, dict) else None
    bot = viewer.get("login") if isinstance(viewer, dict) else None
    if not isinstance(bot, str) or not bot:
        raise refused("the answer names no viewer, so whose record is whose can't be read", answer)
    found = item_list.repository(answer)
    record = next((n for n in _nodes(found, "issues") if _is_record(n, bot)), None)
    now = PoolRecord(None, bot) if record is None else _record_of(repo, graphql, record, bot)
    earlier = [_record_of(repo, graphql, n, bot) for n in reversed(_nodes(found, "closed")) if _is_record(n, bot)]
    if not earlier:
        return now
    declines: dict[ProposalId, Fingerprint | None] = {}
    for each in (*earlier, now):
        declines |= each.declines
    return replace(now, declines=declines, events=tuple(e for each in (*earlier, now) for e in each.events))


def _is_record(node: object, bot: str) -> bool:
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("a record issue needs its number", node)
    return pool_marks.is_record(str(node.get("body") or "")) and same_login(author(node.get("author")), bot)


def _record_of(repo: str, graphql: GraphQL, node: Mapping[str, Any], bot: str) -> PoolRecord:
    editor = node.get("editor")
    trusted = editor is None or same_login(author(editor), bot)
    proposals = proposals_of(str(node.get("body") or "")) if trusted else ()
    runs: list[PoolRun] = []
    events: list[Happened] = []
    times: list[dt.datetime] = []
    comments = _comments(repo, graphql, node)
    for c in comments:
        if not isinstance(c, dict):
            raise refused("a record comment must be an object", c)
        created = item_list.moment(c.get("createdAt"), "a record comment's createdAt")
        times.append(created)
        said = str(c.get("body") or "")
        run = pool_marks.run(said)
        if run is None or not same_login(author(c.get("author")), bot):
            continue
        edited = c.get("editor")
        if edited is not None and not same_login(author(edited), bot):
            continue  # D-16: a run comment someone else edited last is no run of the App's
        ident = c.get("databaseId")
        if not item_list.whole(ident):
            raise refused("a run comment needs its databaseId", c)
        runs.append(PoolRun(str(ident), created, run.at, said, run.open, run.direction, held_of(said)))
        events += events_of(said)
    declines: dict[ProposalId, Fingerprint | None] = {}
    nodes = [
        comment_node(
            PoolComment(
                author(c.get("author")),
                str(c.get("authorAssociation") or "NONE"),
                str(c.get("body") or ""),
                str(c.get("createdAt")),
            )
        )
        for c in comments
    ]
    for note in decision_notes({"comments": {"nodes": nodes}}, bot):
        declined = decline_of(note["choice"], note["until"])
        if declined is not None:
            declines[declined[0]] = declined[1]
    return PoolRecord(node["number"], bot, proposals, tuple(runs), tuple(events), declines, tuple(times))


@dataclass(slots=True)
class Meter:
    """A repository's GraphQL reads, each asking GitHub's rateLimit for its cost: the calls made
    and the points they cost"""

    graphql: GraphQL
    calls: int = 0
    points: int = 0

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        stripped = query.rstrip()
        if not stripped.endswith("}"):
            raise ShipmillError(f"a GraphQL query ends with its closing brace; got {stripped[-40:]!r}")
        answer = self.graphql(stripped[:-1] + " rateLimit { cost } }", variables)
        self.calls += 1
        errors = answer.get("errors")
        if errors:
            raise refused("GitHub answered errors", errors)
        data = answer.get("data")
        limit = data.get("rateLimit") if isinstance(data, dict) else None
        cost = limit.get("cost") if isinstance(limit, dict) else None
        if isinstance(cost, int) and not isinstance(cost, bool):
            self.points += cost
        return answer


def blocking_reads(graphql: GraphQL, repo: str, numbers: Sequence[int]) -> dict[int, dict[str, Any]]:
    """Spec 165: the open issues each candidate blocks, as the triage read asks them of its
    self-found candidates (triage_reads.blocking_reads)"""
    owner, _, name = repo.partition("/")

    def run(query: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        return graphql(query, {k: str(v) for k, v in variables.items()})

    return triage_reads.blocking_reads(run, (owner, name), numbers)


def _facts(item: PoolItem, read: Mapping[str, Any], bot: str) -> ItemFacts:
    """The facts the self-found rule reads of an issue the full read gave: the App's own comments among
    them, where its acceptance is (S-165-5), and what it blocks from read"""
    owner, _, name = item.ref.repo.partition("/")
    login = item.author
    node = {
        "body": item.body,
        "createdAt": stamp(item.created),
        "author": {"login": login, "__typename": "Bot" if login.endswith("[bot]") else "User"},
    }
    return ItemFacts(
        item.ref,
        Kind.ISSUE,
        title=item.title,
        parent=item.parent,
        labels=item.labels,
        body=item_facts.body_facts(node, (owner, name), app_of(bot)),
        comments=item_facts.remarks(
            [comment_node(c) for c in item.comments if same_login(c.login, bot)], (owner, name), app_of(bot)
        ),
        blocking=tuple(r for r in item_facts.open_blocking(read) if r != item.ref),
    )


def self_found_facts(graphql: GraphQL, repo: str, items: Sequence[PoolItem], bot: str) -> dict[ItemRef, ItemFacts]:
    """The facts the self-found rule reads of each candidate, what it blocks in a query of its own"""
    reads = blocking_reads(graphql, repo, [i.ref.number for i in items])
    return {i.ref: _facts(i, reads.get(i.ref.number, {}), bot) for i in items}
