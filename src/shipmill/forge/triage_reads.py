"""The triage read of GitHub: the open issues with every page of what they link, the recent closes and
the tags (fetch), by number for a patched read (spec 103), and the reads beside it. Each takes the
runner its caller hands in, and a read GitHub refuses raises ShipmillError.

Lifted from `state/triage.py` (spec 169, slice 7), which ends its command on it.
"""

import datetime as dt
import json
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from functools import partial
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.closed_rules import CLOSED_COMMENTS_CAP, check_due, closed_at, reading_due, shipmills_reading
from shipmill.domain.items.item_rules import OPPORTUNITY_LABEL, PLANNED_LABEL, ref_state, timestamp
from shipmill.domain.items.item_text import UTC, Ref, dig, issue_labels, loose_labels
from shipmill.domain.items.repo_reads import Answer
from shipmill.domain.items.triage_context import CLASS_LABELS, EXPEDITE_LABEL, latest_stable
from shipmill.domain.items.triage_patch import Context
from shipmill.domain.items.triage_text import added_by_person, moment_or_none
from shipmill.forge.graphql_pages import (
    ResourceLimitsExceeded,
    Runner,
    Sizes,
    Variables,
    advance,
    repository,
    resource_limited,
    sized,
)
from shipmill.forge.item_facts import COMMENTS_CAP, NATIVE_FIELDS, ThreadRead
from shipmill.forge.repo_reads import TAGS_PAGE, Execute, GitHubRepoReads
from shipmill.forge.triage_ahead import Ahead, numbered
from shipmill.forge.triage_answers import NativeUnavailable, gone, graphql_cmd, native_or_text
from shipmill.forge.triage_queries import (
    COMMENTS_PAGE,
    DECLINED_QUERY,
    DECLINED_SEARCH,
    INPUTS_QUERY,
    NATIVE_PAGES,
    OPEN_ISSUES_PAGE,
    OPEN_PAGE,
    QUERY,
    REFS_PAGE,
    SIZES,
    SPEC_TEXT,
    TEXT_OPEN_PAGE,
    TEXT_QUERY,
    TIMELINE_PAGE,
    VETOABLE_PAGE,
    accepted_query,
    changed_query,
    first_query,
    numbered_query,
    numbers_query,
    open_page,
    states_query,
)

# A closed issue labelled decided (item_rules.DECIDED_LABEL) is read back over this window, in the
# first query, never with a call per issue
VETO_WINDOW = dt.timedelta(days=14)


def issue_page(
    run: Runner, query: str, base: Variables, sizes: Sizes, number: int, field: str, cursor: str | None
) -> dict[str, Any]:
    """One page of an issue's connection; with no cursor, its first page (for comments, the newest)"""
    variables: Variables = {**base, "number": number}
    if cursor is not None:
        variables["cursor"] = cursor
    what = {
        "comments": "comments",
        "timelineItems": "cross-references",
        "refs": "cross-references",
        "blockedBy": "blocking issues",
        "subIssues": "sub-issues",
    }[field]
    issue = sized(run, query, variables, sizes, f"the {what} of #{number}").get("issue")
    if issue is None:
        raise ShipmillError(f"issue #{number} vanished while paging its {field}")
    page: dict[str, Any] = issue[field]
    return page


def check_labels(issue: dict[str, Any]) -> None:
    if issue["labels"]["pageInfo"]["hasNextPage"]:
        raise ShipmillError(
            f"bad input: issue #{issue['number']} has more than 100 labels, which triage_state.py does not page"
        )


def complete_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Page an issue's comments backwards, keeping them oldest first. pageInfo on the first
    query's comments trips GitHub's resource limits on a busy repo, so a full first page
    (COMMENTS_CAP) is read again here with it"""
    if len(issue["comments"]["nodes"]) < COMMENTS_CAP:
        return
    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    issue["comments"] = comments
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def older_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Page an issue's comments back from the page its read gave, with its pageInfo, keeping them
    oldest first: a read that asks for the newest comments alone never decides on part of a
    thread (#2960)"""
    comments = dig(issue, "comments")
    if not isinstance(comments, dict) or dig(comments, "pageInfo", "hasPreviousPage") is not True:
        return
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def complete_refs(run: Runner, query: str, base: Variables, sizes: Sizes, issue: dict[str, Any], field: str) -> None:
    """Page an issue's cross-references (or blockedBy, or subIssues) forwards, oldest first"""
    items = issue[field]
    seen: set[str] = set()
    while items["pageInfo"]["hasNextPage"]:
        what = field if field in NATIVE_FIELDS else "cross-references"
        cursor = advance(items["pageInfo"]["endCursor"], seen, f"{what} on #{issue['number']}")
        page = issue_page(run, query, base, sizes, issue["number"], field, cursor)
        items["nodes"] = items["nodes"] + page["nodes"]
        items["pageInfo"] = page["pageInfo"]


