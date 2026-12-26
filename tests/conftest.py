import copy
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import ModuleType
from typing import Concatenate

import pytest

from shipmill.agent_marker import marked
from shipmill.autonomy import HOLD_LABEL
from shipmill.config import CONFIG_PATH, config_path
from shipmill.domain.gate.worktrees import BranchPull, EndedPull
from shipmill.errors import ReleaseError
from shipmill.github import (
    LABELLED_LIMIT,
    Deployment,
    DeploymentState,
    DeploymentStatus,
    Forbidden,
    Issue,
    IssueClose,
    LabelledItems,
    MergeMethods,
    Milestone,
    MilestoneIssues,
    OpenMilestone,
    Outcome,
    RepoLabel,
    RunState,
    ShippedPull,
    WorkflowRun,
)
from shipmill.host.git import Git
from shipmill.label_waits import LabelWaits
from shipmill.leaks import PRIVATE_FILE
from shipmill.model import Labels
from shipmill.policy import Policy

from . import selection, testmap
from .shards import Shard

type MadeItems = pytest.Item | pytest.Collector | list[pytest.Item | pytest.Collector] | None

POLICY = """\
name = "demo"
mode = "release"
branch = "main"
version_files = "pyproject"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added", "Changed"]
patch = ["Fixed"]

[lanes.dev]
quiet_minutes = 30

[lanes.rc]
schedule = ["daily 07:00 UTC"]
github_release = true

[lanes.stable]
promote_from = "rc"
schedule = ["Mon 07:00 UTC"]
github_release = true
dispatch = ["publish.yml"]

[lanes.hotfix]
github_release = true

[[version_lines]]
file = "README.md"
pattern = 'demo \\S+$'
replace = "demo {version}"
"""

CHANGELOG = """\
# Changelog

## [Unreleased]

## [1.0.0] - 2026-09-01

### Added

- The first release

[Unreleased]: https://github.com/o/demo/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/o/demo/releases/tag/v1.0.0
"""

PYPROJECT = """\
[project]
name = "demo"
version = "1.0.0"
"""

UV_LOCK = """\
version = 1

[[package]]
name = "demo"
version = "1.0.0"
source = { editable = "." }
"""

# A fixed timeline: the fixture's 1.0.0 is a month before T0, a Monday
T0 = dt.datetime(2026, 10, 5, tzinfo=dt.UTC)


def at_day(days: float, hour: int = 8) -> dt.datetime:
    """days after T0 at hour:00 UTC"""
    return T0 + dt.timedelta(days=days, hours=hour)


def guarded_home(home: Path) -> Path:
    """home, made when missing, holding the private file, empty as `touch` leaves a new one:
    `shipmill gh` refuses a public write from an [agents] checkout without it (S-081-19, D-102)"""
    path = home / PRIVATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return home


@dataclass
class FakePulls:
    """The pull requests judging a repository's worktrees reads (`domain.gate.worktrees.TreePulls`)"""

    pulls: list[BranchPull] = field(default_factory=list)  # the open ones
    pulls_error: str = ""  # when set, listing the open ones fails with it, as gh would
    merged: list[EndedPull] = field(default_factory=list)  # merged ones, and those closed unmerged
    merged_error: str = ""  # when set, reading the merged ones fails with it, as gh would
    merged_reads: list[tuple[str, ...]] = field(default_factory=list)  # each read's branch names, then its `#<number>`s

    def open(self) -> list[BranchPull]:
        if self.pulls_error:
            raise ReleaseError(f"gh pr list failed: {self.pulls_error}")
        return sorted(self.pulls, key=lambda p: p.number)

    def ended(self, branches: Sequence[str], numbers: Sequence[int] = ()) -> list[EndedPull]:
        if not branches and not numbers:
            return []
        self.merged_reads.append((*branches, *(f"#{n}" for n in numbers)))
        if self.merged_error:
            raise ReleaseError(f"gh api graphql failed: {self.merged_error}")
        found = (p for p in self.merged if p.head in branches or p.number in numbers)
        return sorted(found, key=lambda p: p.number)


