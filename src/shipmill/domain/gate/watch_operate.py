"""Spec 169 slice 19 (S-169-30): the watch's rows of what runs: an environment's health and its due
promotion (`shipmill operate`'s, read from the deployments), the proposals waiting on approval, the
postmortems owed, the active workflow runs, and the repository's branch setting. Lifted from
`state/watch.py`; `forge.watch_reads` makes the reads.
"""

import datetime as dt
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.gate_records import age
from shipmill.domain.gate.watch_facts import Issue, Run, WatchRefused
from shipmill.domain.gate.watch_release import version_key
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import ACTIVE, skill_fix
from shipmill.domain.grammar import ENVIRONMENT_NAME, POSTMORTEM_NAMES
from shipmill.domain.items.label import HOLD

HEALTH_PREFIX = "shipmill health"  # starts the description of every status shipmill operate writes
OPERATE_SILENT = dt.timedelta(hours=1)  # a scheduled operate runs every 10 minutes
PROPOSAL_LABEL = "shipmill-proposal"  # shipmill's github.PROPOSAL_LABEL
PROPOSAL_SEARCH = 'in:title "Ready to"'  # proposals opened before the label; the marker in the body decides
POSTMORTEMS = "docs/postmortems"  # one file per incident, named in an "Incident: owner/repo#N" line
POSTMORTEM_REASONS = {None, "", "COMPLETED"}  # closed as done; "" or None on issues closed before GitHub kept a reason


@dataclass(frozen=True)
class Deployment:
    id: int
    ref: str  # a release tag, as shipmill dispatches deploys on the tag
    sha: str
    created: dt.datetime


@dataclass(frozen=True)
class Status:
    id: int
    state: str
    description: str
    created: dt.datetime


@dataclass(frozen=True)
class Current:
    """An environment's newest deployment that reached success, with its statuses oldest first"""

    deployment: Deployment
    statuses: tuple[Status, ...]

    @property
    def tag(self) -> str:
        return self.deployment.ref.removeprefix("refs/tags/")


class Promotes(Protocol):
    """An environment of the config, as far as its promotion is read"""

    @property
    def name(self) -> str: ...

    @property
    def source(self) -> str | None: ...

    @property
    def deploy(self) -> str: ...

    @property
    def bake_minutes(self) -> int: ...


class Proposed(Protocol):
    """A proposal issue's `propose deploy=` and `tag` pairs, as `release_marks.proposal` reads them"""

    @property
    def deploy(self) -> str | None: ...

    @property
    def tag(self) -> Tagged | None: ...


class Tagged(Protocol):
    @property
    def text(self) -> str: ...


type Pairs = Callable[[str], Proposed | None]
"""A body's proposal pairs, None for one that opens with none"""


def current_deployment(deployments: list[Deployment], statuses_of: Callable[[int], list[Status]]) -> Current | None:
    """The newest of the deployments, newest first, that reached success, as shipmill operate reads it"""
    for deployment in deployments:
        statuses = tuple(statuses_of(deployment.id))
        if any(s.state == "success" for s in statuses):
            return Current(deployment, statuses)
    return None


def operate_idle(caller: tuple[str, bool] | None, runs: list[Run], now: dt.datetime) -> str | None:
    """Why no shipmill operate runs on a schedule, or None while one does"""
    if caller is None:
        return "no workflow calls shipmill's operate.yml"
    name, scheduled = caller
    if not scheduled:
        return f"{name} has no schedule"
    if not runs:
        return f"{name} has never run"
    if now - runs[0].created >= OPERATE_SILENT:
        return f"{name} last ran {age(now - runs[0].created)} ago"
    return None


def unhealthy_row(env: str, current: Current | None, now: dt.datetime) -> WatchRow | None:
    ours = [s for s in current.statuses if s.description.startswith(HEALTH_PREFIX)] if current else []
    if current is None or not ours or ours[-1].state != "failure":
        return None
    why = ours[-1].description[len(HEALTH_PREFIX) :].lstrip(": ")
    fix = f"operate rolls {env} back after [operate] rollback_after failures; check its health check if it persists"
    return made("UNHEALTHY", env, f"{current.tag}: {why}, since {age(now - ours[-1].created)} ago", fix)


def proposal_issues(labelled: list[Issue], search: Callable[[], list[Issue]]) -> list[Issue]:
    """The open proposals: by their label, and always by the title search too, for one opened
    before the label (shipmill labels each on its next update), one issue once by number"""
    seen = {i.number for i in labelled}
    return labelled + [i for i in search() if i.number not in seen]