def comments_to_reading(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """A closed issue's comments, oldest first, back to its readings comment (shipmills_reading)
    and its close, or to its first comment, whichever comes first (reading_due): so they hold
    every comment comments_since_close would; the pages end, as an issue's comments do"""
    events = dig(issue, "timelineItems", "nodes")
    since = moment_or_none(dig(events[0], "createdAt")) if isinstance(events, list) and events else None

    def reached(nodes: list[dict[str, Any]]) -> bool:
        if not any(shipmills_reading(node) for node in nodes):
            return False
        oldest = moment_or_none(dig(nodes[0], "createdAt")) if nodes else None
        return since is None or oldest is None or oldest <= since

    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"] and not reached(comments["nodes"]):
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]
    issue["comments"] = comments


def comments_since_close(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """A closed issue's comments, oldest first, back to its close: the first query asks a
    closed issue for its last few comments only, and the ones after its close tell whether
    a session verified it or someone confirmed it"""
    since = closed_at(issue)
    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    seen: set[str] = set()
    while (
        comments["pageInfo"]["hasPreviousPage"]
        and comments["nodes"]
        and timestamp(comments["nodes"][0]["createdAt"]) > since
    ):
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]
    issue["comments"] = comments


def complete_closed_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Every comment after a closed issue's last close: a person's item may owe a check,
    and any close may have been confirmed. The first query's last few comments are enough
    unless they fill the page and all came after the close; a person's body whose readings
    comment they don't hold is read back to it (reading_due)"""
    if reading_due(issue):
        comments_to_reading(run, base, sizes, issue)
        return
    if check_due(issue):
        comments_since_close(run, base, sizes, issue)
        return
    nodes = issue["comments"]["nodes"]
    events = issue["timelineItems"]["nodes"]
    if (
        len(nodes) >= CLOSED_COMMENTS_CAP
        and events
        and events[0].get("createdAt")
        and timestamp(nodes[0]["createdAt"]) > closed_at(issue)
    ):
        comments_since_close(run, base, sizes, issue)


def fetch(
    repo: str,
    closed: int,
    stable_tag: Callable[[str], bool],
    run: Runner,
    now: dt.datetime | None = None,
    labels: Sequence[str] = (),
    ahead: Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
    say: Callable[[str], object] = lambda _note: None,
) -> dict[str, Any]:
    """One query, plus follow-up pages only for the connections it reports as capped. When
    the forge refuses blockedBy or subIssues, one note (``say``), then the text holds alone.
    ``now`` (default: the clock) dates the window of closed decided issues it reads back;
    ``labels`` (--label, spec 046) narrows the open issues to those carrying any of them;
    ``numbers`` (spec 103, the patched read) reads only those, by number, of which the open
    issues stay, and then the ones ``more`` names of them. With ``ahead``, whose ``graphql``
    is ``run``, each page's follow-up pages start at once, on its threads, while the open
    issues are still paged (#1469); with ``by_number`` too, the open issues past the first
    page are read by number beside each other, from a list of their numbers read beside the
    first query (#1995), the same issues in the same order"""
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        raise ShipmillError(f"repo must be owner/name, got {repo!r}")
    moment = now if now is not None else dt.datetime.now(UTC)
    since = (moment - VETO_WINDOW).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    pages = partial(
        fetch_pages,
        owner,
        name,
        closed,
        stable_tag,
        native_or_text(run),
        since=since,
        labels=labels,
        ahead=ahead,
        by_number=by_number,
    )
    try:
        return pages(native=True, numbers=numbers, more=more)
    except NativeUnavailable as refused:
        say(f"note: native relations unavailable: {refused}\n")
    return pages(native=False, numbers=numbers, more=more)


