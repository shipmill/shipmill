"""The open `upstream` reports of a product's repos, read from GitHub for `state upstream` (spec 038):
the home repo through plain gh, the session's, and each listed repo through `shipmill gh --product
<repo>`, with the coordinator's product token. Any GraphQL error, or a page that can't be read, fails
the read, so a report is never partial; the one exception is a child outside the product that GitHub
says isn't there or may not be read, which is its own report's to show (D-243)."""

import json
from collections.abc import Callable, Collection, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item_rules import UPSTREAM_LABEL, ref_state
from shipmill.domain.items.item_text import Ref
from shipmill.domain.items.upstream_reports import Child, named
from shipmill.forge import pinned_cli
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.repo_reads import Execute
from shipmill.forge.whole_reads import NO_ACCESS

type Readers = Callable[[str], Runner]
"""The runner that reads a repo, owner/name, as the config spells it"""

PAGE = 100
"""A page of reports, comments, labels, sub-issues, and blocked-by issues (GitHub caps sub-issues at 100)"""

CHUNK = 20
"""The children read in one query, each under its own alias"""

REPORTS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(states: OPEN, labels: ["""
    + json.dumps(UPSTREAM_LABEL)
    + """], first: 100, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number author { __typename login } authorAssociation }
    }
  }
}
"""
)
# A trusted report's own fields: only these are ever read of it, and only once it is trusted
REPORT = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      number body createdAt lastEditedAt author { __typename login } authorAssociation
      labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
      comments(last: 100) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt author { __typename login } authorAssociation }
      }
      subIssues(first: 100) {
        pageInfo { hasNextPage } nodes { number state stateReason closedAt repository { nameWithOwner } }
      }
      blockedBy(first: 100) {
        pageInfo { hasNextPage } nodes { number state stateReason closedAt repository { nameWithOwner } }
      }
    }
  }
}
"""
COMMENTS = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      comments(last: 100, before: $cursor) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt author { __typename login } authorAssociation }
      }
    }
  }
}
"""


def children_query(count: int) -> str:
    """One query reading count items, the i-th under alias c<i> with $o<i>, $n<i>, $k<i>"""
    params = ", ".join(f"$o{i}: String!, $n{i}: String!, $k{i}: Int!" for i in range(count))
    aliases = "\n".join(
        f"  c{i}: repository(owner: $o{i}, name: $n{i}) {{ issueOrPullRequest(number: $k{i}) "
        "{ __typename ... on Issue { state stateReason closedAt } ... on PullRequest { state closedAt } } }"
        for i in range(count)
    )
    return f"query({params}) {{\n{aliases}\n}}\n"


def runner(gh: Sequence[str], execute: Execute) -> Runner:
    """One `gh api graphql` call a query, through the gh command gh names. gh exits 1 on GraphQL errors
    with the response on stdout, which is handed back; any other failure, a `shipmill gh` exit 2 among
    them, is refused with its message"""

    def run(query: str, variables: Variables) -> dict[str, Any]:
        cmd = [*gh, "api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
        proc = execute(cmd)
        try:
            response = json.loads(proc.stdout)
        except ValueError:
            response = None
        if isinstance(response, dict) and (proc.returncode == 0 or response.get("errors")):
            return response
        raise ShipmillError((proc.stderr or "").strip() or f"{' '.join(gh)} api graphql exited {proc.returncode}")

    return run


def product_readers(home: str, product_gh: Callable[[], list[str]], execute: Execute) -> Readers:
    """Plain gh for the home repo, `shipmill gh --product <repo>` for a listed one: product_gh gives the
    pinned CLI's gh, asked for only once a listed repo is read; one uv finds no version of runs once
    more with its index refreshed (#597)"""

    def readers(repo: str) -> Runner:
        if repo.lower() == home.lower():
            return runner(("gh",), execute)
        return runner((*product_gh(), "--product", repo), lambda cmd: pinned_cli.pinned(cmd, execute))

    return readers


def data_of(run: Runner, query: str, variables: Variables, what: str) -> dict[str, Any]:
    """The data of one query; any GraphQL error refuses the read"""
    return answered(run(query, variables), what)


def answered(response: dict[str, Any], what: str, allowed: Collection[str] = ()) -> dict[str, Any]:
    """The data of a response; any GraphQL error refuses the read, but one that says an item under an
    alias in allowed isn't there or may not be read"""
    errors = [e for e in response.get("errors") or [] if unread_alias(e) not in allowed]
    if errors:
        raise ShipmillError(f"reading {what}: {first_error(errors)}")
    data = response.get("data")
    if not isinstance(data, dict):
        raise ShipmillError(f"reading {what}: no data in the GraphQL response")
    return data


def unread_alias(error: object) -> str | None:
    """The alias of the repo or the item an error says isn't there or may not be read; None for any other"""
    path = error.get("path") if isinstance(error, dict) and error.get("type") in NO_ACCESS else None
    return str(path[0]) if isinstance(path, list) and 1 <= len(path) <= 2 else None


def first_error(errors: list[Any]) -> str:
    error = errors[0] if errors and isinstance(errors[0], dict) else {}
    message = str(error.get("message") or json.dumps(errors))
    return (message.strip().splitlines() or [message])[0]


def repository(run: Runner, query: str, variables: Variables, what: str) -> dict[str, Any]:
    found = data_of(run, query, variables, what).get("repository")
    if not isinstance(found, dict):
        repo = f"{variables['owner']}/{variables['name']}"
        raise ShipmillError(f"reading {what}: no repository {repo} in the GraphQL response")
    return found


def named_repo(repo: str) -> Variables:
    owner, _, name = repo.partition("/")
    return {"owner": owner, "name": name}


def reports(run: Runner, repo: str) -> list[dict[str, Any]]:
    """The repo's open upstream reports, oldest first: their numbers and authors only"""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    variables = named_repo(repo)
    while True:
        page = repository(run, REPORTS, variables, f"the upstream reports of {repo}")["issues"]
        found += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        cursor = page["pageInfo"]["endCursor"]
        if not cursor or cursor in seen:
            raise ShipmillError(f"GitHub reported more upstream reports of {repo}, but the page cursor did not advance")
        seen.add(cursor)
        variables = {**variables, "cursor": cursor}


def report(run: Runner, repo: str, number: int) -> dict[str, Any]:
    """A trusted report's body, labels, every comment (oldest first), sub-issues, and the issues it is
    blocked by (#3718)"""
    ref = f"{repo}#{number}"
    base: Variables = {**named_repo(repo), "number": number}
    issue = repository(run, REPORT, base, ref).get("issue")
    if not isinstance(issue, dict):
        raise ShipmillError(f"reading {ref}: no such issue")
    for field in ("labels", "subIssues", "blockedBy"):
        if issue[field]["pageInfo"]["hasNextPage"]:
            raise ShipmillError(f"{ref} has more than {PAGE} {field}, which this read does not page")
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            raise ShipmillError(f"GitHub reported more comments on {ref}, but the page cursor did not advance")
        seen.add(cursor)
        older = repository(run, COMMENTS, {**base, "cursor": cursor}, f"the comments of {ref}")
        page = (older.get("issue") or {}).get("comments")
        if not isinstance(page, dict):
            raise ShipmillError(f"{ref} vanished while paging its comments")
        comments = {"pageInfo": page["pageInfo"], "nodes": page["nodes"] + comments["nodes"]}
    issue["comments"] = comments
    return issue


class Product:
    """The home repo and its listed repos, each read through its own runner: a ref's repo picks it, case
    ignored; a repo the product doesn't list is read like the home repo"""

    def __init__(self, home: str, repos: Sequence[str], readers: Readers) -> None:
        self.home = home
        self.repos = tuple(repos)
        self.readers = readers
        self.spelled = {r.lower(): r for r in (home, *repos)}
        self.runners: dict[str, Runner] = {}

    def reader(self, repo: str) -> tuple[str, Runner]:
        """The repo as the config spells it (home's for one it doesn't list), and its runner"""
        key = self.spelled.get(repo.lower(), self.home)
        if key not in self.runners:
            self.runners[key] = self.readers(key)
        return key, self.runners[key]

    def child_states(self, refs: Sequence[Ref]) -> dict[Ref, Child]:
        """Each child's state, an issue's or a pull request's, and when it closed, grouped by the runner
        of its repo, CHUNK per query. A child that can't be read refuses the read, but one outside the
        product, whose access nobody here controls, reads as unreadable, with why (D-243)"""
        outside = {ref for ref in refs if f"{ref[0]}/{ref[1]}".lower() not in self.spelled}
        groups: dict[str, list[Ref]] = {}
        for ref in refs:
            key, _ = self.reader(f"{ref[0]}/{ref[1]}")
            groups.setdefault(key, []).append(ref)
        states: dict[Ref, Child] = {}
        for key, group in groups.items():
            _, run = self.reader(key)
            for start in range(0, len(group), CHUNK):
                states.update(child_chunk(run, group[start : start + CHUNK], outside))
        return states


def child_chunk(run: Runner, chunk: Sequence[Ref], outside: Collection[Ref]) -> dict[Ref, Child]:
    variables: Variables = {}
    for i, (owner, name, number) in enumerate(chunk):
        variables.update({f"o{i}": owner, f"n{i}": name, f"k{i}": number})
    what = "the children " + " ".join(named(r) for r in chunk)
    response = run(children_query(len(chunk)), variables)
    data = answered(response, what, {f"c{i}" for i, ref in enumerate(chunk) if ref in outside})
    unread = {unread_alias(error): first_error([error]) for error in response.get("errors") or []}
    states = {}
    for i, ref in enumerate(chunk):
        if f"c{i}" in unread:
            states[ref] = Child.unreadable(unread[f"c{i}"])
            continue
        node = (data.get(f"c{i}") or {}).get("issueOrPullRequest")
        if not isinstance(node, dict):
            raise ShipmillError(f"reading the child {named(ref)}: no such issue or pull request")
        closed = node.get("closedAt")
        states[ref] = Child(ref_state(node), None if closed is None else str(closed))
    return states
