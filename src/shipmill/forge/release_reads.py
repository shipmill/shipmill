"""What the release commands read of GitHub: `gh` run by `read`, and each answer made a record of
`domain.release.hub_items`. An answer that isn't what the read needs is refused"""

import datetime as dt
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.label_registry import EXPEDITE, FIXED_DATE
from shipmill.domain.release.hub_items import (
    CloseReason,
    Closing,
    IssueClose,
    IssueComment,
    Milestone,
    MilestoneIssues,
    OpenIssue,
    OpenMilestone,
    Outcome,
    ShippedIssue,
    ShippedPull,
)
from shipmill.forge.worktree_pulls import commit_oid

type Read = Callable[..., str]
"""gh's output for its arguments, a failure refused: `RepoGh.read`, or in a workflow's job `WorkflowWriter.read`"""


MILESTONE_LIMIT = 1000  # a milestone's issues read at once; one with more is refused
OPEN_MILESTONE_LIMIT = 100  # open milestones read at once, one page; a repository with more is refused
COMMENTS_READ = 30  # an issue's newest comments read for a close-confirmed marker (D-29)
CLOSERS_READ = 20  # the pull requests read that close an issue
CLOSES_PER_QUERY = 40  # issues read per GraphQL query by issue_closes
_CLOSE_FRAGMENT = (
    "fragment closed on Issue { number state stateReason "
    "timelineItems(itemTypes: [CLOSED_EVENT], last: 1) { nodes { ... on ClosedEvent { createdAt "
    "closer { __typename ... on PullRequest { merged mergeCommit { oid } } ... on Commit { oid } } } } } "
    f"closedByPullRequestsReferences(first: {CLOSERS_READ}, includeClosedPrs: true) "
    "{ nodes { merged mergeCommit { oid } } } "
    f"comments(last: {COMMENTS_READ}) "
    "{ nodes { databaseId createdAt lastEditedAt body authorAssociation author { __typename login } } } }"
)
# what shipped_pulls reads (spec 059): merged pull requests a page, an item's newest comments,
# and a pull request's closing issues; an item with more comments or closing issues is refused,
# since a decided marker missed could release inside its veto window
SHIPPED_PER_PAGE = 25
SHIPPED_PAGES = 40  # 1,000 merged pull requests at most; a longer range is refused
SHIPPED_COMMENTS = 100
SHIPPED_CLOSES = 20
SHIPPED_LABELS = 100  # an item's labels: a `decided` label missed could release inside a legacy window (D-199)
_SHIPPED_COMMENTS = (
    f"comments(last: {SHIPPED_COMMENTS}) {{ totalCount "
    "nodes { databaseId createdAt lastEditedAt body authorAssociation author { __typename login } } }"
)
_SHIPPED_LABELS = f"labels(first: {SHIPPED_LABELS}) {{ totalCount nodes {{ name }} }}"
_SHIPPED_QUERY = (
    "query($owner: String!, $name: String!, $after: String) { repository(owner: $owner, name: $name) { "
    "nameWithOwner "
    f"pullRequests(states: MERGED, orderBy: {{field: UPDATED_AT, direction: DESC}}, first: {SHIPPED_PER_PAGE}, "
    "after: $after) { pageInfo { hasNextPage endCursor } "
    f"nodes {{ number updatedAt mergedAt mergeCommit {{ oid }} {_SHIPPED_COMMENTS} {_SHIPPED_LABELS} "
    f"closingIssuesReferences(first: {SHIPPED_CLOSES}) {{ totalCount "
    f"nodes {{ number repository {{ nameWithOwner }} {_SHIPPED_COMMENTS} {_SHIPPED_LABELS} }} }} }} }} }} }}"
)
# what expedite_outcomes reads (spec 070): the issues labelled expedite, open and recently
# closed, each with its labels, its newest label events, its sub-issues, and the closer of each
# close; a list, an issue's labels, or its sub-issues longer than read is refused
EXPEDITE_READ = 100  # expedite issues read per state
LABELS_READ = 100
LABEL_EVENTS_READ = 100  # an issue's newest labeled events, as watch_state.py's LABELED_LAST
SUB_ISSUES_READ = 100  # as watch_state.py's SUB_ISSUES_FIRST
_EXPEDITE_QUERY = (
    "query($owner: String!, $name: String!, $since: DateTime!) { repository(owner: $owner, name: $name) { "
    "nameWithOwner "
    f'open: issues(labels: ["{EXPEDITE}"], states: OPEN, first: {EXPEDITE_READ}) '
    "{ pageInfo { hasNextPage } nodes { ...outcome } } "
    f'closed: issues(labels: ["{EXPEDITE}"], states: CLOSED, first: {EXPEDITE_READ}, '
    "filterBy: {since: $since}) { pageInfo { hasNextPage } nodes { ...outcome } } } } "
    "fragment closing on Issue { number state repository { nameWithOwner } "
    "closes: timelineItems(itemTypes: [CLOSED_EVENT], last: 1) { nodes { ... on ClosedEvent { createdAt "
    "closer { __typename ... on PullRequest { merged mergeCommit { oid } } } } } } } "
    f"fragment outcome on Issue {{ ...closing labels(first: {LABELS_READ}) {{ totalCount nodes {{ name }} }} "
    f"labelled: timelineItems(itemTypes: [LABELED_EVENT], last: {LABEL_EVENTS_READ}) "
    "{ nodes { ... on LabeledEvent { label { name } actor { __typename login } } } } "
    f"subIssues(first: {SUB_ISSUES_READ}) {{ totalCount nodes {{ ...closing }} }} }}"
)


