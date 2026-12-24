"""What `review history` reads of GitHub (spec 073), batched: a pull request's files one paginated
REST read, the open pull requests a GraphQL page of OPEN_PER_PAGE, the merged pull requests
PULLS_PER_QUERY a query with their first COMMENTS_PER_PAGE comments (one with more reads the rest a
page at a time), the incident issues a page of INCIDENTS_PER_PAGE, and an App's id once per bot.
An answer of another shape is refused, never read as empty"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.area_history import GHOST, IncidentIssue, OpenPull, PullText
from shipmill.domain.items.readings import Text, text_of
from shipmill.forge import gh_call
from shipmill.forge.gh_output import status_named

OPEN_PER_PAGE = 100
OPEN_PAGES = 10  # 1,000 open pull requests at most; a repository with more is refused
FILES_PER_PULL = 100  # an open pull request's files read with it; one with more is read on its own
PULLS_PER_QUERY = 50  # merged pull requests read per GraphQL query
COMMENTS_PER_PAGE = 100  # a pull request's comments read with it; more are read a page at a time
COMMENT_PAGES = 10  # 1,000 comments on one pull request at most; one with more is refused
INCIDENTS_PER_PAGE = 100
INCIDENT_PAGES = 10  # 1,000 incident issues at most; a repository with more is refused
ABSENT = (404, 410)  # GitHub has no such record, or no longer has it

_REPOSITORY = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
_PAGE = "pageInfo { hasNextPage endCursor }"
_AUTHOR = "authorAssociation author { __typename login }"
_NEWEST = "orderBy: {field: CREATED_AT, direction: DESC}"
_OPEN_QUERY = (
    f"{_REPOSITORY} nameWithOwner defaultBranchRef {{ name }}"
    f" pullRequests(states: OPEN, first: {OPEN_PER_PAGE}, after: AFTER, {_NEWEST}) {{ {_PAGE}"
    f" nodes {{ number title headRefName createdAt {_AUTHOR}"
    f" files(first: {FILES_PER_PULL}) {{ totalCount nodes {{ path }} }} }} }} }} }}"
)
_COMMENTS = f"{_PAGE} nodes {{ databaseId body createdAt lastEditedAt {_AUTHOR} }}"
_PULL_FIELDS = f"number title body merged {_AUTHOR} comments(first: {COMMENTS_PER_PAGE}) {{ {_COMMENTS} }}"
_MORE_COMMENTS = (
    f"{_REPOSITORY} pullRequest(number: NUMBER)"
    f" {{ comments(first: {COMMENTS_PER_PAGE}, after: AFTER) {{ {_COMMENTS} }} }} }} }}"
)
_INCIDENT_QUERY = (
    f"{_REPOSITORY} issues(labels: [LABEL], first: {INCIDENTS_PER_PAGE}, after: AFTER, {_NEWEST}) {{ {_PAGE}"
    f" nodes {{ number title body state createdAt closedAt {_AUTHOR} }} }} }} }}"
)


@dataclass(frozen=True, slots=True)
class Repository:
    """The repository's owner/name, its default branch, and its open pull requests"""

    slug: str
    default: str
    pulls: tuple[OpenPull, ...]


class Reads(Protocol):
    """What the history asks of GitHub, reads only; GhReads is the real one, tests pass a fake"""

    def touched(self, number: int) -> tuple[str, ...] | None:
        """The files the pull request changes; None when GitHub has no such pull request"""

    def repository(self) -> Repository: ...

    def pulls(self, numbers: Sequence[int]) -> Mapping[int, PullText]:
        """The pull requests of numbers GitHub has, each with all its comments"""

    def incidents(self, label: str) -> tuple[IncidentIssue, ...]:
        """Every issue labelled label, open or closed"""

    def app_id(self, slug: str) -> int | None:
        """The id of the App whose slug this is; None when there is no such App"""


# -- an answer's parts ---------------------------------------------------------------------------


def _refuse(what: str, found: object) -> ShipmillError:
    return ShipmillError(f"gh api graphql printed {what}: {str(found)[:300]}")


