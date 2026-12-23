"""The GitHub-JSON-to-ItemFacts codec (spec 158, #3113): the fields an item's read asks GitHub
for (issue_fields, PULL_FACTS, PULL_DEPENDS) and the extraction that turns its answer into facts
(issue_facts, pull_facts, person_facts), with the thread paging (complete_thread) and the reads
of what an item depends on (item_depends) they need.

Moved as it was from the triage read (state/triage.py), which re-exports each name, so the item
cache and the list read take it without importing that script module (#3113). It runs no process
and exits nothing: a read it can't take raises a ShipmillError, and a page of older comments is
read through the GraphQL runner its caller passes in (complete_thread's graphql).

Spec 166 (S-1, build 8) lifted it into `forge/` as it was; `item_facts.py` imports each name
back. Its domain names come from `domain/`, and the per-kind readers of the marks an item's facts
carry (`command_marks`, `item_marks`, `thread_marks`, `readings`) are old modules it reads
through `ALLOWED`, until each moves with its family (4.1, 4.2). S-8 dropped `issue_facts`' and
`pull_facts`' unused `marker` parameter.
"""

import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill import command_marks, item_marks, readings, thread_marks
from shipmill.domain import author as authors
from shipmill.domain.author import Association, Author, app_of
from shipmill.domain.codec import AGENT_LINE, CommentRef, Malformed, Marker, parse
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN
from shipmill.domain.item import (
    Closed,
    ItemFacts,
    LinkedPull,
    MergeState,
    PullFacts,
    PullLink,
    PullState,
    Remark,
    Rollup,
    TextFacts,
)
from shipmill.domain.kind import Kind
from shipmill.domain.label import HUMAN, ROLE, TEXT_WAIT, LabelName, Labels
from shipmill.domain.reference import ItemRef

# An open PR's isDraft, author, and labels tell the App's own draft (D-67, #914) from other work;
# a cross-referenced PR's authorAssociation tells a trusted spec PR from an outsider's (#2478)
PR_DRAFT = "isDraft author { __typename login } labels(first: 10) { nodes { name } }"
OPEN_TIMELINE = (
    """
          nodes {
            ... on CrossReferencedEvent {
              willCloseTarget isCrossRepository
              source { ... on PullRequest { number state title body mergedAt closedAt authorAssociation """
    + PR_DRAFT
    + """ } }
            }
            ... on ConnectedEvent { subject { ... on PullRequest { number state mergedAt """
    + PR_DRAFT
    + """ } } }
          }
"""
)


# Who wrote it: GraphQL gives a Bot's login without the "[bot]" that REST and --bot-login carry
AUTHOR = "author { __typename login } authorAssociation"
COMMENT = "databaseId body createdAt lastEditedAt " + AUTHOR  # spec 160: a text's id and edit bind its reading


# The forge's own holds on an issue (spec 017): the issues it is blocked by, and its
# sub-issues, each with its repository, so a relation across repos holds as well
NATIVE_FIELDS = ("blockedBy", "subIssues")
NATIVE_NODES = (
    "pageInfo { hasNextPage endCursor } nodes { number state stateReason closedAt repository { nameWithOwner } }"
)
# A sub-issue's title and body tell a project's check issue (spec 106): the head is held without one;
# its createdAt makes the body's facts, whose item pair says it is a check (S-160-18)
SUB_NODES = NATIVE_NODES.replace("nodes { number", "nodes { number title body createdAt", 1)
FIELD_NODES = {"blockedBy": NATIVE_NODES, "subIssues": SUB_NODES}
NATIVE = "".join(f"\n        {field}(first: 50) {{ {FIELD_NODES[field]} }}" for field in NATIVE_FIELDS)
# A build issue's feature issue is its sub-issue parent, whose milestone it should share; a
# person's item reads STALE_HANDOFF once its parent closed (#1313), from the same field
# (spec 022): one field of the same query, never a call per issue
PARENT = "\n        parent { number state closedAt repository { nameWithOwner } milestone { title } }"


# Spec 165: what tells a self-found issue accepted (the logins of the `+1` reactions on its body,
# S-165-5) and accepted work (the open issues the forge says it blocks, S-165-4). The item cache
# asks them of every issue it reads; the triage read only of its self-found candidates, in a query
# of their own, so its open issues' query stays as it was (S-165-8)
REACTION_CAP = 100  # the `+1` reactions read of one body
ACCEPTED = f"reactions(content: THUMBS_UP, first: {REACTION_CAP}) {{ nodes {{ user {{ login }} }} }}"
BLOCKING = "blocking(first: 50) { nodes { number state repository { nameWithOwner } } }"


def accepted_fields(native: bool) -> str:
    """Spec 165: the fields an issue's acceptance reads, its `+1` reactions, and with ``native``
    the open issues it blocks, which only a forge with issue dependencies has"""
    return ACCEPTED + (" " + BLOCKING if native else "")


UTC = dt.UTC


def issue_fields(native: bool, accepted: bool = True) -> str:
    """An open issue's own fields, as open_issue_fields' nodes and a numbered read (spec 103)
    ask for them; updatedAt is what the patched tier 6 read keeps of it, and lastEditedAt when
    its body was last edited, which ends an opportunity's `Kept open until:` hold (#2266). With
    ``accepted`` (the item cache's read), its `+1` reactions and what it blocks too (spec 165);
    the triage read asks without them (S-165-8)"""
    return (
        """
        number title body createdAt updatedAt lastEditedAt """
        + AUTHOR
        + """
        milestone { title }
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        assignees(first: 10) { nodes { login } }
        comments(last: 50) { nodes { """
        + COMMENT
        + """ } }
        timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: 50) {
          pageInfo { hasNextPage endCursor }"""
        + OPEN_TIMELINE
        + """
        }"""
        + (NATIVE + PARENT if native else "")
        + ("\n        " + accepted_fields(native) if accepted else "")
    )