class ReleaseReads:
    def __init__(self, read: Read) -> None:
        self._gh = read

    def open_issues(self, label: str) -> list[str]:
        found = json.loads(
            self._gh(
                "issue",
                "list",
                "--label",
                label,
                "--state",
                "open",
                "--json",
                "number,title",
                "--limit",
                "50",
            )
        )
        return [f"#{i['number']} {i['title']}" for i in found]

    def milestone(self, title: str) -> Milestone | None:
        found = json.loads(self._gh("api", "repos/{owner}/{repo}/milestones?state=all&per_page=100"))
        for m in found:
            if m["title"] == title:
                return Milestone(int(m["open_issues"]), int(m["closed_issues"]))
        return None

    def open_milestones(self) -> list[OpenMilestone]:
        path = f"repos/{{owner}}/{{repo}}/milestones?state=open&per_page={OPEN_MILESTONE_LIMIT}"
        return parse_open_milestones(json.loads(self._gh("api", path)))

    def milestone_issues(self, title: str) -> MilestoneIssues:
        found = json.loads(
            self._gh(
                "issue", "list", "--milestone", title, "--state", "all", "--json", "number,body,url,state,title,labels",
                "--limit", str(MILESTONE_LIMIT),
            )
        )  # fmt: skip
        return parse_milestone_issues(found, title)

    def issue_closes(self, numbers: Sequence[int]) -> list[IssueClose]:
        wanted = sorted(set(numbers))
        closes: list[IssueClose] = []
        for start in range(0, len(wanted), CLOSES_PER_QUERY):
            chunk = wanted[start : start + CLOSES_PER_QUERY]
            aliases = " ".join(f"i{n}: issue(number: {n}) {{ ...closed }}" for n in chunk)
            query = (
                "query($owner: String!, $name: String!) "
                f"{{ repository(owner: $owner, name: $name) {{ {aliases} }} }} {_CLOSE_FRAGMENT}"
            )
            found = json.loads(
                self._gh("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}")
            )
            closes.extend(parse_issue_closes(found, chunk))
        return closes

    def app_id(self, slug: str) -> int:
        found = json.loads(self._gh("api", f"apps/{slug}"))
        if not isinstance(found, dict) or not isinstance(found.get("id"), int):
            raise ShipmillError(f"gh api apps/{slug} printed no App id: {str(found)[:300]}")
        return int(found["id"])

    def merge_commit(self, pr: int) -> str:
        found = json.loads(self._gh("pr", "view", str(pr), "--json", "state,mergeCommit"))
        if found["state"] != "MERGED" or not found.get("mergeCommit"):
            raise ShipmillError(f"#{pr} is not merged ({found['state']}): a hotfix takes merged pull requests")
        return str(found["mergeCommit"]["oid"])

    def shipped_pulls(self, since: dt.datetime) -> list[ShippedPull]:
        pulls: dict[int, ShippedPull] = {}
        after: str | None = None
        for _ in range(SHIPPED_PAGES):
            cursor = ("-F", "after=null") if after is None else ("-f", f"after={after}")
            found = json.loads(
                self._gh(
                    "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", *cursor,
                    "-f", f"query={_SHIPPED_QUERY}",
                )
            )  # fmt: skip
            page = parse_shipped_pulls(found)
            pulls.update((pull.number, pull) for pull in page.pulls)
            if not page.more or page.oldest < since:
                return [pulls[n] for n in sorted(pulls)]
            after = page.cursor
        raise ShipmillError(
            f"more than {SHIPPED_PAGES * SHIPPED_PER_PAGE} merged pull requests were updated since"
            f" {since:%Y-%m-%d %H:%M} UTC; shipmill reads fewer for [gates] veto_lanes"
        )

    def expedite_outcomes(self, since: dt.datetime) -> list[Outcome]:
        stamp = since.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = json.loads(
            self._gh(
                "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"since={stamp}",
                "-f", f"query={_EXPEDITE_QUERY}",
            )
        )  # fmt: skip
        return parse_expedite_outcomes(found)


