"""Spec 049: GitHub's records of who decided a change, read for `domain.items.credit`: the pull
request, its reviews, commits and comments, the issues it closes, a label's events, and an
account. A record that can't be read is refused, since a misread would credit the wrong person.
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.credit import (
    Account,
    Actor,
    CreditReads,
    FiledIssue,
    Message,
    Messages,
    Pull,
    PullCommit,
    Review,
    ThreadComment,
    by_agent,
)
from shipmill.domain.items.label import LabelName, Labels

CreditReader = Callable[[Path, Path, Mapping[str, str]], CreditReads]  # checkout, gh, and env in


_REPO = "repos/{owner}/{repo}"  # gh fills in the checkout's, or GH_REPO's


class GhText(Protocol):
    """Runs gh with the arguments and gives what it printed; a failure is a `ShipmillError`"""

    def __call__(self, *args: str) -> str: ...


def actor_of(user: Mapping[str, Any]) -> Actor:
    login = str(user["login"])
    return Actor(login, user["type"] == "Bot" or login.endswith("[bot]"))


def _maybe_actor(user: Mapping[str, Any] | None) -> Actor | None:
    """None for a deleted account"""
    return None if user is None else actor_of(user)


def pull_of(pull: Mapping[str, Any]) -> Pull:
    user = pull["user"]
    return Pull(int(pull["number"]), actor_of(user), str(pull["title"]), pull["body"] or "", str(user["type"]))


def review_of(review: Mapping[str, Any]) -> Review:
    state, association = str(review["state"]), str(review["author_association"])
    return Review(_maybe_actor(review["user"]), state, association, by_agent(review.get("body")))


def commit_of(commit: Mapping[str, Any]) -> PullCommit:
    author, linked = commit["commit"]["author"], commit["author"]
    login = None if linked is None else str(linked["login"])
    return PullCommit(str(commit["commit"]["message"]), str(author["name"]), str(author["email"]), login)


def account_of(user: Mapping[str, Any]) -> Account:
    name = user["name"]
    return Account(int(user["id"]), str(user["login"]), None if name is None or not str(name).strip() else str(name))


def messages_of(repo: Mapping[str, Any]) -> Messages:
    def setting(key: str) -> Message:
        value = repo[key]
        if value not in {m.value for m in Message}:
            raise ShipmillError(f"GitHub gave the repo's {key} as {value!r}, not one of {[m.value for m in Message]}")
        return Message(value)

    return Messages(setting("squash_merge_commit_message"), setting("merge_commit_message"))


def comment_of(comment: Mapping[str, Any]) -> ThreadComment:
    body, association = comment.get("body"), str(comment["author_association"])
    return ThreadComment(
        _maybe_actor(comment["user"]), association, body if isinstance(body, str) else "", by_agent(body)
    )


_FILED = (
    "fragment filed on Issue { number repository { nameWithOwner } authorAssociation body "
    "author { login __typename } labels(first: 100) { pageInfo { hasNextPage } nodes { name } } }"
)
# The GraphQL query of the issues a pull request closes and their parents (credit_closes)
CLOSES_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
    "nameWithOwner pullRequest(number: $number) { closingIssuesReferences(first: 100) { "
    "pageInfo { hasNextPage } nodes { ...filed parent { ...filed } } } } } } " + _FILED
)
# The GraphQL query of one issue and its parent, or of the pull request its number names (credit_issue)
ISSUE_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
    "nameWithOwner issueOrPullRequest(number: $number) { __typename ... on Issue { ...filed parent { ...filed } } } "
    "} } " + _FILED
)

Refuse = Callable[[str], ShipmillError]


def _page(holder: Any, key: str, refuse: Refuse) -> list[Any]:
    """A connection's nodes; one past a page is refused, since a misread would credit the wrong person"""
    connection = holder.get(key) if isinstance(holder, dict) else None
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
        raise refuse(f"no {key}")
    info = connection.get("pageInfo")
    if not isinstance(info, dict):
        raise refuse(f"no {key}")
    if info.get("hasNextPage") is not False:
        raise refuse(f"more than one page of {key}")
    return list(connection["nodes"])


def _filed(node: Any, parent: FiledIssue | None, refuse: Refuse) -> FiledIssue:
    """An issue as the `filed` fragment gives it; a body that isn't a string makes it an agent's"""
    if not isinstance(node, dict) or not isinstance(node.get("number"), int):
        raise refuse("an issue without a number")
    author = node.get("author")
    person = None
    if isinstance(author, dict) and isinstance(author.get("login"), str):
        login, bot = author["login"], author.get("__typename") == "Bot"
        person = Actor(login + "[bot]" if bot and not login.endswith("[bot]") else login, bot)
    elif author is not None:
        raise refuse(f"an author {author!r} of #{node['number']}")
    labels = _page(node, "labels", refuse)
    if not all(isinstance(label, dict) and isinstance(label.get("name"), str) for label in labels):
        raise refuse(f"a label without a name on #{node['number']}")
    names = Labels.of(str(label["name"]) for label in labels)
    association = str(node.get("authorAssociation"))
    return FiledIssue(int(node["number"]), person, association, names, parent, by_agent(node.get("body")))