def _repository(found: object, what: str, errors: bool = True) -> dict[str, Any]:
    """An answer's repository; with errors, one that holds an error is refused"""
    if not isinstance(found, dict) or (errors and found.get("errors")):
        raise _refuse(f"errors or no object for {what}", found)
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict):
        raise _refuse(f"no repository for {what}", found)
    return repository


def _page(connection: object, what: str) -> tuple[list[Any], str | None]:
    """A connection's nodes and the next page's cursor, None on the last"""
    info = connection.get("pageInfo") if isinstance(connection, dict) else None
    nodes = connection.get("nodes") if isinstance(connection, dict) else None
    if not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool) or not isinstance(nodes, list):
        raise _refuse(f"no page of {what}", connection)
    cursor = info.get("endCursor") if info["hasNextPage"] else None
    if info["hasNextPage"] and not isinstance(cursor, str):
        raise _refuse(f"a next page of {what} without its cursor", info)
    return nodes, cursor


def _author(node: Mapping[str, Any]) -> Author:
    """A node's author, a Bot's login with `[bot]` as REST spells it, a deleted account's ghost"""
    try:
        association = Association(str(node.get("authorAssociation")))
    except ValueError:
        raise _refuse("an item without its authorAssociation", node) from None
    author = node.get("author")
    if author is None:
        return Author(GHOST, association)
    if not isinstance(author, dict) or not isinstance(author.get("login"), str):
        raise _refuse("an item's author without a login", node)
    login, bot = author["login"], author.get("__typename") == "Bot"
    return Author(f"{login.removesuffix('[bot]')}[bot]" if bot else login, association, bot)


def _time(text: object, node: object) -> dt.datetime:
    if not isinstance(text, str):
        raise _refuse("an item without its time", node)
    return dt.datetime.fromisoformat(text)


def _holds(node: object, **kinds: type | tuple[type, ...]) -> bool:
    """Whether node is an object holding each key with a value of its kind"""
    return isinstance(node, dict) and all(isinstance(node.get(key), kind) for key, kind in kinds.items())


def _comment_id(node: Mapping[str, Any], number: int) -> int:
    """A comment's databaseId, which a reading of it binds to and GitHub always gives"""
    found = node.get("databaseId")
    if type(found) is not int:
        raise _refuse(f"a comment of #{number} with no databaseId", node)
    return found


def comments_of(connection: object, number: int) -> tuple[list[Text], str | None]:
    """A page of pull request #number's comments, oldest first, and the next page's cursor"""
    nodes, cursor = _page(connection, f"#{number}'s comments")
    wrong = next((node for node in nodes if not isinstance(node, dict)), None)
    if wrong is not None:
        raise _refuse(f"a comment of #{number} that is no object", wrong)
    return [text_of(node, _comment_id(node, number)) for node in nodes], cursor


def incidents_of(found: object) -> tuple[list[IncidentIssue], str | None]:
    """A page of the incident-labelled issues and the next page's cursor"""
    nodes, cursor = _page(_repository(found, "the incident issues").get("issues"), "incident issues")
    issues = []
    for node in nodes:
        if not _holds(node, number=int, title=str, body=str) or node.get("state") not in ("OPEN", "CLOSED"):
            raise _refuse("an incident issue without its number, title, body, or state", node)
        closed = None if node["state"] == "OPEN" else _time(node.get("closedAt"), node)
        created = _time(node.get("createdAt"), node)
        issues.append(IncidentIssue(node["number"], node["title"], node["body"], created, closed, _author(node)))
    return issues, cursor


