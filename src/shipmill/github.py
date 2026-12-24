"""What the bot asks of GitHub, behind a protocol so tests pass their own"""

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from shipmill import gh_call
from shipmill.agent_marker import BODY_LIMIT as AGENT_BODY_LIMIT
from shipmill.agent_marker import ROOM as MARKER_ROOM
from shipmill.agent_marker import marked
from shipmill.credit import (
    CLOSES_QUERY,
    ISSUE_QUERY,
    Account,
    Comment,
    Commit,
    Filed,
    Messages,
    Person,
    Pull,
    Review,
    closes_of,
    issue_of,
)
from shipmill.domain.items import item_text
from shipmill.errors import ReleaseError
from shipmill.label_registry import (
    EXPEDITE,
    FIXED_DATE,
    OPPORTUNITY,
    PLANNED,
    PROPOSAL,
    REGISTRY,
    UPGRADE,
    UPGRADE_LATER,
)
from shipmill.label_registry import description as label_description
from shipmill.label_waits import QUERY as LABEL_WAITS_QUERY
from shipmill.label_waits import LabelWaits
from shipmill.label_waits import complete as complete_label_waits
from shipmill.label_waits import parse as parse_label_waits
from shipmill.model import (
    Association,
    Author,
    Change,
    Closed,
    Commented,
    CommentEdited,
    Created,
    ItemClosed,
    ItemRef,
    Kind,
    Labelled,
    LabelName,
    Labels,
)

# The labels' names are the registry's (spec 128)
PROPOSAL_LABEL = PROPOSAL  # on every issue proposing a release or a deploy
UPGRADE_LABEL = UPGRADE  # on every issue proposing a config upgrade (spec 014)
# on an upgrade issue whose maintainer answered "not now": asked again only once a newer
# shipmill release changes the upgrade (S-014-14)
UPGRADE_LATER_LABEL = UPGRADE_LATER
OPPORTUNITY_LABEL = OPPORTUNITY
PLANNED_LABEL = PLANNED  # an accepted opportunity carries both (D-10)
EXPEDITE_LABEL = EXPEDITE
FIXED_DATE_LABEL = FIXED_DATE
OPEN_LIMIT = 100  # open issues read per label: proposals are one per lane and per environment
PULL_LIMIT = 1000  # open pull requests read at once; gh's own default is 30
MERGED_PER_BRANCH = 20  # merged pull requests read per head branch name, the newest
HISTORY_LIMIT = 100  # a merged pull request's commits, and its force-pushes, read: the last ones
# head branch names read per GraphQL query by merged_pull_requests: each costs GitHub up to
# 20 + 20 * 2 * 100 = 4,020 nodes of the 500,000 a query may ask for, so 126 local branches
# in one query were refused; the closed unmerged ones of the name add 20 more (#2062)
BRANCHES_PER_QUERY = 50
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
# apart, since GitHub refuses a query that defines a fragment it doesn't use: a batch of pull
# request numbers alone has no connection to spread `merged` on
_MERGED_FRAGMENT = "fragment merged on PullRequestConnection { nodes { ...pull } } "
# a pull request closed unmerged proves no commit landed, so only where it was found is read (#2062)
_UNMERGED_FRAGMENT = "fragment unmerged on PullRequestConnection { nodes { number headRefName baseRefName } } "
_PULL_FRAGMENT = (
    "fragment pull on PullRequest { number merged state headRefName baseRefName headRefOid "
    f"commits(last: {HISTORY_LIMIT}) {{ nodes {{ commit {{ oid }} }} }} "
    f"timelineItems(itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT], last: {HISTORY_LIMIT}) "
    "{ nodes { ... on HeadRefForcePushedEvent { beforeCommit { oid } afterCommit { oid } } } } }"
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
    f'open: issues(labels: ["{EXPEDITE_LABEL}"], states: OPEN, first: {EXPEDITE_READ}) '
    "{ pageInfo { hasNextPage } nodes { ...outcome } } "
    f'closed: issues(labels: ["{EXPEDITE_LABEL}"], states: CLOSED, first: {EXPEDITE_READ}, '
    "filterBy: {since: $since}) { pageInfo { hasNextPage } nodes { ...outcome } } } } "
    "fragment closing on Issue { number state repository { nameWithOwner } "
    "closes: timelineItems(itemTypes: [CLOSED_EVENT], last: 1) { nodes { ... on ClosedEvent { createdAt "
    "closer { __typename ... on PullRequest { merged mergeCommit { oid } } } } } } } "
    f"fragment outcome on Issue {{ ...closing labels(first: {LABELS_READ}) {{ totalCount nodes {{ name }} }} "
    f"labelled: timelineItems(itemTypes: [LABELED_EVENT], last: {LABEL_EVENTS_READ}) "
    "{ nodes { ... on LabeledEvent { label { name } actor { __typename login } } } } "
    f"subIssues(first: {SUB_ISSUES_READ}) {{ totalCount nodes {{ ...closing }} }} }}"
)
# GitHub's limits, in characters: an issue's body or a comment, and a release's notes (#499)
BODY_LIMIT = AGENT_BODY_LIMIT
NOTES_LIMIT = 125_000
CUT_MARK = "<!-- shipmill:cut -->"  # opens the line ending a text cut to fit
# the statuses of a run not finished yet, each listed with its own query: GitHub filters runs
# by one status at a time
ACTIVE_STATUSES = ("queued", "in_progress", "waiting", "pending", "requested")


class Forbidden(ReleaseError):
    """GitHub refused the call for the token's permissions (HTTP 403, not a rate limit)"""


class Missing(ReleaseError):
    """GitHub has no such record, or no longer has it (HTTP 404 or 410)"""


@dataclass(frozen=True, slots=True)
class FileChange:
    """A file a pull request changes, as GitHub's pull request files list it: its unified diff
    hunks in patch, None when GitHub gives none (a binary file, a diff too large), and its
    added plus deleted lines, None when GitHub's entry gives no count (spec 083)"""

    path: str
    status: str  # added, removed, modified, renamed, copied, changed
    patch: str | None = None
    previous: str | None = None  # a renamed file's old path
    lines: int | None = None

    @property
    def paths(self) -> tuple[str, ...]:
        """The paths the change touches: a rename touches its old path too"""
        return (self.path,) if self.previous is None else (self.path, self.previous)


def _count(*parts: object) -> int | None:
    """The sum of counts GitHub gives, None when one isn't a count from 0, so a change whose
    size can't be read never passes for a small one (spec 083)"""
    if not all(isinstance(p, int) and not isinstance(p, bool) and p >= 0 for p in parts):
        return None
    return sum(p for p in parts if isinstance(p, int))


@dataclass(frozen=True, slots=True)
class PullChange:
    """A pull request's change: the commit it branched from on its base (the merge base, the
    side its diff is against), its head commit, its files, its labels' names as GitHub
    spells them (S-030-23), its body, its base repo's owner/name (spec 063), and the number of
    files GitHub says it changes, None when its answer gives none (spec 083: the files list
    stops at 3000, so fewer listed than changed is a change that can't be measured)"""

    number: int
    base: str
    head: str
    files: tuple[FileChange, ...]
    labels: tuple[str, ...] = ()
    body: str = ""
    repo: str | None = None
    changed: int | None = None


@dataclass(frozen=True, slots=True)
class RunAttempt:
    """A workflow run as of one attempt: the workflow file it ran (its `path`) and the commit it
    ran at (spec 063)"""

    run: int
    attempt: int
    path: str
    head_sha: str


@dataclass(frozen=True, slots=True)
class RunJob:
    """A job of a run's attempt, by the name GitHub shows, with its status and conclusion"""

    name: str
    status: str
    conclusion: str | None

    @property
    def succeeded(self) -> bool:
        return self.status == "completed" and self.conclusion == "success"


@dataclass(frozen=True, slots=True)
class SpecIssue:
    """An issue a spec pull request's `Spec for #N` line names, as classify reads it (spec 067).
    A field GitHub gave no readable value for is None, and counts as not accepted: an issue with
    no labels read is no accepted opportunity, one with no author or body read no maintainer's
    (D-62). A GitHub body of null is an empty body, which reads"""

    number: int
    state: str | None  # open or closed, as GitHub's REST API spells it
    labels: Labels | None
    login: str | None  # the author's; None for a deleted account
    bot: bool | None  # whether the author is a Bot account, such as an App
    association: str | None  # the author's: OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...
    body: str | None
    kind: Kind = Kind.ISSUE  # S-153-2: pull when the number is a pull request's, not an issue's


def spec_issue_of(found: Any, number: int) -> SpecIssue:
    """The issue as `gh api repos/{owner}/{repo}/issues/N` prints it; output that is no JSON
    object stops it, a field that doesn't read is None"""
    if not isinstance(found, dict):
        raise ReleaseError(f"gh api of issue #{number} printed {str(found)[:300]}, not an issue")
    state = found.get("state")
    raw = found.get("labels")
    labels = (
        Labels.of(str(x["name"]) for x in raw)
        if isinstance(raw, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in raw)
        else None
    )
    user = found.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    kind = user.get("type") if isinstance(user, dict) else None
    association = found.get("author_association")
    body = "" if "body" in found and found["body"] is None else found.get("body")
    return SpecIssue(
        number,
        state if isinstance(state, str) else None,
        labels,
        login if isinstance(login, str) else None,
        kind == "Bot" if isinstance(kind, str) else None,
        association if isinstance(association, str) else None,
        body if isinstance(body, str) else None,
        Kind.PULL if "pull_request" in found else Kind.ISSUE,
    )


@dataclass(frozen=True, slots=True)
class IssueParent:
    """An issue's parent, as GitHub's sub-issues read it (spec 122): its number, its repository
    as owner/name, its state (open or closed) and labels. A field GitHub gave no readable value
    for is None, and counts as not accepted"""

    number: int
    repo: str | None
    state: str | None
    labels: Labels | None


# The issue's parent through GraphQL's sub-issues field (as intake_state.py's existing_parents reads it)
PARENT_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
    "issue(number: $number) { parent { number state repository { nameWithOwner } "
    "labels(first: 100) { pageInfo { hasNextPage } nodes { name } } } } } }"
)


def issue_parent_of(found: Any, number: int) -> IssueParent | None:
    """The parent PARENT_QUERY's answer names for issue #number; None with none. An answer that
    names no issue, or a parent with no number, stops it; any other field that doesn't read is None"""
    data = found.get("data") if isinstance(found, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    issue = repository.get("issue") if isinstance(repository, dict) else None
    if not isinstance(issue, dict):
        raise ReleaseError(f"gh api graphql of issue #{number}'s parent printed {str(found)[:300]}, no issue")
    parent = issue.get("parent")
    if parent is None:
        return None
    if not isinstance(parent, dict) or not isinstance(parent.get("number"), int):
        raise ReleaseError(f"gh api graphql gave issue #{number} a parent with no number: {str(parent)[:300]}")
    repo = parent.get("repository")
    name = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    state = parent.get("state")
    raw = parent.get("labels")
    nodes = raw.get("nodes") if isinstance(raw, dict) else None
    more = raw.get("pageInfo", {}).get("hasNextPage") if isinstance(raw, dict) else None
    labels = (
        Labels.of(str(x["name"]) for x in nodes)
        if more is False
        and isinstance(nodes, list)
        and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in nodes)
        else None
    )
    return IssueParent(
        int(parent["number"]),
        name if isinstance(name, str) else None,
        state.lower() if isinstance(state, str) else None,  # GraphQL's OPEN, as REST's open
        labels,
    )