def proposal_rows(issues: list[Issue], caller: str, held: bool, repo: str, proposal: Pairs) -> list[WatchRow]:
    """The open proposal issues shipmill operate opens for a deploy that waits on approval,
    read from the `propose deploy=` and `tag` pairs their bodies open with (spec 160); the fix is
    the detail's approve command, naming the repo. The environment comes from the issue's body,
    which anyone can write on an issue the title search finds, so a name no environment can have
    never reaches the fix (D-16). proposal reads the pairs from a body"""
    rows = []
    for issue in issues:
        found = proposal(issue.body)
        if found is None or found.deploy is None:
            continue
        env = found.deploy
        approve = f"gh workflow run {caller} -f approve={env} -f dry-run=false"
        first = f"close the {HOLD} issues, then " if held else ""
        detail = f"#{issue.number} {found.tag.text if found.tag else issue.title}: {first}{approve}"
        if ENVIRONMENT_NAME.fullmatch(env):
            fix = f"{first}gh workflow run {caller} -R {repo} -f approve={env} -f dry-run=false"
        else:
            n = issue.number
            fix = f"check proposal #{n} by hand, it names no environment: gh issue view {n} -R {repo}"
        rows.append(made("PROMOTION_DUE", env, detail, fix))
    return rows


def bake_start(current: Current) -> dt.datetime | None:
    """When the current healthy stretch began, as shipmill operate counts it: from the first
    success, but after a failed health check from the first health status that followed it;
    None while the newest check failed"""
    ours = [s for s in current.statuses if s.description.startswith(HEALTH_PREFIX)]
    failures = [s for s in ours if s.state == "failure"]
    if not failures:
        return min(s.created for s in current.statuses if s.state == "success")
    recovered = [s for s in ours if s.id > failures[-1].id]
    return recovered[0].created if recovered else None


def unpromoted_row(
    env: Promotes,
    source: Current | None,
    target: Current | None,
    deployments: list[Deployment],
    idle: str | None,
    held: bool,
    command: str,
    now: dt.datetime,
    fix: str,
) -> WatchRow | None:
    """A `from` environment that operate would promote, or propose promoting, now if it ran:
    its source baked a release, the environment is behind it and never tried it, and its
    deploy autonomy isn't observe. With operate running, its proposal issue or its deploy is
    the signal instead; with it idle, no proposal issue ever opens, so this row stands in.
    command is the detail's way to run operate, and fix the same as one line naming the repo"""
    if env.source is None or idle is None or source is None or env.deploy == "observe":
        return None  # observe never promotes, nor proposes
    wanted = version_key(source.tag)
    if wanted is None:
        return None  # operate promotes only a deployment whose ref names a release tag
    on = version_key(target.tag) if target else None
    if on is not None and on >= wanted:
        return None
    if any(d.ref.removeprefix("refs/tags/") == source.tag for d in deployments):
        return None  # tried there already, in any state: operate deploys a release once
    since = bake_start(source)
    if since is None or now - since < dt.timedelta(minutes=env.bake_minutes):
        return None
    healthy = f"{source.tag} healthy on {env.source} for {age(now - since)}"
    if env.deploy == "act" and not held:
        would = f"operate would promote {source.tag} to {env.name} ({healthy})"
    else:  # propose, or act under the hold: operate opens a proposal issue
        after = f" after the {HOLD} issues close" if held else ""
        approve = f"approve with `shipmill operate --approve {env.name}` once it runs{after}"
        would = f"operate would propose promoting {source.tag} to {env.name} ({approve}; {healthy})"
    return made("PROMOTION_DUE", env.name, f"{would}, but {idle}; {command}", fix)


def operate_start(caller: tuple[str, bool] | None, repo: str, repo_dir: Path) -> tuple[str, str]:
    """How an idle operate runs once: the words a PROMOTION_DUE detail ends with, and the fix
    as one line naming the repo and the checkout"""
    if caller:
        command = f"run it once: gh workflow run {caller[0]} -f dry-run=false"
        return command, f"gh workflow run {caller[0]} -R {repo} -f dry-run=false"
    written = f"shipmill --repo {shlex.quote(str(repo_dir))} init --operate"
    fix = f"{written}, land it, then run it once: gh workflow run operate.yml -R {repo} -f dry-run=false"
    return "write one with `shipmill init --operate`, then run it once", fix


DEPLOYMENTS_FORBIDDEN = "DEPLOYMENTS_FORBIDDEN"