COMMENTS_CAP = 50  # comments(last: 50) in OPEN_ISSUE


# An agent's record (spec 050, D-62): `shipmill gh` adds this line to every body it writes, so
# a body carrying it on any line, stripped, is never a person's reply or veto
AGENT_MARKER = AGENT_LINE
GHOST = "ghost"  # the login GitHub gives a deleted account, and login() a null author


# The author associations whose comment answers a question, and whose issue an unattended
# session works on (D-16); CONTRIBUTOR, FIRST_TIMER, NONE, and the rest never count
TRUSTED = authors.TRUSTED  # D-16; an association outside it may still be trusted by write access (D-223)


# A person's item (spec 017): its assignees do it, a hand-off comment tells them it is
# their turn, and a verified comment records that a session checked a close by hand
HUMAN_LABEL = HUMAN
# A role's item (spec 036): labelled role:<name>, a person's item exactly as a human one,
# which counts as role:maintainer. --role NAME=FILLER,... gives each role's fillers, already
# resolved: a role name, a GitHub user login, or a team as @<org>/<team-slug>
ROLE_PREFIX = ROLE
MAINTAINER = "maintainer"


def issue_labels(node: Mapping[str, Any]) -> Labels:
    """Spec 151: an issue's or pull request's labels as GitHub spells them, each compared by
    `LabelName`, case-blind, as GitHub compares a label's name"""
    return Labels.of(str(n["name"]) for n in node["labels"]["nodes"])


def loose_labels(nodes: object) -> Labels:
    """issue_labels read without failing: the label nodes' names that are non-empty strings,
    none from an answer of another shape"""
    if not isinstance(nodes, list):
        return Labels()
    return Labels.of(n["name"] for n in nodes if isinstance(n, dict) and isinstance(n.get("name"), str) and n["name"])


def label_roles(labels: Labels) -> list[str]:
    """item_roles over an item's labels (#2922)"""
    found: list[str] = []
    for label in labels:
        if label == LabelName(HUMAN_LABEL):
            role = MAINTAINER
        elif label.starts(ROLE_PREFIX):
            role = label.key[len(ROLE_PREFIX) :]
        else:
            continue
        if role not in found:
            found.append(role)
    return found


def own_body(node: Mapping[str, Any], bot_login: str | None) -> bool:
    """D-62: whether an item's body is shipmill's own: it carries the agent marker, and where the
    --bot-login names the App, the App wrote it (a node read without its author by the marker
    alone)"""
    body = str(node.get("body") or "")
    if "authorAssociation" not in node and node.get("author") is None:
        return by_agent(body)
    return own_text(body, author_of(node), app_of(bot_login))


def covers_part(pr: Mapping[str, Any], number: int, bot_login: str | None) -> bool:
    """Whether a pull request covers part of the issue (#1678, spec 160 E1): shipmill's own body
    (own_body) by the `item part_of=` pair opening it, as `shipmill pr open --part-of` writes it; a
    person's by the `read part_of=` reading bound to it (readings.node_reading). A `Part of #N` line
    counts for nothing in either. A timeline read gives a linked pull request's body without its
    comments, so a person's binds none there"""
    if own_body(pr, bot_login):
        return item_marks.part_of(str(pr.get("body") or "")) == number
    reading = readings.node_reading(pr, item_marks.HOME, bot_login)
    named = None if reading is None else reading.values.get("part_of")
    return isinstance(named, ItemRef) and named.repo == item_marks.HOME and named.number == number


def spec_for(body: str) -> tuple[str | None, int] | None:
    """The issue a pull request's body is the spec for, its owner/repo (None for a plain #N) and
    number: shipmill's own body (D-62) by the `item spec_for=` pair that opens it, as spec open
    writes it; a person's `Spec for #N` line counts for nothing (spec 160). A person's spec pull
    request is one by its `read spec_for=` reading, which pr_gate.py reads from its thread; the
    timeline read gives a linked pull request's body without its comments, so none here"""
    return item_marks.spec_for(body) if item_marks.signed(body) else None


def timeline_pulls(issue: Mapping[str, Any]) -> list[tuple[dict[str, Any], bool, bool]]:
    """The pull requests of the repo an issue's timeline links, each node's with whether a
    cross-reference gave it (a ConnectedEvent's subject, linked by hand, is none) and whether
    GitHub says it will close the issue (willCloseTarget)"""
    found = []
    for node in issue["timelineItems"]["nodes"]:
        if "subject" in node:
            pr, cross = node["subject"] or {}, False
        elif "source" in node and not node.get("isCrossRepository"):
            pr, cross = node["source"] or {}, True
        else:
            continue
        if "number" in pr:
            found.append((pr, cross, bool(node.get("willCloseTarget"))))
    return found