GH_PLACEHOLDERS = ("{owner}", "{repo}")  # gh api fills these in from the checkout's repository
# Runs one GraphQL query with its variables, as intake_state.py's Runner: the parsed answer
GraphqlRunner = Callable[[str, dict[str, Any]], dict[str, Any]]


def plan_query(comments: str) -> str:
    """One plan issue with the fields intake_state.py's PLAN_ISSUES reads of each, comments its COMMENTS"""
    return (
        "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
        "issue(number: $number) { number title url state stateReason closedAt createdAt lastEditedAt body "
        "author { __typename login } authorAssociation labels(first: 100) { pageInfo { hasNextPage } nodes { name } } "
        f"{comments} }} }} }}"
    )


def read_plan_state(
    run: GraphqlRunner, repo: str, number: int, maintainers: frozenset[str] = frozenset()
) -> str | None:
    """The state product-intake's intake_state.py reads goal-plan issue repo#number in (spec 122):
    its plan_state rule, the plan's filing read by its gh_filing; None for an issue that is no
    plan, or a plan closed that reads no row. Read alone, not beside the repo's other plans: the
    plan's own opener, when a Bot, is the login whose revisions and filed items count (no
    --bot-login is known here), a relay counts when it names one of maintainers (the base's
    [agents.roles] maintainer, as the gate passes --role), the plan pair's goal isn't checked
    against the direction, a hold reads held, and an older plan a newer one of its goal replaces
    reads as itself. A read intake_state.py stops on stops it"""
    from shipmill.answer import MARKER, _intake  # answer's imports reach back to this module

    intake = _intake()
    owner, _, name = repo.partition("/")
    try:
        data = intake.repository(run, plan_query(intake.COMMENTS), {"owner": owner, "name": name, "number": number})
        issue = data.get("issue")
        if issue is None:
            raise Missing(f"no issue {repo}#{number}, which an issue names as its parent")
        author = issue.get("author") or {}
        bot = item_text.login(author) if author.get("__typename") == "Bot" else None
        if not intake.is_plan(issue, bot):
            return None
        intake.complete_plan_comments(run, owner, name, issue)
        row = intake.plan_state(
            issue,
            marker=MARKER,
            bot_login=bot,
            filing=intake.gh_filing(repo, bot, run),
            maintainers=maintainers,
            holds=intake.unmet,
        )
    except SystemExit as exc:  # intake_state.py's fail(), its message already on stderr
        raise ReleaseError(f"intake_state.py couldn't read plan {repo}#{number}'s state") from exc
    return None if row is None else str(row.state)


@dataclass(frozen=True, slots=True)
class MergeMethods:
    """Which merge methods the repo's settings allow, as `GET /repos/<owner>/<repo>` gives them
    (Settings > General > Pull Requests): allow_squash_merge and allow_merge_commit"""

    squash: bool
    merge: bool

    @classmethod
    def parse(cls, found: Any) -> MergeMethods:
        """A field GitHub gave no boolean for stops it: the method's setting can't be told"""
        if not isinstance(found, dict):
            raise ReleaseError(f"gh api of the repo printed {str(found)[:300]}, not a repo")

        def allowed(key: str) -> bool:
            value = found.get(key)
            if not isinstance(value, bool):
                raise ReleaseError(
                    f"GitHub gave the repo's {key} as {value!r}, not true or false, so the merge methods it allows "
                    "can't be told (spec 072)"
                )
            return value

        return cls(allowed("allow_squash_merge"), allowed("allow_merge_commit"))


@dataclass(frozen=True, slots=True)
class Milestone:
    open_issues: int
    closed_issues: int


@dataclass(frozen=True, slots=True)
class OpenMilestone:
    """An open milestone: GitHub's number for it, which a rename names, its title, and how
    many of its issues are open"""

    number: int
    title: str
    open_issues: int


@dataclass(frozen=True, slots=True)
class OpenIssue:
    """An open issue of a milestone: its number, title, and labels (spec 068)"""

    number: int
    title: str
    labels: Labels


@dataclass(frozen=True, slots=True)
class MilestoneIssues:
    """The issues of a milestone, open and closed, with the repository they belong to, and
    the open ones with their titles and labels"""

    repo: str  # owner/name, as GitHub spells it
    issues: tuple[tuple[int, str], ...]  # (number, body)
    open: tuple[OpenIssue, ...] = ()  # by number


class CloseReason(StrEnum):
    """A closed issue's stateReason, as GitHub's GraphQL API names it"""

    COMPLETED = "COMPLETED"
    NOT_PLANNED = "NOT_PLANNED"
    DUPLICATE = "DUPLICATE"


@dataclass(frozen=True, slots=True)
class IssueComment:
    author: str  # the login; a Bot's without "[bot]", as GraphQL spells it
    bot: bool
    association: str  # OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...
    created_at: dt.datetime
    body: str
    # spec 160 section 3: its databaseId and lastEditedAt, which bind a reading to it; None where
    # the read gave none (never edited, for the latter)
    id: int | None = None
    edited: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class IssueClose:
    """How an issue closed: its reason, when it last closed, the commits known to close it
    (the merge commit of each merged pull request that closes it, and the commit that closed
    it), and its newest comments; reason and closed_at are None while it is open"""

    number: int
    reason: CloseReason | None
    closed_at: dt.datetime | None
    fixes: tuple[str, ...]  # full commit SHAs
    comments: tuple[IssueComment, ...]  # the newest COMMENTS_READ, oldest first

    @property
    def open(self) -> bool:
        return self.reason is None


@dataclass(frozen=True, slots=True)
class ShippedIssue:
    """An issue a merged pull request closes by GitHub's closing references, with its newest
    comments, oldest first, and its labels; repo is None for one of this repository (spec 059)"""

    number: int
    repo: str | None
    comments: tuple[IssueComment, ...]
    labels: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"{self.repo or ''}#{self.number}"


@dataclass(frozen=True, slots=True)
class ShippedPull:
    """A merged pull request a release may ship: the commit it landed as, when it merged, its
    newest comments, oldest first, and the issues it closes (spec 059)"""

    number: int
    merge: str  # the merge commit's full SHA
    merged_at: dt.datetime
    comments: tuple[IssueComment, ...]
    closes: tuple[ShippedIssue, ...]
    labels: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"#{self.number}"


@dataclass(frozen=True, slots=True)
class Closing:
    """An issue of an expedite outcome as it closed: its number, whether it is in this
    repository, when it last closed, and the merge commit of the pull request that closed it
    then; closed_at is None while it is open, merge None when no merged pull request closed it"""

    number: int
    here: bool
    closed_at: dt.datetime | None
    merge: str | None  # the merge commit's full SHA

    @property
    def open(self) -> bool:
        return self.closed_at is None


@dataclass(frozen=True, slots=True)
class Outcome:
    """An issue labelled expedite and its sub-issues (spec 070): its labels, the class labels a
    person added (the newest labeled event for each names a User, never a Bot), and how it and
    each sub-issue closed"""

    issue: Closing
    labels: Labels
    counted: frozenset[str]  # of EXPEDITE_LABEL and FIXED_DATE_LABEL, those a person added
    subs: tuple[Closing, ...]

    @property
    def number(self) -> int:
        return self.issue.number

    @property
    def expedite(self) -> bool:
        """An accepted opportunity of class expedite: labelled opportunity and planned, its
        expedite label a person's, and no fixed-date a person added beside it (S-070-1, S-070-2)"""
        accepted = OPPORTUNITY_LABEL in self.labels and PLANNED_LABEL in self.labels
        return accepted and EXPEDITE_LABEL in self.counted and FIXED_DATE_LABEL not in self.counted

    @property
    def completing(self) -> str | None:
        """The merge commit that completed the outcome: of the pull request that closed the
        last of its sub-issues to close, once all are closed, or with no sub-issue, the one that
        closed the opportunity itself; None while it isn't complete, or when no merged pull
        request of this repository closed it"""
        if not self.expedite:
            return None
        if not self.subs:
            last = self.issue
        elif any(s.open for s in self.subs):
            return None
        else:
            last = max(self.subs, key=lambda s: (s.closed_at or dt.datetime.min.replace(tzinfo=dt.UTC), s.number))
        return last.merge if last.here and not last.open else None


@dataclass(frozen=True, slots=True)
class Issue:
    number: int
    title: str
    body: str
    closed_at: dt.datetime | None = None  # None while open
    labels: Labels = Labels()  # read by labelled_issues; empty where a call doesn't read them

    @property
    def closed(self) -> bool:
        return self.closed_at is not None


@dataclass(frozen=True, slots=True)
class AuthoredIssue:
    """An issue with who opened it: whether the account is a Bot, and its author_association
    (OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...), as the issues REST endpoint gives them;
    login is the author's, which the trust read asks write access of (D-223), None unread"""

    issue: Issue
    bot: bool
    association: str
    login: str | None = None


def authored_of(entries: Sequence[Any]) -> list[AuthoredIssue]:
    """The issues of a REST issues listing, newest first; a pull request it lists is skipped,
    and an entry without a readable number, title, body, author, or association stops it"""
    found = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReleaseError(f"GitHub listed {str(entry)[:300]}, not an issue")
        if "pull_request" in entry:
            continue
        number, title, body = entry.get("number"), entry.get("title"), entry.get("body")
        user, association = entry.get("user"), entry.get("author_association")
        kind = user.get("type") if isinstance(user, dict) else None
        closed = entry.get("closed_at")
        if (
            not isinstance(number, int)
            or isinstance(number, bool)
            or not isinstance(title, str)
            or not (body is None or isinstance(body, str))
            or not isinstance(kind, str)
            or not isinstance(association, str)
            or not (closed is None or isinstance(closed, str))
        ):
            raise ReleaseError(
                f"GitHub listed an issue without a number, title, body, author, and association: {str(entry)[:300]}"
            )
        issue = Issue(number, title, body or "", None if closed is None else _time(closed))
        name = user.get("login") if isinstance(user, dict) else None
        found.append(AuthoredIssue(issue, kind == "Bot", association, name if isinstance(name, str) else None))
    return sorted(found, key=lambda a: a.issue.number, reverse=True)


@dataclass(frozen=True, slots=True)
class PullRequest:
    number: int
    head: str  # the head branch's name


@dataclass(frozen=True, slots=True)
class MergedPull:
    """A merged pull request and every commit known to have been its head: its head when
    merged, its commits, and each force-push's commit before and after. One closed unmerged
    (merged False, #2062) has no heads and no commits: it proves nothing landed"""

    number: int
    head: str  # the head branch's name
    heads: frozenset[str]  # full commit SHAs
    base: str  # the branch it merged into: only a merge into the default branch landed
    commits: frozenset[str] = frozenset()  # its commits' full SHAs (the last HISTORY_LIMIT), a subset of heads
    merged: bool = True  # False for one closed without merging