@dataclass
class FakeGitHub:
    blockers: list[str] = field(default_factory=list)
    holds: list[str] = field(default_factory=list)  # open shipmill-hold issues, '#N title'
    issues: dict[int, Issue] = field(default_factory=dict)  # issues shipmill opened, by number
    edits: int = 0  # update_issue calls
    labels: dict[int, tuple[str, ...]] = field(default_factory=dict)  # the labels of issues shipmill opened
    comments: dict[int, list[str]] = field(default_factory=dict)  # by issue, oldest first
    labels_read: list[str] = field(default_factory=list)
    milestones: dict[str, Milestone] = field(default_factory=dict)
    milestone_error: str = ""  # when set, reading a milestone fails with it, as gh would
    milestone_lists: dict[str, MilestoneIssues] = field(default_factory=dict)  # by title
    milestone_reads: list[str] = field(default_factory=list)  # the titles milestone_issues read
    open: list[OpenMilestone] = field(default_factory=list)  # the open milestones
    open_reads: int = 0  # open_milestones calls
    # each milestone write in turn: ("close", milestone number) or ("#<issue>", milestone number)
    milestone_writes: list[tuple[str, int]] = field(default_factory=list)
    milestone_write_error: str = ""  # when set, a milestone write fails with it, as gh would
    closes: dict[int, IssueClose] = field(default_factory=dict)  # how issues closed, by number
    close_reads: list[tuple[int, ...]] = field(default_factory=list)  # the numbers of each issue_closes call
    apps: dict[str, int] = field(default_factory=dict)  # App ids by slug
    merges: dict[int, str] = field(default_factory=dict)
    releases: list[tuple[str, str, str, bool]] = field(default_factory=list)
    dispatched: list[tuple[str, str, str | None, dict[str, str]]] = field(default_factory=list)
    branch_moves: list[tuple[str, str]] = field(default_factory=list)  # each move_branch call: (branch, sha)
    closed: dict[int, str] = field(default_factory=dict)  # issues closed, with their comment
    closed_issues: dict[int, Issue] = field(default_factory=dict)
    now: dt.datetime = T0  # when a status written now is created
    envs: dict[str, list[Deployment]] = field(default_factory=dict)  # deployments by environment, newest first
    statuses: dict[int, list[DeploymentStatus]] = field(default_factory=dict)  # by deployment, oldest first
    status_writes: list[tuple[int, DeploymentState, str]] = field(default_factory=list)
    runs: list[tuple[str, str, WorkflowRun]] = field(default_factory=list)  # (workflow, ref, run), as dispatched
    scan_limit: int = 500  # the newest open issues find_issue reads, as gh lists them
    active: dict[str, list[WorkflowRun]] = field(default_factory=dict)  # unfinished runs by workflow file
    actions_error: str = ""  # when set, listing runs fails with it: Forbidden when it holds "(HTTP 403)"
    # what each read of a run gives, by run id, in turn; the last stays. A run without any passed.
    # An error is raised, as a 404 (Missing) for a run GitHub doesn't serve yet
    run_states: dict[int, list[RunState | ReleaseError]] = field(default_factory=dict)
    run_reads: list[int] = field(default_factory=list)  # the run id of each run_state call
    no_run_url: bool = False  # dispatch names no run, as a gh too old to print its URL
    repo_labels: set[str] = field(default_factory=set)  # the repository's labels, as label_names reads them
    label_reads: int = 0  # label_names calls
    label_descriptions: dict[str, str] = field(default_factory=dict)  # repo_labels' descriptions, '' when absent
    described_reads: int = 0  # described_labels calls (spec 128)
    described_error: str = ""  # when set, described_labels fails with it, as gh would
    labelled: dict[str, tuple[int, ...]] = field(default_factory=dict)  # open items by label, as open_labelled reads
    labelled_reads: list[str] = field(default_factory=list)  # the label of each open_labelled call
    waits: LabelWaits = field(default_factory=lambda: LabelWaits("o/demo"))  # label_waits' answer (spec 126)
    waits_reads: int = 0  # label_waits calls
    waits_login: str | None = None  # the bot_login of the last label_waits call (D-62)
    shipped: list[ShippedPull] = field(default_factory=list)  # merged pull requests shipped_pulls reads
    shipped_reads: list[dt.datetime] = field(default_factory=list)  # the since of each shipped_pulls call
    shipped_error: str = ""  # when set, reading the shipped pull requests fails with it
    allowed: MergeMethods = MergeMethods(squash=True, merge=True)  # the repo's merge settings (spec 072)
    allowed_error: str = ""  # when set, reading the merge settings fails with it, as gh would
    bodies: dict[int, str] = field(default_factory=dict)  # pull request bodies by number, as pull_body reads them
    body_reads: list[int] = field(default_factory=list)  # the number of each pull_body call
    outcomes: list[Outcome] = field(default_factory=list)  # the expedite-labelled issues (spec 070)
    outcome_reads: list[dt.datetime] = field(default_factory=list)  # the since of each expedite_outcomes call
    outcomes_error: str = ""  # when set, reading the expedite outcomes fails with it

    def pull_body(self, number: int) -> str:
        self.body_reads.append(number)
        if number not in self.bodies:
            raise ReleaseError(f"gh api -X GET repos/o/demo/issues/{number} failed: Not Found (HTTP 404)")
        return self.bodies[number]

    def deploy(self, environment: str, ref: str, at: dt.datetime, *states: DeploymentState) -> int:
        """Record a deployment of ref, with its statuses one minute apart from at; its id"""
        number = 1000 + sum(len(d) for d in self.envs.values())
        self.envs.setdefault(environment, []).insert(0, Deployment(number, ref, "0" * 40, at))
        self.statuses[number] = []
        for i, state in enumerate(states):
            self._status(number, state, "", at + dt.timedelta(minutes=i))
        return number

    def _status(self, deployment: int, state: DeploymentState, description: str, at: dt.datetime) -> None:
        number = 1 + sum(len(s) for s in self.statuses.values())
        self.statuses[deployment].append(DeploymentStatus(number, state, at, description))

    def open_issues(self, label: str) -> list[str]:
        self.labels_read.append(label)
        if label == HOLD_LABEL:
            return list(self.holds)
        if label == "release-blocker":
            return list(self.blockers)
        return [f"#{n} {i.title}" for n, i in sorted(self.issues.items()) if label in self.labels.get(n, ())]

    def milestone(self, title: str) -> Milestone | None:
        if self.milestone_error:
            raise ReleaseError(self.milestone_error)
        return self.milestones.get(title)

    def open_milestones(self) -> list[OpenMilestone]:
        self.open_reads += 1
        return sorted(self.open, key=lambda m: m.number)

    def milestone_issues(self, title: str) -> MilestoneIssues:
        self.milestone_reads.append(title)
        return self.milestone_lists.get(title, MilestoneIssues("o/demo", ()))

    def close_milestone(self, number: int) -> None:
        self.milestone_writes.append(("close", number))
        if self.milestone_write_error:
            raise ReleaseError(f"gh api -X PATCH failed: {self.milestone_write_error}")
        self.open = [m for m in self.open if m.number != number]

    def set_milestone(self, issue: int, milestone: int) -> None:
        self.milestone_writes.append((f"#{issue}", milestone))
        if self.milestone_write_error:
            raise ReleaseError(f"gh api -X PATCH failed: {self.milestone_write_error}")

    def issue_closes(self, numbers: Sequence[int]) -> list[IssueClose]:
        self.close_reads.append(tuple(numbers))
        missing = [n for n in numbers if n not in self.closes]
        if missing:
            raise ReleaseError(f"gh api graphql failed: Could not resolve to an Issue with the number of {missing[0]}")
        return [self.closes[n] for n in sorted(set(numbers))]

    def app_id(self, slug: str) -> int:
        return self.apps[slug]

    def merge_commit(self, pr: int) -> str:
        return self.merges[pr]

    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None:
        self.releases.append((tag, title, notes, prerelease))

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        self.dispatched.append((workflow, ref, tag, dict(inputs or {})))
        self.runs.append((workflow, ref, WorkflowRun(len(self.runs) + 1, "queued", self.now)))
        return None if self.no_run_url else f"https://github.com/o/demo/actions/runs/{len(self.runs)}"

    def move_branch(self, branch: str, sha: str) -> None:
        self.branch_moves.append((branch, sha))

    def run_state(self, run: int) -> RunState:
        self.run_reads.append(run)
        states = self.run_states.get(run, [RunState("completed", "success")])
        state = states.pop(0) if len(states) > 1 else states[0]
        if isinstance(state, ReleaseError):
            raise state
        return state

    def workflow_runs(self, workflow: str, ref: str) -> list[WorkflowRun]:
        return [run for w, r, run in reversed(self.runs) if (w, r) == (workflow, ref)]

    def find_issue(self, marker: str) -> Issue | None:
        newest = sorted(self.issues.values(), key=lambda i: -i.number)[: self.scan_limit]
        hits = [i for i in newest if marker in i.body]
        return min(hits, key=lambda i: i.number) if hits else None

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        number = 100 + len(self.issues) + len(self.closed)
        self.issues[number] = Issue(number, title, marked(body))  # as GhCli writes it (spec 050)
        self.labels[number] = tuple(labels)
        return number

    def comment_issue(self, number: int, body: str) -> None:
        assert number in self.issues, f"#{number} is not open"
        self.comments.setdefault(number, []).append(body)

    def labelled_issues(self, label: str) -> list[Issue]:
        found = [
            replace(i, labels=Labels.of(self.labels.get(i.number, ())))
            for i in (*self.issues.values(), *self.closed_issues.values())
        ]
        return sorted((i for i in found if label in i.labels), key=lambda i: -i.number)

    def open_labelled_issues(self, label: str) -> list[Issue]:
        return sorted(
            (i for i in self.issues.values() if label in self.labels.get(i.number, ())), key=lambda i: -i.number
        )

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self.issues[number] = Issue(number, title, marked(body))  # as GhCli writes it (spec 050)
        have = self.labels.get(number, ())
        self.labels[number] = (*have, *(label for label in labels if label not in have))
        self.edits += 1

    def remove_label(self, number: int, label: str) -> None:
        assert label in self.labels.get(number, ()), f"#{number} has no {label} label"
        self.labels[number] = tuple(have for have in self.labels[number] if have != label)

    def label_names(self) -> frozenset[str]:
        self.label_reads += 1
        return frozenset(self.repo_labels)

    def label_waits(self, bot_login: str | None = None) -> LabelWaits:
        self.waits_reads += 1
        self.waits_login = bot_login
        return self.waits

    def described_labels(self) -> tuple[RepoLabel, ...]:
        self.described_reads += 1
        if self.described_error:
            raise ReleaseError(f"gh api --paginate repos/o/demo/labels failed: {self.described_error}")
        return tuple(RepoLabel(name, self.label_descriptions.get(name, "")) for name in sorted(self.repo_labels))

    def open_labelled(self, label: str) -> LabelledItems:
        self.labelled_reads.append(label)
        numbers = sorted(self.labelled.get(label, ()))
        return LabelledItems(tuple(numbers[:LABELLED_LIMIT]), len(numbers))

    def merge_methods(self) -> MergeMethods:
        if self.allowed_error:
            raise ReleaseError(f"gh api -X GET failed: {self.allowed_error}")
        return self.allowed

    def close_issue(self, number: int, comment: str) -> None:
        self.closed_issues[number] = replace(self.issues.pop(number), closed_at=self.now)
        self.closed[number] = comment

    def deployments(self, environment: str) -> list[Deployment]:
        return list(self.envs.get(environment, []))

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        return list(self.statuses[deployment])

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        self.status_writes.append((deployment, state, description))
        self._status(deployment, state, description, self.now)

    def active_runs(self, workflow: str) -> list[WorkflowRun]:
        if "(HTTP 403)" in self.actions_error:
            raise Forbidden(f"gh api -X GET failed: {self.actions_error}")
        if self.actions_error:
            raise ReleaseError(f"gh api -X GET failed: {self.actions_error}")
        return sorted(self.active.get(workflow, []), key=lambda r: -r.id)

    def shipped_pulls(self, since: dt.datetime) -> list[ShippedPull]:
        self.shipped_reads.append(since)
        if self.shipped_error:
            raise ReleaseError(f"gh api graphql failed: {self.shipped_error}")
        return sorted(self.shipped, key=lambda p: p.number)

    def expedite_outcomes(self, since: dt.datetime) -> list[Outcome]:
        self.outcome_reads.append(since)
        if self.outcomes_error:
            raise ReleaseError(f"gh api graphql failed: {self.outcomes_error}")
        return sorted(self.outcomes, key=lambda o: o.number)