def _time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ShipmillError(f"GitHub sent a time without a zone: {text!r}")
    return when


def parse_expedite_outcomes(found: Any) -> list[Outcome]:
    """expedite_outcomes' GraphQL answer, by number; anything else is refused, as is a list, an
    issue's labels, or its sub-issues longer than read, since an outcome missed would wait for
    quiet time, and one read in part could release before it is complete"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for the expedite outcomes: {str(found)[:300]}")

    if not isinstance(found, dict) or found.get("errors"):
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict) or not isinstance(repository.get("nameWithOwner"), str):
        raise refuse("no repository")
    here = str(repository["nameWithOwner"]).lower()
    outcomes: dict[int, Outcome] = {}
    for state in ("open", "closed"):
        connection = repository.get(state)
        info = connection.get("pageInfo") if isinstance(connection, dict) else None
        if (
            not isinstance(connection, dict)
            or not isinstance(connection.get("nodes"), list)
            or not isinstance(info, dict)
        ):
            raise refuse(f"no {state} issues")
        if info.get("hasNextPage") is not False:
            raise refuse(f"more than {EXPEDITE_READ} {state} issues labelled {EXPEDITE}, or no pageInfo")
        for node in connection["nodes"]:
            outcome = _outcome(node, here, refuse)
            outcomes[outcome.number] = outcome
    return [outcomes[n] for n in sorted(outcomes)]


def _closing(node: Any, here: str, refuse: Callable[[str], ShipmillError]) -> Closing:
    """An issue of expedite_outcomes' answer as it closed: the closer of its last close counts
    when it is a merged pull request with a merge commit"""
    if not isinstance(node, dict) or not isinstance(node.get("number"), int) or isinstance(node.get("number"), bool):
        raise refuse("an issue without a number")
    number = int(node["number"])
    repo = node.get("repository")
    if not isinstance(repo, dict) or not isinstance(repo.get("nameWithOwner"), str):
        raise refuse(f"#{number} without a repository")
    state = node.get("state")
    if state not in ("OPEN", "CLOSED"):
        raise refuse(f"#{number} with state {state!r}")
    closes = node.get("closes")
    events = closes.get("nodes") if isinstance(closes, dict) else None
    if not isinstance(events, list):
        raise refuse(f"#{number} without its close events")
    if state == "OPEN":
        return Closing(number, str(repo["nameWithOwner"]).lower() == here, None, None)
    if len(events) != 1 or not isinstance(events[0], dict) or not isinstance(events[0].get("createdAt"), str):
        raise refuse(f"#{number}, closed, without its close event")
    closer = events[0].get("closer")
    merge = None
    if isinstance(closer, dict) and closer.get("__typename") == "PullRequest" and closer.get("merged") is True:
        merge = commit_oid(closer, "mergeCommit")
    elif closer is not None and not isinstance(closer, dict):
        raise refuse(f"#{number} with closer {closer!r}")
    return Closing(number, str(repo["nameWithOwner"]).lower() == here, _time(events[0]["createdAt"]), merge)


def _person_added(events: list[Any], label: str) -> bool:
    """Whether the newest labeled event adding label names a User as its actor, as
    triage_state.py's added_by_person reads it: a Bot (the App), a login ending in [bot], an
    actor that can't be read, or no such event read counts as no label (N-3, D-10)"""
    adding = [
        e
        for e in events
        if isinstance(e, dict)
        and isinstance(name := (e.get("label") or {}).get("name"), str)
        and bool(name)
        and LabelName(name) == LabelName(label)
    ]
    if not adding:
        return False
    actor = adding[-1].get("actor")
    if not isinstance(actor, dict) or actor.get("__typename") != "User":
        return False
    login = actor.get("login")
    return isinstance(login, str) and bool(login) and not login.endswith("[bot]")


