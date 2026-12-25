"""Spec 049: credit the decider. With [agents] credit = "decider", a merge through `shipmill
gh pr merge` names in a Co-authored-by trailer each trusted person a record shows decided
the change, so the merge of the App's pull request shows on their profile.

The records are read by sources, in the spec's order; a source names people, and `deciders`
keeps the trusted ones, once each, never a bot, the App, or the pull request's author. The
body the merge would have had is rebuilt as GitHub writes it, and the trailers go after it.
`forge.credit_reads` reads the records from GitHub.
"""

import functools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain import author
from shipmill.domain.grammar import CO_AUTHOR_EMAIL, WRITTEN_TRAILER
from shipmill.domain.items.closing import body_closes
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import OPPORTUNITY, PLANNED
from shipmill.domain.marks.agent_marker import carries
from shipmill.domain.marks.question_family import REPO, is_question, relay

NO_STATE = frozenset({"COMMENTED", "PENDING"})  # reviews that leave a person's state as it was


def by_agent(body: object) -> bool:
    """D-62: a record is an agent's when its body carries the agent marker (spec 050, as
    agent_marker.carries reads it), and when its body isn't a string in GitHub's answer, since
    a record whose origin can't be read counts as an agent's: a failure is a missed decision,
    never an invented one"""
    return not isinstance(body, str) or carries(body)


@dataclass(frozen=True, slots=True)
class Actor:
    """An account as a record names it; bot is GitHub's type Bot, which an App's account has"""

    login: str
    bot: bool


@dataclass(frozen=True, slots=True)
class Pull:
    """The pull request a merge names, as `GET /repos/<owner>/<repo>/pulls/<n>` gives it;
    author_type is GitHub's type of its author's account (User, Bot, Organization, ...)"""

    number: int
    author: Actor
    title: str
    body: str
    author_type: str


@dataclass(frozen=True, slots=True)
class Review:
    """A submitted review; user None for a deleted account; agent when its body is an agent's
    (by_agent)"""

    user: Actor | None
    state: str  # APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED
    association: str
    agent: bool


@dataclass(frozen=True, slots=True)
class PullCommit:
    """A commit of the pull request: its message, and its author as the commit gives them,
    with the GitHub account linked to them (None when none is)"""

    message: str
    name: str
    email: str
    login: str | None


@dataclass(frozen=True, slots=True)
class Account:
    """An account as `GET /users/<login>` gives it; name None when the profile has none"""

    id: int
    login: str
    name: str | None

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


@dataclass(frozen=True, slots=True)
class ThreadComment:
    """A comment on an issue or a pull request, as `GET .../issues/<n>/comments` gives it;
    user None for a deleted account; body "" when GitHub gives none, and agent when the body is
    an agent's (by_agent)"""

    user: Actor | None
    association: str
    body: str
    agent: bool


@dataclass(frozen=True, slots=True)
class FiledIssue:
    """An issue the pull request closes, or its sub-issue parent (parent None for a parent,
    whose own parent isn't read); author None for a deleted account; labels as GitHub spells
    them, compared case-blind (spec 151); agent when its body is an agent's (by_agent), so its
    filing is no person's decision"""

    number: int
    author: Actor | None
    association: str
    labels: Labels
    parent: FiledIssue | None
    agent: bool


class CreditReads(Protocol):
    """What the credit reads of the pull request and its repo; `forge.credit_reads` has GitHub's, tests pass a fake"""

    def credit_pull(self, number: int) -> Pull: ...

    def credit_reviews(self, number: int) -> list[Review]:
        """Every submitted review, oldest first, as GitHub lists them"""
        ...

    def credit_commits(self, number: int) -> list[PullCommit]:
        """The pull request's commits, in commit order"""
        ...

    def credit_account(self, login: str) -> Account: ...

    def credit_messages(self) -> Messages: ...

    def credit_closes(self, number: int) -> list[FiledIssue]:
        """The issues of the pull request's repo it closes, by GitHub's closing references, in
        GitHub's order, each with its sub-issue parent when that is in the repo too"""
        ...

    def credit_issue(self, number: int) -> FiledIssue | None:
        """The repo's issue number, with its sub-issue parent when that is in the repo too;
        None when number is a pull request (spec 051)"""
        ...

    def credit_comments(self, number: int) -> list[ThreadComment]:
        """Every comment on the issue or pull request, oldest first"""
        ...

    def credit_labelers(self, number: int, label: str) -> list[Actor | None]:
        """Who added label to the issue, one per `labeled` event, oldest first; None for a
        deleted account"""
        ...

    def credit_permission(self, login: str) -> str:
        """The person's permission on the repo: admin, write, read, or none"""
        ...


