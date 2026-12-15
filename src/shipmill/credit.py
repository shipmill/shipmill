"""Spec 049: credit the decider. With [agents] credit = "decider", a merge through `shipmill
gh pr merge` names in a Co-authored-by trailer each trusted person a record shows decided
the change, so the merge of the App's pull request shows on their profile.

The records are read by sources, in the spec's order; a source names people, and `deciders`
keeps the trusted ones, once each, never a bot, the App, or the pull request's author. The
body the merge would have had is rebuilt as GitHub writes it, and the trailers go after it.
"""

import functools
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from shipmill import model
from shipmill.agent_marker import carries
from shipmill.errors import ReleaseError
from shipmill.label_registry import OPPORTUNITY as OPPORTUNITY
from shipmill.label_registry import PLANNED as PLANNED
from shipmill.model import Labels

# The author associations a record's author is trusted by, as needs-decision reads replies
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
_TRAILER_EMAIL = re.compile(r"^co-authored-by:.*<([^<>\s]+)>\s*$", re.IGNORECASE | re.MULTILINE)
_NO_STATE = frozenset({"COMMENTED", "PENDING"})  # reviews that leave a person's state as it was
_TRAILER_LINE = re.compile(r"[A-Za-z0-9-]+: .+")
# The needs-decision protocol (skills/github-issue-triage/references/needs-decision.md): a
# question's first line, and the first line of an answer the App relays from a session, which
# names the person bare or in a code span (D-61); a login as GitHub allows one, a bare one
# ending the line or followed by a space or punctuation, so `@app[bot]` or `@org/team` names
# nobody rather than the account its first part spells
MARKER = "<!-- shipmill:needs-decision -->"
DECISION_BY = re.compile(
    r"Decision by (?:@(?P<bare>" + model.MENTIONED + r")(?=$|\s|[,;:)]|[.!?](?:\s|$))"
    r"|`@(?P<span>" + model.LOGIN.pattern + r")`(?![\w`-]))"
)  # model.DECISION_BY with its groups named
# The permissions on the repo a label event's author is trusted by; GitHub's legacy
# `permission` field reads maintain as write, and a custom role as the one it builds on
WRITERS = frozenset({"admin", "maintain", "write"})
# product-intake's opportunity issue, and the label that accepts it: OPPORTUNITY and PLANNED,
# the registry's (spec 128)


def by_agent(body: object) -> bool:
    """D-62: a record is an agent's when its body carries the agent marker (spec 050, as
    agent_marker.carries reads it), and when its body isn't a string in GitHub's answer, since
    a record whose origin can't be read counts as an agent's: a failure is a missed decision,
    never an invented one"""
    return not isinstance(body, str) or carries(body)


@dataclass(frozen=True, slots=True)
class Person:
    """An account as a record names it; bot is GitHub's type Bot, which an App's account has"""

    login: str
    bot: bool

    @classmethod
    def parse(cls, user: Mapping[str, Any]) -> Person:
        login = str(user["login"])
        return cls(login, user["type"] == "Bot" or login.endswith("[bot]"))


@dataclass(frozen=True, slots=True)
class Pull:
    """The pull request a merge names, as `GET /repos/<owner>/<repo>/pulls/<n>` gives it;
    author_type is GitHub's type of its author's account (User, Bot, Organization, ...)"""

    number: int
    author: Person
    title: str
    body: str
    author_type: str

    @classmethod
    def parse(cls, pull: Mapping[str, Any]) -> Pull:
        user = pull["user"]
        return cls(int(pull["number"]), Person.parse(user), str(pull["title"]), pull["body"] or "", str(user["type"]))


@dataclass(frozen=True, slots=True)
class Review:
    """A submitted review; user None for a deleted account; agent when its body is an agent's
    (by_agent)"""

    user: Person | None
    state: str  # APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED
    association: str
    agent: bool

    @classmethod
    def parse(cls, review: Mapping[str, Any]) -> Review:
        user = review["user"]
        return cls(
            None if user is None else Person.parse(user),
            str(review["state"]),
            str(review["author_association"]),
            by_agent(review.get("body")),
        )