def _outcome(node: Any, here: str, refuse: Callable[[str], ShipmillError]) -> Outcome:
    issue = _closing(node, here, refuse)
    labels = node.get("labels")
    names = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(names, list) or not isinstance(labels.get("totalCount"), int):
        raise refuse(f"#{issue.number} without its labels")
    if labels["totalCount"] > LABELS_READ:
        raise refuse(f"#{issue.number} with more than {LABELS_READ} labels")
    found = Labels.of(str(n["name"]) for n in names if isinstance(n, dict) and isinstance(n.get("name"), str))
    labelled = node.get("labelled")
    events = labelled.get("nodes") if isinstance(labelled, dict) else None
    if not isinstance(events, list) or not all(
        isinstance(e, dict) and isinstance(e.get("label"), dict) for e in events
    ):
        raise refuse(f"#{issue.number} without its label events")
    counted = frozenset(x for x in (EXPEDITE, FIXED_DATE) if x in found and _person_added(events, x))
    subs = node.get("subIssues")
    nodes = subs.get("nodes") if isinstance(subs, dict) else None
    if not isinstance(nodes, list) or not isinstance(subs.get("totalCount"), int):
        raise refuse(f"#{issue.number} without its sub-issues")
    if subs["totalCount"] > SUB_ISSUES_READ:
        raise refuse(f"#{issue.number} with more than {SUB_ISSUES_READ} sub-issues")
    return Outcome(issue, found, counted, tuple(_closing(s, here, refuse) for s in nodes))


@dataclass(frozen=True, slots=True)
class ShippedPage:
    """A page of shipped_pulls' query: its pull requests, the oldest updatedAt on it, and the
    cursor of the next page when there is one"""

    pulls: tuple[ShippedPull, ...]
    oldest: dt.datetime
    more: bool
    cursor: str | None