class DeploymentState(StrEnum):
    """A deployment status's state, as GitHub's REST API names it"""

    ERROR = "error"
    FAILURE = "failure"
    INACTIVE = "inactive"
    IN_PROGRESS = "in_progress"
    QUEUED = "queued"
    PENDING = "pending"
    SUCCESS = "success"
    WAITING = "waiting"  # an Actions job held by the environment's protection rules


@dataclass(frozen=True, slots=True)
class Deployment:
    """A GitHub deployment: what ran where. `ref` is the branch, tag, or sha it was made from"""

    id: int
    ref: str
    sha: str
    created_at: dt.datetime


@dataclass(frozen=True, slots=True)
class DeploymentStatus:
    id: int  # increases with each status, so it orders them where created_at ties
    state: DeploymentState
    created_at: dt.datetime
    description: str
    environment_url: str = ""  # where the release answers, as the deploy job's `environment: url` set it


def address(statuses: Sequence[DeploymentStatus]) -> str | None:
    """Where a deployment answers: the newest non-empty environment_url among its statuses"""
    found = [s.environment_url for s in sorted(statuses, key=lambda s: s.id) if s.environment_url]
    return found[-1] if found else None


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    """A run of a workflow: `status` is GitHub's (queued, in_progress, waiting, completed, ...)"""

    id: int
    status: str
    created_at: dt.datetime


@dataclass(frozen=True, slots=True)
class RunState:
    """Where one workflow run stands: GitHub's `status`, and its `conclusion` once completed
    (success, failure, cancelled, ...), else empty"""

    status: str
    conclusion: str

    @property
    def done(self) -> bool:
        return self.status == "completed"


@dataclass(frozen=True, slots=True)
class RepoLabel:
    """A label as the repository holds it: its name and its description, '' for none"""

    name: str
    description: str


@dataclass(frozen=True, slots=True)
class LabelledItems:
    """The open issues and pull requests carrying a label: the numbers of the first few read,
    and how many there are in all"""

    numbers: tuple[int, ...]
    total: int


LABELLED_LIMIT = 10  # the open items a labelled search reads, as doctor names them (spec 128)


def parse_repo_labels(listed: str) -> tuple[RepoLabel, ...]:
    """The labels a paginated `gh api .../labels --jq '.[] | {name, description}'` printed,
    one JSON object a line; a line that isn't one fails"""
    labels = []
    for line in listed.splitlines():
        if not line.strip():
            continue
        found = json.loads(line)
        name = found.get("name") if isinstance(found, dict) else None
        description = found.get("description") if isinstance(found, dict) else None
        if not isinstance(name, str) or not isinstance(description, str | None):
            raise ReleaseError(f"gh api of the repository's labels printed no named label: {line[:300]}")
        labels.append(RepoLabel(name, description or ""))
    return tuple(labels)


def parse_labelled_items(found: Any, label: str) -> LabelledItems:
    """The open items a search for the label answered; an incomplete answer, or one without
    a count and numbered items, fails"""
    if not isinstance(found, dict) or not isinstance(found.get("total_count"), int):
        raise ReleaseError(f"gh api search/issues for the {label} label gave no count: {str(found)[:300]}")
    if found.get("incomplete_results") is not False:
        raise ReleaseError(f"gh api search/issues for the {label} label gave an incomplete answer")
    items = found.get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) and isinstance(i.get("number"), int) for i in items):
        raise ReleaseError(f"gh api search/issues for the {label} label gave no numbered items: {str(items)[:300]}")
    return LabelledItems(tuple(int(i["number"]) for i in items), int(found["total_count"]))


class GitHub(Protocol):
    def open_issues(self, label: str) -> list[str]:
        """'#N title' for each open issue with the label"""
        ...

    def milestone(self, title: str) -> Milestone | None: ...

    def open_milestones(self) -> list[OpenMilestone]:
        """The repository's open milestones, by number (fewer than OPEN_MILESTONE_LIMIT)"""
        ...

    def milestone_issues(self, title: str) -> MilestoneIssues:
        """Every issue of the milestone with the title, open and closed (MILESTONE_LIMIT at most)"""
        ...

    def close_milestone(self, number: int) -> None:
        """Close the milestone with GitHub's number for it (spec 068)"""
        ...

    def set_milestone(self, issue: int, milestone: int) -> None:
        """Put the issue in the milestone with GitHub's number for it, out of the one it was in (spec 068)"""
        ...

    def issue_closes(self, numbers: Sequence[int]) -> list[IssueClose]:
        """How each of the repository's issues closed, by number; batched, none for no number"""
        ...

    def app_id(self, slug: str) -> int:
        """The id of the GitHub App with the slug (a Bot's login without "[bot]")"""
        ...

    def merge_commit(self, pr: int) -> str:
        """The commit a merged pull request landed as on the default branch"""
        ...

    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None: ...

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        """Start the workflow on ref with -f tag=<tag> (none for tag None: a push environment's
        rollback, spec 125), and -f name=value for each of inputs; the run's URL when GitHub
        tells it"""
        ...

    def move_branch(self, branch: str, sha: str) -> None:
        """Point the branch at the commit, creating it when absent and moving it by force when
        present (spec 125: shipmill's own `shipmill/rollback/<env>`); a ReleaseError holding
        GitHub's message when GitHub refuses"""
        ...

    def find_issue(self, marker: str) -> Issue | None:
        """The open issue whose body holds the marker, among the newest 500"""
        ...

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        """Open an issue; a label the repository lacks is created first"""
        ...

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        """Rewrite an issue and add the labels; a label the repository lacks is created first"""
        ...

    def comment_issue(self, number: int, body: str) -> None: ...

    def labelled_issues(self, label: str) -> list[Issue]:
        """The issues with the label, open and closed, newest first (the newest 100)"""
        ...

    def open_labelled_issues(self, label: str) -> list[Issue]:
        """The open issues with the label, newest first (the newest OPEN_LIMIT)"""
        ...

    def close_issue(self, number: int, comment: str) -> None: ...

    def remove_label(self, number: int, label: str) -> None:
        """Take the label off the issue"""
        ...

    def label_names(self) -> frozenset[str]:
        """The names of the repository's labels (the first 1000), in one read"""
        ...

    def described_labels(self) -> tuple[RepoLabel, ...]:
        """Every label of the repository with its description, across the listing's pages (spec 128)"""
        ...

    def open_labelled(self, label: str) -> LabelledItems:
        """The open issues and pull requests carrying the label: the first LABELLED_LIMIT
        numbers and the count of all, in one search (spec 128)"""
        ...

    def label_waits(self, bot_login: str | None = None) -> LabelWaits:
        """The open issues labelled text-wait with their records of a wait, read with bot_login
        (label_waits.parse), and relations, and the open items labelled blocked (spec 126), in one
        GraphQL query"""
        ...

    def merge_methods(self) -> MergeMethods:
        """The merge methods the repo's settings allow (spec 072), in one read"""
        ...

    def pull_body(self, number: int) -> str:
        """A pull request's body, read through the issues endpoint, which serves it under the
        `issues` permission (spec 084); an empty body is '', as is an issue's, which no
        pull request's body is"""
        ...

    def deployments(self, environment: str) -> list[Deployment]:
        """The environment's deployments, newest first (the newest 100)"""
        ...

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        """The deployment's statuses, oldest first (the newest 100)"""
        ...

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        """Add a status, leaving the environment's other deployments as they are"""
        ...

    def workflow_runs(self, workflow: str, ref: str) -> list[WorkflowRun]:
        """The workflow's runs on the branch or tag, newest first (the newest 100)"""
        ...

    def run_state(self, run: int) -> RunState:
        """Where the workflow run with the id stands"""
        ...

    def open_pull_requests(self) -> list[PullRequest]:
        """The open pull requests, by number (the newest PULL_LIMIT)"""
        ...

    def merged_pull_requests(self, branches: Sequence[str], numbers: Sequence[int] = ()) -> list[MergedPull]:
        """The merged pull requests whose head branch is named one of branches, or whose number
        is one of numbers, by number, with their head history (the newest MERGED_PER_BRANCH per
        name, the last HISTORY_LIMIT commits and force-pushes of each), and beside them the ones
        closed unmerged, found the same way (merged False, no history; #2062); one request for
        all the names and numbers, none for neither. A number with no pull request, or an open
        one, finds nothing"""
        ...

    def active_runs(self, workflow: str) -> list[WorkflowRun]:
        """The workflow's runs on any branch that haven't finished (ACTIVE_STATUSES), newest
        first (the newest 100 of each status); Forbidden when the token can't read Actions"""
        ...

    def shipped_pulls(self, since: dt.datetime) -> list[ShippedPull]:
        """Every merged pull request updated at or after since, so every one merged since, by
        number, with its comments and the issues it closes (spec 059); read only for a lane in
        [gates] veto_lanes"""
        ...

    def expedite_outcomes(self, since: dt.datetime) -> list[Outcome]:
        """The issues labelled expedite that are open, or closed and updated at or after since,
        by number, each with its sub-issues (spec 070); one request, read only for a config
        with [agents]"""
        ...


def _time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ReleaseError(f"GitHub sent a time without a zone: {text!r}")
    return when


def _environment_url(status: Mapping[str, Any], deployment: int) -> str:
    """A deployment status's environment_url: GitHub sends "" or null when none was set"""
    url = status.get("environment_url")
    if url is not None and not isinstance(url, str):
        raise ReleaseError(f"GitHub sent deployment {deployment} a status whose environment_url is {url!r}")
    return url or ""


