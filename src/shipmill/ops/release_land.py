"""`land`: a release commit that passed CI, put where its lane keeps releases, tagged, brought into main when
it was made off it, and published.

It writes in public and in this order: the release commit to its branch, the tag, a sync commit on main when
main had moved, the GitHub release, the lane's workflows, and, once those have published, the workflows that
move the release's references (D-50). No later run finishes a release that stopped part way, so everything
that can refuse one is read before the first push"""

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.issue_origin import WORKFLOW_BOT
from shipmill.domain.release.app_push import AppPush
from shipmill.domain.release.changelog import Changelog, notes
from shipmill.domain.release.fragments import Fragment, entries
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.domain.release.version_text import PYPROJECT
from shipmill.domain.release.work_branch import work_branch
from shipmill.ops.publish_wait import PublishWait, RunStates, Waiting
from shipmill.ops.release_git import ReleaseGit
from shipmill.ops.stamp import Files, sync
from shipmill.policy.environments import deployed_from
from shipmill.policy.pyproject import project_name
from shipmill.policy.release import VersionFiles
from shipmill.policy.settings import Settings

SYNC_ATTEMPTS = 5
TAG_RETRY_WAITS = (2, 5, 10, 0)
"""Seconds after each failed push of the tag; the last is not waited"""
# GitHub's refusal of a push by a branch's rules: GH013 for a ruleset, GH006's "Protected
# branch update failed" for classic protection
_RULES_REFUSE = re.compile(r"GH013|protected branch", re.IGNORECASE)


class LandFiles(Files, Protocol):
    def fragments_at(self, rev: str) -> list[Fragment]: ...


class LandHub(RunStates, Protocol):
    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None: ...

    def dispatch(self, workflow: str, ref: str, tag: str, inputs: Mapping[str, str] | None = None) -> str | None:
        """Start the workflow on ref with -f tag=<tag>, and -f name=value for each of inputs; the run's URL
        when GitHub tells it"""
        ...


@dataclass(frozen=True, slots=True)
class Landed:
    tag: str  # empty when there was nothing to land
    placed: str  # where the release commit went: main, release/X.Y, the tag alone, or why nothing landed
    synced: bool  # a sync commit brought the release into main
    published: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Texts:
    """What land reads of the release commit before it pushes anything"""

    changelog: str
    notes: str  # empty on a lane that makes no GitHub release
    project: str | None  # the project PyPI serves the release as; None when land waits on no index


def nothing_to_land(work: str, version: Version) -> str:
    """Why land landed nothing with no work branch on origin: land.yml's cleanup job runs whatever
    happened, so an earlier attempt of the run deleted it, and only a new run prepares it again (#3600)"""
    return (
        f"nothing to land: {work} is gone from origin, deleted by an earlier attempt of this run;"
        f" the next release run plans {version.tag} again"
    )


def released_by_another(work: str, version: Version, tagged: str, sha: str) -> str:
    """Why land landed nothing when its work branch is gone and the version's tag is on origin
    at a commit other than this run's: a newer run released the version meanwhile (#3721)"""
    return (
        f"nothing to land: {version.tag} is on origin at {tagged[:12]}, released by another run;"
        f" {work} is gone from origin, and this run's {sha[:12]} stays unreleased"
    )