def deployments_forbidden_row(repo: str, unread: list[str]) -> WatchRow:
    """DEPLOYMENTS_FORBIDDEN (#973): one notice per repo naming the environments whose
    deployments GitHub refused the token's App (no deployments: read), so their UNHEALTHY and
    PROMOTION_DUE rows weren't read this pass; never an action nor an agent's"""
    names = ", ".join(unread)
    detail = f"the GitHub App lacks deployments: read, so {names} went unread: no health or promotion check"
    fix = (
        f"the App lacks deployments: read on {repo}: grant it in the App's settings and accept it on the"
        " installation (shipmill/shipmill#968)"
    )
    return made(DEPLOYMENTS_FORBIDDEN, repo, detail, fix)


def postmortem_named(texts: list[str], repo: str) -> set[int]:
    """The incidents of the repo that the postmortems name, by number"""
    named = set()
    for text in texts:
        for url_repo, url_number, short_repo, number in POSTMORTEM_NAMES.findall(text):
            owner_repo = url_repo or short_repo or repo  # a plain #N is the repo's own
            if owner_repo.lower() == repo.lower():
                named.add(int(url_number or number))
    return named


def postmortem_rows(issues: list[Issue], label: str, texts: list[str], repo: str, now: dt.datetime) -> list[WatchRow]:
    """A closed incident that no postmortem names; an open one isn't due yet, and one closed
    as not planned or as a duplicate was no incident"""
    named = postmortem_named(texts, repo)
    rows = []
    for i in issues:
        if label not in i.labels or i.closed is None or i.state_reason not in POSTMORTEM_REASONS or i.number in named:
            continue
        missing = f"no {POSTMORTEMS}/*.md names it (Incident: {repo}#{i.number})"
        line = f"Incident: {repo}#{i.number}"
        draft = f"{skill_fix('github-ship-watch', repo)} (drafts the postmortem with its {line} line)"
        rows.append(
            made("POSTMORTEM_DUE", f"#{i.number}", f"{i.title}; closed {age(now - i.closed)} ago, {missing}", draft)
        )
    return rows


# -- workflows and settings -------------------------------------------------------------------


@dataclass(frozen=True)
class ActiveRun:
    """A workflow run of any workflow, as the RUNS_ACTIVE row shows it"""

    workflow: str
    status: str
    event: str
    branch: str
    created: dt.datetime
    url: str
    id: int


@dataclass(frozen=True)
class Job:
    """A job of an active run, as its RUNS_ACTIVE row names it (#1014)"""

    name: str
    status: str
    started: dt.datetime | None


def active_rows(
    runs: list[ActiveRun], now: dt.datetime, jobs: Callable[[ActiveRun], list[Job] | None]
) -> list[WatchRow]:
    """The queued and running workflow runs, oldest first, each with what its jobs do (#1014):
    a run queued behind another's job on the one runner reads no job started, not a stall"""
    return [
        made(
            "RUNS_ACTIVE",
            r.workflow,
            f"{r.status} {age(now - r.created)}: {r.event} on {r.branch}, {r.url}; {jobs_note(jobs(r))}",
        )
        for r in sorted(runs, key=lambda r: r.created)
        if r.status in ACTIVE
    ]


def jobs_note(jobs: list[Job] | None) -> str:
    """What a run's jobs do: the running ones with their starts, else whether any started;
    None, jobs GitHub wouldn't show, reads unreadable, never a guess"""
    if jobs is None:
        return "jobs unreadable"
    running = [j for j in jobs if j.status == "in_progress"]
    if running:
        return "running: " + ", ".join(f"{j.name} since {clock(j.started)}" for j in running)
    if any(j.status == "completed" for j in jobs):
        return "no job running"
    return "no job started"


def clock(at: dt.datetime | None) -> str:
    """A job's start as HH:MM UTC; a running job without one is GitHub's answer refused"""
    if at is None:
        raise WatchRefused("gh api .../jobs listed an in_progress job with no started_at")
    return at.astimezone(dt.UTC).strftime("%H:%M UTC")


def settings_rows(repo: str, delete_on_merge: object) -> list[WatchRow]:
    """The repo settings the pipeline relies on, from `gh repo view`; a value that isn't a
    boolean is refused, never guessed"""
    if not isinstance(delete_on_merge, bool):
        raise WatchRefused(f"gh repo view {repo}: deleteBranchOnMerge is {delete_on_merge!r}, not a boolean")
    if delete_on_merge:
        return []
    fix = f"gh repo edit {repo} --delete-branch-on-merge"
    return [made("BRANCH_DELETE_OFF", repo, f"merged PR branches stay on GitHub; turn it on: {fix}", fix)]