def fit(text: str, limit: int, link: str, kept: int = 0) -> str:
    """The text whole when it is within limit characters less kept; else cut at a line's end
    where one is near, and ended with a line saying so that links the full text, the two within
    limit less kept, which leaves kept characters for what follows (the agent marker, spec 050)"""
    if len(text) <= limit - kept:
        return text
    tail = f"\n\n{CUT_MARK}\n_Cut to fit GitHub's limit of {limit:,} characters: the full text is at {link}_\n"
    room = limit - kept - len(tail)
    if room <= 0:
        raise ReleaseError(f"the line ending a cut text is {len(tail)} characters, over the limit of {limit}")
    end = text.rfind("\n", 0, room)
    return text[: end if end > room // 2 else room] + tail


def cut_from(stored: str, wanted: str, limit: int, kept: int = 0) -> bool:
    """Whether stored is wanted as fit cut it to limit less kept, with the link its last line
    gives"""
    _, mark, line = stored.partition(f"\n\n{CUT_MARK}\n")
    link = line.rpartition(" the full text is at ")[2].removesuffix("_")
    return bool(mark) and len(wanted) > limit - kept and stored == fit(wanted, limit, link, kept).strip()


def close_milestone_args(number: int) -> tuple[str, ...]:
    """gh's arguments that close the milestone with GitHub's number for it; gh fills in
    {owner}/{repo} from the checkout's repository (spec 068)"""
    return ("api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/milestones/{number}", "-f", "state=closed")


def set_milestone_args(issue: int, milestone: int) -> tuple[str, ...]:
    """gh's arguments that put the issue in the milestone with GitHub's number for it (spec 068)"""
    return ("api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/issues/{issue}", "-F", f"milestone={milestone}")


def labelled_command(label: str) -> tuple[str, ...]:
    """gh's arguments that list the issues with the label, open and closed, the newest 100"""
    fields = "number,title,body,state,closedAt,labels"
    return ("issue", "list", "--label", label, "--state", "all", "--json", fields, "--limit", "100")


def created_description(label: str) -> str:
    """The description a label github.py creates gets: its registry record's (spec 128). The one
    name no record holds is a configured `[operate] incident_label`, which takes the incident
    record's"""
    if REGISTRY.covering(label) is None:
        return REGISTRY.by_key("operate", "incident_label").description.value
    return label_description(label)


def parse_labelled(text: str) -> list[Issue]:
    """labelled_command's output, newest first"""
    found = json.loads(text)
    issues = [
        Issue(
            int(i["number"]),
            i["title"],
            i["body"],
            None if i["state"] == "OPEN" else _time(i["closedAt"]),
            Labels.of(str(label["name"]) for label in i["labels"]),
        )
        for i in found
    ]
    return sorted(issues, key=lambda i: i.number, reverse=True)


def open_pulls_command() -> tuple[str, ...]:
    """gh's arguments that list the open pull requests with their head branches, the newest PULL_LIMIT"""
    return ("pr", "list", "--state", "open", "--json", "number,headRefName", "--limit", str(PULL_LIMIT))


def parse_open_pulls(text: str) -> list[PullRequest]:
    """open_pulls_command's output, by number; anything but a list of numbers and head branches is refused"""
    found = json.loads(text)
    if not isinstance(found, list):
        raise ReleaseError(f"gh pr list printed {type(found).__name__}, not a JSON array")
    pulls = []
    for pr in found:
        if (
            not isinstance(pr, dict)
            or not isinstance(pr.get("number"), int)
            or not isinstance(pr.get("headRefName"), str)
        ):
            raise ReleaseError(f"gh pr list printed {pr!r}: a pull request needs a number and a headRefName")
        pulls.append(PullRequest(pr["number"], pr["headRefName"]))
    return sorted(pulls, key=lambda p: p.number)


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree, the same in every repository
MESSAGES_PER_QUERY = 100  # commits whose messages one GraphQL query reads (spec 102)
ZERO_OID = "0" * 40  # updateRefs' afterOid that deletes a ref (S-102-18)
_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPOSITORY = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name)"  # its fields follow


class RefNotMoved(ReleaseError):
    """GraphQL's updateRefs failed: refused because the tip moved, or failed for another reason"""


@dataclass(frozen=True)
class RefTip:
    """A ref by its full name and the sha it points to"""

    ref: str
    sha: str


_INSTALL_GH = "install GitHub's CLI, https://cli.github.com"
GH_MISSING = f"gh not found on PATH; {_INSTALL_GH}"


def find_gh(environ: Mapping[str, str], gh: str = "gh") -> Path:
    """gh's path: a bare name looked up on environ's PATH (none without PATH), a path checked
    as given; ReleaseError naming the fix when there is none (#1000)"""
    found = shutil.which(gh, path=environ.get("PATH", ""))
    if found is not None:
        return Path(found)
    where = f"gh not found at {gh}" if os.path.dirname(gh) else f"{gh} not found on PATH"
    raise ReleaseError(f"{where}; {_INSTALL_GH}")  # GH_MISSING for the default gh


def write_answer(out: str, what: str) -> dict[str, Any]:
    """Spec 158 section 11: GitHub's JSON answer to a `gh api` write, an object"""
    try:
        found = json.loads(out)
    except json.JSONDecodeError:
        raise ReleaseError(f"{what} answered no JSON, so the write's facts can't be read") from None
    if not isinstance(found, dict):
        raise ReleaseError(f"{what} answered {out.strip()[:80]!r}, no object")
    return found


def answer_time(answer: Mapping[str, Any], name: str, what: str) -> dt.datetime:
    """A time GitHub's answer gives, in UTC; exit 2 on one it doesn't"""
    value = answer.get(name)
    if not isinstance(value, str):
        raise ReleaseError(f"{what} answered no {name}")
    try:
        return dt.datetime.fromisoformat(value).astimezone(dt.UTC)
    except ValueError:
        raise ReleaseError(f"{what} answered {name} {value!r}, no time") from None


def answer_author(answer: Mapping[str, Any], what: str) -> Author:
    """Who GitHub's answer says wrote it: REST's `user.login` (a Bot's with `[bot]`), its
    `author_association`, and whether its `user.type` is Bot"""
    user = answer.get("user") or {}
    try:
        return Author(
            str(user.get("login") or "ghost"),
            Association(str(answer.get("author_association") or "NONE")),
            user.get("type") == "Bot",
        )
    except ValueError:
        raise ReleaseError(f"{what} answered an author GitHub doesn't give: {user!r}") from None


def commented(ref: ItemRef, sent: str, answer: Mapping[str, Any], what: str) -> Commented:
    """S-158-32: the comment a write posted, from GitHub's answer (its id, author, body as stored,
    created_at and html_url); the text sent where the answer holds no body"""
    found = answer.get("id")
    if type(found) is not int:
        raise ReleaseError(f"{what} answered no comment id")
    body = answer.get("body")
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ReleaseError(f"{what} answered no comment URL")
    return Commented(
        ref,
        found,
        answer_author(answer, what),
        body if isinstance(body, str) else sent,
        answer_time(answer, "created_at", what),
        url,
    )


def comment_edited(ref: ItemRef, sent: str, answer: Mapping[str, Any], what: str) -> CommentEdited:
    """S-158-32: a comment a write rewrote, from GitHub's answer (its id, body, updated_at, html_url)"""
    found = answer.get("id")
    if type(found) is not int:
        raise ReleaseError(f"{what} answered no comment id")
    body = answer.get("body")
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ReleaseError(f"{what} answered no comment URL")
    edited = answer_time(answer, "updated_at", what)
    return CommentEdited(ref, found, body if isinstance(body, str) else sent, edited, url)


def item_closed(ref: ItemRef, answer: Mapping[str, Any], what: str) -> ItemClosed:
    """S-158-32: a close a write made, from GitHub's answer to the PATCH (`closed_at`,
    `closed_by.login`, `state_reason`)"""
    if answer.get("state") != "closed":
        raise ReleaseError(f"{what} answered state {answer.get('state')!r}, not closed")
    at = answer_time(answer, "closed_at", what) if answer.get("closed_at") else None
    by = (answer.get("closed_by") or {}).get("login")
    reason = answer.get("state_reason")
    closed = REASONS.get(str(reason)) if reason else None
    return ItemClosed(ref, at, str(by) if by else None, closed)


REASONS = {"completed": Closed.COMPLETED, "not_planned": Closed.NOT_PLANNED, "duplicate": Closed.DUPLICATE}


def created(ref: ItemRef, title: str, sent: str, answer: Mapping[str, Any], what: str) -> Created:
    """S-158-32: an issue a write filed, from GitHub's answer (its body as stored, labels,
    assignees, author, created_at, updated_at and html_url)"""
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ReleaseError(f"{what} answered no issue URL")
    body = answer.get("body")
    labels = Labels.of(str(label["name"]) for label in answer.get("labels") or [] if isinstance(label, dict))
    people = tuple(str(a["login"]) for a in answer.get("assignees") or [] if isinstance(a, dict) and a.get("login"))
    return Created(
        ref,
        Kind.PULL if "pull_request" in answer else Kind.ISSUE,
        str(answer.get("title") or title),
        url,
        body if isinstance(body, str) else sent,
        labels,
        answer_author(answer, what) if answer.get("user") else None,
        answer_time(answer, "created_at", what) if answer.get("created_at") else None,
        answer_time(answer, "updated_at", what) if answer.get("updated_at") else None,
        people,
    )


@dataclass(frozen=True, slots=True)
class WriteThrough:
    """Spec 158 section 11: where GhCli's writes name their changes: the repo its `{owner}/{repo}`
    stands for, and what follows them (the item cache's apply, through the CLI's shared path):
    the changes, and the items written on whose change GitHub's answer couldn't name, whose
    rows it drops"""

    repo: str
    apply: Callable[[Sequence[Change], Sequence[ItemRef]], None]