@dataclass(frozen=True, slots=True)
class Commit:
    """A commit of the pull request: its message, and its author as the commit gives them,
    with the GitHub account linked to them (None when none is)"""

    message: str
    name: str
    email: str
    login: str | None

    @classmethod
    def parse(cls, commit: Mapping[str, Any]) -> Commit:
        author = commit["commit"]["author"]
        linked = commit["author"]
        login = None if linked is None else str(linked["login"])
        return cls(str(commit["commit"]["message"]), str(author["name"]), str(author["email"]), login)


@dataclass(frozen=True, slots=True)
class Account:
    """An account as `GET /users/<login>` gives it; name None when the profile has none"""

    id: int
    login: str
    name: str | None

    @classmethod
    def parse(cls, user: Mapping[str, Any]) -> Account:
        name = user["name"]
        return cls(int(user["id"]), str(user["login"]), None if name is None or not str(name).strip() else str(name))

    @property
    def email(self) -> str:
        """The noreply address GitHub credits the account's commits to"""
        return f"{self.id}+{self.login}@users.noreply.github.com"

    @property
    def trailer(self) -> str:
        name = self.login if self.name is None else self.name.strip()
        return f"Co-authored-by: {name} <{self.email}>"


class Message(StrEnum):
    """The repo's squash_merge_commit_message or merge_commit_message: the body GitHub writes"""

    PR_BODY = "PR_BODY"
    COMMIT_MESSAGES = "COMMIT_MESSAGES"
    BLANK = "BLANK"
    PR_TITLE = "PR_TITLE"


@dataclass(frozen=True, slots=True)
class Messages:
    """The repo's two settings, as `GET /repos/<owner>/<repo>` gives them"""

    squash: Message
    merge: Message

    @classmethod
    def parse(cls, repo: Mapping[str, Any]) -> Messages:
        def setting(key: str) -> Message:
            value = repo[key]
            if value not in {m.value for m in Message}:
                raise ReleaseError(
                    f"GitHub gave the repo's {key} as {value!r}, not one of {[m.value for m in Message]}"
                )
            return Message(value)

        return cls(setting("squash_merge_commit_message"), setting("merge_commit_message"))


@dataclass(frozen=True, slots=True)
class Comment:
    """A comment on an issue or a pull request, as `GET .../issues/<n>/comments` gives it;
    user None for a deleted account; body "" when GitHub gives none, and agent when the body is
    an agent's (by_agent)"""

    user: Person | None
    association: str
    body: str
    agent: bool

    @classmethod
    def parse(cls, comment: Mapping[str, Any]) -> Comment:
        user, body = comment["user"], comment.get("body")
        return cls(
            None if user is None else Person.parse(user),
            str(comment["author_association"]),
            body if isinstance(body, str) else "",
            by_agent(body),
        )


@dataclass(frozen=True, slots=True)
class Filed:
    """An issue the pull request closes, or its sub-issue parent (parent None for a parent,
    whose own parent isn't read); author None for a deleted account; labels as GitHub spells
    them, compared case-blind (spec 151); agent when its body is an agent's (by_agent), so its
    filing is no person's decision"""

    number: int
    author: Person | None
    association: str
    labels: Labels
    parent: Filed | None
    agent: bool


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

Refuse = Callable[[str], ReleaseError]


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