def numbered_repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    """``repository`` for a numbered read: an alias GitHub can't resolve (gone) reads as null,
    and a query rejected for its resource limits fails with one line, as a page at MIN_PAGE does"""
    response = run(query, variables)
    errors = [e for e in response.get("errors") or [] if not gone(e)]
    answer = {**response, "errors": errors} if errors else {k: v for k, v in response.items() if k != "errors"}
    try:
        return repository(lambda _q, _v: answer, query, variables)
    except ResourceLimitsExceeded:
        where = f"{variables['owner']}/{variables['name']}"
        raise ShipmillError(f"{where}: GitHub's resource limits rejected a read of open issues by number") from None


def numbered_open(
    run: Runner,
    base: Variables,
    closed: int,
    since: str,
    native: bool,
    numbers: Sequence[int],
    more: Context | None = None,
) -> dict[str, Any]:
    """The first query's answer as a numbered read gives it (spec 103): the tags, recent closes,
    and closed decided issues, with "open" holding those of ``numbers`` that are open issues,
    in the order asked, OPEN_ISSUES_PAGE of them a query; then those ``more`` names of them,
    the context their readings need, read the same way after them"""
    asked = list(dict.fromkeys(numbers))
    first = asked[:OPEN_ISSUES_PAGE]
    data = numbered_repository(run, numbered_query(native, first, True), {**base, "closed": closed, "since": since})
    found = open_nodes([data.pop(f"i{n}", None) for n in first])
    found += numbered_nodes(run, base, native, asked[OPEN_ISSUES_PAGE:])
    if more is not None:
        extra = [n for n in dict.fromkeys(more(found)) if n not in set(asked)]
        found += numbered_nodes(run, base, native, extra)
    data["open"] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": found}
    return data


def numbered_nodes(run: Runner, base: Variables, native: bool, numbers: Sequence[int]) -> list[dict[str, Any]]:
    """The open issues of ``numbers``, OPEN_ISSUES_PAGE of them a query"""
    found: list[dict[str, Any]] = []
    for i in range(0, len(numbers), OPEN_ISSUES_PAGE):
        chunk = numbers[i : i + OPEN_ISSUES_PAGE]
        page = numbered_repository(run, numbered_query(native, chunk, False), base)
        found += open_nodes([page.get(f"i{n}") for n in chunk])
    return found


def open_nodes(nodes: Sequence[object]) -> list[dict[str, Any]]:
    """The answers that are open issues, without the state they were asked with: a pull
    request answers no field, and a closed or gone issue drops out"""
    found = []
    for node in nodes:
        if isinstance(node, dict) and node.pop("state", None) == "OPEN":
            found.append(node)
    return found


