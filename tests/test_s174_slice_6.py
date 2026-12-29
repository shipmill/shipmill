"""Spec 174, slice 6: `prepare`, `land` and `cleanup` in v2's commands. What each refuses, what it tries again,
and the order `land` writes in public. Every push goes to a throwaway origin"""

import importlib.util
import json
import re
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.cut_text import CUT_MARK
from shipmill.domain.release.deployment import StartedRun
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.plan import Decision, Event
from shipmill.domain.release.version import Version
from shipmill.domain.release.work_branch import work_branch
from shipmill.domain.release.workflow_run import Forbidden, Missing, RunState
from shipmill.forge import pypi
from shipmill.forge.land_gh import NOTES_LIMIT, LandGh, RunReads
from shipmill.forge.person_login import UrllibWeb
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.forge.writer import AppReach
from shipmill.host.git import Git
from shipmill.ops import release_prepare
from shipmill.ops.publish_wait import Waiting
from shipmill.ops.release_land import SYNC_ATTEMPTS, Landed
from shipmill.policy.pyproject import project_name
from shipmill.store.token_files import TokenFiles

from .conftest import FakeGitHub, Repo, Repos, at_day
from .moved_commands import Ran, text
from .release_commands import release
from .release_steps import JOB, land, no_gh, prepare
from .test_app import FakeSigner, key_file
from .test_app_token import MintApi
from .test_land_as_app import APP, AS_APP, AS_JOB, FIX, GH013, SHAPES, _app_stable_unmoved, _flow, _rc
from .test_lanes import THIS_RUN, WORKFLOW_REF, _orphaned, plan
from .test_publish_first import FAILED, NOT_SERVED, PASSED, PUBLISH_FIRST, RUNNING, Clock, configure

DAY = at_day(1).date()
HUNG_UP = "fatal: the remote end hung up unexpectedly"


@dataclass
class Fault:
    """What happens to the next `times` pushes to `ref`: `before` runs, then the push goes out when `lands`,
    and git reports `error` either way; with no error the push is an ordinary one"""

    ref: str
    times: int = 1
    error: str = HUNG_UP
    lands: bool = False
    before: Callable[[], object] = lambda: None


class FaultyGit(Git):
    """A real Git whose pushes can fail, each written to `log` as `push <ref>`"""

    def __init__(self, repo: Repo, log: list[str], *faults: Fault) -> None:
        super().__init__(repo.root, "bot", "bot@example.com")
        self.env = dict(repo.git.env)
        self.log = log
        self.faults = faults

    def push(self, *refspecs: str, config: tuple[tuple[str, str], ...] = ()) -> str:
        ref = refspecs[-1].rpartition(":")[2]
        self.log.append(f"push {ref}")
        for fault in self.faults:
            if fault.ref == ref and fault.times:
                fault.times -= 1
                fault.before()
                if fault.error and not fault.lands:
                    return fault.error
                return super().push(*refspecs, config=config) or fault.error
        return super().push(*refspecs, config=config)


@dataclass
class LoggedHub(FakeGitHub):
    """GitHub that writes each release and each start of a workflow to the same `log`"""

    log: list[str] = field(default_factory=list)

    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None:
        self.log.append(f"release {tag}")
        super().create_release(tag, title, notes, prerelease)

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        self.log.append(f"start {workflow}")
        return super().dispatch(workflow, ref, tag, inputs)

    def run_state(self, run: int) -> RunState:
        self.log.append(f"read run {run}")
        return super().run_state(run)


@dataclass(frozen=True)
class Commit:
    """A release commit on its work branch, as `land` is given it"""

    lane: Lane
    version: Version
    sha: str
    base: str

    @property
    def argv(self) -> list[str]:
        words = ["--lane", self.lane.value, "--version", str(self.version), "--sha", self.sha]
        return [*words, "--base", self.base, "--date", str(DAY)]


def prepared(repo: Repo, decision: Decision) -> Commit:
    assert decision.lane is not None and decision.version is not None, decision.reason
    done = prepare(
        repo.git, repo.policy, decision.lane, decision.version, decision.base, DAY, decision.merges, decision.prs,
        commit=True, push=True,
    )  # fmt: skip
    return Commit(decision.lane, decision.version, done.sha, decision.base)


def shaped(repos: Repos, tmp_path: Path, shape: str) -> tuple[Repo, Commit]:
    """A copy of the shape's repo, its release commit on the work branch"""

    def build(repo: Repo) -> Commit:
        return prepared(repo, SHAPES[shape](repo))

    return repos.after(tmp_path, BUILT.setdefault(shape, build))


BUILT: dict[str, Callable[[Repo], Commit]] = {}
"""One build a shape, so `Repos` builds each once"""


@dataclass
class Landing:
    """One `land` of a commit, with everything it did in public in `log`"""

    repo: Repo
    commit: Commit
    faults: tuple[Fault, ...] = ()
    log: list[str] = field(default_factory=list)
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.hub = LoggedHub(log=self.log)

    def pypi(self, url: str) -> int:
        self.log.append("ask PyPI")
        return self.clock.pypi(url)

    def run(self) -> Landed:
        git = FaultyGit(self.repo, self.log, *self.faults)
        waiting = Waiting(self.pypi, self.clock.clock, self.clock.sleep, timeout=60.0, poll=15.0)
        c = self.commit
        return land(
            git, self.repo.policy, self.hub, c.lane, c.version, c.sha, c.base, DAY, waiting=waiting
        )  # fmt: skip

    def refused(self) -> str:
        with pytest.raises(ShipmillError) as caught:
            self.run()
        return str(caught.value)


def origin(repo: Repo) -> str:
    return repo.git.run("ls-remote", "origin")