def linked_pulls(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> tuple[LinkedPull, ...]:
    """#2920: the pull requests of the repo an issue's timeline links, as facts with no text, by
    number: how each names the issue (willCloseTarget, covers_part; a hand link closes it whole), whether its
    body's `item spec_for=` pair names it (spec_prs, its trust left to the reader), its
    author (a cross-reference's, with its association), draft, labels, merge and close"""
    number = int(issue["number"])
    own = "/".join(repo).lower()
    rank = {None: 0, PullLink.PART: 1, PullLink.WHOLE: 2}
    seen: dict[int, dict[str, Any]] = {}
    for pr, cross, will in timeline_pulls(issue):
        n = int(pr["number"])
        was = seen.setdefault(n, {"link": None, "spec": False, "author": None, "draft": False})
        was["state"] = PullState(pr["state"])
        link = None
        if not cross or will:
            link = PullLink.WHOLE
        elif covers_part(pr, number, bot_login):
            link = PullLink.PART
        if rank[link] > rank[was["link"]]:  # a closer by any of its links closes it whole (linked_prs)
            was["link"] = link
        if cross:
            named = spec_for(str(pr.get("body") or ""))
            was["spec"] |= named is not None and named[1] == number and (named[0] is None or named[0].lower() == own)
        if was["author"] is None or (cross and "authorAssociation" in pr):
            was["author"] = author_of(pr)
        was["draft"] |= pr.get("isDraft") is True
        if "labels" in pr:
            was["labels"] = issue_labels(pr)
        for key, field in (("merged_at", "mergedAt"), ("closed_at", "closedAt")):
            if pr.get(field):
                was[key] = str(pr[field])
    return tuple(LinkedPull(n, **seen[n]) for n in sorted(seen))


def said(node: Mapping[str, Any]) -> command_marks.Said:
    """One comment node as the hold read takes it: its text, and the databaseId, author and times
    a reading binds to, where the read gave them"""
    created = node.get("createdAt")
    return command_marks.Said(
        str(node.get("body") or ""),
        author_of(node) if node.get("author") is not None or "authorAssociation" in node else None,
        comment_id(node),
        None if not created else timestamp(str(created)).astimezone(UTC),
        edited_at(node),
    )


def body_depends(node: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23: the items an item's body says it depends on beyond what the forge holds: shipmill's
    own body (own_body, D-62) by the `item depends=` pair that opens it, which `chains.py link`
    writes where the forge can't hold the blocked-by relation; a person's body by the
    `read depends=` reading bound to it (readings.node_reading). A plain #N is one of repo's own,
    each once in order. A `Depends on` line counts for nothing, and a pair pasted into a person's
    body holds nothing. A node read without its comments binds no reading, so a person's body
    names none then, and neither does a body whose author the model refuses (#2915:
    readable_facts, the issue gated by its text)"""
    if own_body(node, bot_login):
        return list(dict.fromkeys(ref_of(r) for r in item_marks.depends(str(node.get("body") or ""), "/".join(repo))))
    whole_thread(node, repo)  # the readings comment may be among the comments the read left out
    try:
        reading = readings.node_reading(node, "/".join(repo), bot_login)
    except ShipmillError:
        return []
    named = () if reading is None else reading.values.get("depends", ())
    refs = named if isinstance(named, tuple) else ()
    return list(dict.fromkeys(ref_of(r) for r in refs if isinstance(r, ItemRef)))


# S-160-23: an item's fields item_depends reads: what tells shipmill's own body from a person's and
# binds a person's body to its reading, and the newest THREAD_WINDOW comments, its readings comment
# and waits-on pairs among them, with where older ones start (complete_thread pages them back)
THREAD_WINDOW = 50
THREAD_PAGE = 100  # GitHub's largest page, for the older comments complete_thread reads
WINDOW_INFO = "pageInfo { hasPreviousPage startCursor }"
PULL_DEPENDS = (
    "number body createdAt lastEditedAt "
    + AUTHOR
    + f" comments(last: {THREAD_WINDOW}) {{ {WINDOW_INFO} nodes {{ "
    + COMMENT
    + " } }"
)
# (query, its $owner and $name) -> GitHub's whole answer, as a read's own GraphQL runner gives it
ThreadRead = Callable[[str, Mapping[str, str]], Mapping[str, Any]]


def older_page(number: int, cursor: str) -> str:
    """The query of an issue's or a pull request's THREAD_PAGE comments before cursor, its number
    and cursor written into it, so every read's runner can run it with $owner and $name alone"""
    comments = f"comments(last: {THREAD_PAGE}, before: {json.dumps(cursor)}) {{ {WINDOW_INFO} nodes {{ {COMMENT} }} }}"
    return (
        "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
        f" issueOrPullRequest(number: {number}) {{ ... on Issue {{ {comments} }}"
        f" ... on PullRequest {{ {comments} }} }} }} }}"
    )


def complete_thread(item: dict[str, Any], repo: tuple[str, str], graphql: ThreadRead) -> None:
    """Spec 160 (#2960): an item's comments, read as its newest THREAD_WINDOW with WINDOW_INFO,
    paged back through graphql until none is left out, oldest first, so its readings comment and
    every waits-on pair are read; a read that left none out reads nothing more. A page GitHub
    refuses, or a cursor that doesn't advance, fails the read, as any failed read does"""
    comments = item.get("comments")
    ref = f"{'/'.join(repo)}#{item.get('number')}"
    if not isinstance(comments, dict) or dig(comments, "pageInfo", "hasPreviousPage") is not True:
        return
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = thread_cursor(comments["pageInfo"].get("startCursor"), seen, ref)
        answer = graphql(older_page(int(item["number"]), cursor), {"owner": repo[0], "name": repo[1]})
        if answer.get("errors"):
            raise ShipmillError(f"{ref}'s older comments can't be read: {json.dumps(answer['errors'])[:200]}")
        page = dig(answer, "data", "repository", "issueOrPullRequest", "comments")
        if not isinstance(page, dict) or not isinstance(page.get("nodes"), list):
            raise ShipmillError(f"{ref}'s older comments can't be read: GitHub answered no page of them")
        info = page.get("pageInfo")
        if not isinstance(info, dict) or not isinstance(info.get("hasPreviousPage"), bool):
            raise ShipmillError(f"{ref}'s older comments can't be read: GitHub answered a page with no pageInfo")
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = info


def thread_cursor(cursor: str | None, seen: set[str], ref: str, what: str = "older comments") -> str:
    """complete_thread's next cursor (#3041): advance's check, failing as a ShipmillError naming
    the item, so a read that pages a long thread back fails as any failed read does"""
    if not cursor or cursor in seen:
        raise ShipmillError(f"{ref}: GitHub reported {what}, but the page cursor did not advance ({cursor!r})")
    seen.add(cursor)
    return cursor


RELATION_PAGE = 100  # GitHub's largest page, for the later pages complete_relations reads
RELATION_WORDS = {"blockedBy": "blocking issues", "subIssues": "sub-issues", "timelineItems": "timeline events"}
TIMELINE_TYPES = "itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT]"


def later_page(number: int, field: str, cursor: str) -> str:
    """The query of an issue's next RELATION_PAGE blockedBy, subIssues or timelineItems after cursor,
    its number and cursor written into it, as older_page writes its own"""
    timeline = field == "timelineItems"
    types = f"{TIMELINE_TYPES}, " if timeline else ""
    nodes = f"pageInfo {{ hasNextPage endCursor }}{OPEN_TIMELINE}" if timeline else FIELD_NODES[field]
    return (
        "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
        f" issue(number: {number}) {{ {field}({types}first: {RELATION_PAGE}, after: {json.dumps(cursor)})"
        f" {{ {nodes} }} }} }} }}"
    )


def complete_relations(item: dict[str, Any], repo: tuple[str, str], graphql: ThreadRead) -> None:
    """#3173, #3344: an issue's blockedBy, subIssues and timelineItems, read as their first page with
    its pageInfo, paged forward through graphql until none is left out, as the triage read's
    complete_refs pages them, so an issue past 50 of any keeps every one. A page
    GitHub refuses, or a cursor that doesn't advance, fails the read, as complete_thread's does"""
    ref = f"{'/'.join(repo)}#{item.get('number')}"
    for field in RELATION_WORDS:
        items = item.get(field)
        if not isinstance(items, dict) or dig(items, "pageInfo", "hasNextPage") is not True:
            continue
        what = RELATION_WORDS[field]
        seen: set[str] = set()
        while items["pageInfo"]["hasNextPage"]:
            cursor = thread_cursor(items["pageInfo"].get("endCursor"), seen, ref, f"more {what}")
            answer = graphql(later_page(int(item["number"]), field, cursor), {"owner": repo[0], "name": repo[1]})
            if answer.get("errors"):
                raise ShipmillError(f"{ref}'s {what} can't be read: {json.dumps(answer['errors'])[:200]}")
            page = dig(answer, "data", "repository", "issue", field)
            if not isinstance(page, dict) or not isinstance(page.get("nodes"), list):
                raise ShipmillError(f"{ref}'s {what} can't be read: GitHub answered no page of them")
            info = page.get("pageInfo")
            if not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool):
                raise ShipmillError(f"{ref}'s {what} can't be read: GitHub answered a page with no pageInfo")
            items["nodes"] = items["nodes"] + page["nodes"]
            items["pageInfo"] = info


def whole_thread(item: Mapping[str, Any], repo: tuple[str, str]) -> None:
    """Spec 160 (#2960): an item whose read left older comments out (`pageInfo.hasPreviousPage`)
    is no input to a state reader: each read that asks for WINDOW_INFO completes the thread first
    (complete_thread), so this guard fails only a read that forgot to, never a long thread"""
    if dig(item, "comments", "pageInfo", "hasPreviousPage") is True:
        raise ShipmillError(
            f"{'/'.join(repo)}#{item.get('number')}: its read holds only its newest comments, and its"
            " state is read from its whole thread (its readings comment, its waits-on pairs);"
            " complete_thread pages them back first"
        )


def own_waits(
    item: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """S-160-23: each comment of shipmill's own (D-62) on an item that a `waits-on` pair opens,
    oldest first, with its pair; with trusted_only, a trusted author's alone (D-16, #2478),
    filtered before the newest is taken, so an outsider's pasted pair can't displace the wait. On
    a pull request the newest is its wait (pull_depends), and `chains.py unlink` deletes them all
    to take it up; on an issue each one without `turn` holds its item (item_depends), and unlink
    deletes those naming the item it takes off"""
    whole_thread(item, repo)
    app = app_of(bot_login)
    found: list[tuple[Mapping[str, Any], command_marks.WaitMark]] = []
    for node in item["comments"]["nodes"]:
        # the pair first: a comment that opens with none is no wait, whoever wrote it, so an
        # author the model refuses on it (#2915) leaves the issue read by its text
        wait = command_marks.waits_on(str(node.get("body") or ""), "/".join(repo))
        if wait is None or not said(node).own(app):
            continue
        if not trusted_only or by_trusted(dict(node), bot_login):
            found.append((node, wait))
    return found


def pull_depends(
    pull: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[Ref]:
    """S-160-23: the items a pull request depends on, which GitHub's blocked-by relation can't
    hold (it holds issues alone): the `depends=` of the reading bound to a person's body
    (body_depends), and the item of the newest `waits-on` pair that opens a comment of shipmill's
    own (D-62, own_waits), as `shipmill wait` and `chains.py link` post it on shipmill's own pull
    request, where that pair has no `turn`: a newer pair replaces an older one, as walk.waits_on
    reads it, and a newer `turn` pair holds nothing. With trusted_only, that pair holds where a
    trusted author wrote its comment alone (D-16, #2478). A `Depends on #N` line counts for
    nothing, and so does a comment's prose. A plain #N is one of repo's own, each item once in
    order, the pull request itself none. The node carries its body's createdAt and lastEditedAt
    and its comments (PULL_DEPENDS)"""
    found = body_depends(pull, repo, bot_login)
    waits = own_waits(pull, repo, bot_login, trusted_only)
    if waits and waits[-1][1].holds:
        found.append(ref_of(waits[-1][1].item))
    own = fold((*repo, int(pull["number"])))
    return list(dict.fromkeys(r for r in found if fold(r) != own))


# D-62 where the App is set but the reader doesn't know its login (doctor, or `chains.py link`
# without --bot-login): a login no account has, so no text matches it by login; app_texts reads it
ANY_APP = "(the App)[bot]"


def _by_bot(node: Mapping[str, Any]) -> bool:
    author = node.get("author")
    return isinstance(author, Mapping) and author.get("__typename") == "Bot"


def app_texts(node: Mapping[str, Any], bot_login: str | None) -> tuple[Mapping[str, Any], str | None]:
    """D-62, failing closed: with bot_login ANY_APP, the node with a Bot's texts alone, its other
    comments dropped and a body a Bot didn't write emptied, read then as without an App (the agent
    marker alone), so a person's pasted pair or waits-on comment holds nothing, since no person
    writes as a Bot; any other bot_login, the node and the login as they are"""
    if bot_login != ANY_APP:
        return node, bot_login
    found = dict(node)
    comments = node.get("comments")
    if isinstance(comments, Mapping):
        found["comments"] = {**comments, "nodes": [c for c in comments.get("nodes") or [] if _by_bot(c)]}
    if not _by_bot(node):
        found["body"] = ""
    return found, None


def issue_waits(
    issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """S-160-23, D-62, D-16: the waits-on comments that record an issue's waits, oldest first, as
    every reader and `chains.py link` count them: shipmill's own (own_waits: the App's where
    bot_login names it; ANY_APP a Bot's, app_texts; with no login the agent marker) and by a
    trusted author (by_trusted: the --bot-login, or an OWNER, MEMBER or COLLABORATOR) or, read
    with no login, a Bot, since no person writes as one; so an outsider's pasted pair records
    nothing, and where a login is given it alone, not any Bot, is the App"""
    texts, login = app_texts(issue, bot_login)
    unknown = login is None  # no login given, or ANY_APP, whose texts app_texts kept are a Bot's
    return [(c, w) for c, w in own_waits(texts, repo, login) if by_trusted(dict(c), login) or (unknown and _by_bot(c))]


def item_depends(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23: the items an issue depends on beyond what its blocked-by relations hold, where the
    forge refused one or the issue waits on a pull request: the `item depends=` pair that opens
    shipmill's own body (D-62, read with bot_login; ANY_APP a Bot's body, app_texts), or a
    person's reading's `depends=` (body_depends), and each item whose newest `waits-on` pair among
    the comments that record a wait (issue_waits) holds it (holding_waits), as `chains.py link`
    posts one per item through `shipmill wait` on a person's issue. A `Depends on #N` line, an
    outsider's pasted pair, and, with the App set, a pair pasted into a person's body count for
    nothing. A plain #N is one of repo's own, each item once in order, the issue itself none. The
    node carries its body's author, createdAt and lastEditedAt and its comments (PULL_DEPENDS)"""
    texts, login = app_texts(issue, bot_login)
    found = body_depends(texts, repo, login)
    found.extend(ref_of(item) for item in holding_waits(issue_waits(issue, repo, bot_login)))
    own = fold((*repo, int(issue["number"])))
    return list(dict.fromkeys(r for r in found if fold(r) != own))


def holding_waits(waits: Sequence[tuple[Mapping[str, Any], command_marks.WaitMark]]) -> list[ItemRef]:
    """S-160-23: the items an issue's waits-on pairs (own_waits, oldest first) hold it on: each
    item's newest pair, where it has no `turn`, as pull_depends judges a pull request's one wait;
    in the order each item was first named"""
    return held_items([wait for _, wait in waits])


def held_items(waits: Sequence[command_marks.WaitMark]) -> list[ItemRef]:
    """holding_waits over the pairs alone, as an issue's facts hold them (recorded_facts)"""
    newest: dict[tuple[str, str, int], command_marks.WaitMark] = {}
    for wait in waits:
        newest[fold(ref_of(wait.item))] = wait  # a later pair on the item replaces an earlier one
    order = list(dict.fromkeys(fold(ref_of(w.item)) for w in waits))
    return [newest[key].item for key in order if newest[key].holds]


def recorded_depends(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23, S-041-23: what records an issue's wait beyond its relations, for HOLD_UNLINKED and
    the issue's facts: its body's (body_depends), and its own waits-on comments (item_depends)
    only while it carries `text-wait`, which `chains.py link` adds with the comment it posts where
    the forge refused the relation (spec 126). A `shipmill wait` hold whose link never ran is the
    same comment with no label: it is the hold to link, not its record. A node read without its
    labels reads by its body alone"""
    labels = (issue.get("labels") or {}).get("nodes")
    if isinstance(labels, list) and TEXT_WAIT in loose_labels(labels):
        return item_depends(issue, repo, bot_login)
    own = fold((*repo, int(issue["number"])))
    return [r for r in body_depends(issue, repo, bot_login) if fold(r) != own]


def dig(value: Any, *keys: str) -> Any:
    """``value[k1][k2]...``, or None where a step isn't a dict holding the key"""
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


Ref = tuple[str, str, int]


def ref_of(ref: ItemRef) -> Ref:
    """An item reference as the triage read spells one, (owner, name, number)"""
    owner, name = ref.repo.split("/")
    return owner, name, ref.number


def fold(ref: Ref) -> Ref:
    """GitHub owner and repo names ignore case: O/R#3 and o/r#3 are one issue"""
    return (ref[0].lower(), ref[1].lower(), ref[2])


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time; tagger dates carry an offset, comment dates a "Z", which
    fromisoformat rejects before Python 3.11; one without a timezone or not ISO 8601 raises a
    ShipmillError (the triage read's own timestamp turns it into its exit 2)"""
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise ShipmillError(f"gh returned a time without a timezone or not ISO 8601: {text!r}")
    return moment


def login(author: dict[str, Any] | None) -> str:
    """An author's login as REST and --bot-login spell it: a Bot's with "[bot]", a deleted
    account's as ghost"""
    if not author:
        return GHOST
    name = str(author.get("login") or GHOST)
    if author.get("__typename") == "Bot" and not name.endswith("[bot]"):
        name += "[bot]"
    return name


def same_login(a: str, b: str) -> bool:
    return a.lower() == b.lower()  # GitHub logins ignore case


def by_agent(body: str) -> bool:
    """Whether a body carries the agent marker (spec 050): any line, stripped, is
    <!-- shipmill:agent --> or the marker with attributes after a space"""
    return any(AGENT_MARKER.fullmatch(line.strip()) for line in body.splitlines())


def trusted(author: str, association: str, bot_login: str | None) -> bool:
    """D-16: an OWNER, MEMBER, or COLLABORATOR, or the sessions' own bot; D-223: or a person with
    write access whose association reads NONE or CONTRIBUTOR to the token that read it"""
    if bot_login is not None and same_login(author, bot_login):
        return True
    return authors.trusted(association, author)


def by_trusted(comment: dict[str, Any], bot_login: str | None) -> bool:
    """A comment by an OWNER, MEMBER, or COLLABORATOR, or by the --bot-login (D-16): the
    only authors whose hand-off or verified marker counts"""
    return trusted(login(comment.get("author")), str(comment.get("authorAssociation") or "NONE"), bot_login)


def opening_kind(remark: Remark) -> str | None:
    """The kind of the marker whose pair opens a comment, which says what the comment is; None
    for a person's comment, a plain one, or one whose opening pair is malformed"""
    found = remark.opening
    return None if found is None else found.kind


def opens_as(remark: Remark, kind: str) -> bool:
    """Whether a comment's opening pair is a well-formed marker of kind"""
    return opening_kind(remark) == kind


def author_of(node: Mapping[str, Any]) -> Author:
    """Spec 158: who wrote a node, its login as login() spells it, its association, and whether
    GitHub gave it as a Bot; an association GitHub doesn't give is refused"""
    association = str(node.get("authorAssociation") or "NONE")
    author = node.get("author") or {}
    try:
        return Author(login(author), Association(association), author.get("__typename") == "Bot")
    except ValueError as error:
        raise ShipmillError(f"an author association GitHub doesn't give: {association!r}") from error


def remark(comment: Mapping[str, Any], repo: tuple[str, str], app: str | None = None) -> Remark:
    """Spec 158, S-160-18: one comment as this read gives it: its native facts, whether it is
    shipmill's own and its markers, as the codec parses them, never its text. D-62: where the App
    is set (``app``, its login), a comment carrying the agent marker by anyone else is a person's,
    its pairs none, so a person who pastes the agent line counts for nothing as shipmill"""
    body = str(comment.get("body") or "")
    author = author_of(comment)
    at = timestamp(str(comment.get("createdAt"))).astimezone(UTC)
    marks, malformed = text_marks(body, author, at, repo, app)
    return Remark(
        author,
        at,
        own_text(body, author, app),  # #2915: the marker on a line of its own, by the App where set (D-62)
        comment_id(comment),
        edited_at(comment),
        marks,
        malformed,
    )


def own_text(body: str, author: Author, app: str | None) -> bool:
    """D-62: whether a text is shipmill's own: it carries the agent marker on a line of its own,
    and where the App is set (``app``, its login), the App wrote it"""
    return by_agent(body) and (app is None or author.login.lower() == app.lower())


def text_marks(
    body: str, author: Author, at: dt.datetime, repo: tuple[str, str], app: str | None = None
) -> tuple[tuple[Marker, ...], tuple[Malformed, ...]]:
    """Spec 160 part 3: a text's markers and malformed lines, as the codec parses them (S-160-6:
    a text without the agent marker holds none; D-62: where the App is set, ``app``, a text by
    anyone else holds none either)"""
    found = parse(body, author, at, "/".join(repo), app=app)
    return (
        tuple(m for m in found if isinstance(m, Marker)),
        tuple(m for m in found if isinstance(m, Malformed)),
    )


def comment_id(node: Mapping[str, Any]) -> int | None:
    """A comment's databaseId; None where the read didn't ask for it"""
    found = node.get("databaseId")
    if found is None:
        return None
    if type(found) is not int or found < 1:
        raise ShipmillError(f"a comment's databaseId is a whole number from 1, got {found!r}")
    return found


def edited_at(node: Mapping[str, Any]) -> dt.datetime | None:
    """A text's lastEditedAt in UTC; None when never edited or not read"""
    found = node.get("lastEditedAt")
    return None if not found else timestamp(str(found)).astimezone(UTC)


def body_facts(node: Mapping[str, Any], repo: tuple[str, str], app: str | None = None) -> TextFacts | None:
    """Spec 160 part 3: an item's body as the prose rule reads it, its native facts and markers,
    never its text; None for a read that gave no body or no createdAt. D-62: where the App is set
    (``app``), a body by anyone else is a person's, whatever lines it carries"""
    body, created = node.get("body"), node.get("createdAt")
    if not isinstance(body, str) or not created:
        return None
    author = author_of(node)
    at = timestamp(str(created)).astimezone(UTC)
    marks, malformed = text_marks(body, author, at, repo, app)
    own = own_text(body, author, app)
    return TextFacts(CommentRef(None), author, at, edited_at(node), own, marks, malformed)


def remarks(comments: Sequence[Mapping[str, Any]], repo: tuple[str, str], app: str | None = None) -> tuple[Remark, ...]:
    """Spec 158: an item's comments, oldest first, as remark gives each, the App's login, ``app``,
    telling shipmill's own from a person's (D-62)"""
    return tuple(remark(comment, repo, app) for comment in comments)


def relation_refs(issue: Mapping[str, Any], field: str) -> tuple[ItemRef, ...]:
    nodes = (issue.get(field) or {}).get("nodes", [])
    return tuple(dict.fromkeys(ItemRef(n["repository"]["nameWithOwner"], int(n["number"])) for n in nodes))


def opened(node: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Whether a node is open, and when it closed: a node read without `state` is an open one,
    as the open issues' connection reads them"""
    state = node.get("state", "OPEN")
    if state not in ("OPEN", "CLOSED", "MERGED"):
        raise ShipmillError(f"#{node.get('number')}: a state GitHub doesn't give: {state!r}")
    closed = node.get("closedAt") if state != "OPEN" else None
    if state != "OPEN" and not isinstance(closed, str):
        raise ShipmillError(f"#{node.get('number')}: a closed item needs its closedAt")
    return state == "OPEN", closed


def issue_facts(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None) -> ItemFacts:
    """Spec 158: an issue's facts from the triage read's node: its title, updatedAt, labels,
    author, `Serves:` goal, the items it waits on (its blocked-by relations and its body's
    `item depends=` pair or reading, whatever their state), its parent, sub-issues and the pull requests that
    close it whole, the pull requests of its repo its timeline links (#2920), each comment's
    remark, its assignees and its milestone (#2922). No body or comment text, no state and no
    trust. D-62: where the --bot-login names the App, only the App's text is shipmill's own"""
    app = app_of(bot_login)
    ref = ItemRef("/".join(repo), int(issue["number"]))
    whole_thread(issue, repo)
    open_, closed = opened(issue)
    lines = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in recorded_depends(issue, repo, bot_login))
    blocked = tuple(r for r in relation_refs(issue, "blockedBy") if r != ref)
    waits = tuple(r for r in dict.fromkeys((*blocked, *lines)) if r != ref)
    parent = issue.get("parent")
    pulls = linked_pulls(issue, repo, bot_login)
    closes = tuple(ItemRef(ref.repo, p.number) for p in pulls if p.link is PullLink.WHOLE)
    children = tuple(r for r in relation_refs(issue, "subIssues") if r != ref)
    return ItemFacts(
        ref,
        Kind.ISSUE,
        open=open_,
        title=str(issue["title"]),
        updated_at=issue.get("updatedAt"),
        closed_at=closed,
        waits_on=waits,
        parent=None if not parent else ItemRef(parent["repository"]["nameWithOwner"], int(parent["number"])),
        children=children,
        closes=tuple(dict.fromkeys(closes)),
        labels=issue_labels(issue),
        author=author_of(issue),
        comments=remarks(issue["comments"]["nodes"], repo, app),
        blocked_by=blocked,
        pulls=pulls,
        assignees=tuple(str(n["login"]) for n in (issue.get("assignees") or {}).get("nodes", [])),
        milestone=(issue.get("milestone") or {}).get("title"),
        closed_as=None if open_ or not issue.get("stateReason") else Closed(issue["stateReason"]),
        child_count=child_count(issue, children),
        body=body_facts(issue, repo, app),
        accepted_by=accepted_logins(issue),
        blocking=tuple(r for r in open_blocking(issue) if r != ref),
    )


def accepted_logins(issue: Mapping[str, Any]) -> tuple[str, ...]:
    """S-165-5: the logins of the `+1` reactions on an issue's body, each once, in GitHub's order;
    a reaction whose user GitHub gives none (a deleted account) names nobody. None asked, none"""
    nodes = (issue.get("reactions") or {}).get("nodes") or []
    found = (dig(n, "user", "login") for n in nodes if isinstance(n, dict))
    return tuple(dict.fromkeys(str(login) for login in found if isinstance(login, str) and LOGIN.fullmatch(login)))


def open_blocking(issue: Mapping[str, Any]) -> tuple[ItemRef, ...]:
    """S-165-4: the open issues an issue's `blocking` relation names, each once; none asked, none"""
    nodes = (issue.get("blocking") or {}).get("nodes") or []
    return tuple(
        dict.fromkeys(
            ItemRef(n["repository"]["nameWithOwner"], int(n["number"]))
            for n in nodes
            if isinstance(n, dict) and n.get("state") == "OPEN"
        )
    )


def child_count(issue: Mapping[str, Any], children: Sequence[ItemRef]) -> int | None:
    """#3173: how many sub-issues the forge counts: its subIssues' totalCount where the read asked
    it (the item cache's), else the children it read; None when the read gave no subIssues"""
    subs = issue.get("subIssues")
    if subs is None:
        return None
    total = subs.get("totalCount") if isinstance(subs, dict) else None
    if total is None:
        return len(children)
    if type(total) is not int or total < 0:
        raise ShipmillError(f"#{issue.get('number')}: a sub-issue totalCount is a whole number, got {total!r}")
    return total


# Spec 158: a pull request's own read, as the item cache reads one in full: the facts the list read
# gives and its head, base, draft, merge state, check rollup, fork, assignees and comments
PULL_FACTS = (
    "number title body createdAt lastEditedAt state closedAt updatedAt "
    + AUTHOR
    + " labels(first: 100) { nodes { name } } headRefOid baseRefName isDraft mergeStateStatus"
    + " isCrossRepository assignees(first: 100) { nodes { login } }"
    + " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
    + f" comments(last: {THREAD_WINDOW}) {{ {WINDOW_INFO} nodes {{ "
    + COMMENT
    + " } }"
)


def pull_facts(pull: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None) -> ItemFacts:
    """Spec 158: a pull request's facts from a PULL_FACTS node: its title, updatedAt, labels,
    author, assignees, `Serves:` goal, what it depends on (pull_depends, S-160-23), head, base,
    draft, merge state, check rollup and fork, and each comment's remark. No body or comment text"""
    ref = ItemRef("/".join(repo), int(pull["number"]))
    open_, closed = opened(pull)
    commits = (pull.get("commits") or {}).get("nodes") or []
    rollup = ((commits[0].get("commit") or {}).get("statusCheckRollup") or {}).get("state") if commits else None
    whole_thread(pull, repo)
    # S-160-23: a pull request has no blocked-by relation: its reading's depends= and its waits-on pairs
    waits = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in pull_depends(pull, repo, bot_login))
    return ItemFacts(
        ref,
        Kind.PULL,
        open=open_,
        title=str(pull["title"]),
        updated_at=pull.get("updatedAt"),
        closed_at=closed,
        waits_on=waits,
        labels=issue_labels(pull),
        author=author_of(pull),
        comments=remarks(pull["comments"]["nodes"], repo, app_of(bot_login)),
        pull=PullFacts(
            str(pull["headRefOid"]),
            str(pull["baseRefName"]),
            pull["isDraft"] is True,
            MergeState(pull["mergeStateStatus"]),
            None if rollup is None else Rollup(rollup),
            pull["isCrossRepository"] is True,
        ),
        assignees=tuple(str(a["login"]) for a in pull["assignees"]["nodes"]),
        closed_as=None if open_ else Closed.MERGED if pull["state"] == "MERGED" else Closed.UNMERGED,
        body=body_facts(pull, repo, app_of(bot_login)),
    )


def labels_assignee_note(labels: Labels) -> str:
    """no_assignee_note over an item's labels (#2922)"""
    if HUMAN_LABEL in labels:
        return "labelled human, no assignee"
    shown = " ".join(label.key for label in labels.prefixed(ROLE_PREFIX))
    return f"labelled {shown}, no assignee"


@dataclass(frozen=True)
class Parent:
    """#2922: what the triage read gives of an issue's sub-issue parent beside its reference: its
    state, when it closed, and its milestone's title, the parent's own facts, which the person
    readings take as context (parent_read), as holds_facts takes its relations' states"""

    state: str | None
    closed_at: str | None
    milestone: str | None


@dataclass(frozen=True)
class Person:
    """#2922: what classify_open reads of a person's item (spec 017, spec 036) and of a build
    issue's milestone (spec 022): its roles (item_roles), its assignees (a person's item's), NO_ASSIGNEE's note, the
    OFF_MILESTONE note (off_milestone), STALE_HANDOFF's for a closed parent (stale_handoff), and
    its comments' trusted hand-offs (each with its index and time), done reports (index and
    author, done_report) and counted still-waits comments' times (still_waits). person_text reads
    them from an issue's text, person_facts from its facts; tests/test_s158_triage_person.py
    holds the two equal"""

    roles: tuple[str, ...]
    people: tuple[str, ...]
    unassigned: str
    missed: str | None
    stale: str | None
    handoffs: tuple[tuple[int, dt.datetime], ...]
    done: tuple[tuple[int, str], ...]
    still: tuple[dt.datetime, ...]

    def waits_after(self, since: dt.datetime) -> bool:
        """still_waits: a counted still-waits comment created after ``since``"""
        return any(at > since for at in self.still)


def person_facts(facts: ItemFacts, bot_login: str | None, parent: Parent | None) -> Person:
    """#2922, S-158-6: Person from an issue's facts, reading no text; ``parent``, its parent's
    state, close and milestone as the read gave them (parent_read), is None exactly when the
    facts name no parent"""
    if (parent is None) != (facts.parent is None):
        given = "none" if parent is None else f"a parent ({parent.state or 'no state'})"
        named = "none" if facts.parent is None else str(facts.parent)
        raise ShipmillError(
            f"{facts.ref}: its parent's read and its facts' parent disagree: "
            f"the read gives {given}, the facts name {named}"
        )
    roles = label_roles(facts.labels)
    people = facts.assignees if roles else ()
    still = tuple(
        r.at
        for r in facts.comments
        if opens_as(r, thread_marks.STILL_WAITS) and trusted(r.author.login, r.author.association.value, bot_login)
    )
    missed = stale = None
    if facts.parent is not None and parent is not None:
        if facts.parent.repo.lower() == facts.ref.repo.lower() and parent.milestone not in (None, facts.milestone):
            where = f"milestone {facts.milestone}" if facts.milestone is not None else "no milestone"
            missed = f"parent #{facts.parent.number} is in milestone {parent.milestone}, this is in {where}"
        closed = parent.closed_at
        waits = closed is not None and any(at > timestamp(closed) for at in still)
        if parent.state == "CLOSED" and roles and not waits:
            stale = f"parent {facts.parent} closed"

    def counts(r: Remark) -> bool:
        return trusted(r.author.login, r.author.association.value, bot_login)

    read = readings.remark_readings(facts.comments, bot_login)

    def done(r: Remark) -> bool:  # done_report over a remark: its reading's done=yes
        return r.id is not None and readings.says(read.get(r.id), "done")

    return Person(
        tuple(roles),
        people,
        labels_assignee_note(facts.labels) if roles else "",
        missed,
        stale,
        tuple((i, r.at) for i, r in enumerate(facts.comments) if opens_as(r, thread_marks.HANDOFF) and counts(r)),
        tuple(
            (i, r.author.login)
            for i, r in enumerate(facts.comments)
            if done(r) and (any(same_login(r.author.login, p) for p in people) or counts(r))
        ),
        still,
    )
