"""`prepare`, `land` and `cleanup` of spec 174's slice 6 as one call each, on a throwaway checkout and a stand-in
for GitHub"""

import datetime as dt
import subprocess
from collections.abc import Sequence

from shipmill.domain.release.app_push import AppPush
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_run import ActionsRun
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import release_land, release_prepare
from shipmill.ops.publish_wait import Waiting
from shipmill.ops.release_land import TAG_RETRY_WAITS, Landed
from shipmill.ops.release_prepare import Prepared
from shipmill.policy.settings import Settings

from .conftest import FakeGitHub

__all__ = ["JOB", "cleanup", "land", "no_gh", "no_wait", "prepare"]

JOB = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "o/demo", "GH_TOKEN": "ghs_theWorkflowsToken"}
"""The environment `land` reads in its workflow's job"""


def no_gh(argv: Sequence[str], token: str, stdin: str | None) -> subprocess.CompletedProcess[str]:
    """gh for a command whose every call goes to the stand-in for GitHub"""
    raise AssertionError(f"gh was run: {argv}")


def _not_asked(url: str) -> int:
    raise AssertionError(f"this release waits on no index, and {url} was asked")


def no_wait() -> Waiting:
    """A wait that asks no index and sleeps for no time"""
    return Waiting(pypi=_not_asked, sleep=lambda _: None)


def prepare(
    git: Git,
    policy: Settings,
    lane: Lane,
    version: Version,
    base: str,
    day: dt.date,
    merges: Sequence[str] = (),
    prs: Sequence[int] = (),
    commit: bool = False,
    push: bool = False,
    github: FakeGitHub | None = None,
    run: ActionsRun | None = None,
) -> Prepared:
    files = ReleaseFiles(git, policy)
    return release_prepare.prepare(
        git, files, policy, lane, version, base, day, merges, prs, commit=commit, push=push, runs=github, run=run
    )


def cleanup(git: Git, version: Version) -> bool:
    """Whether cleanup deleted the version's work branch"""
    return release_prepare.cleanup(git, version).deleted


def land(
    git: Git,
    policy: Settings,
    github: FakeGitHub,
    lane: Lane,
    version: Version,
    sha: str,
    base: str,
    day: dt.date,
    retry_waits: Sequence[float] = TAG_RETRY_WAITS,
    waiting: Waiting | None = None,
    app: AppPush | None = None,
) -> Landed:
    files = ReleaseFiles(git, policy)
    waits = waiting or no_wait()
    return release_land.land(git, files, policy, github, lane, version, sha, base, day, waits, app, retry_waits)