def land(
    git: ReleaseGit,
    files: LandFiles,
    policy: Settings,
    hub: LandHub,
    lane: Lane,
    version: Version,
    sha: str,
    base: str,
    today: dt.date,
    waiting: Waiting,
    app: AppPush | None = None,
    retry_waits: Sequence[float] = TAG_RETRY_WAITS,
) -> Landed:
    """Land the release commit sha, made on base, as version. With app, the release commit's push to
    its branch and the sync commit's go as the App, while the tag keeps the workflow token (spec 054).
    With no work branch on origin, as on a re-run of a run whose cleanup job deleted it once its CI was
    cancelled, it lands nothing: its tag is empty and placed says why (#3600), also when the version's tag
    is on origin at another commit, which another run released (#3721); the tag at sha itself, which an
    earlier attempt pushed, raises"""
    work = work_branch(version)
    policy.rule(lane)  # a lane the policy doesn't enable is refused first
    if git.remote_branch(work) is None:
        tagged = git.remote_tag_commit(version.tag)
        if tagged == sha:  # an earlier attempt landed it in part: never nothing to land
            raise ShipmillError(f"{version.tag} exists on origin already, and {work} is gone from it")
        if tagged is not None:  # another run released the version meanwhile (#3721)
            return Landed("", released_by_another(work, version, tagged, sha), False, ())
        return Landed("", nothing_to_land(work, version), False, ())
    git.fetch(f"+refs/heads/{work}:refs/remotes/origin/{work}")
    if git.sha(f"origin/{work}") != sha:
        raise ShipmillError(f"{work} is not at {sha[:12]}: another run replaced it")
    if git.remote_tag(version.tag):
        raise ShipmillError(f"{version.tag} exists on origin already")
    if git.first_parent(sha) != base:
        raise ShipmillError(f"{sha[:12]} is not a release commit on {base[:12]}")
    texts = _read(git, files, policy, lane, version, sha)

    branch = _branch(git, policy, lane, version, base)
    if branch is not None:
        _push_commit(git, sha, branch, app)
    git.run("tag", "-a", version.tag, "-m", policy.tag_message.format(name=policy.name, version=version), sha)
    _push_tag(git, version, sha, retry_waits, waiting)
    synced = lane in (Lane.STABLE, Lane.HOTFIX) and branch != policy.branch
    if synced:
        newest = all(t.version <= version for t in git.tags() if t.version.is_stable)
        _sync_main(git, files, policy, version, texts.changelog, today, newest, app)
    published = _publish(policy, hub, lane, version, texts, waiting)
    # the milestone (spec 068) is land.yml's milestone job, after this one: its writes need the
    # caller's `issues: write`, which the land job's own permissions don't grant
    return Landed(version.tag, branch or "tag only", synced, tuple(published))


def _read(git: ReleaseGit, files: LandFiles, policy: Settings, lane: Lane, version: Version, sha: str) -> _Texts:
    released = files.text_at(sha, policy.changelog)
    rule = policy.rule(lane)
    text = ""
    if rule.github_release:
        stable = [t.version for t in git.tags() if t.version.is_stable and t.version < version]
        pending = [] if version.is_stable else entries(files.fragments_at(sha))
        text = notes(Changelog(released, policy.style), version, max(stable, default=None), pending)
    waits_on_index = bool(rule.after_publish) and policy.version_files is VersionFiles.PYPROJECT
    project = project_name(files.text_at(sha, PYPROJECT), sha[:12]) if waits_on_index else None
    return _Texts(released, text, project)


def _branch(git: ReleaseGit, policy: Settings, lane: Lane, version: Version, base: str) -> str | None:
    """The branch the release commit goes to: main when a stable release was made on its head, release/X.Y
    for a hotfix, none for any other, which its tag alone keeps"""
    if lane is Lane.STABLE and git.remote_branch(policy.branch) == base:
        return policy.branch
    if lane is not Lane.HOTFIX:
        return None
    branch = f"release/{version.series}"
    current = git.remote_branch(branch)
    if current is not None and current != base:
        raise ShipmillError(f"{branch} moved to {current[:12]} since the hotfix was planned on {base[:12]}")
    return branch


def _branch_config(app: AppPush | None) -> tuple[tuple[str, str], ...]:
    """The push settings of a protected branch: the App's under spec 054, else none (S-054-2)"""
    return () if app is None else app.config()


def _refused(what: str, branch: str, error: str, app: AppPush | None) -> ShipmillError:
    """A refused push of a protected branch: git's error, plus the fix when GitHub's branch
    rules refused it (S-054-9)"""
    said = f"{what} was rejected: {error}"
    if _RULES_REFUSE.search(error):
        identity = WORKFLOW_BOT if app is None else app.identity
        said += (
            f"; {branch}'s rules refuse {identity}: run shipmill doctor, and see Protected default branch"
            " in docs/release-lanes.md"
        )
    return ShipmillError(said)