@dataclass(frozen=True, slots=True)
class Named:
    """A record naming a person as one who decided the change: trusted by its own rule (an
    author association, or for a label event a permission), and why, as the stderr line says"""

    person: Actor
    trusted: bool
    why: str  # such as "approved the pull request"


# A source reads the records of the pull request, knowing the App's bot login (`<slug>[bot]`)
Source = Callable[[CreditReads, Pull, str], list[Named]]


def approvers(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-3: each person whose latest review is APPROVED, trusted by that review's author
    association, in the order of their reviews. As GitHub reads a review's state, a comment
    doesn't count: an approval stands until a later DISMISSED or CHANGES_REQUESTED. An approval
    whose body is an agent's names no one (S-050-12)"""
    latest: dict[str, tuple[Actor, Review]] = {}
    for review in reads.credit_reviews(pull.number):
        if review.user is not None and review.state not in NO_STATE:
            latest.pop(review.user.login.lower(), None)  # a later review moves them to its place
            latest[review.user.login.lower()] = (review.user, review)
    return [
        Named(person, author.trusted(review.association, person.login, person.bot), "approved the pull request")
        for person, review in latest.values()
        if review.state == "APPROVED" and not review.agent
    ]


def filed(reads: CreditReads, pull: Pull) -> list[FiledIssue]:
    """The issues the pull request closes and their parents, each once: an issue, then its
    parent, in the order of the closing references"""
    return with_parents(reads.credit_closes(pull.number))


def answers(comments: Sequence[ThreadComment], where: str, app: str) -> list[Named]:
    """S-049-4: who answered a needs-decision question in comments, by the protocol's reply
    rules: a question is a comment carrying the needs-decision marker (question_family), by the App (its bot login,
    app) or an OWNER, MEMBER, or COLLABORATOR other than a bot; a reply is a later comment
    without the marker by a person, trusted by its author association, and whose body is no
    agent's (S-050-12). A comment of the App's that opens with a relay marker relays the answer
    of its by=, given in a session, read by its author and marker (spec 160 section 2); another
    bot's comment is neither a question nor a relay"""
    why = f"answered the decision on {where}"
    found: list[Named] = []
    asked = False
    for comment in comments:
        if comment.user is None:
            continue
        by_app = comment.user.login.lower() == app.lower()
        if is_question(comment.body):
            asked = (
                asked or by_app or (not comment.user.bot and author.trusted(comment.association, comment.user.login))
            )
        elif comment.user.bot:
            relayed = relay(comment.body, REPO) if by_app else None  # a question's relay names no item
            if relayed is not None:
                found.append(Named(Actor(relayed.by, False), True, why))
        elif asked and not comment.agent:
            trusted = author.trusted(comment.association, comment.user.login, comment.user.bot)
            found.append(Named(comment.user, trusted, why))
    return found


def answerers(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-4: the answerers of needs-decision questions on the pull request, then on each
    issue it closes and that issue's parent"""
    found = answers(reads.credit_comments(pull.number), "the pull request", app)
    return found + issue_answerers(reads, filed(reads, pull), app)


def issue_answerers(reads: CreditReads, issues: Sequence[FiledIssue], app: str) -> list[Named]:
    """S-049-4: the answerers of needs-decision questions on each issue, in order"""
    found: list[Named] = []
    for issue in issues:
        found.extend(answers(reads.credit_comments(issue.number), f"#{issue.number}", app))
    return found


def authors(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-5: the author of each issue the pull request closes and of its parent"""
    return issue_authors(filed(reads, pull))


def issue_authors(issues: Sequence[FiledIssue]) -> list[Named]:
    """S-049-5: the author of each issue, trusted by the issue's author association, since the
    filing is the decision; an issue whose body is an agent's names no one, whoever its author
    (S-050-11)"""
    return [
        Named(
            issue.author,
            author.trusted(issue.association, issue.author.login, issue.author.bot),
            f"filed #{issue.number}",
        )
        for issue in issues
        if issue.author is not None and not issue.agent
    ]


def accepters(reads: CreditReads, pull: Pull, app: str) -> list[Named]:
    """S-049-6: the accepters of the issues the pull request closes and their parents"""
    return issue_accepters(reads, filed(reads, pull), app)


def relayed_accepter(comments: Sequence[ThreadComment], app: str) -> Actor | None:
    """S-108-10: the person the App's newest relay of an accept names, its relay marker's by= with
    answer=accept (D-115, spec 160 section 2); None without one"""
    for comment in reversed(comments):
        if comment.user is None or comment.user.login.lower() != app.lower():
            continue
        relayed = relay(comment.body, REPO)  # read for by= and answer= alone, so the family's repo reads it
        if relayed is not None and relayed.answer == "accept":
            return Actor(relayed.by, False)
    return None


def issue_accepters(reads: CreditReads, issues: Sequence[FiledIssue], app: str) -> list[Named]:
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
                trusted = reads.credit_permission(relayed.login) in author.WRITE
                found.append(Named(relayed, trusted, f"accepted #{issue.number} ({PLANNED}, relayed)"))
            continue
        if person is not None:
            trusted = not person.bot and reads.credit_permission(person.login) in author.WRITE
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
    return _first_named((functools.partial(source, reads, pull, app) for source in sources), seen)


def opened_by(pull: Pull, login: str) -> bool:
    """Whether login (such as the App's bot login) opened the pull request, so GitHub makes it
    the author of the pull request's squash merge (D-133)"""
    return pull.author.login.lower() == login.lower()


def _first_named(named_by: Iterable[Callable[[], list[Named]]], seen: set[str]) -> list[Named]:
    """The trusted people each reader names, in order, each once, never a bot or a login seen
    (lowercase); each reader runs only once those before it have"""
    found: list[Named] = []
    for read in named_by:
        for named in read():
            key = named.person.login.lower()
            if named.trusted and not named.person.bot and key not in seen:
                seen.add(key)
                found.append(named)
    return found


def issue_deciders(reads: CreditReads, issues: Sequence[FiledIssue], app: str) -> list[Named]:
    """Spec 051: the deciders of issues alone, by spec 049's sources 2 to 4 in its order (their
    needs-decision answerers, their authors, the accepters of the planned opportunities among
    them), each once, never a bot or the App (app, its bot login)"""
    return _first_named(
        (
            lambda: issue_answerers(reads, issues, app),
            lambda: issue_authors(issues),
            lambda: issue_accepters(reads, issues, app),
        ),
        {app.lower()},
    )


def with_parents(issues: Iterable[FiledIssue]) -> list[FiledIssue]:
    """Each issue, then its parent, each once, in order"""
    found: dict[int, FiledIssue] = {}
    for issue in issues:
        for one in (issue, issue.parent):
            if one is not None and one.number not in found:
                found[one.number] = one
    return list(found.values())


def closed_by(body: str, repo: str) -> list[int]:
    """The numbers of repo's issues a pull request's body closes once sent, by `body_closes`, each
    once, in order. An issue of another repo is left out, since its records are that repo's"""
    return [ref.number for ref in body_closes(body, repo) if ref.repo.lower() == repo.lower()]


def default_body(setting: Message, pull: Pull, commits: Sequence[PullCommit], squash: bool) -> str:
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
    return {email.lower() for email in CO_AUTHOR_EMAIL.findall(text)}


def with_trailers(text: str, trailers: Sequence[str]) -> str:
    """text with trailers after it: in its last paragraph when that holds trailers already, as
    git reads only the last one, else in a paragraph of their own"""
    text = text.rstrip()
    if not trailers:
        return text
    if not text:
        return "\n".join(trailers)
    last = text.rpartition("\n\n")[2]
    joint = "\n" if all(WRITTEN_TRAILER.fullmatch(line) for line in last.splitlines()) else "\n\n"
    return text + joint + "\n".join(trailers)


def credited_body(base: str, accounts: Sequence[Account]) -> str | None:
    """base with one trailer per account its trailers don't already name by email, compared
    without case; None when every account is named already, so nothing changes"""
    named = trailer_emails(base)
    new = [a.trailer for a in accounts if a.email.lower() not in named]
    return None if not new else with_trailers(base, new)