def fetch_pages(
    owner: str,
    name: str,
    closed: int,
    stable_tag: Callable[[str], bool],
    run: Runner,
    native: bool,
    since: str,
    labels: Sequence[str] = (),
    ahead: Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
) -> dict[str, Any]:
    base: Variables = {"owner": owner, "name": name}
    sizes = dict(SIZES)
    first, later = (QUERY, OPEN_PAGE) if native else (TEXT_QUERY, TEXT_OPEN_PAGE)
    if labels:  # the same queries narrowed, at their page sizes
        sizes[first_query(native, labels)], sizes[open_page(native, labels)] = sizes[first], sizes[later]
        first, later = first_query(native, labels), open_page(native, labels)
    what = "the first query (open issues, tags, recent closes)"
    # #1995: with by_number, the open issues' numbers are listed beside the first query
    listing = OpenListing(ahead, base, native, labels) if by_number and ahead is not None and numbers is None else None
    if numbers is not None:
        data = numbered_open(run, base, closed, since, native, numbers, more)
    else:
        data = sized(run, first, {**base, "closed": closed, "since": since}, sizes, what)

    issues = data["open"]
    # A first query that had to shrink says how heavy this repo's issues are
    sizes[later] = min(sizes[later], sizes[first])
    if ahead is not None:
        ahead.follow_ups(base, sizes, dig(issues, "nodes"), dig(data, "closed", "nodes"), dig(data, "vetoable"), since)
    # #1995: the open issues past the first page read by number, beside each other, unless the
    # first query had to shrink (a page of OPEN_ISSUES_PAGE may not fit) or the list failed
    rest = None
    if listing is not None and issues["pageInfo"]["hasNextPage"] and sizes[first] == OPEN_ISSUES_PAGE:
        rest = listing.rest(run, issues["nodes"], sizes, since)
    if rest is not None:
        issues["nodes"] = issues["nodes"] + rest
        issues["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    seen: set[str] = set()
    while issues["pageInfo"]["hasNextPage"]:
        cursor = advance(issues["pageInfo"]["endCursor"], seen, "open issues")
        what = f"the open issues after the first {len(issues['nodes'])}"
        page = sized(run, later, {**base, "cursor": cursor}, sizes, what)["open"]
        if ahead is not None:
            ahead.follow_ups(base, sizes, dig(page, "nodes"), None, None, since)
        issues["nodes"] = issues["nodes"] + page["nodes"]
        issues["pageInfo"] = page["pageInfo"]
    for issue in issues["nodes"]:
        check_labels(issue)
        complete_comments(run, base, sizes, issue)
        complete_refs(run, TIMELINE_PAGE, base, sizes, issue, "timelineItems")
        for field, query in NATIVE_PAGES.items():
            if issue.get(field) is not None:  # absent when the query didn't ask for it
                complete_refs(run, query, base, sizes, issue, field)
    for issue in data["closed"]["nodes"]:
        check_labels(issue)
        complete_refs(run, REFS_PAGE, base, sizes, issue, "refs")
        complete_closed_comments(run, base, sizes, issue)
    # The closed issues labelled decided in the veto window: every comment, since a veto
    # counts only after the decided marker, however far back that is
    decided = data["vetoable"]
    seen = set()
    while decided["pageInfo"]["hasNextPage"]:
        cursor = advance(decided["pageInfo"]["endCursor"], seen, "closed decided issues")
        variables: Variables = {**base, "cursor": cursor, "since": since}
        page = sized(run, VETOABLE_PAGE, variables, sizes, "the closed decided issues")["vetoable"]
        decided["nodes"] = decided["nodes"] + page["nodes"]
        decided["pageInfo"] = page["pageInfo"]
    for issue in decided["nodes"]:
        complete_comments(run, base, sizes, issue)

    page_tags(run, base, sizes, data["tags"], stable_tag)
    return data


def page_tags(
    run: Runner, base: Variables, sizes: Sizes, tags: dict[str, Any], stable_tag: Callable[[str], bool]
) -> None:
    """Only the newest stable tag is used: page back until one is in hand, not through every tag"""
    seen: set[str] = set()
    while tags["pageInfo"]["hasPreviousPage"] and latest_stable(tags["nodes"], stable_tag) is None:
        cursor = advance(tags["pageInfo"]["startCursor"], seen, "tags")
        page = sized(run, TAGS_PAGE, {**base, "cursor": cursor}, sizes, "older tags")["tags"]
        tags["nodes"] = page["nodes"] + tags["nodes"]
        tags["pageInfo"] = page["pageInfo"]


def gh_thread_read(read: Callable[[list[str]], str]) -> ThreadRead:
    """A ThreadRead over a read that runs a gh command and gives its output: `gh api graphql`
    with the query and its $owner and $name"""
    return lambda query, variables: json.loads(read(graphql_cmd(query, dict(variables))))


def planned_refs(data: dict[str, Any], ordered: list[Ref], labelled: frozenset[Ref]) -> frozenset[Ref]:
    """#2054: the ``labelled`` refs states_query answered as issues carrying the planned label,
    an opportunity the maintainer accepted; one with no node, or no labels read, carries none"""
    found = set()
    for i, ref in enumerate(ordered):
        node = (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}
        names = loose_labels((node.get("labels") or {}).get("nodes") or [])
        if ref in labelled and node.get("__typename") == "Issue" and PLANNED_LABEL in names:
            found.add(ref)
    return frozenset(found)


def issue_refs(data: dict[str, Any], ordered: list[Ref]) -> frozenset[Ref]:
    """states_query's refs GitHub answered as issues: the holds `shipmill link` can record
    (#1645); a pull request, or one it gave no node for, is none"""
    return frozenset(
        ref
        for i, ref in enumerate(ordered)
        if ((data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}).get("__typename") == "Issue"
    )


def read_states(data: dict[str, Any], ordered: list[Ref]) -> tuple[dict[Ref, str], dict[Ref, str]]:
    """states_query's answer: each ref's state (UNKNOWN when no node came back) and when it closed"""
    states = {}
    closes = {}
    for i, ref in enumerate(ordered):
        node = (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}
        states[ref] = ref_state(node)
        if node.get("closedAt"):
            closes[ref] = str(node["closedAt"])
    return states, closes


def product_states(
    refs: list[Ref], home: str, gh: Sequence[str], execute: Execute, say: Callable[[str], object]
) -> tuple[dict[Ref, str], dict[Ref, str]]:
    """The states of holds on other repos' items, read with the read token (spec 065, D-84):
    one `<gh> --product <repo> api graphql` per owner, its repo the home when the owner is the
    home's, else the owner's first repo among the refs. A read that fails (a non-zero exit
    without a GraphQL answer, such as `shipmill gh`'s exit 2 for a repo outside the product)
    leaves its holds UNKNOWN, as before (S-065-9), with one note (``say``); a node GitHub doesn't
    return stays UNKNOWN too"""
    owners: dict[str, list[Ref]] = {}
    for ref in sorted(refs):
        owners.setdefault(ref[0].lower(), []).append(ref)
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    for owner, group in owners.items():
        via = home if owner == home.partition("/")[0].lower() else f"{group[0][0]}/{group[0][1]}"
        proc = execute([*gh, "--product", via, "api", "graphql", "-f", f"query={states_query(group)}"])
        try:
            response = json.loads(proc.stdout or "")
        except ValueError:
            response = None
        answered = isinstance(response, dict) and (proc.returncode == 0 or bool(response.get("errors")))
        if not answered or not isinstance(response, dict):
            said = (proc.stderr or "").strip().splitlines()
            say(
                f"note: shipmill gh --product {via} exited {proc.returncode}"
                + (f": {said[0]}" if said else "")
                + f"; {len(group)} hold(s) of {owner} read unknown\n"
            )
            continue
        found, closed = read_states(response.get("data") or {}, group)
        states.update(found)
        closes.update(closed)
    return states, closes


LABELED_EVENTS = 100  # an opportunity's newest label events read, for who added its class label


CLASS_CHUNK = 50  # opportunities one label-event query reads


# Spec 165 (S-165-5, S-165-8): the self-found candidates' `+1` reactions, and what each blocks,
# read in a query of their own, an alias a<N> each, so the open issues' query stays as it was
ACCEPTED_PAGE = 50  # candidates a query


def accepted_reads(
    run: Runner, repo: tuple[str, str], numbers: Sequence[int], native: bool
) -> dict[int, dict[str, Any]]:
    """Spec 165: each of numbers' `reactions` (and `blocking`) as GitHub gives them, ACCEPTED_PAGE a
    query; an issue GitHub answers no node for gives none, and any other error fails the read"""
    base: Variables = {"owner": repo[0], "name": repo[1]}
    found: dict[int, dict[str, Any]] = {}
    for at in range(0, len(numbers), ACCEPTED_PAGE):
        chunk = numbers[at : at + ACCEPTED_PAGE]
        data = numbered_repository(run, accepted_query(chunk, native), base)
        for n in chunk:
            node = data.get(f"a{n}")
            if isinstance(node, dict):
                found[n] = node
    return found


def expedite_outcomes(repo: str, issues: list[dict[str, Any]], bot_login: str | None, run: Runner) -> frozenset[int]:
    """Spec 070: the open accepted opportunities of class expedite, an `expedite` label a person
    added (added_by_person) and no counted `fixed-date` beside it (both read as standard). Their
    label events are read in one query per CLASS_CHUNK, and only for the open issues labelled
    opportunity, planned, and expedite; none, no read"""
    wanted = sorted(
        issue["number"]
        for issue in issues
        if all(name in issue_labels(issue) for name in (OPPORTUNITY_LABEL, PLANNED_LABEL, EXPEDITE_LABEL))
    )
    named = {issue["number"]: issue_labels(issue) for issue in issues}
    owner, _, name = repo.partition("/")
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_EVENTS})"
        " { nodes { ... on LabeledEvent { label { name } actor { __typename login } } } }"
    )
    found: set[int] = set()
    for start in range(0, len(wanted), CLASS_CHUNK):
        chunk = wanted[start : start + CLASS_CHUNK]
        parts = " ".join(f"n{n}: issue(number: {n}) {{ {events} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            nodes = ((data.get(f"n{n}") or {}).get("timelineItems") or {}).get("nodes")
            if not isinstance(nodes, list):
                raise ShipmillError(f"no label events for {repo}#{n} in the GraphQL response")
            counted = {x for x in CLASS_LABELS if x in named[n] and added_by_person(nodes, x, bot_login)}
            if counted == {EXPEDITE_LABEL}:
                found.add(n)
    return frozenset(found)


ListPage = tuple[list[int], str | None, int]  # a list page's numbers, the next page's cursor (None: last), the total


class OpenListing:
    """#1995: the open issues' numbers, listed on two of ahead's threads (the newest page by
    page, and the oldest page beside its first) while the first query runs, each chunk of
    OPEN_ISSUES_PAGE past the first page's started ahead as a numbered read once its numbers
    are in hand. The list only chooses which reads start early and which numbers the run reads
    by number: a list that fails in any way reads as none, and the run then pages the open
    issues by cursor as without it, with that read's own errors"""

    def __init__(self, ahead: Ahead, base: Variables, native: bool, labels: Sequence[str]) -> None:
        self.ahead = ahead
        self.base = base
        self.native = native
        self.newest = numbers_query(labels, "DESC")
        self.future: Future[list[int] | None] = ahead.pool.submit(self.read)
        self.oldest: Future[ListPage | None] = ahead.pool.submit(self.page, numbers_query(labels, "ASC"), None)

    def start_chunks(self, numbers: list[int], done: int, final: bool) -> int:
        """Start the numbered reads of numbers' chunks past the first page from done on, each
        full one, and the last part too when final; the position read up to"""
        while True:
            chunk = numbers[OPEN_ISSUES_PAGE + done : OPEN_ISSUES_PAGE + done + OPEN_ISSUES_PAGE]
            if not chunk or (len(chunk) < OPEN_ISSUES_PAGE and not final):
                return done
            self.ahead.start_graphql(numbered_query(self.native, chunk, False), self.base)
            done += len(chunk)

    def page(self, query: str, cursor: str | None) -> ListPage | None:
        """One page of a list: its numbers, the next page's cursor (None on the last), and how
        many open issues there are; None for any answer but such a page"""
        variables: Variables = dict(self.base) if cursor is None else {**self.base, "cursor": cursor}
        proc = self.ahead.execute(graphql_cmd(query, variables))
        if proc.returncode != 0:
            return None
        try:
            found = dig(json.loads(proc.stdout), "data", "repository", "open")
        except ValueError:
            return None
        nodes = dig(found, "nodes")
        numbers = [dig(n, "number") for n in nodes] if isinstance(nodes, list) else None
        more, after = dig(found, "pageInfo", "hasNextPage"), dig(found, "pageInfo", "endCursor")
        total = dig(found, "totalCount")
        if numbers is None or not all(type(n) is int for n in numbers) or more not in (True, False):
            return None
        if type(total) is not int:
            return None
        if not more:
            return numbers, None, total
        return (numbers, after, total) if isinstance(after, str) and after else None

    def met(self, numbers: list[int], total: int) -> list[int] | bool:
        """The whole list, newest first, once the newest pages and the oldest page overlap: the
        newest pages' oldest number is on the oldest page too. The two are read at different
        moments, so a count alone proves nothing (a close in one and a reopen past the other
        keep it); an overlap does, for every issue open through both reads is in one of them.
        False while they hold too few to meet (or there is no oldest page), True when the totals
        differ or they hold enough but don't overlap, which the run can't tell from a change
        between the reads, so it pages by cursor"""
        oldest = self.oldest.result()
        if oldest is None or not numbers:  # no oldest page: the newest pages are read to the end
            return False
        if oldest[2] != total:
            return True
        if numbers[-1] not in oldest[0]:
            return len(numbers) + len(oldest[0]) >= total
        whole = numbers + oldest[0][: oldest[0].index(numbers[-1])][::-1]
        return whole if len(set(whole)) == len(whole) else True

    def read(self) -> list[int] | None:
        numbers: list[int] = []
        seen: set[str] = set()
        cursor: str | None = None
        done = 0
        while True:
            found = self.page(self.newest, cursor)
            if found is None:
                return None
            numbers += found[0]
            cursor, total = found[1], found[2]
            whole = numbers if cursor is None else self.met(numbers, total)
            if isinstance(whole, list):
                self.start_chunks(whole, done, True)
                return whole
            if whole or cursor is None or cursor in seen:
                return None
            seen.add(cursor)
            done = self.start_chunks(numbers, done, False)

    def rest(self, run: Runner, first: object, sizes: Sizes, since: str) -> list[dict[str, Any]] | None:
        """The open issues past the first page's, first, read by number OPEN_ISSUES_PAGE a query,
        in the list's order, each chunk's follow-up calls started as it is read, as a page's
        are; None when the list failed or GitHub's resource limits reject a read, for the run
        to page by cursor instead"""
        listed = self.future.result()
        if listed is None:
            return None
        had = {n["number"] for n in numbered(first)}
        # the chunks start_chunks started, by position past the first page, so a first page that
        # differs from the list's reruns none of them; the list's first page's numbers the first
        # query lacks are read first, in a chunk of their own
        missed = [n for n in listed[:OPEN_ISSUES_PAGE] if n not in had]
        later = listed[OPEN_ISSUES_PAGE:]
        chunks = [missed] if missed else []
        chunks += [later[i : i + OPEN_ISSUES_PAGE] for i in range(0, len(later), OPEN_ISSUES_PAGE)]
        found: list[dict[str, Any]] = []
        for chunk in chunks:
            response = run(numbered_query(self.native, chunk, False), self.base)
            if resource_limited(response):
                return None

            def answered(_q: str, _v: Variables, answer: dict[str, Any] = response) -> dict[str, Any]:
                return answer

            page = numbered_repository(answered, "", self.base)
            nodes = open_nodes([page.get(f"i{n}") for n in chunk if n not in had])
            self.ahead.follow_ups(self.base, sizes, nodes, None, None, since)
            found += nodes
        return found


class RunReads(GitHubRepoReads):
    """`domain.RepoReads` over one triage read: ``first``, the tags the read's first query gave and
    page_tags paged, answers for the newest tags once it is in hand, so they are asked once"""

    first: Answer | None = None

    def tags(self, repo: str, before: str | None = None, *, max_age: dt.timedelta) -> Answer:
        if before is None and self.first is not None:
            return self.first
        return super().tags(repo, before, max_age=max_age)


def declined(run: Runner, repo: str) -> list[dict[str, Any]]:
    """Spec 111: the closed requests declined as hitting a non-goal, found with one search of at
    most 100 issues, each with every comment, since its newest verdict may be older than a page"""
    response = run(DECLINED_QUERY, {"q": DECLINED_SEARCH.format(repo=repo)})
    if resource_limited(response):
        raise ShipmillError(f"{repo}: GitHub's resource limits rejected the declined requests' search")
    if response.get("errors"):
        raise ShipmillError(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    nodes = dig(response, "data", "search", "nodes")
    if not isinstance(nodes, list):
        raise ShipmillError(f"{repo}: the declined requests' search answered no nodes")
    owner, _, name = repo.partition("/")
    sizes = dict(SIZES)
    for issue in nodes:
        older_comments(run, {"owner": owner, "name": name}, sizes, issue)
        number, title, comments = dig(issue, "number"), dig(issue, "title"), dig(issue, "comments", "nodes")
        if type(number) is not int or not isinstance(title, str) or not isinstance(comments, list):
            raise ShipmillError(
                f"{repo}: the declined requests' search answered an issue without number, title, or comments"
            )
    return nodes


def patch_inputs(
    run: Runner, repo: str, since: dt.datetime | None, held: Sequence[int], stable_tag: Callable[[str], bool]
) -> dict[str, Any]:
    """Spec 103: the repo-wide inputs of a patched read (the tags, the milestones), and with
    ``since`` what changed after it, in one query; S-165-14: with ``held``, those issues' `+1`
    reactions in the same query, one since gone reading as null"""
    owner, _, name = repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    if since is None:
        answer = repository(run, INPUTS_QUERY, base)
    else:
        moment = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        read = numbered_repository if held else repository
        answer = read(run, changed_query(held), {**base, "since": moment})
    page_tags(run, base, dict(SIZES), answer["tags"], stable_tag)
    return answer


def spec_text(run: Runner, repo: str, path: str) -> str | None:
    """The text of the file at path on repo's default branch; None for no such file"""
    owner, _, name = repo.partition("/")
    found = dig(repository(run, SPEC_TEXT, {"owner": owner, "name": name, "at": f"HEAD:{path}"}), "object")
    text = found.get("text") if isinstance(found, dict) else None
    return text if isinstance(text, str) else None