def _push_commit(git: ReleaseGit, sha: str, branch: str, app: AppPush | None) -> None:
    """Push the release commit to its branch, once. An error of git's after which the branch is at the
    commit is a push that landed: stopping there would leave a release on main with no tag"""
    error = git.push(f"{sha}:refs/heads/{branch}", config=_branch_config(app))
    if error and (_RULES_REFUSE.search(error) or git.remote_branch(branch) != sha):
        raise _refused(f"pushing {sha[:12]} to {branch}", branch, error, app)


def _push_tag(git: ReleaseGit, version: Version, sha: str, retry_waits: Sequence[float], waiting: Waiting) -> None:
    """Push the release tag, with the workflow's token. A rejection is retried: by then the release
    commit is on its branch, so a tag that never arrives leaves a release no later run can finish"""
    errors = []
    for wait in retry_waits:
        if not (error := git.push(f"refs/tags/{version.tag}")):
            return
        errors.append(error)
        if git.remote_tag(version.tag):
            git.fetch(f"+refs/tags/{version.tag}:refs/tags/{version.tag}")
            if git.sha(version.tag) == sha:
                return  # the push landed although git reported an error
            raise ShipmillError(f"{version.tag} appeared on origin at another commit: {error}")
        waiting.sleep(wait)
    raise ShipmillError(f"pushing tag {version.tag} was rejected {len(errors)} times: {errors[-1]}")


def _sync_main(
    git: ReleaseGit,
    files: LandFiles,
    policy: Settings,
    version: Version,
    released: str,
    today: dt.date,
    newest: bool,
    app: AppPush | None,
) -> None:
    """Commit the release's CHANGELOG section (and version, when newest) onto main, retrying
    when a merge lands on main between the fetch and the push; a push the branch's rules
    refuse fails at once, since no retry passes them (S-054-9). A push that landed although git
    reported an error is done: synced again, main would refuse its own section"""
    fetched = f"+refs/heads/{policy.branch}:refs/remotes/origin/{policy.branch}"
    git.fetch(fetched)
    for _ in range(SYNC_ATTEMPTS):
        git.run("checkout", "-q", "--detach", f"origin/{policy.branch}")
        sync(files, policy, version, released, today, newest)
        git.run("add", "-A")
        git.run("commit", "-q", "-m", f"Sync {version} into {policy.branch}")
        if not (error := git.push(f"HEAD:refs/heads/{policy.branch}", config=_branch_config(app))):
            return
        if _RULES_REFUSE.search(error):
            raise _refused(f"pushing the sync of {version} to {policy.branch}", policy.branch, error, app)
        git.fetch(fetched)
        if git.is_ancestor("HEAD", f"origin/{policy.branch}"):
            return
    raise ShipmillError(f"{policy.branch} kept moving: the sync of {version} failed {SYNC_ATTEMPTS} times: {error}")


def _publish(
    policy: Settings, hub: LandHub, lane: Lane, version: Version, texts: _Texts, waiting: Waiting
) -> list[str]:
    """The GitHub release, the lane's workflows and its environments' deploys; then, once the workflows
    passed and PyPI serves the version, the after_publish workflows"""
    rule = policy.rule(lane)
    published = []
    if rule.github_release:
        title = policy.release_title.format(name=policy.name, version=version)
        hub.create_release(version.tag, title, texts.notes, lane.is_pre)
        published.append("github-release")
    started: list[tuple[str, str | None]] = []
    for workflow in rule.dispatch:
        started.append((workflow, hub.dispatch(workflow, policy.branch, version.tag)))
        published.append(workflow)
    for env in deployed_from(policy.environments, lane):
        # on the tag, so the deployment GitHub records names it as its ref: operate reads it there
        hub.dispatch(env.workflow, version.tag, version.tag, env.inputs)
        published.append(f"{env.workflow}@{env.name}")
    if rule.after_publish:
        wait = PublishWait.of(waiting, policy, rule.after_publish, version)
        for workflow, url in started:
            wait.run(hub, workflow, url)
        if texts.project is not None:
            wait.index(texts.project, version)
        for workflow in rule.after_publish:
            hub.dispatch(workflow, policy.branch, version.tag)
            published.append(workflow)
    return published