def open_page(found: object) -> tuple[str, str, list[OpenPull], str | None]:
    """A page of the open pull requests: the repo's owner/name, its default branch, the pull
    requests, and the next page's cursor"""
    repository = _repository(found, "the open pull requests")
    slug, branch = repository.get("nameWithOwner"), repository.get("defaultBranchRef")
    if not isinstance(slug, str):
        raise _refuse("no repository's name", repository)
    if not isinstance(branch, dict) or not isinstance(branch.get("name"), str) or not branch["name"]:
        raise _refuse("no default branch", repository)
    nodes, cursor = _page(repository.get("pullRequests"), "open pull requests")
    pulls = []
    for node in nodes:
        held = _holds(node, number=int, title=str, headRefName=str, files=dict)
        if not held or not _holds(node["files"], totalCount=int, nodes=list):
            raise _refuse("an open pull request without its number, title, head, or files", node)
        listed = node["files"]["nodes"]
        if not all(_holds(file, path=str) for file in listed):
            raise _refuse("an open pull request's file without its path", node)
        files = tuple(file["path"] for file in listed) if node["files"]["totalCount"] <= len(listed) else None
        created = _time(node.get("createdAt"), node)
        pulls.append(OpenPull(node["number"], node["title"], node["headRefName"], created, _author(node), files))
    return slug, branch["name"], pulls, cursor


def pulls_of(found: object, numbers: Sequence[int]) -> tuple[dict[int, PullText], dict[int, str]]:
    """The `n<i>` pull requests of a pulls query, with their first page of comments, and the cursor
    of the next page for each that has more; a null alias, which `Gh.numbers` lets through only for
    GitHub's NOT_FOUND, is a number with no pull request"""
    repository = _repository(found, "the merged pull requests", errors=False)
    pulls = {}
    more = {}
    for i, number in enumerate(numbers):
        node = repository.get(f"n{i}")
        if node is None:
            continue
        if not _holds(node, title=str, merged=bool, body=(str, type(None))) or node.get("number") != number:
            raise _refuse(f"pull request #{number} without its number, title, body, or merged state", node)
        comments, cursor = comments_of(node.get("comments"), number)
        if cursor is not None:
            more[number] = cursor
        pulls[number] = PullText(
            number, node["title"], node["body"] or "", node["merged"], _author(node), tuple(comments)
        )
    return pulls, more


def only_absent(found: object, numbers: int) -> bool:
    """Whether an answer's every error is an `n<i>` alias (i below numbers) GitHub has no pull
    request for, and it has some"""
    errors = found.get("errors") if isinstance(found, dict) else None
    if not isinstance(found, dict) or not isinstance(found.get("data"), dict) or not isinstance(errors, list):
        return False
    paths = [["repository", f"n{i}"] for i in range(numbers)]
    absent = [_holds(e, path=list) and e.get("type") == "NOT_FOUND" and e["path"] in paths for e in errors]
    return bool(absent) and all(absent)


# -- gh ------------------------------------------------------------------------------------------

type Run = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""Runs one gh command in the checkout, so `{owner}` and `{repo}` are its repository's"""


@dataclass(frozen=True, slots=True)
class Gh:
    """The gh calls the reads make"""

    run: Run

    @classmethod
    def of(cls, checkout: Path) -> Gh:
        return cls(lambda cmd: gh_call.run(cmd, checkout))

    def _gh(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        try:
            return self.run(["gh", *args])
        except FileNotFoundError:  # #1000
            raise ShipmillError("gh not found on PATH", "install GitHub's CLI, https://cli.github.com") from None

    @staticmethod
    def _failed(args: Sequence[str], stderr: str) -> ShipmillError:
        return ShipmillError(f"gh {' '.join(args[:3])} failed: {stderr.strip()}")

    @staticmethod
    def _query(query: str) -> list[str]:
        return ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}"]

    def _absent(self, args: list[str]) -> str | None:
        """gh's stdout, None when GitHub has no such record"""
        proc = self._gh(args)
        if proc.returncode == 0:
            return proc.stdout
        if status_named(proc.stderr) in ABSENT:
            return None
        raise self._failed(args, proc.stderr)

    def graphql(self, query: str) -> Any:
        args = self._query(query)
        proc = self._gh(args)
        if proc.returncode != 0:
            raise self._failed(args, proc.stderr)
        return json.loads(proc.stdout)

    def numbers(self, query: str, numbers: int) -> Any:
        """The query's answer, where each `n<i>` alias GitHub has no pull request for answers null
        with its NOT_FOUND error instead of failing"""
        args = self._query(query)
        proc = self._gh(args)
        try:
            found = json.loads(proc.stdout)
        except ValueError:
            found = None
        if proc.returncode != 0 and not only_absent(found, numbers):
            raise self._failed(args, proc.stderr)
        return found

    def files(self, number: int) -> tuple[str, ...] | None:
        """Every file the pull request changes, a renamed file's old name too"""
        where = f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100"
        names = ".[] | .filename, (.previous_filename // empty)"
        listed = self._absent(["api", "-X", "GET", "--paginate", where, "--jq", names])
        return None if listed is None else tuple(dict.fromkeys(line for line in listed.splitlines() if line))

    def app_id(self, slug: str) -> int | None:
        out = self._absent(["api", f"apps/{slug}"])
        if out is None:
            return None
        found = json.loads(out)
        if not _holds(found, id=int):
            raise ShipmillError(f"gh api apps/{slug} printed no App id: {str(found)[:300]}")
        return int(found["id"])