def parse_shipped_pulls(found: Any) -> ShippedPage:
    """A page of shipped_pulls' GraphQL answer; anything else is refused, as is an item with
    more comments or closing issues than it reads, since a decided marker missed could release
    inside its veto window (spec 059)"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for the merged pull requests: {str(found)[:300]}")

    if not isinstance(found, dict) or found.get("errors"):
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict) or not isinstance(repository.get("nameWithOwner"), str):
        raise refuse("no repository")
    here = str(repository["nameWithOwner"]).lower()
    connection = repository.get("pullRequests")
    info = connection.get("pageInfo") if isinstance(connection, dict) else None
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list) or not isinstance(info, dict):
        raise refuse("no pullRequests connection")
    more, cursor = info.get("hasNextPage"), info.get("endCursor")
    if not isinstance(more, bool) or (more and not isinstance(cursor, str)):
        raise refuse("no pageInfo")
    pulls = []
    oldest: dt.datetime | None = None
    for node in connection["nodes"]:
        if not isinstance(node, dict) or not isinstance(node.get("number"), int):
            raise refuse("a pull request without a number")
        number = int(node["number"])
        updated, merged = node.get("updatedAt"), node.get("mergedAt")
        if not isinstance(updated, str) or not isinstance(merged, str):
            raise refuse(f"#{number} without updatedAt or mergedAt")
        when = _time(updated)
        oldest = when if oldest is None or when < oldest else oldest
        merge = commit_oid(node, "mergeCommit")
        if merge is None:
            raise refuse(f"#{number}, merged, without a mergeCommit")
        closes = []
        for issue in _counted(node, "closingIssuesReferences", SHIPPED_CLOSES, f"#{number}"):
            repo = issue.get("repository") if isinstance(issue, dict) else None
            if not isinstance(issue, dict) or not isinstance(issue.get("number"), int):
                raise refuse(f"an issue #{number} closes without a number")
            if not isinstance(repo, dict) or not isinstance(repo.get("nameWithOwner"), str):
                raise refuse(f"an issue #{number} closes without a repository")
            other = str(repo["nameWithOwner"])
            closes.append(
                ShippedIssue(
                    int(issue["number"]),
                    None if other.lower() == here else other,
                    _comments(issue, f"#{issue['number']}"),
                    _labels(issue, f"#{issue['number']}"),
                )
            )
        pulls.append(
            ShippedPull(
                number, merge, _time(merged), _comments(node, f"#{number}"), tuple(closes), _labels(node, f"#{number}")
            )
        )
    if oldest is None:
        if more:
            raise refuse("an empty page with more after it")
        oldest = dt.datetime.max.replace(tzinfo=dt.UTC)  # nothing more to read
    return ShippedPage(tuple(pulls), oldest, more, cursor if more else None)


def _labels(holder: dict[str, Any], item: str) -> tuple[str, ...]:
    """holder's label names, refused past SHIPPED_LABELS or for a label without a name"""
    names = [
        label.get("name") if isinstance(label, dict) else None
        for label in _counted(holder, "labels", SHIPPED_LABELS, item)
    ]
    if not all(isinstance(name, str) for name in names):
        raise ShipmillError(f"gh api graphql printed a label without a name for {item}")
    return tuple(str(name) for name in names)


def _counted(holder: dict[str, Any], key: str, limit: int, item: str) -> list[Any]:
    """holder[key]'s nodes, refused when its totalCount is over the limit read"""
    connection = holder.get(key)
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
        raise ShipmillError(f"gh api graphql printed no {key} for {item}")
    total = connection.get("totalCount")
    if not isinstance(total, int):
        raise ShipmillError(f"gh api graphql printed no {key} totalCount for {item}")
    if total > limit:
        raise ShipmillError(f"{item} has {total} {key}, over the {limit} shipmill reads for [gates] veto_lanes")
    return list(connection["nodes"])


def _comments(holder: dict[str, Any], item: str) -> tuple[IssueComment, ...]:
    return tuple(_comment(c, item) for c in _counted(holder, "comments", SHIPPED_COMMENTS, item))


