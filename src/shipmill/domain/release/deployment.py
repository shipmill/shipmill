"""A GitHub deployment, its statuses and a workflow's run, as records, and what `shipmill operate` reads in
them: the release a deployment runs, and which of its statuses shipmill wrote. `forge.operate_gh` makes each
record from GitHub's answer"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.grammar import SHA
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import PATTERN, TAG_PREFIX, Version

OPERATE_NAME = OPERATE_CALLER.name

STATUS_PREFIX = "shipmill health"  # starts the description of every health status shipmill writes
COMPARE_PREFIX = "shipmill compare:"  # starts a compare status's (spec 084), which is not a health status
ROLLBACK_PREFIX = "shipmill rollback:"  # starts the mark of a rollback with no incident yet (#3814), neither of the two
DESCRIPTION_LIMIT = 140  # GitHub's limit on a status description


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
class StartedRun:
    """A run of a workflow: `status` is GitHub's (queued, in_progress, waiting, completed, ...), and
    `conclusion` how a completed one ended (success, failure, cancelled, ...), empty until then"""

    id: int
    status: str
    created_at: dt.datetime
    conclusion: str = ""
    url: str = ""  # its page on GitHub


def tag_of(deployment: Deployment, tags: Sequence[Tag]) -> Version | None:
    """The release a deployment runs: its ref when that is a release tag (shipmill dispatches
    deploys on the tag), else the newest release tag on its ref when the ref is a sha"""
    ref = deployment.ref.removeprefix("refs/tags/")
    if ref.startswith(TAG_PREFIX) and PATTERN.fullmatch(ref[len(TAG_PREFIX) :]):
        return Version.of_tag(ref)
    if SHA.fullmatch(ref):
        on = [t.version for t in tags if t.commit == ref]
        return max(on) if on else None
    return None


def is_health(status: DeploymentStatus) -> bool:
    """A health status shipmill wrote"""
    return status.description.startswith(STATUS_PREFIX)


def is_compare(status: DeploymentStatus) -> bool:
    """A compare status shipmill wrote: not part of the health history"""
    return status.description.startswith(COMPARE_PREFIX)


def is_rollback(status: DeploymentStatus) -> bool:
    """The mark that shipmill rolled this deployment back while it had no incident (#3814): not part
    of the health history"""
    return status.description.startswith(ROLLBACK_PREFIX)


def differed(statuses: Sequence[DeploymentStatus]) -> bool:
    """Whether a deployment carries a failure compare status: its answers differ from the
    previous release's, unexplained, so it is neither promoted nor rolled back to (spec 084)"""
    return any(is_compare(s) and s.state is DeploymentState.FAILURE for s in statuses)