class GhCli:
    """GitHub through the gh CLI, authenticated by GH_TOKEN in Actions. A body or release
    notes go on stdin, never in argv, which Linux caps at 128 KiB an argument (#499); one
    over GitHub's limit is cut to fit, linking the changelog that holds the full text"""

    def __init__(
        self,
        root: Path,
        gh: str = "gh",
        changelog: str = "CHANGELOG.md",
        env: Mapping[str, str] | None = None,
        through: WriteThrough | None = None,
        pause: Callable[[float], None] = time.sleep,
        ledger: Path | None = None,
    ) -> None:
        """env, when given, is gh's whole environment (`shipmill gh`'s, with the App's token);
        else gh gets this process's. gh is found on that environment's PATH here, before any
        call, so a host without it fails with the fix rather than a traceback (#1000). through,
        when given, takes the change each write that files, comments on, closes or unlabels an
        issue names (spec 158 section 11). pause waits before a transient read's one rerun, the
        real sleep unless a test passes its own (#3136). ledger is the host's budget folder each
        call records in (spec 155), None the real one"""
        find_gh(os.environ if env is None else env, gh)
        self.root = root
        self.gh = gh
        self.changelog = changelog
        self.env = None if env is None else dict(env)
        self.through = through
        self.pause = pause
        self.ledger = ledger
        self._url: str | None = None
        self._repository_id: str | None = None

    def _run(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        # gh reads and writes UTF-8, whatever the locale says; a transient read run once more (#2117)
        return gh_call.run([self.gh, *args], self.root, self.env, stdin, pause=self.pause, ledger=self.ledger)

    def _changelog_at(self, ref: str) -> str:
        """The changelog's URL at the ref; the repository's URL is asked of gh once"""
        if self._url is None:
            url = self._gh("repo", "view", "--json", "url", "--jq", ".url").strip()
            if not url.startswith("https://"):
                raise ReleaseError(f"gh repo view printed {url!r}, not the repository's URL")
            self._url = url
        return f"{self._url}/blob/{ref}/{self.changelog}"

    def _fit(self, text: str, limit: int, ref: str = "HEAD", kept: int = 0) -> str:
        return text if len(text) <= limit - kept else fit(text, limit, self._changelog_at(ref), kept)

    def _marked(self, body: str) -> str:
        """An issue's body or a comment as shipmill writes it: cut to leave room for the agent
        marker, then ended with it (spec 050), so a cut body keeps it too"""
        return marked(self._fit(body, BODY_LIMIT, kept=MARKER_ROOM))

    def _gh(self, *args: str, stdin: str | None = None) -> str:
        proc = self._run(*args, stdin=stdin)
        if proc.returncode != 0:
            raise _failure(args, proc.stderr)
        return proc.stdout

    def graphql(self, query: str) -> Any:
        """The query's answer, with $owner and $name set to the repository's (spec 056)"""
        return json.loads(
            self._gh("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}")
        )

    def graphql_numbers(self, query: str, numbers: int) -> Any:
        """The query's answer, as graphql's, where each `n<i>` alias (i below numbers) under
        repository that GitHub has no pull request for answers null with its NOT_FOUND error
        instead of failing; any other error fails (spec 073)"""
        args = ("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}")
        proc = self._run(*args)
        if proc.returncode != 0 and not _missing_numbers_only(_json_or_none(proc.stdout), numbers):
            raise _failure(args, proc.stderr)
        return json.loads(proc.stdout)

    def pull_files(self, number: int) -> tuple[str, ...]:
        """Every file the pull request changes, across its pages, a renamed file's old name too
        (spec 073); Missing when GitHub has no such pull request"""
        where = f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100"
        listed = self._gh(
            "api", "-X", "GET", "--paginate", where, "--jq", ".[] | .filename, (.previous_filename // empty)"
        )
        return tuple(dict.fromkeys(line for line in listed.splitlines() if line))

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

    def close_milestone(self, number: int) -> None:
        self._gh(*close_milestone_args(number))

    def set_milestone(self, issue: int, milestone: int) -> None:
        self._gh(*set_milestone_args(issue, milestone))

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
        found = self._api(f"apps/{slug}")
        if not isinstance(found, dict) or not isinstance(found.get("id"), int):
            raise ReleaseError(f"gh api apps/{slug} printed no App id: {str(found)[:300]}")
        return int(found["id"])

    def merge_commit(self, pr: int) -> str:
        found = json.loads(self._gh("pr", "view", str(pr), "--json", "state,mergeCommit"))
        if found["state"] != "MERGED" or not found.get("mergeCommit"):
            raise ReleaseError(f"#{pr} is not merged ({found['state']}): a hotfix takes merged pull requests")
        return str(found["mergeCommit"]["oid"])

    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None:
        args = ["release", "create", tag, "--verify-tag", "--title", title, "--notes-file", "-"]
        if prerelease:
            args.append("--prerelease")
        self._gh(*args, stdin=self._fit(notes, NOTES_LIMIT, tag))

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        fields = [*([f"tag={tag}"] if tag is not None else []), *(f"{k}={v}" for k, v in (inputs or {}).items())]
        out = self._gh("workflow", "run", workflow, "--ref", ref, *(a for f in fields for a in ("-f", f)))
        found = re.search(r"https://\S+/actions/runs/\d+", out)  # gh prints the run's URL when GitHub returns it
        return found[0] if found else None

    def find_issue(self, marker: str) -> Issue | None:
        found = json.loads(
            self._gh("issue", "list", "--state", "open", "--json", "number,title,body", "--limit", "500")
        )
        hits = [Issue(int(i["number"]), i["title"], i["body"]) for i in found if marker in i["body"]]
        return min(hits, key=lambda i: i.number) if hits else None

    def label_names(self) -> frozenset[str]:
        return frozenset(
            str(label["name"]) for label in json.loads(self._gh("label", "list", "--json", "name", "--limit", "1000"))
        )

    def label_waits(self, bot_login: str | None = None) -> LabelWaits:
        answer = self.graphql(LABEL_WAITS_QUERY)
        complete_label_waits(answer, lambda query, _: self.graphql(query))  # #2960: older comments
        return parse_label_waits(answer, bot_login)

    def described_labels(self) -> tuple[RepoLabel, ...]:
        where = "repos/{owner}/{repo}/labels?per_page=100"
        return parse_repo_labels(self._gh("api", "--paginate", where, "--jq", ".[] | {name, description}"))

    def open_labelled(self, label: str) -> LabelledItems:
        query = "repo:{owner}/{repo} is:open label:" + json.dumps(label, ensure_ascii=False)
        found = self._api("-X", "GET", "search/issues", "-F", f"q={query}", "-F", f"per_page={LABELLED_LIMIT}")
        return parse_labelled_items(found, label)

    def _create_labels(self, labels: Sequence[str]) -> None:
        """Create each label the repository lacks, as `gh issue create --label` won't. One
        another run created meanwhile (GitHub's 422, "already exists") is there: success"""
        if not labels:
            return
        have = {LabelName(name) for name in self.label_names()}
        for label in labels:
            if LabelName(label) not in have:
                described = created_description(label)
                proc = self._run("label", "create", label, "--description", described)
                if proc.returncode != 0 and "already exists" not in proc.stderr:
                    raise ReleaseError(f"gh label create {label} failed: {proc.stderr.strip()}")

    def _wrote(self, number: int, change: Callable[[ItemRef], Change]) -> None:
        """Spec 158 section 11: the change a write on issue number named, handed to through when
        given; none is built without it, so GitHub's answer is read only for the cache"""
        if self.through is None:
            return
        ref = ItemRef(self.through.repo, number)
        try:
            found = change(ref)
        except ReleaseError:  # the write went through: its row goes, as one no change names does
            self.through.apply((), (ref,))
            raise
        self.through.apply((found,), ())

    def create_issue(self, title: str, body: str, labels: Sequence[str] = (), assignees: Sequence[str] = ()) -> int:
        self._create_labels(labels)
        # spec 158 section 11: REST's create, whose JSON answer names the issue the cache follows
        args = ["-f", f"title={title}", "-F", "body=@-"]
        args += [a for label in labels for a in ("-f", f"labels[]={label}")]
        args += [a for login in assignees for a in ("-f", f"assignees[]={login}")]  # spec 060: assigned at once
        what = "gh api repos/{owner}/{repo}/issues"
        sent = self._marked(body)
        answer = write_answer(self._gh("api", "repos/{owner}/{repo}/issues", *args, stdin=sent), what)
        number = answer.get("number")
        if type(number) is not int or number < 1:
            raise ReleaseError(f"{what} answered no issue number")
        self._wrote(number, lambda ref: created(ref, title, sent, answer, what))
        return number

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self._create_labels(labels)
        args = [a for label in labels for a in ("--add-label", label)]
        self._gh("issue", "edit", str(number), "--title", title, "--body-file", "-", *args, stdin=self._marked(body))

    def close_issue(self, number: int, comment: str) -> None:
        # the comment first, as `gh issue close --comment` posts it; then REST's close, whose answer names it
        self.comment_issue(number, comment)
        route = f"repos/{{owner}}/{{repo}}/issues/{number}"
        out = self._gh("api", "-X", "PATCH", route, "-f", "state=closed")
        self._wrote(number, lambda ref: item_closed(ref, write_answer(out, f"gh api {route}"), f"gh api {route}"))

    def comment_issue(self, number: int, body: str) -> None:
        route = f"repos/{{owner}}/{{repo}}/issues/{number}/comments"
        sent = self._marked(body)
        out = self._gh("api", route, "-F", "body=@-", stdin=sent)
        self._wrote(number, lambda ref: commented(ref, sent, write_answer(out, f"gh api {route}"), f"gh api {route}"))

    def remove_label(self, number: int, label: str) -> None:
        # `gh issue edit`, which takes a label the issue lacks as done: its arguments name the change
        self._gh("issue", "edit", str(number), "--remove-label", label)
        self._wrote(number, lambda ref: Labelled(ref, (), (LabelName(label),)))

    def labelled_issues(self, label: str) -> list[Issue]:
        return parse_labelled(self._gh(*labelled_command(label)))

    def authored_issues(self, label: str) -> list[AuthoredIssue]:
        """Every issue with the label, open and closed, with who opened it, across the listing's
        pages, newest first (spec 083); a GET"""
        where = f"repos/{{owner}}/{{repo}}/issues?labels={quote(label, safe='')}&state=all&per_page=100"
        return authored_of(self._pages(where))

    def open_labelled_issues(self, label: str) -> list[Issue]:
        found = json.loads(
            self._gh(
                "issue", "list", "--label", label, "--state", "open", "--json", "number,title,body",
                "--limit", str(OPEN_LIMIT),
            )
        )  # fmt: skip
        issues = [Issue(int(i["number"]), i["title"], i["body"]) for i in found]
        return sorted(issues, key=lambda i: i.number, reverse=True)

    def _api(self, *args: str) -> Any:
        return json.loads(self._gh("api", *args))

    def pull_change(self, number: int) -> PullChange:
        """The pull request's merge base, head, every file it changes with its patch (spec 030),
        and its labels (S-030-23)"""
        pull = self._api(f"repos/{{owner}}/{{repo}}/pulls/{number}")
        head, tip = str(pull["head"]["sha"]), str(pull["base"]["sha"])
        labels = pull.get("labels")
        named = isinstance(labels, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels)
        if not named:
            raise ReleaseError(f"gh api of pull request #{number} gave no list of named labels: {labels!r}")
        compare = f"repos/{{owner}}/{{repo}}/compare/{tip}...{head}"
        base = self._gh("api", compare, "--jq", ".merge_base_commit.sha").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", base):
            raise ReleaseError(f"gh api {compare} named no merge base, got {base!r}")
        files_of = f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100"
        listed = self._gh("api", "--paginate", files_of, "--jq", ".[]")  # one file per line, every page
        files = []
        for line in listed.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            patch = entry.get("patch")
            if patch is None and entry.get("changes") == 0:  # a rename without changes: an empty diff
                patch = ""
            files.append(
                FileChange(
                    str(entry["filename"]),
                    str(entry["status"]),
                    None if patch is None else str(patch),
                    None if entry.get("previous_filename") is None else str(entry["previous_filename"]),
                    _count(entry.get("additions"), entry.get("deletions")),
                )
            )
        names = tuple(str(label["name"]) for label in labels)
        # GitHub always names the base repo; a recorded answer may not, and then a run a Proof:
        # line names can't be placed (spec 063), which classify refuses only when there is one
        held = pull["base"].get("repo")
        repo = held.get("full_name") if isinstance(held, dict) else None
        if repo is not None and (not isinstance(repo, str) or repo.count("/") != 1):
            raise ReleaseError(f"gh api of pull request #{number} named no owner/name base repo, got {repo!r}")
        body = pull.get("body")
        text = "" if body is None else str(body)
        changed = _count(pull.get("changed_files"))
        return PullChange(number, base, head, tuple(files), names, text, repo, changed)

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt:
        """The run as of the attempt, or of its latest attempt for None (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/actions/runs/{run}" + ("" if attempt is None else f"/attempts/{attempt}")
        found = self._api("-X", "GET", where)
        path, sha, number = found.get("path"), found.get("head_sha"), found.get("run_attempt")
        if not isinstance(path, str) or not isinstance(sha, str) or not isinstance(number, int):
            raise ReleaseError(f"gh api {where} gave no path, head_sha, and run_attempt: {str(found)[:300]}")
        return RunAttempt(run, number, path, sha)

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]:
        """Every job of the run's attempt, across its pages (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"
        listed = self._gh("api", "-X", "GET", "--paginate", where, "--jq", ".jobs[]")
        found = [json.loads(line) for line in listed.splitlines() if line.strip()]
        return tuple(RunJob(str(j["name"]), str(j["status"]), j.get("conclusion")) for j in found)

    def blob_at(self, sha: str, path: str) -> str:
        """The file's blob sha at a commit, through the contents API (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/contents/{quote(path)}?ref={sha}"
        blob = self._gh("api", "-X", "GET", where, "--jq", ".sha").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", blob):
            raise ReleaseError(f"gh api {where} named no blob, got {blob!r}")
        return blob

    def spec_issue(self, number: int) -> SpecIssue:
        """The issue a spec pull request's `Spec for #N` line names: its state, labels, author,
        and body (spec 067); a GET. Missing when GitHub has no such issue"""
        return spec_issue_of(self._api("-X", "GET", f"repos/{{owner}}/{{repo}}/issues/{number}"), number)

    def run_graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """One GraphQL read with its variables, as intake_state.py's runner: an int goes as a
        number, gh's {owner} and {repo} placeholders as the repository's, any other value as a
        string; a failed call stops it"""
        args = ["api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            typed = isinstance(value, int) or value in GH_PLACEHOLDERS  # -F fills a placeholder in
            args += ["-F" if typed else "-f", f"{key}={value}"]
        found = json.loads(self._gh(*args))
        if not isinstance(found, dict):
            raise ReleaseError(f"gh api graphql printed {str(found)[:300]}, not an answer")
        return found

    def issue_parent(self, number: int) -> IssueParent | None:
        """The issue's parent through GitHub's sub-issues field (spec 122); None with none. A read"""
        variables: dict[str, Any] = {"owner": "{owner}", "name": "{repo}", "number": number}
        return issue_parent_of(self.run_graphql(PARENT_QUERY, variables), number)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """The goal-plan issue's state as intake_state.py reads it (spec 122); reads alone"""
        return read_plan_state(self.run_graphql, repo, number, maintainers)

    def pull_body(self, number: int) -> str:
        """A pull request's body, through `GET /repos/{owner}/{repo}/issues/{N}` (spec 084);
        a body GitHub gives no text for stops it. A number that names an issue, which anyone may
        file, names no pull request: its body is ''"""
        found = self.spec_issue(number)
        if found.kind is not Kind.PULL:
            return ""
        if found.body is None:
            raise ReleaseError(f"gh api of #{number} gave no readable body")
        return found.body

    def pull_of(self, selector: str | None) -> str:
        """The URL of the pull request gh resolves selector to (a branch; None for the current
        branch's), as `gh pr view` does for `gh pr merge`"""
        return self._gh("pr", "view", *([] if selector is None else [selector]), "--json", "url", "--jq", ".url")

    def merge_methods(self) -> MergeMethods:
        """The merge methods the repo's settings allow (spec 072); a GET"""
        return MergeMethods.parse(self._api("-X", "GET", "repos/{owner}/{repo}"))

    def _pages(self, path: str) -> list[Any]:
        """Every entry of a listing, across its pages, one JSON value a line"""
        listed = self._gh("api", "--paginate", path, "--jq", ".[]")
        return [json.loads(line) for line in listed.splitlines() if line.strip()]

    def credit_pull(self, number: int) -> Pull:
        """The pull request's author, title, and body (spec 049)"""
        return Pull.parse(self._api(f"repos/{{owner}}/{{repo}}/pulls/{number}"))

    def credit_reviews(self, number: int) -> list[Review]:
        found = self._pages(f"repos/{{owner}}/{{repo}}/pulls/{number}/reviews?per_page=100")
        return [Review.parse(r) for r in found if r["state"] != "PENDING"]  # a draft review isn't one yet

    def credit_commits(self, number: int) -> list[Commit]:
        return [Commit.parse(c) for c in self._pages(f"repos/{{owner}}/{{repo}}/pulls/{number}/commits?per_page=100")]

    def credit_account(self, login: str) -> Account:
        return Account.parse(self._api(f"users/{quote(login)}"))

    def credit_messages(self) -> Messages:
        return Messages.parse(self._api("repos/{owner}/{repo}"))

    def credit_closes(self, number: int) -> list[Filed]:
        found = self._gh(
            "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={number}",
            "-f", f"query={CLOSES_QUERY}",
        )  # fmt: skip
        return closes_of(json.loads(found), number)

    def credit_issue(self, number: int) -> Filed | None:
        found = self._gh(
            "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={number}",
            "-f", f"query={ISSUE_QUERY}",
        )  # fmt: skip
        return issue_of(json.loads(found), number)

    def credit_comments(self, number: int) -> list[Comment]:
        found = self._pages(f"repos/{{owner}}/{{repo}}/issues/{number}/comments?per_page=100")
        return [Comment.parse(c) for c in found]

    def credit_labelers(self, number: int, label: str) -> list[Person | None]:
        found = self._pages(f"repos/{{owner}}/{{repo}}/issues/{number}/events?per_page=100")
        return [
            None if e["actor"] is None else Person.parse(e["actor"])
            for e in found
            if e["event"] == "labeled" and LabelName(str(e["label"]["name"])) == LabelName(label)
        ]

    def item_labels(self, number: int) -> tuple[str, ...]:
        """The names of the labels issue or pull request number carries now (spec 087, Per item)"""
        labels = self._api(f"repos/{{owner}}/{{repo}}/issues/{number}").get("labels")
        named = isinstance(labels, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels)
        if not named:
            raise ReleaseError(f"gh api of #{number} gave no list of named labels: {labels!r}")
        return tuple(str(x["name"]) for x in labels)

    def label_events(self, number: int) -> tuple[tuple[str, Person | None, bool], ...]:
        """Every `labeled` and `unlabeled` event of issue or pull request number, oldest first as
        GitHub lists them: the label's name, its actor (None when GitHub names none), and whether
        it added the label (spec 087, Per item)"""
        found = []
        for e in self._pages(f"repos/{{owner}}/{{repo}}/issues/{number}/events?per_page=100"):
            if not isinstance(e, dict) or e.get("event") not in ("labeled", "unlabeled"):
                continue
            label, actor = e.get("label"), e.get("actor")
            if not isinstance(label, dict) or not isinstance(label.get("name"), str):
                raise ReleaseError(f"a {e['event']} event of #{number} names no label: {label!r}")
            if actor is not None and not (isinstance(actor, dict) and isinstance(actor.get("login"), str)):
                raise ReleaseError(f"a {e['event']} event of #{number} names no actor's login: {actor!r}")
            person = None if actor is None else Person.parse(actor)
            found.append((str(label["name"]), person, e["event"] == "labeled"))
        return tuple(found)

    def credit_permission(self, login: str) -> str:
        return str(self._api(f"repos/{{owner}}/{{repo}}/collaborators/{quote(login)}/permission")["permission"])

    def text_at(self, sha: str, path: str) -> str:
        """The file's text at a commit, through the contents API; a missing file fails"""
        where = f"repos/{{owner}}/{{repo}}/contents/{quote(path)}?ref={sha}"
        return self._gh("api", "-H", "Accept: application/vnd.github.raw+json", where)

    def deployments(self, environment: str) -> list[Deployment]:
        found = self._api(
            "-X", "GET", "repos/{owner}/{repo}/deployments", "-f", f"environment={environment}", "-f", "per_page=100"
        )
        deployments = [Deployment(int(d["id"]), str(d["ref"]), str(d["sha"]), _time(d["created_at"])) for d in found]
        return sorted(deployments, key=lambda d: d.id, reverse=True)

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        found = self._api(
            "-X", "GET", f"repos/{{owner}}/{{repo}}/deployments/{deployment}/statuses", "-f", "per_page=100"
        )
        statuses = [
            DeploymentStatus(
                int(s["id"]),
                DeploymentState(s["state"]),
                _time(s["created_at"]),
                s["description"] or "",
                _environment_url(s, deployment),
            )
            for s in found
        ]
        return sorted(statuses, key=lambda s: s.id)

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        self._gh(
            "api",
            "-X",
            "POST",
            f"repos/{{owner}}/{{repo}}/deployments/{deployment}/statuses",
            "-f",
            f"state={state}",
            "-f",
            f"description={description}",
            "-F",
            "auto_inactive=false",
        )

    def workflow_runs(self, workflow: str, ref: str) -> list[WorkflowRun]:
        found = self._api(
            "-X", "GET", f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs", "-f", f"branch={ref}",
            "-f", "per_page=100",
        )  # fmt: skip
        runs = [WorkflowRun(int(r["id"]), str(r["status"]), _time(r["created_at"])) for r in found["workflow_runs"]]
        return sorted(runs, key=lambda r: r.id, reverse=True)

    def active_runs(self, workflow: str) -> list[WorkflowRun]:
        runs = {}
        # in_progress is asked again last: a run approved after the first in_progress query and
        # before the waiting one would otherwise be in neither list
        for status in (*ACTIVE_STATUSES, "in_progress"):
            found = self._api(
                "-X", "GET", f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs", "-f", f"status={status}",
                "-f", "per_page=100",
            )  # fmt: skip
            for r in found["workflow_runs"]:
                runs[int(r["id"])] = WorkflowRun(int(r["id"]), str(r["status"]), _time(r["created_at"]))
        return sorted(runs.values(), key=lambda r: r.id, reverse=True)

    def run_state(self, run: int) -> RunState:
        found = self._api("-X", "GET", f"repos/{{owner}}/{{repo}}/actions/runs/{run}")
        return RunState(str(found["status"]), str(found["conclusion"] or ""))

    def open_pull_requests(self) -> list[PullRequest]:
        return parse_open_pulls(self._gh(*open_pulls_command()))

    def merged_pull_requests(self, branches: Sequence[str], numbers: Sequence[int] = ()) -> list[MergedPull]:
        # a number alias costs GitHub less than a name's, so both count against one limit
        wanted: list[str | int] = [*sorted(set(branches)), *sorted(set(numbers))]
        pulls: dict[int, MergedPull] = {}
        for start in range(0, len(wanted), BRANCHES_PER_QUERY):
            chunk = wanted[start : start + BRANCHES_PER_QUERY]
            names = [w for w in chunk if isinstance(w, str)]
            nums = [w for w in chunk if isinstance(w, int)]
            params = "".join(f", $b{i}: String!" for i in range(len(names)))
            params += "".join(f", $n{i}: Int!" for i in range(len(nums)))
            aliases = " ".join(
                [
                    f"b{i}: pullRequests(headRefName: $b{i}, states: MERGED, last: {MERGED_PER_BRANCH}) "
                    "{ ...merged } "
                    f"c{i}: pullRequests(headRefName: $b{i}, states: CLOSED, last: {MERGED_PER_BRANCH}) "
                    "{ ...unmerged }"
                    for i in range(len(names))
                ]
                + [f"n{i}: pullRequest(number: $n{i}) {{ ...pull }}" for i in range(len(nums))]
            )
            fragments = f"{_MERGED_FRAGMENT}{_UNMERGED_FRAGMENT}{_PULL_FRAGMENT}" if names else _PULL_FRAGMENT
            query = (
                f"query($owner: String!, $name: String!{params}) "
                f"{{ repository(owner: $owner, name: $name) {{ {aliases} }} }} {fragments}"
            )
            variables = [a for i, n in enumerate(names) for a in ("-f", f"b{i}={n}")]
            variables += [a for i, n in enumerate(nums) for a in ("-F", f"n{i}={n}")]
            args = ("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}", *variables)
            proc = self._run(*args)
            # gh exits 1 on any GraphQL error, printing the answer: a number GitHub has no pull
            # request for is one (NOT_FOUND on its alias), and only such answers are read on
            if proc.returncode != 0 and not _missing_numbers_only(_json_or_none(proc.stdout), len(nums)):
                raise _failure(args, proc.stderr)
            found = json.loads(proc.stdout)
            pulls.update((pull.number, pull) for pull in parse_merged_pulls(found, len(names), len(nums)))
        return [pulls[n] for n in sorted(pulls)]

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
        raise ReleaseError(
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

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        """A commit on the empty tree with the message and parents, by `POST git/commits`
        (spec 102: `POST git/trees` refuses an empty tree, so it is named directly); its sha"""
        body = json.dumps({"message": message, "tree": EMPTY_TREE, "parents": list(parents)})
        found = json.loads(
            self._gh("api", "-X", "POST", "repos/{owner}/{repo}/git/commits", "--input", "-", stdin=body)
        )
        return _sha_of(found.get("sha") if isinstance(found, dict) else None, "gh api git/commits")

    def create_ref(self, ref: str, sha: str) -> bool:
        """Create the ref at the commit by `POST git/refs`; False when GitHub refuses it with
        422, a ref that exists (spec 102), and any other failure raises naming the ref"""
        args = ("api", "-X", "POST", "repos/{owner}/{repo}/git/refs", "--input", "-")
        proc = self._run(*args, stdin=json.dumps({"ref": ref, "sha": sha}))
        if proc.returncode == 0:
            return True
        if re.search(r"\bHTTP 422\b", proc.stderr):
            return False
        raise _failure(args, proc.stderr)

    def move_branch(self, branch: str, sha: str) -> None:
        # PATCH moves a branch that exists, by force; GitHub answers 422 "Reference does not
        # exist" for one that doesn't yet, which POST then creates
        patch = ("api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/git/refs/heads/{branch}", "--input", "-")
        proc = self._run(*patch, stdin=json.dumps({"sha": sha, "force": True}))
        if proc.returncode == 0:
            return
        if not (re.search(r"\bHTTP 422\b", proc.stderr) and "Reference does not exist" in proc.stderr):
            raise _failure(patch, proc.stderr)
        post = ("api", "-X", "POST", "repos/{owner}/{repo}/git/refs", "--input", "-")
        self._gh(*post, stdin=json.dumps({"ref": f"refs/heads/{branch}", "sha": sha}))

    def update_ref(self, ref: str, before: str, after: str) -> None:
        """Move the ref from before to after with GraphQL's `updateRefs`, which refuses a move
        whose before isn't the tip; RefNotMoved on any failure, since GitHub's refusal is an
        untyped error (spec 102) the caller reads the ref back to tell apart"""
        self._update_refs(
            [{"name": ref, "beforeOid": before, "afterOid": after}], f"moving {ref} from {before} to {after}"
        )

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        """Delete each ref at its tip with one GraphQL `updateRefs`, afterOid all zeros and
        beforeOid the tip (S-102-18): GitHub applies the batch atomically and refuses it whole
        when any ref's tip isn't its beforeOid, so a ref moved since its read is never deleted;
        RefNotMoved on any failure"""
        if not tips:
            raise ReleaseError("delete_refs needs at least one ref")
        updates = [{"name": t.ref, "beforeOid": _sha_of(t.sha, f"{t.ref}'s tip"), "afterOid": ZERO_OID} for t in tips]
        self._update_refs(updates, f"deleting {', '.join(t.ref for t in tips)}")

    def _update_refs(self, updates: list[dict[str, str]], what: str) -> None:
        """One GraphQL `updateRefs` of the updates; RefNotMoved naming what on any failure"""
        mutation = "mutation($input: UpdateRefsInput!) { updateRefs(input: $input) { clientMutationId } }"
        variables = {"input": {"repositoryId": self.repository_id(), "refUpdates": updates}}
        body = json.dumps({"query": mutation, "variables": variables})
        proc = self._run("api", "graphql", "--input", "-", stdin=body)
        answer = _json_or_none(proc.stdout)
        if proc.returncode != 0 or not isinstance(answer, dict) or answer.get("errors"):
            told = proc.stderr.strip() or proc.stdout.strip()
            raise RefNotMoved(f"updateRefs {what} failed: {told[:300]}")

    def ref_tip(self, ref: str) -> str:
        """The sha the ref points to, by REST `GET git/ref/...`; Missing when there is no such ref"""
        if not ref.startswith("refs/"):
            raise ReleaseError(f"a ref is read by its full name, refs/...; got {ref!r}")
        found = self._api("-X", "GET", f"repos/{{owner}}/{{repo}}/git/ref/{ref.removeprefix('refs/')}")
        target = found.get("object") if isinstance(found, dict) else None
        return _sha_of(target.get("sha") if isinstance(target, dict) else None, f"gh api git/ref for {ref}")

    def repository_id(self) -> str:
        """The repository's GraphQL node id, asked of GitHub once"""
        if self._repository_id is None:
            found = self.graphql(f"{_REPOSITORY} {{ id }} }}")
            node = _repository(found)
            if node is None or not isinstance(node.get("id"), str) or not node["id"]:
                raise ReleaseError(f"gh api graphql printed no repository id: {str(found)[:300]}")
            self._repository_id = str(node["id"])
        return self._repository_id

    def matching_refs(self, prefix: str) -> list[RefTip]:
        """Every ref under the prefix with its tip, by REST `git/matching-refs`, across its
        pages (spec 102: GraphQL's `refs(refPrefix:)` lists nothing outside heads and tags)"""
        if not prefix.startswith("refs/") or not prefix.endswith("/"):
            raise ReleaseError(f"a ref prefix is refs/.../; got {prefix!r}")
        where = f"repos/{{owner}}/{{repo}}/git/matching-refs/{prefix.removeprefix('refs/')}?per_page=100"
        return [_ref_tip(entry, prefix) for entry in self._pages(where)]

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        """Each commit's message by its sha, one GraphQL query of aliased `object(oid:)` per
        MESSAGES_PER_QUERY; an object that isn't a commit has none and is left out, and one
        GitHub doesn't have is refused"""
        wanted = list(dict.fromkeys(shas))
        messages: dict[str, str] = {}
        for start in range(0, len(wanted), MESSAGES_PER_QUERY):
            chunk = wanted[start : start + MESSAGES_PER_QUERY]
            aliases = " ".join(
                f"c{i}: object(oid: {json.dumps(_sha_of(sha, 'a commit asked'))}) {{ ... on Commit {{ message }} }}"
                for i, sha in enumerate(chunk)
            )
            messages.update(parse_commit_messages(self.graphql(f"{_REPOSITORY} {{ {aliases} }} }}"), chunk))
        return messages


def _repository(found: Any) -> dict[str, Any] | None:
    """A GraphQL answer's data.repository, None when it has none"""
    data = found.get("data") if isinstance(found, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    return repository if isinstance(repository, dict) else None


def _sha_of(value: object, where: str) -> str:
    if not isinstance(value, str) or not _SHA.match(value):
        raise ReleaseError(f"{where} gave {value!r}, not a commit sha")
    return value


def _ref_tip(entry: Any, prefix: str) -> RefTip:
    target = entry.get("object") if isinstance(entry, dict) else None
    ref = entry.get("ref") if isinstance(entry, dict) else None
    if not isinstance(ref, str) or not ref.startswith(prefix) or not isinstance(target, dict):
        raise ReleaseError(f"gh api git/matching-refs printed {str(entry)[:300]}, not a ref under {prefix}")
    return RefTip(ref, _sha_of(target.get("sha"), f"gh api git/matching-refs for {ref}"))


def parse_commit_messages(found: Any, shas: Sequence[str]) -> dict[str, str]:
    """commit_messages' GraphQL answer for the shas, aliased `c<i>` in order"""
    repository = _repository(found)
    if repository is None or found.get("errors"):
        raise ReleaseError(f"gh api graphql printed no commits: {str(found)[:300]}")
    messages: dict[str, str] = {}
    for i, sha in enumerate(shas):
        node = repository.get(f"c{i}")
        if not isinstance(node, dict):
            raise ReleaseError(f"GitHub has no object {sha}")
        message = node.get("message")
        if message is None:
            continue  # not a commit: no message
        if not isinstance(message, str):
            raise ReleaseError(f"gh api graphql printed {str(node)[:300]} for {sha}, not a commit's message")
        messages[sha] = message
    return messages


def parse_expedite_outcomes(found: Any) -> list[Outcome]:
    """expedite_outcomes' GraphQL answer, by number; anything else is refused, as is a list, an
    issue's labels, or its sub-issues longer than read, since an outcome missed would wait for
    quiet time, and one read in part could release before it is complete"""

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for the expedite outcomes: {str(found)[:300]}")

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
            raise refuse(f"more than {EXPEDITE_READ} {state} issues labelled {EXPEDITE_LABEL}, or no pageInfo")
        for node in connection["nodes"]:
            outcome = _outcome(node, here, refuse)
            outcomes[outcome.number] = outcome
    return [outcomes[n] for n in sorted(outcomes)]


def _closing(node: Any, here: str, refuse: Callable[[str], ReleaseError]) -> Closing:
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
        merge = _oid(closer, "mergeCommit")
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


def _outcome(node: Any, here: str, refuse: Callable[[str], ReleaseError]) -> Outcome:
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
    counted = frozenset(x for x in (EXPEDITE_LABEL, FIXED_DATE_LABEL) if x in found and _person_added(events, x))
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

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for the merged pull requests: {str(found)[:300]}")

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
        merge = _oid(node, "mergeCommit")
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
        raise ReleaseError(f"gh api graphql printed a label without a name for {item}")
    return tuple(str(name) for name in names)


def _counted(holder: dict[str, Any], key: str, limit: int, item: str) -> list[Any]:
    """holder[key]'s nodes, refused when its totalCount is over the limit read"""
    connection = holder.get(key)
    if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
        raise ReleaseError(f"gh api graphql printed no {key} for {item}")
    total = connection.get("totalCount")
    if not isinstance(total, int):
        raise ReleaseError(f"gh api graphql printed no {key} totalCount for {item}")
    if total > limit:
        raise ReleaseError(f"{item} has {total} {key}, over the {limit} shipmill reads for [gates] veto_lanes")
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
        raise ReleaseError(f"gh api graphql printed {c!r} for {item}: a comment needs createdAt, body, author")
    author = c.get("author")  # null for a deleted account
    if author is not None and (not isinstance(author, dict) or not isinstance(author.get("login"), str)):
        raise ReleaseError(f"gh api graphql printed {author!r} for {item}: an author needs a login")
    login = str(author["login"]) if author else "ghost"
    bot = isinstance(author, dict) and author.get("__typename") == "Bot"
    number, edited = c.get("databaseId"), c.get("lastEditedAt")
    if (number is not None and type(number) is not int) or (edited is not None and not isinstance(edited, str)):
        raise ReleaseError(f"gh api graphql printed {c!r} for {item}: a comment's databaseId or lastEditedAt")
    when = None if edited is None else _time(edited)
    return IssueComment(login, bot, c["authorAssociation"], _time(c["createdAt"]), c["body"], number, when)


def _failure(args: Sequence[str], stderr: str) -> ReleaseError:
    """The error a gh command that exited non-zero raises"""
    error = stderr.strip()
    message = f"gh {' '.join(args[:3])} failed: {error}"
    # gh prints "<GitHub's message> (HTTP 403)"; a 403 for a rate limit isn't a permission
    if re.search(r"\bHTTP 403\b", error) and "rate limit" not in error.lower():
        return Forbidden(message)
    if re.search(r"\bHTTP (?:404|410)\b", error):
        return Missing(message)
    return ReleaseError(message)


def _json_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _missing_numbers(found: Any, numbers: int) -> set[str] | None:
    """The `n<i>` aliases a GraphQL answer's errors say GitHub has no pull request for; None when
    it holds an error of any other kind, or for no alias of the numbers asked"""
    errors = found.get("errors") if isinstance(found, dict) else None
    if not errors:
        return set()
    if not isinstance(errors, list):
        return None
    missing = set()
    aliases = {f"n{i}" for i in range(numbers)}
    for error in errors:
        if not isinstance(error, dict):
            return None
        path = error.get("path")
        if error.get("type") != "NOT_FOUND" or not isinstance(path, list) or len(path) != 2:
            return None
        if path[0] != "repository" or path[1] not in aliases:
            return None
        missing.add(str(path[1]))
    return missing


def _missing_numbers_only(found: Any, numbers: int) -> bool:
    """An answer whose every error is a number GitHub has no pull request for, and that has some"""
    missing = _missing_numbers(found, numbers)
    return bool(missing) and isinstance(found, dict) and isinstance(found.get("data"), dict)


def parse_merged_pulls(found: Any, aliases: int, numbers: int = 0) -> list[MergedPull]:
    """The `b<i>` connections (merged), `c<i>` connections (closed unmerged, #2062), and `n<i>`
    pull requests of merged_pull_requests' GraphQL answer; an `n<i>` that is null with
    GitHub's NOT_FOUND error for it, or open, finds nothing, and one closed unmerged is read as
    a `c<i>` one is. Anything else is refused, since a pull request misread could prove a
    branch landed that didn't, or remove a worktree still in use"""

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for the merged pull requests: {str(found)[:300]}")

    missing = _missing_numbers(found, numbers)
    if not isinstance(found, dict) or missing is None:
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict):
        raise refuse("no repository")
    unreadable = "a pull request without a number, headRefName, baseRefName, headRefOid, commits, or timeline"
    pulls: dict[int, MergedPull] = {}
    for i in range(aliases):
        connection = repository.get(f"b{i}")
        if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
            raise refuse(f"no b{i} connection")
        for node in connection["nodes"]:
            pull = _merged_pull(node)
            if pull is None:
                raise refuse(unreadable)
            pulls[pull.number] = pull
    for i in range(aliases):
        connection = repository.get(f"c{i}")
        if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
            raise refuse(f"no c{i} connection")
        for node in connection["nodes"]:
            closed = _closed_pull(node)
            if closed is None:
                raise refuse("a closed pull request without a number, headRefName, or baseRefName")
            pulls.setdefault(closed.number, closed)
    for i in range(numbers):
        node = repository.get(f"n{i}")
        if node is None:
            if f"n{i}" not in missing:
                raise refuse(f"no n{i} pull request and no NOT_FOUND error for it")
            continue
        merged = node.get("merged") if isinstance(node, dict) else None
        state = node.get("state") if isinstance(node, dict) else None
        pull = _merged_pull(node)
        if pull is None or not isinstance(merged, bool) or state not in PULL_STATES:
            raise refuse(unreadable + ", merged, or state")
        if merged:
            pulls[pull.number] = pull
        elif state == "CLOSED":
            pulls.setdefault(pull.number, MergedPull(pull.number, pull.head, frozenset(), pull.base, merged=False))
    return [pulls[n] for n in sorted(pulls)]


PULL_STATES = ("OPEN", "CLOSED", "MERGED")  # GraphQL's PullRequestState


def _closed_pull(node: Any) -> MergedPull | None:
    """A `c<i>` node: a pull request closed unmerged, with no history, as it proves nothing landed"""
    if not isinstance(node, dict):
        return None
    number, head, base = node.get("number"), node.get("headRefName"), node.get("baseRefName")
    if not isinstance(number, int) or not isinstance(head, str) or not isinstance(base, str):
        return None
    return MergedPull(number, head, frozenset(), base, merged=False)


def _oid(holder: Any, key: str) -> str | None:
    """holder[key]["oid"]; None when holder[key] is null (a commit GitHub no longer has)"""
    if not isinstance(holder, dict):
        raise ReleaseError(f"gh api graphql printed {holder!r} where an object holds {key}")
    value = holder.get(key)
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("oid"), str) or not value["oid"]:
        raise ReleaseError(f"gh api graphql printed {holder!r}: {key} needs an oid")
    return str(value["oid"])


def _merged_pull(node: Any) -> MergedPull | None:
    if not isinstance(node, dict):
        return None
    number, head, oid = node.get("number"), node.get("headRefName"), node.get("headRefOid")
    base, commits, timeline = node.get("baseRefName"), node.get("commits"), node.get("timelineItems")
    if (
        not isinstance(number, int)
        or not isinstance(head, str)
        or not isinstance(base, str)
        or not isinstance(oid, str)
        or not isinstance(commits, dict)
        or not isinstance(commits.get("nodes"), list)
        or not isinstance(timeline, dict)
        or not isinstance(timeline.get("nodes"), list)
    ):
        return None
    heads = {oid}
    own = set()
    for c in commits["nodes"]:
        sha = _oid(c, "commit")
        if sha is None:
            raise ReleaseError(f"gh api graphql printed {c!r} for #{number}: a commit needs an oid")
        own.add(sha)
    heads |= own
    for event in timeline["nodes"]:
        if not isinstance(event, dict):
            raise ReleaseError(f"gh api graphql printed {event!r} for #{number}: not a force-push event")
        for key in ("beforeCommit", "afterCommit"):
            sha = _oid(event, key)
            if sha is not None:
                heads.add(sha)
    return MergedPull(number, head, frozenset(heads), base, frozenset(own))


_ISSUE_URL = re.compile(r"^https://[^/]+/([\w.-]+/[\w.-]+)/issues/(\d+)$")


def parse_milestone_issues(found: Any, title: str) -> MilestoneIssues:
    """`gh issue list --milestone --json number,body,url,state,title,labels`'s output; the
    repository comes from the issues' URLs, so a milestone with no issue has none"""
    if not isinstance(found, list):
        raise ReleaseError(f"gh issue list --milestone {title} printed {type(found).__name__}, not a JSON array")
    if len(found) >= MILESTONE_LIMIT:
        raise ReleaseError(f"milestone {title} holds {MILESTONE_LIMIT} issues or more; shipmill reads fewer")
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
            raise ReleaseError(
                f"gh issue list printed {i!r}: an issue needs a number, a body, a title, a state, and an issue URL"
            )
        if int(link.group(2)) != i["number"]:
            raise ReleaseError(f"gh issue list printed #{i['number']} with the URL {url}")
        labels = i.get("labels")
        if not isinstance(labels, list) or not all(
            isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels
        ):
            raise ReleaseError(f"gh issue list printed #{i['number']} with labels {labels!r}, not a list of names")
        repos.add(link.group(1))
        issues.append((int(i["number"]), str(i["body"])))
        if i["state"] == "OPEN":
            opened.append(OpenIssue(int(i["number"]), str(i["title"]), Labels.of(str(x["name"]) for x in labels)))
    if len(repos) > 1:
        raise ReleaseError(f"milestone {title} lists issues of several repositories: {sorted(repos)}")
    return MilestoneIssues(
        repos.pop() if repos else "", tuple(sorted(issues)), tuple(sorted(opened, key=lambda o: o.number))
    )


def parse_open_milestones(found: Any) -> list[OpenMilestone]:
    """`gh api repos/<repo>/milestones?state=open`'s answer, by number; a full page is
    refused, since a milestone past it would read as not open"""
    if not isinstance(found, list):
        raise ReleaseError(f"gh api milestones printed {type(found).__name__}, not a JSON array")
    if len(found) >= OPEN_MILESTONE_LIMIT:
        raise ReleaseError(f"the repository has {OPEN_MILESTONE_LIMIT} open milestones or more; shipmill reads fewer")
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
            raise ReleaseError(
                f"gh api milestones printed {m!r}: an open milestone needs a number, a title, and open_issues"
            )
        milestones.append(OpenMilestone(number, title, count))
    return sorted(milestones, key=lambda m: m.number)


def parse_issue_closes(found: Any, numbers: Sequence[int]) -> list[IssueClose]:
    """The `i<N>` issues of issue_closes' GraphQL answer; anything else is refused, since a
    close misread could prove a goal shipped that didn't"""

    def refuse(what: str) -> ReleaseError:
        return ReleaseError(f"gh api graphql printed {what} for the issues' closes: {str(found)[:300]}")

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
        raise ReleaseError(f"gh api graphql printed no {key} for #{number}")
    return list(connection["nodes"])


def _merged_oid(pr: Any, number: int) -> str | None:
    """A merged pull request's merge commit; None for one not merged"""
    if not isinstance(pr, dict) or not isinstance(pr.get("merged"), bool):
        raise ReleaseError(f"gh api graphql printed {pr!r} for #{number}: a pull request needs merged")
    if not pr["merged"]:
        return None
    oid = _oid(pr, "mergeCommit")
    if oid is None:
        raise ReleaseError(f"gh api graphql printed {pr!r} for #{number}: a merged pull request needs a mergeCommit")
    return oid


def _issue_close(node: dict[str, Any]) -> IssueClose:
    number = int(node["number"])
    state, reason = node.get("state"), node.get("stateReason")
    if state == "OPEN":
        return IssueClose(number, None, None, (), ())
    if state != "CLOSED" or reason not in set(CloseReason):
        raise ReleaseError(f"gh api graphql printed state {state!r}, stateReason {reason!r} for #{number}")
    fixes: list[str] = []
    closed_at = None
    events = _nodes(node, "timelineItems", number)
    if events:
        event = events[-1]
        if not isinstance(event, dict) or not isinstance(event.get("createdAt"), str):
            raise ReleaseError(f"gh api graphql printed {event!r} for #{number}: a close event needs createdAt")
        closed_at = _time(event["createdAt"])
        closer = event.get("closer")
        if isinstance(closer, dict) and closer.get("__typename") == "PullRequest":
            if (oid := _merged_oid(closer, number)) is not None:
                fixes.append(oid)
        elif isinstance(closer, dict) and closer.get("__typename") == "Commit":
            if not isinstance(closer.get("oid"), str) or not closer["oid"]:
                raise ReleaseError(f"gh api graphql printed {closer!r} for #{number}: a commit needs an oid")
            fixes.append(str(closer["oid"]))
        elif closer is not None and not isinstance(closer, dict):
            raise ReleaseError(f"gh api graphql printed {closer!r} for #{number}: not a closer")
    for pr in _nodes(node, "closedByPullRequestsReferences", number):
        if (oid := _merged_oid(pr, number)) is not None and oid not in fixes:
            fixes.append(oid)
    comments = tuple(_comment(c, f"#{number}") for c in _nodes(node, "comments", number))
    return IssueClose(number, CloseReason(reason), closed_at, tuple(fixes), comments)