def _after(query: str, cursor: str | None) -> str:
    return query.replace("AFTER", "null" if cursor is None else json.dumps(cursor))


@dataclass(frozen=True, slots=True)
class GhReads:
    """The history's reads through gh"""

    gh: Gh

    def touched(self, number: int) -> tuple[str, ...] | None:
        return self.gh.files(number)

    def repository(self) -> Repository:
        after: str | None = None
        pulls: list[OpenPull] = []
        for _ in range(OPEN_PAGES):
            slug, default, page, after = open_page(self.gh.graphql(_after(_OPEN_QUERY, after)))
            pulls.extend(page)
            if after is None:
                return Repository(slug, default, tuple(pulls))
        raise ShipmillError(
            f"the repo has more than {OPEN_PAGES * OPEN_PER_PAGE} open pull requests, more than review history"
            " reads: close the stale ones"
        )

    def pulls(self, numbers: Sequence[int]) -> dict[int, PullText]:
        found: dict[int, PullText] = {}
        for start in range(0, len(numbers), PULLS_PER_QUERY):
            chunk = numbers[start : start + PULLS_PER_QUERY]
            aliases = " ".join(f"n{i}: pullRequest(number: {n}) {{ {_PULL_FIELDS} }}" for i, n in enumerate(chunk))
            pulls, more = pulls_of(self.gh.numbers(f"{_REPOSITORY} {aliases} }} }}", len(chunk)), chunk)
            for number, cursor in more.items():
                pulls[number] = replace(pulls[number], comments=pulls[number].comments + self._comments(number, cursor))
            found.update(pulls)
        return found

    def _comments(self, number: int, after: str) -> tuple[Text, ...]:
        """Pull request #number's comments past the first page, a page at a time"""
        comments: list[Text] = []
        cursor: str | None = after
        for _ in range(COMMENT_PAGES - 1):
            query = _after(_MORE_COMMENTS.replace("NUMBER", str(number)), cursor)
            pull = _repository(self.gh.graphql(query), f"#{number}'s comments").get("pullRequest")
            if not isinstance(pull, dict):
                raise _refuse(f"no pull request #{number} for its comments", pull)
            page, cursor = comments_of(pull.get("comments"), number)
            comments.extend(page)
            if cursor is None:
                return tuple(comments)
        raise ShipmillError(
            f"pull request #{number} has more than {COMMENT_PAGES * COMMENTS_PER_PAGE} comments, more than review"
            " history reads"
        )

    def incidents(self, label: str) -> tuple[IncidentIssue, ...]:
        after: str | None = None
        issues: list[IncidentIssue] = []
        query = _INCIDENT_QUERY.replace("LABEL", json.dumps(label))
        for _ in range(INCIDENT_PAGES):
            page, after = incidents_of(self.gh.graphql(_after(query, after)))
            issues.extend(page)
            if after is None:
                return tuple(issues)
        raise ShipmillError(
            f"the repo has more than {INCIDENT_PAGES * INCIDENTS_PER_PAGE} issues labelled {label!r}, more than"
            " review history reads"
        )

    def app_id(self, slug: str) -> int | None:
        return self.gh.app_id(slug)
