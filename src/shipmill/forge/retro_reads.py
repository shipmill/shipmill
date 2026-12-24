"""What the weekly retro reads of a repo (specs 027, 030 and 075): the pull requests closed in the
week, the issues and pull requests with their comments paged back as far as each count needs, and the
review records. Every read goes at the report's priority (spec 114), and a cursor that doesn't
advance is refused"""

import datetime as dt
import subprocess
from collections.abc import Callable

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.decision_tally import Talk
from shipmill.domain.measures.goal_work import latest_verdict
from shipmill.domain.measures.measured import Node, agent_made, timestamp
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import REPORT_PRIORITY, Runner, Sizes, Variables, advance, dig, pages, sized
from shipmill.forge.measure_reads import PULL_COMMITS, pull_commits
from shipmill.forge.run_reads import Command, gh_json

PULL_LIMIT = 500
"""The closed pull requests of one window; more is refused, never cut"""

REOPENINGS = 100
"""An issue's reopenings since the windows' start; more is refused, never cut"""

_BACK = "pageInfo { hasPreviousPage startCursor }"
_COMMENTS = (
    f"{_BACK} nodes {{ databaseId body createdAt lastEditedAt url authorAssociation author {{ __typename login }} }}"
)
_REVIEWS = f"{_BACK} nodes {{ state body submittedAt author {{ __typename login }} }}"
_NEWEST = "orderBy: {field: UPDATED_AT, direction: DESC}"


def _listing(connection: str, declared: str, fields: str) -> str:
    """A query for every node of the repo's connection, newest update first"""
    return f"""
query($owner: String!, $name: String!, $size: Int!, $cursor: String{declared}) {{
  repository(owner: $owner, name: $name) {{
    {connection} {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ {fields} }}
    }}
  }}
}}
"""


def _earlier(item: str, connection: str, fields: str) -> str:
    """A query for one item's connection before a cursor"""
    return f"""
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $number: Int!) {{
  repository(owner: $owner, name: $name) {{
    {item}(number: $number) {{ {connection}(last: $size, before: $cursor) {{ {fields} }} }}
  }}
}}
"""


_ISSUES_SINCE = f"issues(first: $size, after: $cursor, filterBy: {{since: $since}}, {_NEWEST})"
_PULLS = f"pullRequests(first: $size, after: $cursor, {_NEWEST})"
_THREAD = f"number updatedAt comments(last: 50) {{ {_COMMENTS} }}"

ISSUES = _listing(
    _ISSUES_SINCE,
    ", $since: DateTime!",
    f"number state stateReason closedAt comments(last: 50) {{ {_COMMENTS} }}",
)
MERGED = _listing(
    f"pullRequests(states: MERGED, first: $size, after: $cursor, {_NEWEST})",
    "",
    "number title url body updatedAt mergedAt"
    " commits(first: 100) { pageInfo { hasNextPage endCursor } nodes { commit { message } } }",
)
ISSUE_THREADS = _listing(
    _ISSUES_SINCE,
    ", $since: DateTime!",
    f"{_THREAD} timelineItems(itemTypes: [REOPENED_EVENT], since: $since, first: {REOPENINGS})"
    " { pageInfo { hasNextPage } nodes { ... on ReopenedEvent { createdAt } } }",
)
PULL_THREADS = _listing(_PULLS, "", f"{_THREAD} title body mergedAt")
REVIEW_PULLS = _listing(_PULLS, "", f"number updatedAt reviews(last: 50) {{ {_REVIEWS} }}")
ISSUE_COMMENTS = _earlier("issue", "comments", _COMMENTS)
PULL_COMMENTS = _earlier("pullRequest", "comments", _COMMENTS)
PULL_REVIEWS = _earlier("pullRequest", "reviews", _REVIEWS)


def run_report(args: list[str]) -> subprocess.CompletedProcess[str]:
    """gh with these arguments, at the report's priority"""
    return gh_call.run(["gh", *args], env=gh_call.environ_with(REPORT_PRIORITY))


def named(repo: RepoName) -> Variables:
    owner, _, name = repo.value.partition("/")
    return {"owner": owner, "name": name}


def closed_pulls(command: Command, repo: RepoName, since: dt.datetime) -> list[Node]:
    """The pull requests closed since that day, merged or not, with their reviews"""
    search = ["--state", "closed", "--search", f"closed:>={since:%Y-%m-%d}", "-L", str(PULL_LIMIT)]
    fields = ["--json", "number,title,url,mergedAt,closedAt,reviews"]
    found: list[Node] = gh_json(command, ["pr", "list", "-R", repo.value, *search, *fields])
    if len(found) >= PULL_LIMIT:
        raise ShipmillError(f"{repo} closed {PULL_LIMIT}+ pull requests since {since:%Y-%m-%d}; use a shorter --days")
    return found