@dataclass
class Repo:
    root: Path
    git: Git
    github: FakeGitHub

    @property
    def policy(self) -> Policy:
        return Policy.load(config_path(self.root))

    @property
    def policy_file(self) -> str:
        """The policy file shipmill reads here, relative to the root"""
        return str(config_path(self.root).relative_to(self.root))

    def at(self, when: dt.datetime) -> None:
        """Make the next commits and tags carry this time"""
        stamp = when.isoformat()
        self.git.env = {"GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp}

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def read(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8")

    def merge(self, pr: int, heading: str, entry: str, path: str = "", text: str = "") -> str:
        """Land a pull request on main: an Unreleased entry plus an optional file change"""
        self.git.run("checkout", "-q", "main")
        self.git.run("reset", "-q", "--hard", "origin/main")
        changelog = self.read("CHANGELOG.md")
        marker = "## [Unreleased]\n\n"
        head, rest = changelog.split(marker, 1)
        block = f"### {heading}\n\n"
        line = f"- {entry} (#{pr})\n"
        rest = block + line + (rest[len(block) :] if rest.startswith(block) else "\n" + rest)
        self.write("CHANGELOG.md", head + marker + rest)
        if path:
            self.write(path, text)
        self.git.run("add", "-A")
        self.git.run("commit", "-q", "-m", f"Merge #{pr}")
        self.git.run("push", "-q", "origin", "main")
        sha = self.git.sha()
        self.github.merges[pr] = sha
        return sha

    def main_text(self, path: str) -> str:
        self.git.fetch("+refs/heads/main:refs/remotes/origin/main")
        text = self.git.show("origin/main", path)
        assert text is not None
        return text


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


# The files where git writes a repo's absolute paths: a clone's origin url, a worktree's links
PATH_FILES = frozenset({"config", ".git", "gitdir"})


def no_auto_maintenance(*repos: Path) -> None:
    """Keep git's detached auto-maintenance out of these repos: its lock files and prunes come and
    go while copy_tree copies a template, which fails the copy (seen under pytest -n auto)"""
    for repo in repos:
        for key, value in (("maintenance.auto", "false"), ("gc.auto", "0"), ("receive.autogc", "false")):
            _git("config", key, value, cwd=repo)


def copy_tree(template: Path, dest: Path) -> None:
    """Copy each entry of template into dest, moving the absolute paths git wrote from template
    to dest: a few file copies instead of the git init, clone, and commits that built it; build
    the template's repos with no_auto_maintenance"""
    dest.mkdir(parents=True, exist_ok=True)
    for entry in template.iterdir():
        if entry.is_dir():
            shutil.copytree(entry, dest / entry.name, symlinks=True)
        else:
            shutil.copy2(entry, dest / entry.name)
    old, new = f"{template}/", f"{dest}/"
    for path in dest.rglob("*"):
        if path.name in PATH_FILES and path.is_file():
            text = path.read_text(encoding="utf-8")
            if old in text:
                path.write_text(text.replace(old, new), encoding="utf-8")


@dataclass
class Templates:
    """Trees a test helper builds the same way each time, such as a checkout's `git init`, built
    once per session (per xdist worker) and copied per call: the repos fixture's way for a
    helper that takes no fixture (#3137)"""

    root: Path | None = None  # the session's folder for them, set by the templates fixture
    made: dict[object, Path] = field(default_factory=dict)  # by key

    def copy(self, dest: Path, key: object, build: Callable[[Path], None]) -> None:
        """Copy into dest the tree build made in an empty folder; build runs once per key, so it
        must make the same tree whenever it runs, and its repos' absolute paths are moved as
        copy_tree moves them"""
        if self.root is None:
            raise RuntimeError("no folder for templates: the session's templates fixture sets it")
        if key not in self.made:
            tree = Path(tempfile.mkdtemp(dir=self.root))  # a build may copy another template first
            build(tree)
            self.made[key] = tree
        copy_tree(self.made[key], dest)


TEMPLATES = Templates()

DEMO_ORIGIN = "https://github.com/romamo/demo.git"


def _inited(tree: Path, origin: str) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main", str(tree)], check=True)
    Git(tree).run("remote", "add", "origin", origin)
    at_origin_head(tree)


def at_origin_head(root: Path) -> Path:
    """root, its origin/HEAD at a commit with the working tree's config, or with none when it has none:
    what a command reads of the default branch (#3536). The other files origin/main has stay. A bare folder
    becomes a checkout; HEAD and the index of one that is stay as they are"""
    if not (root / ".git").exists():
        inited_checkout(root)
    main, path = "refs/remotes/origin/main", root / CONFIG_PATH
    name = CONFIG_PATH.as_posix().encode()
    changed = b"D %s\n" % name
    if path.is_file():
        data = path.read_bytes()
        changed = b"M 100644 inline %s\ndata %d\n%s\n" % (name, len(data), data)
    parent, when = "", "1700000000"
    if Git(root).ok("rev-parse", "--verify", "--quiet", main):  # its date too, so a walk by date goes on past it
        parent, when = f"from {main}^0\n", Git(root).run("log", "-1", "--format=%ct", main).strip()
    head = f"commit {main}\ncommitter Amy <amy@example.com> {when} +0000\ndata 6\nconfig\n{parent}"
    fed = head.encode() + changed
    subprocess.run(["git", "-C", str(root), "fast-import", "--quiet", "--force"], input=fed, check=True)
    Git(root).run("symbolic-ref", "refs/remotes/origin/HEAD", main)
    named = Git(root).run("remote", "get-url", "origin").strip() if Git(root).ok("remote", "get-url", "origin") else ""
    if named and Path(named).is_dir():  # an origin on this disk has it too, so a fetch keeps it
        Git(root).run("push", "-q", "--force", "origin", f"{main}:refs/heads/main")
    return root


def inited_checkout(root: Path, origin: str = DEMO_ORIGIN) -> Git:
    """A new checkout at root, with no commit of its own, whose origin is origin: a copy of the session's
    one per origin instead of a `git init` and `remote add` per call (#3137)"""
    TEMPLATES.copy(root, ("inited_checkout", origin), lambda tree: _inited(tree, origin))
    return Git(root)


@pytest.fixture
def tmp_checkout(tmp_path: Path) -> Path:
    """tmp_path as a git checkout, for a test whose command reads the settings of the checkout it
    runs in (#3489): `pytestmark = pytest.mark.usefixtures("tmp_checkout")` for a whole module"""
    inited_checkout(tmp_path)
    return tmp_path


@pytest.fixture(scope="session", autouse=True)
def templates(tmp_path_factory: pytest.TempPathFactory) -> Templates:
    TEMPLATES.root = tmp_path_factory.mktemp("templates")
    return TEMPLATES


@pytest.fixture(scope="session")
def repo_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The repo fixture's origin.git and work clone, built once per session (per xdist worker)"""
    base = tmp_path_factory.mktemp("repo-template")
    origin = base / "origin.git"
    _git("init", "-q", "--bare", "-b", "main", str(origin), cwd=base)
    root = base / "work"
    _git("clone", "-q", str(origin), str(root), cwd=base)
    no_auto_maintenance(origin, root)
    git = Git(root, "bot", "bot@example.com")
    r = Repo(root, git, FakeGitHub())
    r.at(T0 - dt.timedelta(days=30))
    r.write(str(CONFIG_PATH), POLICY)
    r.write("CHANGELOG.md", CHANGELOG)
    r.write("pyproject.toml", PYPROJECT)
    r.write("uv.lock", UV_LOCK)
    r.write("README.md", "# demo\n\ndemo 1.0.0\n")
    r.write("src/app.py", "VALUE = 1\n")
    git.run("checkout", "-q", "-b", "main")
    git.run("add", "-A")
    git.run("commit", "-q", "-m", "Release 1.0.0")
    git.run("tag", "-a", "v1.0.0", "-m", "demo 1.0.0")
    git.run("push", "-q", "origin", "main", "v1.0.0")
    return base


def bot_repo(root: Path, github: FakeGitHub, env: Mapping[str, str]) -> Repo:
    r = Repo(root, Git(root, "bot", "bot@example.com"), github)
    r.git.env = dict(env)
    return r


@dataclass(frozen=True)
class Built[T]:
    tree: Path
    github: FakeGitHub
    env: dict[str, str]
    value: T


@dataclass
class Repos:
    """Repo states built once per session (per xdist worker) and copied per test: a test that
    starts where other tests start copies that state instead of replaying its git commands"""

    base: Path
    template: Path  # the repo fixture's origin.git and work
    built: dict[tuple[object, str], Built[object]] = field(default_factory=dict)  # by build and repr(args)

    def fresh(self, dest: Path) -> Repo:
        """The repo fixture's state, at dest"""
        copy_tree(self.template, dest)
        r = bot_repo(dest / "work", FakeGitHub(), {})
        r.at(T0 - dt.timedelta(days=30))
        return r

    def after[**P, T](
        self, dest: Path, build: Callable[Concatenate[Repo, P], T], *args: P.args, **kwargs: P.kwargs
    ) -> tuple[Repo, T]:
        """A copy at dest of the repo fixture after build(repo, *args, **kwargs) ran on it, and
        what build returned; build runs once per arguments, so it must give the same state
        whenever it runs"""
        key = (build, repr((args, sorted(kwargs.items()))))
        if key not in self.built:
            tree = self.base / str(len(self.built))
            r = self.fresh(tree)
            value: object = build(r, *args, **kwargs)
            self.built[key] = Built(tree, r.github, dict(r.git.env), value)
        done = self.built[key]
        copy_tree(done.tree, dest)
        value = copy.deepcopy(done.value)
        return bot_repo(dest / "work", copy.deepcopy(done.github), done.env), value  # type: ignore[return-value]


@pytest.fixture(scope="session")
def repos(tmp_path_factory: pytest.TempPathFactory, repo_template: Path) -> Repos:
    return Repos(tmp_path_factory.mktemp("repos"), repo_template)


@pytest.fixture
def repo(tmp_path: Path, repos: Repos) -> Repo:
    return repos.fresh(tmp_path)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--shard",
        default=None,
        metavar="N/M",
        help="run only group N of the suite split into M (CI runs each group as its own job, #2510)",
    )
    testmap.add_option(parser)
    selection.add_option(parser)


def pytest_configure(config: pytest.Config) -> None:
    testmap.configure(config)  # records the test map under --test-map-build alone (spec 164)
    selection.configure(config)  # keeps the tests a diff can reach under --test-map-select alone, before --shard


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    """A test whose module calls the gate through tests/tick_cases.py is one of its cases (spec 173)"""
    cases = sys.modules.get(f"{__package__}.tick_cases")
    if cases is None or TEMPLATES.root is None:
        return (yield)
    record = bool(os.environ.get(cases.RECORD))
    with cases.running(cases.Case(item.nodeid, TEMPLATES.root.parent, record=record)):
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_pycollect_makeitem(
    collector: pytest.Module | pytest.Class,
) -> Generator[None, MadeItems, MadeItems]:
    """Beside each gate case with a tick that starts no session, a second item in which v2's tick decides it
    (spec 173, S-173-21)"""
    made = yield
    cases = sys.modules.get(f"{__package__}.tick_cases")
    if cases is None or os.environ.get(cases.RECORD) or not isinstance(made, list):
        return made
    return [twin for item in made for twin in with_v2(item, cases)]


def with_v2(item: pytest.Item | pytest.Collector, cases: ModuleType) -> list[pytest.Item | pytest.Collector]:
    if not isinstance(item, pytest.Function) or not cases.again_by_v2(item.nodeid):
        return [item]
    spec = getattr(item, "callspec", None)
    again = pytest.Function.from_parent(
        item.parent,
        name=f"{item.name}{cases.V2}",
        callspec=spec,
        fixtureinfo=item._fixtureinfo,
        keywords=None if spec is None else {spec.id: True},
        originalname=item.originalname,
    )
    return [item, again]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    text = config.getoption("--shard")
    if text is None:
        return
    try:
        shard = Shard.parse(text)
    except ValueError as exc:
        raise pytest.UsageError(f"--shard: {exc}") from None
    kept = [item for item in items if shard.holds(item.nodeid)]
    dropped = [item for item in items if not shard.holds(item.nodeid)]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = kept
