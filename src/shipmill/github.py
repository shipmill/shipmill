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
from shipmill.domain.gate.pull_change import FileChange, IssueParent, PullChange, RunAttempt, RunJob, SpecIssue
from shipmill.domain.items.credit import Actor
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.release.cut_text import fit
from shipmill.errors import ReleaseError
from shipmill.forge import plan_reads
from shipmill.forge.credit_reads import actor_of
from shipmill.forge.labelled_issues import labelled_command as labelled_command
from shipmill.forge.labelled_issues import parse_labelled as parse_labelled
from shipmill.forge.release_writes import parse_filed
from shipmill.forge.worktree_pulls import missing_numbers_only
from shipmill.label_registry import (
    PROPOSAL,
    REGISTRY,
    UPGRADE,
    UPGRADE_LATER,
)
from shipmill.label_registry import description as label_description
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
Issue = LabelledIssue
PROPOSAL_LABEL = PROPOSAL  # on every issue proposing a release or a deploy
UPGRADE_LABEL = UPGRADE  # on every issue proposing a config upgrade (spec 014)
# on an upgrade issue whose maintainer answered "not now": asked again only once a newer
# shipmill release changes the upgrade (S-014-14)
UPGRADE_LATER_LABEL = UPGRADE_LATER
OPEN_LIMIT = 100  # open issues read per label: proposals are one per lane and per environment
# GitHub's limits, in characters: an issue's body or a comment, and a release's notes (#499)
BODY_LIMIT = AGENT_BODY_LIMIT
NOTES_LIMIT = 125_000
# the statuses of a run not finished yet, each listed with its own query: GitHub filters runs
# by one status at a time
ACTIVE_STATUSES = ("queued", "in_progress", "waiting", "pending", "requested")


class Forbidden(ReleaseError):
    """GitHub refused the call for the token's permissions (HTTP 403, not a rate limit)"""


class Missing(ReleaseError):
    """GitHub has no such record, or no longer has it (HTTP 404 or 410)"""


def _count(*parts: object) -> int | None:
    """The sum of counts GitHub gives, None when one isn't a count from 0, so a change whose
    size can't be read never passes for a small one (spec 083)"""
    if not all(isinstance(p, int) and not isinstance(p, bool) and p >= 0 for p in parts):
        return None
    return sum(p for p in parts if isinstance(p, int))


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


def read_plan_state(
    run: GraphqlRunner, repo: str, number: int, maintainers: frozenset[str] = frozenset()
) -> str | None:
    """The state goal-plan issue repo#number reads (spec 122), None for no plan (`forge.plan_reads`);
    Missing for an issue the repo doesn't have"""
    try:
        return plan_reads.read_plan_state(run, repo, number, maintainers)
    except plan_reads.NoPlanIssue as exc:
        raise Missing(str(exc)) from exc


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

    def app_id(self, slug: str) -> int:
        """The id of the GitHub App with the slug (a Bot's login without "[bot]")"""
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

    def newest_issues(self) -> list[Issue]:
        """The newest 500 open issues, each with its author"""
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

    def active_runs(self, workflow: str) -> list[WorkflowRun]:
        """The workflow's runs on any branch that haven't finished (ACTIVE_STATUSES), newest
        first (the newest 100 of each status); Forbidden when the token can't read Actions"""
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


def created_description(label: str) -> str:
    """The description a label github.py creates gets: its registry record's (spec 128). The one
    name no record holds is a configured `[operate] incident_label`, which takes the incident
    record's"""
    if REGISTRY.covering(label) is None:
        return REGISTRY.by_key("operate", "incident_label").description.value
    return label_description(label)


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
        if proc.returncode != 0 and not missing_numbers_only(proc.stdout, numbers):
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

    def app_id(self, slug: str) -> int:
        found = self._api(f"apps/{slug}")
        if not isinstance(found, dict) or not isinstance(found.get("id"), int):
            raise ReleaseError(f"gh api apps/{slug} printed no App id: {str(found)[:300]}")
        return int(found["id"])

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

    def newest_issues(self) -> list[Issue]:
        listed = self._gh("issue", "list", "--state", "open", "--json", "number,title,body,author", "--limit", "500")
        return [Issue(i.number, i.title, i.body, author=i.author) for i in parse_filed(listed)]

    def label_names(self) -> frozenset[str]:
        return frozenset(
            str(label["name"]) for label in json.loads(self._gh("label", "list", "--json", "name", "--limit", "1000"))
        )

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
        listed = self._gh(
            "issue", "list", "--label", label, "--state", "open", "--json", "number,title,body,author",
            "--limit", str(OPEN_LIMIT),
        )  # fmt: skip
        issues = [Issue(i.number, i.title, i.body, author=i.author) for i in parse_filed(listed)]
        return sorted(issues, key=lambda i: i.number, reverse=True)

    def text(self, *args: str) -> str:
        """What gh printed, for a reader of `forge` that takes the gh to run"""
        return self._gh(*args)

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

    def item_labels(self, number: int) -> tuple[str, ...]:
        """The names of the labels issue or pull request number carries now (spec 087, Per item)"""
        labels = self._api(f"repos/{{owner}}/{{repo}}/issues/{number}").get("labels")
        named = isinstance(labels, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels)
        if not named:
            raise ReleaseError(f"gh api of #{number} gave no list of named labels: {labels!r}")
        return tuple(str(x["name"]) for x in labels)

    def label_events(self, number: int) -> tuple[tuple[str, Actor | None, bool], ...]:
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
            person = None if actor is None else actor_of(actor)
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