def commit_on(repo: Repo, branch: str, files: Mapping[str, str | None] | None = None) -> str:
    """A commit on origin's branch made without the checkout, as another person's merge is: the files written,
    or deleted where None"""
    git = Git(repo.root, "someone", "someone@example.com")
    git.env = dict(repo.git.env) | {"GIT_INDEX_FILE": str(repo.root / ".git" / "another-index")}
    git.fetch(f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    git.run("read-tree", f"origin/{branch}")
    for path, said in (files or {"theirs.txt": "a merge\n"}).items():
        if said is None:
            git.run("update-index", "--force-remove", path)
        else:
            blob = git.run("hash-object", "-w", "--stdin", stdin=said.encode()).strip()
            git.run("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
    tree = git.run("write-tree").strip()
    sha = git.run("commit-tree", tree, "-p", f"origin/{branch}", "-m", "Their merge").strip()
    assert git.push(f"{sha}:refs/heads/{branch}") == ""
    return sha


def refuse_pushes(repo: Repo, why: str) -> None:
    """Make origin refuse every push"""
    hook = Path(repo.git.run("remote", "get-url", "origin").strip()) / "hooks" / "pre-receive"
    hook.write_text(f"#!/bin/sh\necho '{why}' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)


def test_s174_14_s174_15_the_commands_run_from_v2_and_the_old_module_is_gone() -> None:
    for name in ("prepare", "land", "cleanup"):
        assert (name,) in commands.MOVED, name
    assert importlib.util.find_spec("shipmill.land") is None


# -- S-174-14: prepare ---------------------------------------------------------------------------


def prepare_argv(decision: Decision, *more: str) -> list[str]:
    assert decision.lane is not None and decision.version is not None
    words = ["--lane", decision.lane.value, "--version", str(decision.version), "--base", decision.base]
    return [*words, "--date", str(DAY), *more]


@pytest.mark.parametrize("left", ["an edit", "a new file"])
def test_s174_14_prepare_refuses_a_checkout_with_uncommitted_changes(repos: Repos, tmp_path: Path, left: str) -> None:
    repo, decision = repos.after(tmp_path, _rc)
    repo.write("README.md" if left == "an edit" else "notes.txt", "mine\n")
    before = origin(repo)
    done = release(repo, "prepare", *prepare_argv(decision, "--push"))
    assert (done.code, done.out) == (2, "")
    assert done.err == "shipmill: the checkout has uncommitted changes; prepare stamps a clean checkout\n"
    assert origin(repo) == before


def test_s174_14_prepare_stamps_and_pushes_nothing_on_a_dry_run(repos: Repos, tmp_path: Path) -> None:
    repo, decision = repos.after(tmp_path, _rc)
    before, output = origin(repo), tmp_path / "output"
    repo.github.actions_error = "a dry run lists no runs"
    said = text(release(repo, "prepare", *prepare_argv(decision, "--github-output", str(output))))
    assert "stamped pyproject.toml\n" in said
    assert output.read_text(encoding="utf-8") == "sha=\n"
    assert origin(repo) == before
    assert 'version = "1.1.0rc1"' in repo.read("pyproject.toml")


def test_s174_14_prepare_names_the_commit_it_pushed_to_the_next_job(repos: Repos, tmp_path: Path) -> None:
    repo, decision = repos.after(tmp_path, _rc)
    output = tmp_path / "output"
    said = text(release(repo, "prepare", *prepare_argv(decision, "--push", "--github-output", str(output))))
    pushed = repo.git.remote_branch("shipmill/v1.1.0rc1")
    assert output.read_text(encoding="utf-8") == f"sha={pushed}\n"
    assert "::" not in said  # no work branch was found, so there is nothing to annotate


@pytest.mark.parametrize(
    ("active", "error", "in_actions", "why"),
    [
        ([19, 20], "", True, "another queued or in-progress run of release.yml may own it"),
        ([20], "Resource not accessible by integration (HTTP 403)", True, "grant `actions: read` to the prepare job"),
        ([20], "", False, "outside a GitHub Actions run nothing tells whether a run owns it"),
    ],
)
def test_s174_14_prepare_leaves_a_work_branch_that_may_be_in_use_and_hands_on_no_commit(
    repos: Repos, tmp_path: Path, active: list[int], error: str, in_actions: bool, why: str
) -> None:
    """D-18: the run stays green, and the empty sha skips its CI and land jobs"""
    repo, (decision, work, left) = repos.after(tmp_path, _orphaned)
    repo.github.active["release.yml"] = [StartedRun(n, "in_progress", at_day(1)) for n in active]
    repo.github.actions_error = error
    output, summary = tmp_path / "output", tmp_path / "summary"
    environ = {"GITHUB_WORKFLOW_REF": WORKFLOW_REF, "GITHUB_RUN_ID": "20"} if in_actions else {}
    argv = prepare_argv(decision, "--push", "--github-output", str(output))
    said = text(release(repo, "prepare", *argv, environ=environ | {"GITHUB_STEP_SUMMARY": str(summary)}))
    assert f"::warning title=Work branch held::{work} is on origin at {left[:12]}" in said and why in said
    assert why in summary.read_text(encoding="utf-8")
    assert output.read_text(encoding="utf-8") == "sha=\n"
    assert repo.git.remote_branch(work) == left


def test_s174_14_prepare_replaces_an_orphaned_work_branch(repos: Repos, tmp_path: Path) -> None:
    repo, (decision, work, left) = repos.after(tmp_path, _orphaned)
    repo.github.active["release.yml"] = [StartedRun(20, "in_progress", at_day(1))]
    environ = {"GITHUB_WORKFLOW_REF": WORKFLOW_REF, "GITHUB_RUN_ID": "20"}
    said = text(release(repo, "prepare", *prepare_argv(decision, "--push"), environ=environ))
    assert "::notice title=Orphaned work branch replaced::" in said
    assert repo.git.remote_branch(work) not in (left, None)


def test_s174_14_a_work_branch_that_moves_before_its_delete_is_kept(repos: Repos, tmp_path: Path) -> None:
    """The lease: another run replaced the branch after prepare found no run that owns it"""
    repo, (decision, work, left) = repos.after(tmp_path, _orphaned)
    assert decision.lane is not None and decision.version is not None
    theirs: list[str] = []
    moves = Fault(f"refs/heads/{work}", error="", before=lambda: theirs.append(commit_on(repo, work)))
    git = FaultyGit(repo, [], moves)
    with pytest.raises(
        ShipmillError, match=f"(?s)deleting the orphaned {work} at {left[:12]} was rejected: .*stale info"
    ):
        prepare(
            git, repo.policy, decision.lane, decision.version, decision.base, DAY,
            commit=True, push=True, github=repo.github, run=THIS_RUN,
        )  # fmt: skip
    assert [repo.git.remote_branch(work)] == theirs


def test_s174_14_a_refused_push_of_the_work_branch_stops_prepare(repos: Repos, tmp_path: Path) -> None:
    repo, decision = repos.after(tmp_path, _rc)
    refuse_pushes(repo, "closed for the holidays")
    output = tmp_path / "output"
    done = release(repo, "prepare", *prepare_argv(decision, "--push", "--github-output", str(output)))
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith("shipmill: pushing shipmill/v1.1.0rc1 was rejected: ")
    assert "closed for the holidays" in done.err
    assert not output.exists()


def test_3799_a_push_of_the_work_branch_that_landed_although_git_reported_an_error_is_done(
    repos: Repos, tmp_path: Path
) -> None:
    """As a push stopped at its limit may have: the orphan's delete, then the push of this run's own commit"""
    repo, (decision, work, left) = repos.after(tmp_path, _orphaned)
    assert decision.lane is not None and decision.version is not None
    git = FaultyGit(repo, [], Fault(f"refs/heads/{work}", times=2, lands=True))
    done = prepare(
        git, repo.policy, decision.lane, decision.version, decision.base, DAY,
        commit=True, push=True, github=repo.github, run=THIS_RUN,
    )  # fmt: skip
    assert done.pushed and done.found == left
    assert repo.git.remote_branch(work) == done.sha


@pytest.mark.parametrize(("flag", "value"), [("--prs", "12,x"), ("--run-id", "20")])
def test_s174_14_prepare_refuses_a_malformed_argument(repos: Repos, tmp_path: Path, flag: str, value: str) -> None:
    repo, decision = repos.after(tmp_path, _rc)
    before = origin(repo)
    done = release(repo, "prepare", *prepare_argv(decision, "--push", flag, value))
    assert (done.code, done.out) == (2, "") and done.err.startswith("shipmill: ")
    assert origin(repo) == before


# -- S-174-14: cleanup ---------------------------------------------------------------------------


def test_s174_14_cleanup_deletes_the_work_branch_whatever_the_config_says(repos: Repos, tmp_path: Path) -> None:
    """land.yml runs it whatever happened and gives it no token"""
    repo, commit = shaped(repos, tmp_path, "rc")
    (repo.root / repo.policy_file).write_text("not = [toml", encoding="utf-8")
    assert text(release(repo, "cleanup", "--version", str(commit.version))) == "deleted the work branch\n"
    assert repo.git.remote_branch(work_branch(commit.version)) is None
    assert text(release(repo, "cleanup", "--version", str(commit.version))) == "no work branch to delete\n"


def test_s174_14_cleanup_says_a_refused_delete(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "rc")
    refuse_pushes(repo, "closed for the holidays")
    done = release(repo, "cleanup", "--version", str(commit.version))
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith("shipmill: deleting shipmill/v1.1.0rc1 was rejected: ")


def test_3800_cleanup_leaves_a_work_branch_another_run_replaced(repos: Repos, tmp_path: Path) -> None:
    """Run A's cleanup, run again after run B found A's branch orphaned (D-18) and pushed its own there"""
    repo, commit = shaped(repos, tmp_path, "rc")
    work = work_branch(commit.version)
    theirs = commit_on(repo, work)
    argv = ("--version", str(commit.version), "--sha", commit.sha)
    said = text(release(repo, "cleanup", *argv))
    assert repo.git.remote_branch(work) == theirs
    assert said == f"left {work} alone: another run replaced it, at {theirs[:12]}, not {commit.sha[:12]}\n"


def test_3800_cleanup_deletes_the_work_branch_at_its_own_commit(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "rc")
    argv = ("--version", str(commit.version), "--sha", commit.sha)
    assert text(release(repo, "cleanup", *argv)) == "deleted the work branch\n"
    assert repo.git.remote_branch(work_branch(commit.version)) is None
    assert text(release(repo, "cleanup", *argv)) == "no work branch to delete\n"


def _handed_on(repo: Repo, decision: Decision, output: Path, **given: Any) -> str:
    """The sha prepare hands to land.yml's `sha` input, as release.yml passes it from job to job"""
    argv = prepare_argv(decision, "--push", "--merges", " ".join(decision.merges), "--github-output", str(output))
    text(release(repo, "prepare", *argv, "--prs", ",".join(str(n) for n in decision.prs), **given))
    [line] = output.read_text(encoding="utf-8").splitlines()
    return line.removeprefix("sha=")


def _dev(repo: Repo) -> Decision:
    repo.merge(1, "Added", "Feature A")
    return plan(repo, at_day(1), event=Event.MANUAL, lane=Lane.DEV)


@pytest.mark.parametrize("shape", ["dev", *SHAPES])
def test_3800_the_sha_prepare_hands_on_is_the_work_branchs_head_in_every_lane(
    repos: Repos, tmp_path: Path, shape: str
) -> None:
    """Else the lease never matches and every release leaves its branch"""
    repo, decision = repos.after(tmp_path, _dev if shape == "dev" else SHAPES[shape])
    assert decision.lane is not None and decision.version is not None
    assert decision.lane.value == shape.split()[0]
    work, sha = work_branch(decision.version), _handed_on(repo, decision, tmp_path / "output")
    assert repo.git.remote_branch(work) == sha
    argv = ("--version", str(decision.version), "--sha", sha)
    assert text(release(repo, "cleanup", *argv)) == "deleted the work branch\n"


def test_3800_a_whole_rerun_hands_on_the_commit_it_replaced_the_branch_with(repos: Repos, tmp_path: Path) -> None:
    """Every job again: prepare finds the first attempt's branch, which no other run owns, and pushes its own"""
    repo, decision = repos.after(tmp_path, _rc)
    assert decision.version is not None
    first = _handed_on(repo, decision, tmp_path / "first")
    repo.github.active["release.yml"] = [StartedRun(20, "in_progress", at_day(1))]
    environ = {"GITHUB_WORKFLOW_REF": WORKFLOW_REF, "GITHUB_RUN_ID": "20"}
    repo.git.env = repo.git.env | {"GIT_COMMITTER_DATE": at_day(2).isoformat()}
    second = _handed_on(repo, decision, tmp_path / "second", environ=environ)
    work = work_branch(decision.version)
    assert repo.git.remote_branch(work) == second != ""
    text(release(repo, "cleanup", "--version", str(decision.version), "--sha", second))
    assert repo.git.remote_branch(work) is None and len(first) == 40


def test_3800_land_yml_hands_cleanup_the_release_commit() -> None:
    text_ = (Path(__file__).parents[1] / ".github" / "workflows" / "land.yml").read_text(encoding="utf-8")
    job = text_.split("\n  cleanup:\n", 1)[1].split("\n  upgrade:\n", 1)[0]
    assert "          SHA: ${{ inputs.sha }}\n" in job
    assert 'shipmill cleanup --version "$VERSION" --sha "$SHA"\n' in job


@pytest.mark.parametrize("known", [True, False])
def test_3800_a_work_branch_replaced_before_its_delete_is_left_alone(repos: Repos, tmp_path: Path, known: bool) -> None:
    """The lease: another run replaces the branch after cleanup read it, with or without --sha"""
    repo, commit = shaped(repos, tmp_path, "rc")
    work = work_branch(commit.version)
    theirs: list[str] = []
    moves = Fault(f"refs/heads/{work}", error="", before=lambda: theirs.append(commit_on(repo, work)))
    cleaned = release_prepare.cleanup(FaultyGit(repo, [], moves), commit.version, commit.sha if known else None)
    assert [cleaned.left] == [repo.git.remote_branch(work)] == theirs


def test_3800_a_delete_that_landed_although_git_reported_an_error_is_done(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "rc")
    work = work_branch(commit.version)
    git = FaultyGit(repo, [], Fault(f"refs/heads/{work}", lands=True))
    assert release_prepare.cleanup(git, commit.version, commit.sha).deleted
    assert repo.git.remote_branch(work) is None


# -- S-174-15: what land prints, and what it refuses before its first push -----------------------


def land_cli(repo: Repo, commit: Commit, *more: str, tty: bool = False, **given: Any) -> Ran:
    """`shipmill land` as land.yml's job runs it"""
    given = {"environ": JOB, "gh": no_gh} | given
    return release(repo, "land", *commit.argv, *more, tty=tty, **given)


@pytest.mark.parametrize("tty", [False, True])
def test_s174_15_land_prints_the_json_land_yml_reads(repos: Repos, tmp_path: Path, tty: bool) -> None:
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    printed = text(land_cli(repo, commit, tty=tty))
    found = {"tag": "v1.1.0", "placed": "main", "synced": False, "published": ["github-release", "publish.yml"]}
    assert printed == json.dumps(found, indent=2) + "\n"
    assert '"tag": ""' not in printed


def test_s174_15_s174_16_with_the_work_branch_gone_the_tag_is_empty_as_land_yml_looks_for_it(
    repos: Repos, tmp_path: Path
) -> None:
    repo, commit = shaped(repos, tmp_path, "rc")
    text(release(repo, "cleanup", "--version", str(commit.version)))
    before = origin(repo)
    printed = text(land_cli(repo, commit))
    assert '"tag": ""' in printed  # the step's grep
    assert "nothing to land: shipmill/v1.1.0rc1 is gone from origin" in json.loads(printed)["placed"]
    assert origin(repo) == before and repo.github.releases == [] and repo.github.dispatched == []


def _another_commit(repo: Repo, commit: Commit) -> Commit:
    commit_on(repo, work_branch(commit.version))
    return commit


def _another_base(repo: Repo, commit: Commit) -> Commit:
    return Commit(commit.lane, commit.version, commit.sha, repo.git.sha("v1.0.0"))


def _tag_there(repo: Repo, commit: Commit) -> Commit:
    repo.git.run("push", "-q", "origin", f"{commit.base}:refs/tags/{commit.version.tag}")
    return commit


def _own_tag_and_no_work_branch(repo: Repo, commit: Commit) -> Commit:
    _rerun(repo, commit, commit.sha)
    return commit


def _rerun(repo: Repo, commit: Commit, tagged: str | None) -> None:
    """Origin as a re-run finds it: the work branch deleted, and the version's tag, annotated as land
    writes it, at `tagged`"""
    tag = commit.version.tag
    if tagged is not None:
        repo.git.run("tag", "-a", tag, "-m", "a release", tagged)
        repo.git.run("push", "-q", "origin", f"refs/tags/{tag}")
        repo.git.run("tag", "-d", tag)
    repo.git.run("push", "-q", "origin", f":refs/heads/{work_branch(commit.version)}")


def _replaced(repo: Repo, commit: Commit, files: Mapping[str, str | None]) -> Commit:
    """The release commit replaced on its work branch by one on the same base, with the files changed"""
    work = work_branch(commit.version)
    repo.git.run("push", "-q", "-f", "origin", f"{commit.base}:refs/heads/{work}")
    return Commit(commit.lane, commit.version, commit_on(repo, work, files), commit.base)


def _no_changelog(repo: Repo, commit: Commit) -> Commit:
    return _replaced(repo, commit, {"CHANGELOG.md": None})


def _no_section(repo: Repo, commit: Commit) -> Commit:
    return _replaced(repo, commit, {"README.md": "# demo\n"})


REFUSALS: list[tuple[str, Callable[[Repo, Commit], Commit], str]] = [
    ("stable unmoved", _another_commit, "another run replaced it"),
    ("stable unmoved", _another_base, "is not a release commit on"),
    ("stable unmoved", _tag_there, "v1.1.0 exists on origin already"),
    ("stable unmoved", _own_tag_and_no_work_branch, "exists on origin already, and shipmill/v1.1.0 is gone from it"),
    ("stable unmoved", _no_changelog, "no CHANGELOG.md at "),
    ("stable unmoved", _no_section, "1.1.0"),
]


@pytest.mark.parametrize(("shape", "broken", "why"), REFUSALS, ids=lambda v: getattr(v, "__name__", None))
def test_s174_15_land_pushes_nothing_when_it_refuses(
    repos: Repos, tmp_path: Path, shape: str, broken: Callable[[Repo, Commit], Commit], why: str
) -> None:
    repo, commit = shaped(repos, tmp_path, shape)
    commit = broken(repo, commit)
    before = origin(repo)
    done = land_cli(repo, commit)
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith("shipmill: ") and why in done.err
    assert origin(repo) == before
    assert "v1.1.0" not in [found[0] for found in repo.github.releases] and repo.github.dispatched == []


@pytest.mark.parametrize("released", [False, True], ids=["no tag", "another run's tag"])
def test_s174_16_land_lands_nothing_with_its_work_branch_gone(repos: Repos, tmp_path: Path, released: bool) -> None:
    """The third case, the tag at this run's own commit, refuses: `_own_tag_and_no_work_branch` above"""
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    _rerun(repo, commit, commit.base if released else None)
    before = origin(repo)
    done = land_cli(repo, commit)
    assert done.code == 0, done.err
    said = json.loads(done.out)
    assert (said["tag"], said["synced"], said["published"]) == ("", False, [])
    why = f"v1.1.0 is on origin at {commit.base[:12]}, released by another run" if released else "is gone from origin"
    assert said["placed"].startswith("nothing to land: ") and why in said["placed"]
    assert '"tag": ""' in done.out  # what land.yml looks for
    assert origin(repo) == before
    assert "v1.1.0" not in [found[0] for found in repo.github.releases] and repo.github.dispatched == []


def test_s174_15_land_pushes_nothing_when_the_hotfix_branch_moved(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "hotfix")
    repo.git.run("push", "-q", "origin", f"{commit.base}:refs/heads/release/1.0")
    theirs = commit_on(repo, "release/1.0")
    before = origin(repo)
    done = land_cli(repo, commit)
    assert (done.code, done.out) == (2, "")
    assert f"release/1.0 moved to {theirs[:12]} since the hotfix was planned on {commit.base[:12]}" in done.err
    assert origin(repo) == before


@pytest.mark.parametrize(
    ("pyproject", "why"),
    [("[tool.x]\n", "has no [project] name"), ("[project\n", "is not TOML"), (None, "no pyproject")],
)
def test_s174_15_land_pushes_nothing_when_it_could_not_ask_pypi_later(
    repo: Repo, pyproject: str | None, why: str
) -> None:
    configure(repo, PUBLISH_FIRST)
    commit = _replaced(repo, prepared(repo, _rc(repo)), {"pyproject.toml": pyproject})
    before = origin(repo)
    landing = Landing(repo, commit)
    assert why in landing.refused()
    assert origin(repo) == before and landing.log == []


def test_s174_15_land_pushes_nothing_on_a_lane_the_config_leaves_out(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "hotfix")
    config = repo.read(repo.policy_file)
    repo.write(repo.policy_file, config.replace("[lanes.hotfix]\ngithub_release = true\n", ""))
    before = origin(repo)
    done = land_cli(repo, commit)
    assert (done.code, done.out) == (2, "") and "hotfix" in done.err
    assert origin(repo) == before


@pytest.mark.parametrize(
    ("environ", "why"),
    [
        ({}, "runs only in a GitHub Actions job"),
        (JOB | {"GH_TOKEN": ""}, "GH_TOKEN is not set"),
        (JOB | {"CLAUDECODE": "1"}, "this is an agent's session"),
        (JOB | {"PATH": "/nonexistent"}, "gh is not on PATH"),
        (JOB, "gh is not on PATH"),
    ],
)
def test_s174_15_land_pushes_nothing_where_it_could_not_publish(
    repos: Repos, tmp_path: Path, environ: dict[str, str], why: str
) -> None:
    """Outside its workflow's job, or with no gh, it would leave a tag with no GitHub release"""
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    before = origin(repo)
    done = land_cli(repo, commit, environ=environ, gh=None)
    assert (done.code, done.out) == (2, "")
    assert why in done.err
    assert origin(repo) == before


# -- S-174-16: the order of land's writes, and what it tries again --------------------------------

ORDER = {
    "rc": ["push refs/tags/v1.1.0rc1", "release v1.1.0rc1"],
    "stable unmoved": ["push refs/heads/main", "push refs/tags/v1.1.0", "release v1.1.0", "start publish.yml"],
    "stable moved": ["push refs/tags/v1.1.0", "push refs/heads/main", "release v1.1.0", "start publish.yml"],
    "hotfix": ["push refs/heads/release/1.0", "push refs/tags/v1.0.1", "push refs/heads/main", "release v1.0.1"],
}


@pytest.mark.parametrize("shape", list(ORDER))
def test_s174_16_land_publishes_only_after_its_pushes(repos: Repos, tmp_path: Path, shape: str) -> None:
    repo, commit = shaped(repos, tmp_path, shape)
    landing = Landing(repo, commit)
    landed = landing.run()
    assert landing.log == ORDER[shape]
    assert landed.synced == (shape in ("stable moved", "hotfix"))
    repo.git.fetch("+refs/heads/main:refs/remotes/origin/main")
    assert repo.git.is_ancestor(commit.sha, "origin/main") == (shape == "stable unmoved")
    if commit.version.is_stable:
        assert f"## [{commit.version}] - {DAY}" in repo.main_text("CHANGELOG.md")


def test_s174_16_a_refused_tag_push_is_tried_again(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    landing = Landing(repo, commit, (Fault("refs/tags/v1.1.0", times=3),))
    landing.run()
    assert landing.clock.slept == [2, 5, 10]
    assert landing.log == [
        "push refs/heads/main",
        *["push refs/tags/v1.1.0"] * 4,
        "release v1.1.0",
        "start publish.yml",
    ]


def test_s174_16_a_tag_refused_every_time_is_not_published(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    landing = Landing(repo, commit, (Fault("refs/tags/v1.1.0", times=9),))
    assert landing.refused() == f"pushing tag v1.1.0 was rejected 4 times: {HUNG_UP}"
    assert landing.log == ["push refs/heads/main", *["push refs/tags/v1.1.0"] * 4]


def test_s174_16_a_tag_that_landed_although_git_reported_an_error_is_pushed_once(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    landing = Landing(repo, commit, (Fault("refs/tags/v1.1.0", lands=True),))
    assert landing.run().tag == "v1.1.0"
    assert landing.log == ORDER["stable unmoved"] and landing.clock.slept == []


def test_s174_16_a_tag_another_run_pushed_meanwhile_stops_the_release(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "rc")
    taken = Fault("refs/tags/v1.1.0rc1", before=lambda: _tag_there(repo, commit))
    landing = Landing(repo, commit, (taken,))
    assert landing.refused() == f"v1.1.0rc1 appeared on origin at another commit: {HUNG_UP}"
    assert landing.log == ["push refs/tags/v1.1.0rc1"]


@pytest.mark.parametrize(("shape", "branch"), [("stable unmoved", "main"), ("hotfix", "release/1.0")])
def test_s174_16_a_refused_push_of_the_release_commit_leaves_no_tag(
    repos: Repos, tmp_path: Path, shape: str, branch: str
) -> None:
    repo, commit = shaped(repos, tmp_path, shape)
    before = origin(repo)
    landing = Landing(repo, commit, (Fault(f"refs/heads/{branch}"),))
    assert landing.refused() == f"pushing {commit.sha[:12]} to {branch} was rejected: {HUNG_UP}"
    assert landing.log == [f"push refs/heads/{branch}"]
    assert origin(repo) == before


@pytest.mark.parametrize(("shape", "branch"), [("stable unmoved", "main"), ("hotfix", "release/1.0")])
def test_s174_16_a_release_commit_that_landed_although_git_reported_an_error_is_tagged(
    repos: Repos, tmp_path: Path, shape: str, branch: str
) -> None:
    """Stopping there would leave a release on the branch that no later run tags"""
    repo, commit = shaped(repos, tmp_path, shape)
    landing = Landing(repo, commit, (Fault(f"refs/heads/{branch}", lands=True),))
    assert landing.run().placed == branch
    assert landing.log == ORDER[shape]


def test_s174_16_main_that_moves_after_the_check_refuses_the_release_commit(repos: Repos, tmp_path: Path) -> None:
    """A merge between land's read of main and its push: git refuses it, and nothing is tagged"""
    repo, commit = shaped(repos, tmp_path, "stable unmoved")
    moves = Fault("refs/heads/main", error="", before=lambda: commit_on(repo, "main"))
    landing = Landing(repo, commit, (moves,))
    assert landing.refused().startswith(f"pushing {commit.sha[:12]} to main was rejected: ")
    assert landing.log == ["push refs/heads/main"]
    assert not repo.git.remote_tag("v1.1.0")


@pytest.mark.parametrize("merges", [1, SYNC_ATTEMPTS - 1])
def test_s174_16_the_sync_is_made_again_when_main_moves(repos: Repos, tmp_path: Path, merges: int) -> None:
    repo, commit = shaped(repos, tmp_path, "stable moved")
    theirs: list[str] = []

    def merge() -> None:
        theirs.append(commit_on(repo, "main", {f"{len(theirs)}.txt": "a merge\n"}))

    landing = Landing(repo, commit, (Fault("refs/heads/main", times=merges, error="", before=merge),))
    assert landing.run().synced
    assert landing.log.count("push refs/heads/main") == merges + 1
    repo.git.fetch("+refs/heads/main:refs/remotes/origin/main")
    assert len(theirs) == merges and all(repo.git.is_ancestor(sha, "origin/main") for sha in theirs)
    assert repo.main_text("CHANGELOG.md").count("## [1.1.0] - ") == 1
    assert landing.log[-2:] == ["release v1.1.0", "start publish.yml"]


def test_s174_16_a_main_that_keeps_moving_stops_the_release_after_its_tag(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "stable moved")
    landing = Landing(repo, commit, (Fault("refs/heads/main", times=99),))
    assert landing.refused() == f"main kept moving: the sync of 1.1.0 failed 5 times: {HUNG_UP}"
    assert landing.log == ["push refs/tags/v1.1.0", *["push refs/heads/main"] * SYNC_ATTEMPTS]


def test_s174_16_a_sync_that_landed_although_git_reported_an_error_is_made_once(repos: Repos, tmp_path: Path) -> None:
    repo, commit = shaped(repos, tmp_path, "stable moved")
    landing = Landing(repo, commit, (Fault("refs/heads/main", lands=True),))
    assert landing.run().synced
    assert landing.log == ORDER["stable moved"]
    assert repo.main_text("CHANGELOG.md").count("## [1.1.0] - ") == 1


@pytest.mark.parametrize(
    ("shape", "what"), [("stable unmoved", "pushing "), ("stable moved", "pushing the sync of 1.1.0")]
)
def test_s174_16_a_push_the_branchs_rules_refuse_is_not_tried_again(
    repos: Repos, tmp_path: Path, shape: str, what: str
) -> None:
    repo, commit = shaped(repos, tmp_path, shape)
    landing = Landing(repo, commit, (Fault("refs/heads/main", times=99, error=GH013.format(branch="main")),))
    said = landing.refused()
    assert said.startswith(what) and said.endswith(f"; main's rules refuse github-actions[bot]: {FIX}")
    assert landing.log.count("push refs/heads/main") == 1
    assert landing.hub.releases == [] and landing.hub.dispatched == []


# -- S-174-17: the publish, then the workflows that move the references ---------------------------


def publish_first(repo: Repo, *states: RunState | ShipmillError, answers: Sequence[int | str] = (200,)) -> Landing:
    configure(repo, PUBLISH_FIRST)
    landing = Landing(repo, prepared(repo, _rc(repo)), clock=Clock(answers=list(answers)))
    landing.hub.run_states[1] = list(states)
    return landing


PUBLISHED = ["push refs/tags/v1.1.0rc1", "release v1.1.0rc1", "start publish.yml"]


def test_s174_17_after_publish_starts_once_the_run_passed_and_pypi_serves_the_version(repo: Repo) -> None:
    landing = publish_first(repo, Missing(NOT_SERVED), RUNNING, PASSED, answers=[404, "timed out", 200])
    landed = landing.run()
    waited = [*["read run 1"] * 3, *["ask PyPI"] * 3]
    assert landing.log == [*PUBLISHED, *waited, "start move-major-tag.yml"]
    assert landed.published == ("github-release", "publish.yml", "move-major-tag.yml")


@pytest.mark.parametrize(
    ("states", "answers", "why"),
    [
        ([FAILED], [200], "ended failure"),
        ([RUNNING], [200], "is still in_progress after 60s"),
        ([Missing(NOT_SERVED)], [200], "GitHub never served publish.yml run"),
        ([Forbidden("not accessible (HTTP 403)")], [200], "can't be read: not accessible (HTTP 403)"),
        ([ShipmillError("the connection was reset")], [200], "can't be read: the connection was reset"),
        ([PASSED], [404], "PyPI still answers HTTP 404"),
        ([PASSED], ["timed out"], "PyPI still answers no answer ("),
    ],
)
def test_s174_17_a_failed_wait_names_the_workflows_still_to_start(
    repo: Repo, states: list[RunState | ShipmillError], answers: list[int | str], why: str
) -> None:
    landing = publish_first(repo, *states, answers=answers)
    said = landing.refused()
    assert why in said
    assert "move-major-tag.yml not started, so the references stay on the previous release" in said
    assert "gh workflow run move-major-tag.yml --ref main -f tag=v1.1.0rc1" in said
    assert "start move-major-tag.yml" not in landing.log


def test_s174_17_a_publish_started_with_no_run_named_starts_nothing_after_it(repo: Repo) -> None:
    landing = publish_first(repo)
    landing.hub.no_run_url = True
    said = landing.refused()
    assert "dispatching publish.yml named no run" in said and "move-major-tag.yml not started" in said
    assert landing.log == PUBLISHED


# -- S-174-18: who pushes what -------------------------------------------------------------------


@pytest.mark.parametrize("as_app", [True, False])
@pytest.mark.parametrize("shape", ["stable unmoved", "stable moved", "hotfix"])
def test_s174_18_the_app_pushes_the_branches_and_the_workflows_token_the_tag(
    repos: Repos, tmp_path: Path, shape: str, as_app: bool
) -> None:
    repo, decision = repos.after(tmp_path, SHAPES[shape])
    git, _ = _flow(repo, decision, APP if as_app else None)
    by = {refs[-1].rpartition(":")[2]: config for refs, config in git.pushes}
    assert decision.version is not None
    assert by.pop(f"refs/tags/{decision.version.tag}") == ()
    assert by.pop(f"refs/heads/{work_branch(decision.version)}") == ()  # prepare's push and cleanup's
    assert "refs/heads/main" in by and set(by.values()) == {AS_APP if as_app else ()}


@pytest.mark.parametrize("as_app", [True, False])
def test_s174_18_the_command_hands_its_app_key_to_the_right_pushes(repos: Repos, tmp_path: Path, as_app: bool) -> None:
    """The pre-push hook sees each push the command makes, and whether it carries settings of its own"""
    repo, decision = repos.after(tmp_path, _app_stable_unmoved)
    commit = prepared(repo, decision)
    seen = tmp_path / "seen"
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(
        f'#!/bin/sh\nread local sha ref old\ncase "$(git config --get-all http.https://github.com/.extraheader)" in\n'
        f'  *basic*) echo "$ref app" >> "{seen}" ;;\n  *) echo "$ref workflow" >> "{seen}" ;;\nesac\n',
        encoding="utf-8",
    )
    hook.chmod(0o755)
    key = ["--app-key", str(key_file(tmp_path))] if as_app else []
    reach = AppReach(MintApi(), FakeSigner(), UrllibWeb(), TokenFiles())
    done = land_cli(repo, commit, *key, environ=AS_JOB, reach=reach)
    assert done.code == 0, done.err
    who = "app" if as_app else "workflow"
    assert seen.read_text(encoding="utf-8") == f"refs/heads/main {who}\nrefs/tags/v1.1.0 workflow\n"


# -- GitHub and PyPI as land reaches them ---------------------------------------------------------


@dataclass
class Answers:
    """gh that answers by a function of its arguments and keeps each call"""

    answer: Callable[[list[str]], tuple[int, str]]
    calls: list[list[str]] = field(default_factory=list)
    stdin: list[str | None] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        self.stdin.append(stdin)
        code, said = self.answer(args)
        return subprocess.CompletedProcess(args, code, said if code == 0 else "", said if code else "")


def writer(tmp_path: Path, answer: Callable[[list[str]], tuple[int, str]]) -> tuple[WorkflowWriter, Answers]:
    gh = Answers(answer)
    return WorkflowWriter(tmp_path, "land", environ=JOB, gh=gh), gh


def test_s174_16_release_notes_go_out_whole_on_stdin(tmp_path: Path) -> None:
    through, gh = writer(tmp_path, lambda args: (0, ""))
    LandGh(through, "CHANGELOG.md").create_release("v1.1.0rc1", "demo 1.1.0rc1", "- a\n", prerelease=True)
    words = ["release", "create", "v1.1.0rc1", "--verify-tag", "--title", "demo 1.1.0rc1", "--notes-file", "-"]
    assert gh.calls == [[*words, "--prerelease"]] and gh.stdin == ["- a\n"]


def test_s174_16_notes_over_githubs_limit_are_cut_and_link_the_changelog_at_the_tag(tmp_path: Path) -> None:
    through, gh = writer(tmp_path, lambda args: (0, "https://github.com/o/demo\n" if args[0] == "repo" else ""))
    whole = "- an entry\n" * (NOTES_LIMIT // 11 + 1)
    LandGh(through, "docs/CHANGES.md").create_release("v1.1.0", "demo 1.1.0", whole, prerelease=False)
    sent = gh.stdin[-1]
    assert sent is not None and len(sent) <= NOTES_LIMIT and CUT_MARK in sent
    assert sent.endswith("the full text is at https://github.com/o/demo/blob/v1.1.0/docs/CHANGES.md_\n")
    assert gh.calls[-1][-2:] == ["--notes-file", "-"]


def test_s174_16_a_workflow_is_started_with_the_tag_and_its_inputs(tmp_path: Path) -> None:
    url = "https://github.com/o/demo/actions/runs/77"
    through, gh = writer(tmp_path, lambda args: (0, f"Created workflow_dispatch event\n{url}\n"))
    hub = LandGh(through, "CHANGELOG.md")
    assert hub.dispatch("deploy.yml", "v1.1.0", "v1.1.0", {"environment": "staging"}) == url
    fields = ["-f", "tag=v1.1.0", "-f", "environment=staging"]
    assert gh.calls == [["workflow", "run", "deploy.yml", "--ref", "v1.1.0", *fields]]


def test_s174_17_a_gh_that_prints_no_run_names_none(tmp_path: Path) -> None:
    through, _ = writer(tmp_path, lambda args: (0, "Created workflow_dispatch event\n"))
    assert LandGh(through, "CHANGELOG.md").dispatch("publish.yml", "main", "v1.1.0") is None


@pytest.mark.parametrize("write", ["release", "dispatch"])
def test_s174_16_a_write_github_refuses_is_said(tmp_path: Path, write: str) -> None:
    through, _ = writer(tmp_path, lambda args: (1, "gh: Resource not accessible by integration (HTTP 403)"))
    hub = LandGh(through, "CHANGELOG.md")
    with pytest.raises(ShipmillError, match="Resource not accessible by integration"):
        if write == "release":
            hub.create_release("v1.1.0", "demo 1.1.0", "- a\n", prerelease=False)
        else:
            hub.dispatch("publish.yml", "main", "v1.1.0")


def reads(tmp_path: Path, answer: Callable[[list[str]], tuple[int, str]]) -> tuple[RunReads, Answers]:
    through, gh = writer(tmp_path, answer)
    return RunReads(through.read), gh


def run_row(number: int, status: str) -> dict[str, object]:
    return {"id": number, "status": status, "created_at": "2026-10-06T08:00:00Z"}


def test_s174_14_each_unfinished_status_is_asked_for(tmp_path: Path) -> None:
    rows = {"status=queued": 7, "status=in_progress": 9}

    def answer(args: list[str]) -> tuple[int, str]:
        [status] = [a for a in args if a.startswith("status=")]
        found = [run_row(rows[status], status)] if status in rows else []
        return 0, json.dumps({"workflow_runs": found})

    hub, gh = reads(tmp_path, answer)
    assert [run.id for run in hub.active_runs("release.yml")] == [9, 7]
    asked = [a for call in gh.calls for a in call if a.startswith("status=")]
    assert asked == [
        *("status=queued", "status=in_progress", "status=waiting", "status=pending", "status=requested"),
        "status=in_progress",
    ]
    assert gh.calls[0][:4] == ["api", "-X", "GET", "repos/{owner}/{repo}/actions/workflows/release.yml/runs"]


def test_s174_14_a_run_approved_between_two_queries_is_still_seen(tmp_path: Path) -> None:
    """Run 7 waits on an environment when in_progress is asked for, and is approved before waiting is (#175)"""
    asked: list[str] = []

    def answer(args: list[str]) -> tuple[int, str]:
        [status] = [a for a in args if a.startswith("status=")]
        approved = status == "status=in_progress" and status in asked
        asked.append(status)
        return 0, json.dumps({"workflow_runs": [run_row(7, "in_progress")] if approved else []})

    hub, _ = reads(tmp_path, answer)
    assert [run.id for run in hub.active_runs("release.yml")] == [7]


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("gh: Resource not accessible by integration (HTTP 403)", Forbidden),
        ("gh: API rate limit exceeded for installation (HTTP 403)", ShipmillError),
        ("gh: Not Found (HTTP 404)", Missing),
        ("gh: Gone (HTTP 410)", Missing),
        ("error connecting to api.github.com", ShipmillError),
    ],
)
def test_s174_14_s174_17_a_failed_read_says_which_kind_it_is(
    tmp_path: Path, said: str, kind: type[ShipmillError]
) -> None:
    hub, _ = reads(tmp_path, lambda args: (1, said))
    for read in (lambda: hub.active_runs("release.yml"), lambda: hub.run_state(1)):
        with pytest.raises(ShipmillError, match=re.escape(said)) as caught:
            read()
        assert type(caught.value) is kind


@pytest.mark.parametrize(
    ("row", "state"),
    [
        ({"status": "in_progress", "conclusion": None}, RunState("in_progress", "")),
        ({"status": "completed", "conclusion": "success"}, RunState("completed", "success")),
    ],
)
def test_s174_17_a_runs_state_is_read_by_its_id(tmp_path: Path, row: dict[str, object], state: RunState) -> None:
    hub, gh = reads(tmp_path, lambda args: (0, json.dumps(row)))
    assert hub.run_state(77) == state
    assert gh.calls == [["api", "-X", "GET", "repos/{owner}/{repo}/actions/runs/77"]]


class _Index(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200 if self.path.endswith("/1.1.0/json") else 404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None: ...


@pytest.fixture
def index() -> Iterator[str]:
    """A package index on this machine, and its URL"""
    with HTTPServer(("127.0.0.1", 0), _Index) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()
        thread.join()


def test_s174_17_pypis_answer_is_its_status(index: str) -> None:
    assert pypi.status(f"{index}/pypi/demo/1.1.0/json") == 200
    assert pypi.status(f"{index}/pypi/demo/1.2.0/json") == 404


def test_s174_17_an_index_that_does_not_answer_is_said() -> None:
    with HTTPServer(("127.0.0.1", 0), _Index) as server:
        url = f"http://127.0.0.1:{server.server_port}/pypi/demo/1.1.0/json"
    with pytest.raises(ShipmillError, match=re.escape(url)):
        pypi.status(url)


def test_s174_17_the_project_pypi_serves_is_the_manifests_name() -> None:
    assert project_name('[project]\nname = "demo"\n', "0123456789ab") == "demo"