def _comment(c: Any, item: str) -> IssueComment:
    """A GraphQL comment node: a deleted account's author reads as ghost, never a Bot"""
    if (
        not isinstance(c, dict)
        or not isinstance(c.get("createdAt"), str)
        or not isinstance(c.get("body"), str)
        or not isinstance(c.get("authorAssociation"), str)
    ):
        raise ShipmillError(f"gh api graphql printed {c!r} for {item}: a comment needs createdAt, body, author")
    author = c.get("author")  # null for a deleted account
    if author is not None and (not isinstance(author, dict) or not isinstance(author.get("login"), str)):
        raise ShipmillError(f"gh api graphql printed {author!r} for {item}: an author needs a login")
    login = str(author["login"]) if author else "ghost"
    bot = isinstance(author, dict) and author.get("__typename") == "Bot"
    number, edited = c.get("databaseId"), c.get("lastEditedAt")
    if (number is not None and type(number) is not int) or (edited is not None and not isinstance(edited, str)):
        raise ShipmillError(f"gh api graphql printed {c!r} for {item}: a comment's databaseId or lastEditedAt")
    when = None if edited is None else _time(edited)
    return IssueComment(login, bot, c["authorAssociation"], _time(c["createdAt"]), c["body"], number, when)


_ISSUE_URL = re.compile(r"^https://[^/]+/([\w.-]+/[\w.-]+)/issues/(\d+)$")


def parse_milestone_issues(found: Any, title: str) -> MilestoneIssues:
    """`gh issue list --milestone --json number,body,url,state,title,labels`'s output; the
    repository comes from the issues' URLs, so a milestone with no issue has none"""
    if not isinstance(found, list):
        raise ShipmillError(f"gh issue list --milestone {title} printed {type(found).__name__}, not a JSON array")
    if len(found) >= MILESTONE_LIMIT:
        raise ShipmillError(f"milestone {title} holds {MILESTONE_LIMIT} issues or more; shipmill reads fewer")
    repos = set()
    issues = []
    opened = []
    for i in found:
        url = i.get("url") if isinstance(i, dict) else None
        link = _ISSUE_URL.match(url) if isinstance(url, str) else None
        if (
            link is None
            or not isinstance(i.get("number"), int)
            or not isinstance(i.get("body"), str)
            or not isinstance(i.get("title"), str)
            or i.get("state") not in ("OPEN", "CLOSED")
        ):
            raise ShipmillError(
                f"gh issue list printed {i!r}: an issue needs a number, a body, a title, a state, and an issue URL"
            )
        if int(link.group(2)) != i["number"]:
            raise ShipmillError(f"gh issue list printed #{i['number']} with the URL {url}")
        labels = i.get("labels")
        if not isinstance(labels, list) or not all(
            isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels
        ):
            raise ShipmillError(f"gh issue list printed #{i['number']} with labels {labels!r}, not a list of names")
        repos.add(link.group(1))
        issues.append((int(i["number"]), str(i["body"])))
        if i["state"] == "OPEN":
            opened.append(OpenIssue(int(i["number"]), str(i["title"]), Labels.of(str(x["name"]) for x in labels)))
    if len(repos) > 1:
        raise ShipmillError(f"milestone {title} lists issues of several repositories: {sorted(repos)}")
    return MilestoneIssues(
        repos.pop() if repos else "", tuple(sorted(issues)), tuple(sorted(opened, key=lambda o: o.number))
    )


