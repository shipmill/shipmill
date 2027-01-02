"""The GitHub-JSON-to-ItemFacts codec (spec 158, #3113): the fields an item's read asks GitHub
for (issue_fields, PULL_FACTS, PULL_DEPENDS) and the extraction that turns its answer into facts
(issue_facts, pull_facts, person_facts), with the thread paging (complete_thread) and the reads
of what an item depends on (item_depends) they need.

Moved as it was from the triage read (state/triage.py), so the item cache and the list read take
it without importing that script module (#3113). It runs no process
and exits nothing: a read it can't take raises a ShipmillError, and a page of older comments is
read through the GraphQL runner its caller passes in (complete_thread's graphql).

Spec 166 (S-1, build 8) lifted it into `forge/` as it was; `item_facts.py` imports each name
back. Spec 169 slice 4 moved what the triage rules read of an item's text and people to
`domain/items/item_text.py`, whose names it imports back. S-8 dropped `issue_facts`' and
`pull_facts`' unused `marker` parameter.
"""

import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from shipmill.domain import author as authors
from shipmill.domain.author import app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import issue_origin, label
from shipmill.domain.items.issue_origin import Opened, Written, Wrote
from shipmill.domain.items.item import (
    Closed,
    CloseEvent,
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
from shipmill.domain.items.item_text import AGENT_MARKER as AGENT_MARKER
from shipmill.domain.items.item_text import ANY_APP as ANY_APP
from shipmill.domain.items.item_text import GHOST as GHOST
from shipmill.domain.items.item_text import HUMAN_LABEL as HUMAN_LABEL
from shipmill.domain.items.item_text import MAINTAINER as MAINTAINER
from shipmill.domain.items.item_text import ROLE_PREFIX as ROLE_PREFIX
from shipmill.domain.items.item_text import UTC as UTC
from shipmill.domain.items.item_text import Parent as Parent
from shipmill.domain.items.item_text import Person as Person
from shipmill.domain.items.item_text import Ref as Ref
from shipmill.domain.items.item_text import _by_bot as _by_bot
from shipmill.domain.items.item_text import app_keeps as app_keeps
from shipmill.domain.items.item_text import app_texts as app_texts
from shipmill.domain.items.item_text import author_named as author_named
from shipmill.domain.items.item_text import author_of as author_of
from shipmill.domain.items.item_text import body_depends as body_depends
from shipmill.domain.items.item_text import body_own as body_own
from shipmill.domain.items.item_text import body_refs as body_refs
from shipmill.domain.items.item_text import by_agent as by_agent
from shipmill.domain.items.item_text import by_trusted as by_trusted
from shipmill.domain.items.item_text import comment_id as comment_id
from shipmill.domain.items.item_text import counts_verdict as counts_verdict
from shipmill.domain.items.item_text import covers_part as covers_part
from shipmill.domain.items.item_text import depends_facts as depends_facts
from shipmill.domain.items.item_text import depends_of as depends_of
from shipmill.domain.items.item_text import dig as dig
from shipmill.domain.items.item_text import edited_at as edited_at
from shipmill.domain.items.item_text import facts_own_waits as facts_own_waits
from shipmill.domain.items.item_text import facts_waits as facts_waits
from shipmill.domain.items.item_text import first_line as first_line
from shipmill.domain.items.item_text import fold as fold
from shipmill.domain.items.item_text import held_items as held_items
from shipmill.domain.items.item_text import issue_labels as issue_labels
from shipmill.domain.items.item_text import issue_waits as issue_waits
from shipmill.domain.items.item_text import item_depends as item_depends
from shipmill.domain.items.item_text import label_roles as label_roles
from shipmill.domain.items.item_text import labels_assignee_note as labels_assignee_note
from shipmill.domain.items.item_text import login as login
from shipmill.domain.items.item_text import loose_labels as loose_labels
from shipmill.domain.items.item_text import maintainers_item as maintainers_item
from shipmill.domain.items.item_text import opening_kind as opening_kind
from shipmill.domain.items.item_text import opens_as as opens_as
from shipmill.domain.items.item_text import own_body as own_body
from shipmill.domain.items.item_text import own_text as own_text
from shipmill.domain.items.item_text import own_waits as own_waits
from shipmill.domain.items.item_text import part_covered as part_covered
from shipmill.domain.items.item_text import person_facts as person_facts
from shipmill.domain.items.item_text import records_wait as records_wait
from shipmill.domain.items.item_text import ref_of as ref_of
from shipmill.domain.items.item_text import refused_id as refused_id
from shipmill.domain.items.item_text import remark as remark
from shipmill.domain.items.item_text import said as said
from shipmill.domain.items.item_text import said_bot as said_bot
from shipmill.domain.items.item_text import said_depends as said_depends
from shipmill.domain.items.item_text import said_issue_waits as said_issue_waits
from shipmill.domain.items.item_text import said_own_waits as said_own_waits
from shipmill.domain.items.item_text import said_trusted as said_trusted
from shipmill.domain.items.item_text import said_verdict as said_verdict
from shipmill.domain.items.item_text import said_who as said_who
from shipmill.domain.items.item_text import same_login as same_login
from shipmill.domain.items.item_text import spec_for as spec_for
from shipmill.domain.items.item_text import text_asks as text_asks
from shipmill.domain.items.item_text import text_marks as text_marks
from shipmill.domain.items.item_text import timeline_pulls as timeline_pulls
from shipmill.domain.items.item_text import timestamp as timestamp
from shipmill.domain.items.item_text import triage_comments as triage_comments
from shipmill.domain.items.item_text import triage_remarks as triage_remarks
from shipmill.domain.items.item_text import trusted as trusted
from shipmill.domain.items.item_text import unbound as unbound
from shipmill.domain.items.item_text import whole_thread as whole_thread
from shipmill.domain.items.item_text import without_refused_ids as without_refused_ids
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.pull_plan import goals_served
from shipmill.domain.items.triage_text import opened as opened_text
from shipmill.domain.marks.codec import CommentRef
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


# Spec 165: what tells accepted work, the open issues the forge says an issue blocks (S-165-4). The
# item cache asks them of every issue it reads; the triage read only of its self-found candidates, in
# a query of their own, so its open issues' query stays as it was (S-165-8)
BLOCKING = "blocking(first: 50) { nodes { number state repository { nameWithOwner } } }"


# #4076, S-162-31: an issue's last close event and its closer, native fields (D-198), under an alias of
# its own since timelineItems asks the linked pull requests. The item cache's read alone asks it,
# one node an issue; an issue closed, reopened and closed again reads its latest close
CLOSE_FIELD = "closeEvent"
CLOSE_EVENT = (
    f"{CLOSE_FIELD}: timelineItems(itemTypes: [CLOSED_EVENT], last: 1) {{ nodes {{ ... on ClosedEvent {{"
    " createdAt actor { __typename login }"
    " closer { __typename ... on PullRequest { number } ... on Commit { abbreviatedOid } } } } }"
)


def last_close(
    events: Sequence[Mapping[str, Any]],
    number: object,
    stamp: Callable[[str], dt.datetime] = timestamp,
    projects: bool = False,
) -> CloseEvent | None:
    """#2921: an issue's last close from its read's close events (the newest alone): when (by stamp),
    who (as login() spells it), and the pull request or commit that closed it, never its closer's
    message; None when the read gave no close event. With projects, a project's workflow as closer
    (GitHub's Closer union holds ProjectV2) is a close by neither (#4077 review). A closer it doesn't
    take raises"""
    if not events:
        return None
    event = events[0]
    moment = event.get("createdAt")
    closer = event.get("closer")
    pull = commit = None
    if closer is not None:
        kind = closer.get("__typename")
        if kind == "PullRequest":
            pull = int(closer["number"])
        elif kind == "Commit" and isinstance(closer.get("abbreviatedOid"), str):
            commit = closer["abbreviatedOid"]
        elif not (projects and kind == "ProjectV2"):
            raise ShipmillError(f"#{number}: a closer the read doesn't take: {closer!r}")
    at = stamp(moment).astimezone(UTC) if moment else None
    return CloseEvent(at, login(event.get("actor")), pull, commit)


def issue_fields(native: bool, blocking: bool = True) -> str:
    """An open issue's own fields, as open_issue_fields' nodes and a numbered read (spec 103)
    ask for them; updatedAt is what the patched tier 6 read keeps of it, and lastEditedAt when
    its body was last edited, which ends an opportunity's `Kept open until:` hold (#2266). With
    ``blocking`` (the item cache's read), the open issues it blocks too (spec 165), on a forge with
    issue dependencies;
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
        + ("\n        " + BLOCKING if native and blocking else "")
    )


COMMENTS_CAP = 50  # comments(last: 50) in OPEN_ISSUE


# The author associations whose comment answers a question, and whose issue an unattended
# session works on (D-16); CONTRIBUTOR, FIRST_TIMER, NONE, and the rest never count
TRUSTED = authors.TRUSTED  # D-16; an association outside it may still be trusted by write access (D-223)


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


def pull_depends(
    pull: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[Ref]:
    """S-160-23: the items a pull request depends on, which GitHub's blocked-by relation can't
    hold (it holds issues alone): the `depends=` of the reading bound to a person's body
    (body_depends), and the item of the newest `waits-on` pair that opens a comment of shipmill's
    own (D-62, own_waits), as `shipmill wait` and `chains.py link` post it on shipmill's own pull
    request, where that pair has no `turn`: a newer pair replaces an older one, as change_check.waits_on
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


def app_pull_depends(pull: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """pull_depends over the texts app_texts keeps of a pull request's node (D-62; with ANY_APP a
    Bot's texts alone), as `link` reads what a pull request depends on (#3430)"""
    texts, login = app_texts(pull, bot_login)
    return pull_depends(texts, repo, login)


def body_facts(node: Mapping[str, Any], repo: tuple[str, str], app: str | None = None) -> TextFacts | None:
    """Spec 160 part 3: an item's body as the prose rule reads it, its native facts and markers,
    never its text; None for a read that gave no body or no createdAt. D-62: where the App is set
    (``app``), a body by anyone else is a person's, whatever lines it carries, save the opening pairs of an
    issue of shipmill's own kind that the workflows' Bot opened (#4027)"""
    body, created = node.get("body"), node.get("createdAt")
    if not isinstance(body, str) or not created:
        return None
    author = author_of(node)
    at = timestamp(str(created)).astimezone(UTC)
    labels = loose_labels((node.get("labels") or {}).get("nodes"))
    own, marks, malformed = issue_origin.body_marks(body, author, labels, at, repo, app)
    return TextFacts(CommentRef(None), author, at, edited_at(node), own, marks, malformed)


def remarks(comments: Sequence[Mapping[str, Any]], repo: tuple[str, str], app: str | None = None) -> tuple[Remark, ...]:
    """Spec 158: an item's comments, oldest first, as remark gives each, the App's login, ``app``,
    telling shipmill's own from a person's (D-62)"""
    return tuple(remark(comment, repo, app) for comment in comments)


def wrote_node(issue: Mapping[str, Any]) -> Wrote:
    """An issue's author as its node gives it, one the model refuses too"""
    author = issue.get("author")
    bot = (author or {}).get("__typename") == "Bot"
    return Wrote(login(author), str(issue.get("authorAssociation") or "NONE"), bot)


def written_node(issue: Mapping[str, Any], bot_login: str | None, incident: str = label.INCIDENT) -> Written:
    """issue_origin.origin over an issue's node: who wrote it, and its kind's row where shipmill did. Its labels
    and body are read for the App's and the workflows' Bot's issue alone (#3430)"""

    def said() -> Opened:
        return opened_text(issue_labels(issue), issue.get("body") or "")

    return issue_origin.origin(wrote_node(issue), said, bot_login, incident)


def upgrade_node(issue: Mapping[str, Any]) -> bool:
    """Whether the workflows' Bot opened an issue any session may take up, a config upgrade's: a kind of
    issue_origin.KINDS over its node, whose labels and body are read for that Bot's issue alone (#3430)"""
    return wrote_node(issue).workflow and written_node(issue, None).any_session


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
    author, `Serves:` goal, the items it waits on (its blocked-by relations and what its
    marks record, item_depends, whatever their state), its parent, sub-issues and the pull requests that
    close it whole, the pull requests of its repo its timeline links (#2920), each comment's
    remark, its assignees and its milestone (#2922), and a closed one's last close where the read
    asked it (CLOSE_EVENT, #4076). No body or comment text, no state and no trust. D-62: where the
    --bot-login names the App, only the App's text is shipmill's own"""
    app = app_of(bot_login)
    ref = ItemRef("/".join(repo), int(issue["number"]))
    whole_thread(issue, repo)
    open_, closed = opened(issue)
    lines = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in item_depends(issue, repo, bot_login))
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
        close=None
        if open_ or CLOSE_FIELD not in issue
        else last_close(issue[CLOSE_FIELD]["nodes"], ref.number, projects=True),
        child_count=child_count(issue, children),
        body=body_facts(issue, repo, app),
        blocking=tuple(r for r in open_blocking(issue) if r != ref),
    )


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
            goals_served(str(pull.get("body") or ""), pull["isCrossRepository"] is True),
        ),
        assignees=tuple(str(a["login"]) for a in pull["assignees"]["nodes"]),
        closed_as=None if open_ else Closed.MERGED if pull["state"] == "MERGED" else Closed.UNMERGED,
        body=body_facts(pull, repo, app_of(bot_login)),
    )