def _filed(node: Any, parent: Filed | None, refuse: Refuse) -> Filed:
    """An issue as the `filed` fragment gives it; a body that isn't a string makes it an agent's"""
    if not isinstance(node, dict) or not isinstance(node.get("number"), int):
        raise refuse("an issue without a number")
    author = node.get("author")
    person = None
    if isinstance(author, dict) and isinstance(author.get("login"), str):
        login, bot = author["login"], author.get("__typename") == "Bot"
        person = Person(login + "[bot]" if bot and not login.endswith("[bot]") else login, bot)
    elif author is not None:
        raise refuse(f"an author {author!r} of #{node['number']}")
    labels = _page(node, "labels", refuse)
    if not all(isinstance(label, dict) and isinstance(label.get("name"), str) for label in labels):
        raise refuse(f"a label without a name on #{node['number']}")
    names = Labels.of(str(label["name"]) for label in labels)
    association = str(node.get("authorAssociation"))
    return Filed(int(node["number"]), person, association, names, parent, by_agent(node.get("body")))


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


def _with_parent(node: Any, repo: str, refuse: Refuse) -> Filed:
    """The issue, with its parent when that is of repo too"""
    parent = node.get("parent")
    return _filed(
        node, None if parent is None or _home(parent, refuse) != repo else _filed(parent, None, refuse), refuse
    )


def closes_of(found: Any, number: int) -> list[Filed]:
    """CLOSES_QUERY's answer for pull request number: the issues of its repo it closes, each
    with its parent when that is of the repo too. Anything malformed, or a list past one page,
    is refused, since a misread would credit the wrong person; a body that isn't a string is
    not refused but makes that issue an agent's (S-050-11), so the merge goes on without it"""

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for #{number}'s closing issues: {str(found)[:300]}")

    repository = _repository(found, refuse)
    repo = repository["nameWithOwner"].lower()
    closes: list[Filed] = []
    for node in _page(repository.get("pullRequest"), "closingIssuesReferences", refuse):
        if _home(node, refuse) != repo:
            continue  # an issue of another repo: its records are that repo's, not this one's
        closes.append(_with_parent(node, repo, refuse))
    return closes


def issue_of(found: Any, number: int) -> Filed | None:
    """ISSUE_QUERY's answer for number: the issue, with its parent when that is of the repo
    too; None when number is a pull request. Anything malformed is refused, as closes_of
    refuses it"""

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for #{number}: {str(found)[:300]}")

    repository = _repository(found, refuse)
    node = repository.get("issueOrPullRequest")
    kind = node.get("__typename") if isinstance(node, dict) else None
    if kind == "PullRequest":
        return None
    if kind != "Issue":
        raise refuse("no issue or pull request")
    return _with_parent(node, repository["nameWithOwner"].lower(), refuse)


class CreditReads(Protocol):
    """What the credit reads of the pull request and its repo; GhCli is one, tests pass a fake"""

    def credit_pull(self, number: int) -> Pull: ...

    def credit_reviews(self, number: int) -> list[Review]:
        """Every submitted review, oldest first, as GitHub lists them"""
        ...

    def credit_commits(self, number: int) -> list[Commit]:
        """The pull request's commits, in commit order"""
        ...

    def credit_account(self, login: str) -> Account: ...

    def credit_messages(self) -> Messages: ...

    def credit_closes(self, number: int) -> list[Filed]:
        """The issues of the pull request's repo it closes, by GitHub's closing references, in
        GitHub's order, each with its sub-issue parent when that is in the repo too"""
        ...

    def credit_issue(self, number: int) -> Filed | None:
        """The repo's issue number, with its sub-issue parent when that is in the repo too;
        None when number is a pull request (spec 051)"""
        ...

    def credit_comments(self, number: int) -> list[Comment]:
        """Every comment on the issue or pull request, oldest first"""
        ...

    def credit_labelers(self, number: int, label: str) -> list[Person | None]:
        """Who added label to the issue, one per `labeled` event, oldest first; None for a
        deleted account"""
        ...

    def credit_permission(self, login: str) -> str:
        """The person's permission on the repo: admin, write, read, or none"""
        ...


CreditReader = Callable[[Path, Path, Mapping[str, str]], CreditReads]  # checkout, gh, and env in