def back(
    held: Node, enough: Callable[[list[Node]], bool], run: Runner, query: str, base: Variables, what: str
) -> list[Node]:
    """A connection's nodes, oldest first, held being its newest page: the pages before it read by
    query while enough says the nodes so far don't reach back far enough. query names the item and
    the connection it pages"""
    item = "issue" if query == ISSUE_COMMENTS else "pullRequest"
    connection = "reviews" if query == PULL_REVIEWS else "comments"
    sizes: Sizes = {query: 100}
    nodes: list[Node] = list(held["nodes"])
    info = held["pageInfo"]
    seen: set[str] = set()
    while info["hasPreviousPage"] and not enough(nodes):
        cursor = advance(info["startCursor"], seen, what)
        page = dig(sized(run, query, {**base, "cursor": cursor}, sizes, what), [item, connection], what)
        nodes = [*page["nodes"], *nodes]
        info = page["pageInfo"]
    return nodes


def _since(repo: RepoName, since: dt.datetime) -> Variables:
    return {**named(repo), "since": since.isoformat().replace("+00:00", "Z")}


def _before(key: str, since: dt.datetime) -> Callable[[list[Node]], bool]:
    """Whether the oldest node was made before since; none, or one with no time yet, was not"""
    return lambda nodes: bool(nodes) and bool(nodes[0].get(key)) and timestamp(nodes[0][key]) < since


def _older(since: dt.datetime) -> Callable[[Node], bool]:
    return lambda node: timestamp(node["updatedAt"]) < since


def issues_since(run: Runner, repo: RepoName, since: dt.datetime, bots: frozenset[str]) -> list[Node]:
    """Issues updated since, each with its comments paged back to its latest trusted verdict"""
    issues = pages(run, ISSUES, _since(repo, since), {ISSUES: 50}, ["issues"], "issues updated in the weeks")
    for issue in issues:
        base: Variables = {**named(repo), "number": issue["number"]}
        nodes = back(
            issue["comments"],
            lambda read: latest_verdict(read, bots) is not None,
            run,
            ISSUE_COMMENTS,
            base,
            f"the comments of #{issue['number']}",
        )
        issue["comments"] = {**issue["comments"], "nodes": nodes}
    return issues


def merged_since(run: Runner, repo: RepoName, since: dt.datetime) -> list[Node]:
    """Pull requests merged since, newest update first (a merge updates its pull request)"""
    found = pages(run, MERGED, named(repo), {MERGED: 50}, ["pullRequests"], "merged pull requests", _older(since))
    return [p for p in found if p["mergedAt"] and timestamp(p["mergedAt"]) > since]


def talks_since(run: Runner, repo: RepoName, since: dt.datetime) -> list[Talk]:
    """Issues and pull requests updated since, each with its comments paged back past since;
    an issue with its reopenings since then, a pull request with its title, body, and merge
    time (spec 058)"""
    what = "updated in the windows"
    issues = pages(run, ISSUE_THREADS, _since(repo, since), {ISSUE_THREADS: 50}, ["issues"], f"issues {what}")
    pulls = pages(
        run, PULL_THREADS, named(repo), {PULL_THREADS: 50}, ["pullRequests"], f"pull requests {what}", _older(since)
    )

    def comments(node: Node, query: str) -> list[Node]:
        base: Variables = {**named(repo), "number": node["number"]}
        said = f"the comments of #{node['number']}"
        return back(node["comments"], _before("createdAt", since), run, query, base, said)

    found: list[Talk] = []
    for issue in issues:
        if _older(since)(issue):
            continue
        timeline = issue["timelineItems"]
        if timeline["pageInfo"]["hasNextPage"]:
            raise ShipmillError(f"#{issue['number']} was reopened {REOPENINGS}+ times since {since:%Y-%m-%d}")
        reopened = tuple(timestamp(event["createdAt"]) for event in timeline["nodes"])
        found.append(Talk("issue", issue["number"], comments(issue, ISSUE_COMMENTS), reopened))
    for pull in pulls:
        if _older(since)(pull):
            continue
        merged = timestamp(pull["mergedAt"]) if pull["mergedAt"] else None
        said = comments(pull, PULL_COMMENTS)
        found.append(Talk("pull", pull["number"], said, (), pull["title"], pull["body"] or "", merged))
    return found


def reviews_since(run: Runner, repo: RepoName, since: dt.datetime) -> dict[int, list[Node]]:
    """Each pull request updated since (a review updates its pull request), with its reviews,
    oldest first, paged back past since: one query pages the pull requests, and a pull request
    with more reviews than its page reads the older ones alone"""
    what = "pull requests updated in the window"
    pulls = pages(run, REVIEW_PULLS, named(repo), {REVIEW_PULLS: 50}, ["pullRequests"], what, _older(since))
    found: dict[int, list[Node]] = {}
    for pull in pulls:
        if _older(since)(pull):
            continue
        number = int(pull["number"])
        base: Variables = {**named(repo), "number": number}
        said = f"the reviews of #{number}"
        found[number] = back(pull["reviews"], _before("submittedAt", since), run, PULL_REVIEWS, base, said)
    return found


def agent_pull(run: Runner, repo: RepoName, pull: Node) -> bool:
    """Whether an agent made the pull request, its commits read until one says so"""
    pull_commits(run, named(repo), {PULL_COMMITS: 100}, pull)
    return agent_made(pull)
