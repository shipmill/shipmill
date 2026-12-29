"""An incident before its rollback, and its rollback's result after (#3814): the incident is opened, or an open one
rewritten, as a rollback a person may approve; the rollback starts; the incident is completed with what came of it.
So a pass that dies at any point leaves one that neither starts a second rollback nor opens a second incident.

GitHub refusing the incident doesn't keep the environment broken: the rollback is marked on the bad release's
deployment and started all the same, the run exits 2, and a later pass opens the incident (`ops.incident_late`)"""

import contextlib
from collections.abc import Callable
from dataclasses import replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import DeploymentState
from shipmill.domain.release.incident_issue import HOLDS_START, CommitIncident, Incident, read_incident
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.release_marks import Cause
from shipmill.domain.release.rollback_mark import mark_text
from shipmill.domain.release.version import Version
from shipmill.ops.observed import Observed
from shipmill.ops.operate_hub import OperateHub
from shipmill.ops.rollback import CommitRollback, Rollback
from shipmill.policy.settings import Settings


def incidents(policy: Settings, github: OperateHub) -> list[Incident | CommitIncident]:
    """The incidents shipmill opened, a tag's and a commit's, open and closed, newest first"""
    found = (read_incident(i) for i in github.labelled_issues(policy.operate.incident_label))
    return [i for i in found if i is not None]


def bad_release(incident: Incident | CommitIncident) -> Version | str:
    """What the incident is about: its bad tag, or a push environment's bad commit"""
    return incident.tag if isinstance(incident, Incident) else incident.commit


def holds_line(policy: Settings, comments: str) -> str:
    """An incident body's paragraph on the lanes it holds and how it ends; comments: when shipmill
    comments on it again"""
    lanes = ", ".join(str(lane) for lane in Lane if lane in policy.blocker_lanes)
    return (
        f"{HOLDS_START}the {lanes} lanes don't release: the `{policy.operate.incident_label}`"
        " label holds them like the blocker label. Close it once resolved, by hand or with a hotfix pull"
        f' request\'s "Fixes #N". shipmill comments here {comments}'
    )


def refusal(exc: ShipmillError) -> str:
    """GitHub's refusal of an incident, with the grant it may lack"""
    fix = f"grant `issues: write` to the job that calls operate.yml in {OPERATE_CALLER}"
    return f"{exc}; if GitHub refused it (403): {fix}"


def _landed(policy: Settings, github: OperateHub, env: str, bad: Version | str) -> int | None:
    """The open incident a refused creation made after all, its answer lost; None when there is none, or
    when that can't be read either: the mark then stands, and the next pass finds the incident"""
    try:
        found = incidents(policy, github)
    except ShipmillError:
        return None
    return next((i.number for i in found if i.env == env and bad_release(i) == bad and not i.issue.closed), None)


def open_and_roll_back[R: (Rollback, CommitRollback)](
    policy: Settings,
    github: OperateHub,
    seen: Observed,
    cause: Cause,
    title: str,
    body: Callable[[R], str],
    planned: R,
    start: Callable[[R], R],
) -> R:
    """Open the environment's incident, then start its planned rollback and complete the incident with the
    result. One without a rollback to start raises when GitHub refuses it: the next pass tries again"""
    assert seen.current is not None
    number: int | None
    refused = ""
    try:
        number = github.create_issue(title, body(planned), (policy.operate.incident_label,))
    except ShipmillError as exc:
        if not planned.starts:
            raise ShipmillError(refusal(exc)) from exc
        refused = refusal(exc)
        number = _landed(policy, github, seen.env.name, seen.tag if seen.tag is not None else seen.current.sha)
    if not planned.starts:
        return replace(planned, text=f"opened incident #{number}; {planned.text}")
    if number is None:
        # the mark first: a rollback with neither an incident nor a mark is one nothing tells of
        to = planned.to.tag if isinstance(planned, Rollback) and planned.to is not None else str(planned.to)
        try:
            github.create_deployment_status(seen.current.id, DeploymentState.FAILURE, mark_text(to, cause))
        except ShipmillError as exc:
            why = f"incident not opened: {refused}; rollback not started, since it can't be marked either"
            raise ShipmillError(f"{why}: {exc}") from exc
        done = start(planned)
        return replace(done, text=f"{done.text}; its incident not opened", unopened=refused)
    done = start(planned)
    _complete(github, number, title, body(done), done.text)
    return replace(done, text=f"opened incident #{number}; {done.text}")


def roll_back_again[R: (Rollback, CommitRollback)](
    github: OperateHub, number: int, title: str, body: Callable[[R], str], planned: R, start: Callable[[R], R]
) -> R:
    """Start the planned rollback of an incident that was healthy again: on its record before and after. A
    refused first write doesn't hold the rollback back, since the open incident is there to tell of it"""
    if not planned.starts:
        github.update_issue(number, title, body(planned))
        return planned
    with contextlib.suppress(ShipmillError):  # the write after the rollback says it all, and raises if refused
        github.update_issue(number, title, body(planned))
    done = start(planned)
    _complete(github, number, title, body(done), done.text)
    return done


def _complete(github: OperateHub, number: int, title: str, body: str, text: str) -> None:
    """Write the rollback's result on its incident. Refused, the error tells the result, which nothing
    else does until the next pass reads it from the deployments"""
    try:
        github.update_issue(number, title, body)
    except ShipmillError as exc:
        raise ShipmillError(f"{text}; not recorded on incident #{number}: {exc}") from exc