@dataclass(frozen=True, slots=True)
class Named:
    """A record naming a person as one who decided the change: trusted by its own rule (an
    author association, or for a label event a permission), and why, as the stderr line says"""

    person: Person
    trusted: bool
    why: str  # such as "approved the pull request"


# A source reads the records of the pull request, knowing the App's bot login (`<slug>[bot]`)
Source = Callable[[CreditReads, Pull, str], list[Named]]


def approvers(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-3: each person whose latest review is APPROVED, trusted by that review's author
    association, in the order of their reviews. As GitHub reads a review's state, a comment
    doesn't count: an approval stands until a later DISMISSED or CHANGES_REQUESTED. An approval
    whose body is an agent's names no one (S-050-12)"""
    latest: dict[str, tuple[Person, Review]] = {}
    for review in reads.credit_reviews(pull.number):
        if review.user is not None and review.state not in _NO_STATE:
            latest.pop(review.user.login.lower(), None)  # a later review moves them to its place
            latest[review.user.login.lower()] = (review.user, review)
    return [
        Named(person, review.association in TRUSTED, "approved the pull request")
        for person, review in latest.values()
        if review.state == "APPROVED" and not review.agent
    ]


def first_line(body: str) -> str:
    """A comment's first line, past any leading blank lines, as triage_state.py reads it"""
    return body.lstrip().split("\n", 1)[0].strip()


def filed(reads: CreditReads, pull: Pull) -> list[Filed]:
    """The issues the pull request closes and their parents, each once: an issue, then its
    parent, in the order of the closing references"""
    return with_parents(reads.credit_closes(pull.number))


def answers(comments: Sequence[Comment], where: str, app: str) -> list[Named]:
    """S-049-4: who answered a needs-decision question in comments, by the protocol's reply
    rules: a question is a comment whose first line is the marker, by the App (its bot login,
    app) or an OWNER, MEMBER, or COLLABORATOR other than a bot; a reply is a later comment
    without the marker by a person, trusted by its author association, and whose body is no
    agent's (S-050-12). A comment of the App's whose first line is `Decision by @<login>` or
    ``Decision by `@<login>` `` relays the answer of <login>, given in a session, read by its
    author and first line whatever agent marker it carries; another bot's comment is neither a
    question nor a relay"""
    why = f"answered the decision on {where}"
    found: list[Named] = []
    asked = False
    for comment in comments:
        if comment.user is None:
            continue
        line = first_line(comment.body)
        by_app = comment.user.login.lower() == app.lower()
        if line == MARKER:
            asked = asked or by_app or (not comment.user.bot and comment.association in TRUSTED)
        elif comment.user.bot:
            relayed = DECISION_BY.match(line) if by_app else None
            if relayed is not None:
                found.append(Named(Person(relayed["bare"] or relayed["span"], False), True, why))
        elif asked and not comment.agent:
            found.append(Named(comment.user, comment.association in TRUSTED, why))
    return found


def answerers(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-4: the answerers of needs-decision questions on the pull request, then on each
    issue it closes and that issue's parent"""
    found = answers(reads.credit_comments(pull.number), "the pull request", app)
    return found + issue_answerers(reads, filed(reads, pull), app)


def issue_answerers(reads: CreditReads, issues: Sequence[Filed], app: str) -> list[Named]:
    """S-049-4: the answerers of needs-decision questions on each issue, in order"""
    found: list[Named] = []
    for issue in issues:
        found.extend(answers(reads.credit_comments(issue.number), f"#{issue.number}", app))
    return found


def authors(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-5: the author of each issue the pull request closes and of its parent"""
    return issue_authors(filed(reads, pull))


def issue_authors(issues: Sequence[Filed]) -> list[Named]:
    """S-049-5: the author of each issue, trusted by the issue's author association, since the
    filing is the decision; an issue whose body is an agent's names no one, whoever its author
    (S-050-11)"""
    return [
        Named(issue.author, issue.association in TRUSTED, f"filed #{issue.number}")
        for issue in issues
        if issue.author is not None and not issue.agent
    ]


def accepters(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-6: the accepters of the issues the pull request closes and their parents"""
    return issue_accepters(reads, filed(reads, pull), app)


def relayed_accepter(comments: Sequence[Comment], app: str) -> Person | None:
    """S-108-10: the person the App's newest relay of an accept names, its header
    ``Decision by `@<login>` `` and its move's line starting `accept` (D-115); None without one"""
    for comment in reversed(comments):
        if comment.user is None or comment.user.login.lower() != app.lower():
            continue
        lines = [line.strip() for line in comment.body.splitlines() if line.strip()]
        relayed = DECISION_BY.match(lines[0]) if len(lines) > 1 else None
        if relayed is not None and lines[1].split()[0] == "accept":
            return Person(relayed["bare"] or relayed["span"], False)
    return None


def issue_accepters(reads: CreditReads, issues: Sequence[Filed], app: str) -> list[Named]:
    """S-049-6: for each opportunity issue labelled planned, the person whose `labeled` event
    added planned last, trusted by a write, maintain, or admin permission on the repo; when the
    App added it (spec 108, D-115), the maintainer its relay of the accept names"""
    found: list[Named] = []
    for issue in issues:
        if OPPORTUNITY not in issue.labels or PLANNED not in issue.labels:
            continue
        added = reads.credit_labelers(issue.number, PLANNED)
        person = added[-1] if added else None
        if person is not None and person.bot and person.login.lower() == app.lower():
            relayed = relayed_accepter(reads.credit_comments(issue.number), app)
            if relayed is not None:  # trusted as a hand label is, by the named person's permission
                trusted = reads.credit_permission(relayed.login) in WRITERS
                found.append(Named(relayed, trusted, f"accepted #{issue.number} ({PLANNED}, relayed)"))
            continue
        if person is not None:
            trusted = not person.bot and reads.credit_permission(person.login) in WRITERS
            found.append(Named(person, trusted, f"accepted #{issue.number} ({PLANNED})"))
    return found


# The records that name a decider, in the spec's order; each person is credited by the first
# that names them
SOURCES: tuple[Source, ...] = (approvers, answerers, authors, accepters)


def deciders(
    reads: CreditReads, pull: Pull, app: str, sources: Sequence[Source] = SOURCES, *, keep_author: bool = False
) -> list[Named]:
    """S-049-7: the trusted people the sources name, in order, each once; never a bot, the App
    (app, its bot login), or the pull request's author, whom the commit already credits. With
    keep_author (S-051-11, D-133), a merge written as a person, the author is kept: the decider
    is named whoever opened the pull request"""
    seen = {app.lower()} if keep_author else {pull.author.login.lower(), app.lower()}
    return _first_named(functools.partial(source, reads, pull, app) for source in sources)(seen)


def opened_by(pull: Pull, login: str) -> bool:
    """Whether login (such as the App's bot login) opened the pull request, so GitHub makes it
    the author of the pull request's squash merge (D-133)"""
    return pull.author.login.lower() == login.lower()


def _first_named(named_by: Iterable[Callable[[], list[Named]]]) -> Callable[[set[str]], list[Named]]:
    """The trusted people each reader names, in order, each once, never a bot or a login seen
    (lowercase); each reader runs only once those before it have"""

    def keep(seen: set[str]) -> list[Named]:
        found: list[Named] = []
        for read in named_by:
            for named in read():
                key = named.person.login.lower()
                if named.trusted and not named.person.bot and key not in seen:
                    seen.add(key)
                    found.append(named)
        return found

    return keep


def issue_deciders(reads: CreditReads, issues: Sequence[Filed], app: str) -> list[Named]:
    """Spec 051: the deciders of issues alone, by spec 049's sources 2 to 4 in its order (their
    needs-decision answerers, their authors, the accepters of the planned opportunities among
    them), each once, never a bot or the App (app, its bot login)"""
    return _first_named(
        (
            lambda: issue_answerers(reads, issues, app),
            lambda: issue_authors(issues),
            lambda: issue_accepters(reads, issues, app),
        )
    )({app.lower()})


def with_parents(issues: Iterable[Filed]) -> list[Filed]:
    """Each issue, then its parent, each once, in order"""
    found: dict[int, Filed] = {}
    for issue in issues:
        for one in (issue, issue.parent):
            if one is not None and one.number not in found:
                found[one.number] = one
    return list(found.values())


# GitHub's closing keywords starting a line (after a list bullet), before an issue of the repo
# by #n, owner/name#n, or its URL: triage_state.py's keyword_closes rule (#368, #416)
_CLOSING = re.compile(
    r"^\s*(?:[-*]\s*)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+"
    r"(?:#|(?P<repo>[A-Za-z0-9-]+/[A-Za-z0-9._-]+)#|https://github\.com/(?P<url>[A-Za-z0-9-]+/[A-Za-z0-9._-]+)/issues/)"
    r"(?P<number>[1-9][0-9]*)\b",
    re.IGNORECASE,
)
_CODE_SPAN = re.compile(r"`+[^`]*`+")
_FENCE = re.compile(r"^[ \t]*(?:```|~~~)")


def closed_by(body: str, repo: str) -> list[int]:
    """The numbers of repo's issues a pull request's body closes with GitHub's keywords
    (`Fixes #9`, `closes owner/name#9`, `Resolves <issue URL>`), each once, in order, by the
    rule triage links a pull request to an issue by: a keyword starting a line, after an
    optional list bullet, outside a code fence; one quoted mid-line or in backticks names
    nothing (#416). An issue of another repo is left out, since its records are that repo's"""
    found: list[int] = []
    fenced = False
    for line in body.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        match = None if fenced else _CLOSING.match(_CODE_SPAN.sub("", line))
        if match is None:
            continue
        named = match["repo"] or match["url"]
        number = int(match["number"])
        if (named is None or named.lower() == repo.lower()) and number not in found:
            found.append(number)
    return found


def default_body(setting: Message, pull: Pull, commits: Sequence[Commit], squash: bool) -> str:
    """S-049-8: the body GitHub writes for the setting, with the co-author trailers a squash
    gets by default: one per distinct author of the commits other than the pull request's"""
    text = ""
    if setting is Message.PR_BODY:
        text = pull.body.strip()
    elif setting is Message.COMMIT_MESSAGES and len(commits) == 1:
        text = commits[0].message.partition("\n")[2].strip()
    elif setting is Message.COMMIT_MESSAGES:
        text = "\n\n".join(f"* {c.message.strip()}" for c in commits)
    if not squash:
        return text
    named = trailer_emails(text)
    others: list[str] = []
    for commit in commits:
        if commit.login is not None and commit.login.lower() == pull.author.login.lower():
            continue
        if commit.email.lower() not in named:
            named.add(commit.email.lower())
            others.append(f"Co-authored-by: {commit.name} <{commit.email}>")
    return with_trailers(text, others)


def trailer_emails(text: str) -> set[str]:
    """The emails text's Co-authored-by trailers name, lowercased"""
    return {email.lower() for email in _TRAILER_EMAIL.findall(text)}


def with_trailers(text: str, trailers: Sequence[str]) -> str:
    """text with trailers after it: in its last paragraph when that holds trailers already, as
    git reads only the last one, else in a paragraph of their own"""
    text = text.rstrip()
    if not trailers:
        return text
    if not text:
        return "\n".join(trailers)
    last = text.rpartition("\n\n")[2]
    joint = "\n" if all(_TRAILER_LINE.fullmatch(line) for line in last.splitlines()) else "\n\n"
    return text + joint + "\n".join(trailers)


def credited_body(base: str, accounts: Sequence[Account]) -> str | None:
    """base with one trailer per account its trailers don't already name by email, compared
    without case; None when every account is named already, so nothing changes"""
    named = trailer_emails(base)
    new = [a.trailer for a in accounts if a.email.lower() not in named]
    return None if not new else with_trailers(base, new)


# -- spec 119: a merge's origin ------------------------------------------------------------------

SESSION_KEY = "Shipmill-Session"
ORIGIN_KEY = "Shipmill-Origin"
NO_SESSION = "none"
ORIGIN_METHODS = frozenset({"squash", "merge"})  # the methods whose merge gets a body (S-119-7)
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class Origin(StrEnum):
    """Who made a change (spec 119); UNKNOWN only for a merge whose pull request names none"""

    GATE = "gate"
    STEERED = "steered"
    HAND = "hand"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Provenance:
    """A change's origin and the session that made it, a lowercase UUID or `none`"""

    session: str
    origin: Origin

    @property
    def trailers(self) -> list[str]:
        return [f"{SESSION_KEY}: {self.session}", f"{ORIGIN_KEY}: {self.origin}"]


def _value(line: str, key: str) -> str | None:
    """The value of line when it is key's (`Key: value`, its key read without case), else None"""
    name, colon, value = line.strip().partition(":")
    return value.strip() if colon and name.lower() == key.lower() else None


def carried_origin(body: str) -> Provenance | None:
    """The pair a pull request's body carries, each on a line of its own and each once, well
    formed (S-119-1's form: an origin of gate, steered, or hand; a session a lowercase UUID or
    none; steered with a UUID, hand with none); None when it carries no such pair"""
    lines = body.splitlines()
    sessions = [v for v in (_value(line, SESSION_KEY) for line in lines) if v is not None]
    origins = [v for v in (_value(line, ORIGIN_KEY) for line in lines) if v is not None]
    if len(sessions) != 1 or len(origins) != 1:
        return None
    session, origin = sessions[0], origins[0]
    if origin not in {Origin.GATE, Origin.STEERED, Origin.HAND}:
        return None
    if session != NO_SESSION and not SESSION_ID.fullmatch(session):
        return None
    if (origin == Origin.STEERED and session == NO_SESSION) or (origin == Origin.HAND and session != NO_SESSION):
        return None
    return Provenance(session, Origin(origin))


def merge_origin(pull: Pull) -> tuple[Provenance, str | None]:
    """S-119-8: the origin a merge of pull writes, and the stderr line saying it reads as
    unknown (None otherwise): the pair its body carries; with none, `hand` for a GitHub User
    whose login doesn't end in [bot] and whose body has no agent marker as a line of its own,
    else `unknown`. Never a refusal"""
    found = carried_origin(pull.body)
    if found is not None:
        return found, None
    if pull.author_type == "User" and not pull.author.login.endswith("[bot]") and not carries(pull.body):
        return Provenance(NO_SESSION, Origin.HAND), None
    return Provenance(NO_SESSION, Origin.UNKNOWN), f"origin: #{pull.number} names none; written as unknown"


def without_origin(text: str) -> str:
    """text with every Shipmill-Session and Shipmill-Origin line removed from its last
    paragraph, the one git reads trailers from; the paragraphs above it are kept as they are. A
    last paragraph of origin lines only goes whole, and the one above it, last now, is read the
    same way, so no origin line is left where the trailers will be written"""
    text = text.rstrip()
    head, gap, last = text.rpartition("\n\n")
    kept = [
        line for line in last.splitlines() if _value(line, SESSION_KEY) is None and _value(line, ORIGIN_KEY) is None
    ]
    if kept:
        return head + gap + "\n".join(kept)
    return without_origin(head) if head.strip() else ""


def with_origin(text: str, provenance: Provenance) -> str:
    """S-119-7: text with its last paragraph's origin lines removed and provenance's two lines
    added to its trailer block, after any trailer there (a credit's Co-authored-by)"""
    return with_trailers(without_origin(text), provenance.trailers)