def parse_open_milestones(found: Any) -> list[OpenMilestone]:
    """`gh api repos/<repo>/milestones?state=open`'s answer, by number; a full page is
    refused, since a milestone past it would read as not open"""
    if not isinstance(found, list):
        raise ShipmillError(f"gh api milestones printed {type(found).__name__}, not a JSON array")
    if len(found) >= OPEN_MILESTONE_LIMIT:
        raise ShipmillError(f"the repository has {OPEN_MILESTONE_LIMIT} open milestones or more; shipmill reads fewer")
    milestones = []
    for m in found:
        fields = m if isinstance(m, dict) else {}
        number, title, count = fields.get("number"), fields.get("title"), fields.get("open_issues")
        if (
            not isinstance(number, int)
            or isinstance(number, bool)
            or not isinstance(count, int)
            or isinstance(count, bool)
            or not isinstance(title, str)
            or fields.get("state") != "open"
        ):
            raise ShipmillError(
                f"gh api milestones printed {m!r}: an open milestone needs a number, a title, and open_issues"
            )
        milestones.append(OpenMilestone(number, title, count))
    return sorted(milestones, key=lambda m: m.number)


def parse_issue_closes(found: Any, numbers: Sequence[int]) -> list[IssueClose]:
    """The `i<N>` issues of issue_closes' GraphQL answer; anything else is refused, since a
    close misread could prove a goal shipped that didn't"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for the issues' closes: {str(found)[:300]}")

    if not isinstance(found, dict) or found.get("errors"):
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict):
        raise refuse("no repository")
    closes = []
    for n in numbers:
        node = repository.get(f"i{n}")
        if not isinstance(node, dict) or node.get("number") != n:
            raise refuse(f"no issue #{n}")
        closes.append(_issue_close(node))
    return closes


def _nodes(holder: Any, key: str, number: int) -> list[Any]:
    connection = holder.get(key)
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
        raise ShipmillError(f"gh api graphql printed no {key} for #{number}")
    return list(connection["nodes"])


def _merged_oid(pr: Any, number: int) -> str | None:
    """A merged pull request's merge commit; None for one not merged"""
    if not isinstance(pr, dict) or not isinstance(pr.get("merged"), bool):
        raise ShipmillError(f"gh api graphql printed {pr!r} for #{number}: a pull request needs merged")
    if not pr["merged"]:
        return None
    oid = commit_oid(pr, "mergeCommit")
    if oid is None:
        raise ShipmillError(f"gh api graphql printed {pr!r} for #{number}: a merged pull request needs a mergeCommit")
    return oid


def _issue_close(node: dict[str, Any]) -> IssueClose:
    number = int(node["number"])
    state, reason = node.get("state"), node.get("stateReason")
    if state == "OPEN":
        return IssueClose(number, None, None, (), ())
    if state != "CLOSED" or reason not in set(CloseReason):
        raise ShipmillError(f"gh api graphql printed state {state!r}, stateReason {reason!r} for #{number}")
    fixes: list[str] = []
    closed_at = None
    events = _nodes(node, "timelineItems", number)
    if events:
        event = events[-1]
        if not isinstance(event, dict) or not isinstance(event.get("createdAt"), str):
            raise ShipmillError(f"gh api graphql printed {event!r} for #{number}: a close event needs createdAt")
        closed_at = _time(event["createdAt"])
        closer = event.get("closer")
        if isinstance(closer, dict) and closer.get("__typename") == "PullRequest":
            if (oid := _merged_oid(closer, number)) is not None:
                fixes.append(oid)
        elif isinstance(closer, dict) and closer.get("__typename") == "Commit":
            if not isinstance(closer.get("oid"), str) or not closer["oid"]:
                raise ShipmillError(f"gh api graphql printed {closer!r} for #{number}: a commit needs an oid")
            fixes.append(str(closer["oid"]))
        elif closer is not None and not isinstance(closer, dict):
            raise ShipmillError(f"gh api graphql printed {closer!r} for #{number}: not a closer")
    for pr in _nodes(node, "closedByPullRequestsReferences", number):
        if (oid := _merged_oid(pr, number)) is not None and oid not in fixes:
            fixes.append(oid)
    comments = tuple(_comment(c, f"#{number}") for c in _nodes(node, "comments", number))
    return IssueClose(number, CloseReason(reason), closed_at, tuple(fixes), comments)