def _home(node: Any, refuse: Refuse) -> str:
    where = node.get("repository") if isinstance(node, dict) else None
    name = where.get("nameWithOwner") if isinstance(where, dict) else None
    if not isinstance(name, str):
        raise refuse("an issue without its repository")
    return name.lower()


def _repository(found: Any, refuse: Refuse) -> dict[str, Any]:
    if not isinstance(found, dict) or found.get("errors"):
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict) or not isinstance(repository.get("nameWithOwner"), str):
        raise refuse("no repository")
    return repository


def _with_parent(node: Any, repo: str, refuse: Refuse) -> FiledIssue:
    """The issue, with its parent when that is of repo too"""
    parent = node.get("parent")
    return _filed(
        node, None if parent is None or _home(parent, refuse) != repo else _filed(parent, None, refuse), refuse
    )


def closes_of(found: Any, number: int) -> list[FiledIssue]:
    """CLOSES_QUERY's answer for pull request number: the issues of its repo it closes, each
    with its parent when that is of the repo too. Anything malformed, or a list past one page,
    is refused, since a misread would credit the wrong person; a body that isn't a string is
    not refused but makes that issue an agent's (S-050-11), so the merge goes on without it"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for #{number}'s closing issues: {str(found)[:300]}")

    repository = _repository(found, refuse)
    repo = repository["nameWithOwner"].lower()
    closes: list[FiledIssue] = []
    for node in _page(repository.get("pullRequest"), "closingIssuesReferences", refuse):
        if _home(node, refuse) != repo:
            continue  # an issue of another repo: its records are that repo's, not this one's
        closes.append(_with_parent(node, repo, refuse))
    return closes


def issue_of(found: Any, number: int) -> FiledIssue | None:
    """ISSUE_QUERY's answer for number: the issue, with its parent when that is of the repo
    too; None when number is a pull request. Anything malformed is refused, as closes_of
    refuses it"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for #{number}: {str(found)[:300]}")

    repository = _repository(found, refuse)
    node = repository.get("issueOrPullRequest")
    kind = node.get("__typename") if isinstance(node, dict) else None
    if kind == "PullRequest":
        return None
    if kind != "Issue":
        raise refuse("no issue or pull request")
    return _with_parent(node, repository["nameWithOwner"].lower(), refuse)


class GitHubCredit:
    """CreditReads over GitHub, through the gh the caller passes in"""

    def __init__(self, gh: GhText) -> None:
        self._gh = gh

    def _api(self, path: str) -> Any:
        return json.loads(self._gh("api", path))

    def _pages(self, path: str) -> list[Any]:
        """Every entry of a listing, across its pages, one JSON value a line"""
        listed = self._gh("api", "--paginate", f"{_REPO}/{path}?per_page=100", "--jq", ".[]")
        return [json.loads(line) for line in listed.splitlines() if line.strip()]

    def _graphql(self, query: str, number: int) -> Any:
        """The query's answer, with $owner and $name set to the repo's"""
        fields = ("-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={number}")
        return json.loads(self._gh("api", "graphql", *fields, "-f", f"query={query}"))

    def credit_pull(self, number: int) -> Pull:
        return pull_of(self._api(f"{_REPO}/pulls/{number}"))

    def credit_reviews(self, number: int) -> list[Review]:
        found = self._pages(f"pulls/{number}/reviews")
        return [review_of(r) for r in found if r["state"] != "PENDING"]  # a draft review isn't one yet

    def credit_commits(self, number: int) -> list[PullCommit]:
        return [commit_of(c) for c in self._pages(f"pulls/{number}/commits")]

    def credit_account(self, login: str) -> Account:
        return account_of(self._api(f"users/{quote(login)}"))

    def credit_messages(self) -> Messages:
        return messages_of(self._api(_REPO))

    def credit_closes(self, number: int) -> list[FiledIssue]:
        return closes_of(self._graphql(CLOSES_QUERY, number), number)

    def credit_issue(self, number: int) -> FiledIssue | None:
        return issue_of(self._graphql(ISSUE_QUERY, number), number)

    def credit_comments(self, number: int) -> list[ThreadComment]:
        return [comment_of(c) for c in self._pages(f"issues/{number}/comments")]

    def credit_labelers(self, number: int, label: str) -> list[Actor | None]:
        return [
            _maybe_actor(e["actor"])
            for e in self._pages(f"issues/{number}/events")
            if e["event"] == "labeled" and LabelName(str(e["label"]["name"])) == LabelName(label)
        ]

    def credit_permission(self, login: str) -> str:
        return str(self._api(f"{_REPO}/collaborators/{quote(login)}/permission")["permission"])
