"""Rolling an environment back, once, under the rollback autonomy and the hold: a tag's environment to the last tag
that ran there healthily, a push environment to the last such commit, through shipmill's own branch (spec 125).
A rollback is planned and started apart, so its incident is on record in between (#3814): `ops.incident_opening`"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import (
    OPERATE_NAME,
    Deployment,
    DeploymentState,
    StartedRun,
    is_health,
    is_rollback,
)
from shipmill.domain.release.incident_issue import ROLLBACK_STARTING
from shipmill.domain.release.release_marks import IncidentState
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.observed import Observed, previous_release
from shipmill.ops.operate_hub import OperateHub, Starts
from shipmill.policy.autonomy import HOLD_LABEL, Autonomy, Hold, Stage
from shipmill.policy.environments import Environment
from shipmill.policy.settings import Settings


def start_workflow(github: OperateHub, dispatcher: Starts, env: Environment, ref: str, tag: str | None) -> str | None:
    """Start the environment's workflow on the ref, with the tag (none for a push
    environment's rollback, spec 125), through the dispatcher: the App's client when
    operate.yml minted its token, so the run's triggering actor is the App (#2276), else
    github itself, the workflow token's"""
    try:
        return dispatcher.dispatch(env.workflow, ref, tag, env.inputs)
    except ShipmillError as exc:
        if dispatcher is github:
            raise
        fix = "give the App in [agents] app_id Actions: write on this repository"
        raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc


@dataclass(frozen=True, slots=True)
class Rollback:
    """What this run did about rolling an environment back, or plans to while `starts` is set"""

    to: Version | None
    state: IncidentState
    text: str  # a sentence for the incident and the summary
    how: tuple[str, ...] = ()  # the approve lines, for a proposed rollback
    refused: str = ""  # GitHub's refusal of the dispatch, which ends the run in exit 2
    starts: bool = False  # planned: start_rollback starts it once its incident is on record
    unopened: str = ""  # GitHub's refusal of the incident, which ends the run in exit 2 (#3814)


def _last_good(github: OperateHub, seen: Observed, tags: Sequence[Tag]) -> Version | None:
    """The tag a rollback deploys: the previous release's"""
    found = previous_release(github, seen, tags)
    return found.tag if found is not None else None


def rollback_branch(env: str) -> str:
    """shipmill's own branch a push environment's rollback moves and deploys (D-143)"""
    return f"shipmill/rollback/{env}"


def target_deployments(env: Environment, deployments: Sequence[Deployment], bad: Deployment, to: str) -> list[int]:
    """The deployments of the rollback's tag, or its commit in a push environment, after the bad one, newest first"""
    ran = ((d.id, d.sha if env.push else d.ref.removeprefix("refs/tags/")) for d in deployments)
    return [id_ for id_, ref in ran if id_ > bad.id and ref == to]


@dataclass(frozen=True, slots=True)
class Started:
    """A rollback that was started: how that shows, and why it failed, empty unless it did (#3835)"""

    how: str
    failure: str = ""
    deployed: bool = False  # a deployment of the target shows, not only a run of the workflow


def rollback_started(
    github: OperateHub,
    env: Environment,
    deployments: Sequence[Deployment],
    bad: Deployment,
    to: str,
    since: dt.datetime,
) -> Started | None:
    """Whether the rollback to the tag or the commit was started: a deployment of it after the bad one, or a
    run of the workflow since then (still queued, say) on the tag, or on the rollback branch of a push
    environment. It failed when no run is unfinished, no such deployment ever reached success, and the newest
    deployment or run ended otherwise, or the run deployed nothing here"""
    ref = rollback_branch(env.name) if env.push else to
    runs = [r for r in github.workflow_runs(env.workflow, ref) if r.created_at >= since]
    found = target_deployments(env, deployments, bad, to)
    made = {d.id: d.created_at for d in deployments}
    if runs and runs[0].status == "completed" and not any(made[d] >= runs[0].created_at for d in found):
        # the deployments were read before the runs: one that ended in between made its deployment since,
        # though an earlier attempt's shows already
        found = target_deployments(env, github.deployments(env.name), bad, to)
    if found:
        how = f"deployment {found[0]}"
    elif runs:
        how = f"run {runs[0].id}, {runs[0].status}"
    else:
        return None
    if any(r.status != "completed" for r in runs):
        return Started(how, deployed=bool(found))
    return Started(how, _failure(github, env, found, runs[0] if runs else None), deployed=bool(found))


def _failure(github: OperateHub, env: Environment, found: Sequence[int], run: StartedRun | None) -> str:
    """Why a rollback with no unfinished run failed, with its newest run's link; empty when it didn't, or when
    its deployment is still going and no run tells otherwise"""
    histories = [sorted(github.deployment_statuses(d), key=lambda s: s.id) for d in found]
    if any(s.state is DeploymentState.SUCCESS for statuses in histories for s in statuses):
        return ""
    link = f": {run.url}" if run is not None and run.url else ""
    if run is not None and run.conclusion != "success":
        return f"run {run.id} ended in {run.conclusion or 'no conclusion'}{link}"
    if not found:
        return f"run {run.id} succeeded and deployed nothing to {env.name}{link}" if run is not None else ""
    state = histories[0][-1].state if histories[0] else DeploymentState.PENDING
    if state in (DeploymentState.FAILURE, DeploymentState.ERROR):
        return f"deployment {found[0]} ended in {state}{link}"
    return ""


def _started(github: OperateHub, seen: Observed, to: str) -> Started | None:
    """How the current deployment's rollback shows it was started since its checks began failing"""
    assert seen.current is not None
    since = seen.failing_since or seen.current.created_at
    return rollback_started(github, seen.env, seen.deployments, seen.current, to, since)


def started_already(env: str, to: str, started: Started) -> tuple[IncidentState, str, tuple[str, ...]]:
    """What an incident says of a rollback started before it: its state, a sentence, and, for one that
    failed, how a person starts it again"""
    if started.failure:
        return IncidentState.PROPOSED, f"{failed_text(to)}{started.failure} (started already)", failed_how(env)
    return IncidentState.ROLLED_BACK, f"rollback to {to} started already ({started.how})", ()


def approve_lines(env: str, how: str) -> tuple[str, ...]:
    """The command that approves the environment's rollback, under a line that says when to use it"""
    command = f"gh workflow run {OPERATE_NAME} -f approve-rollback={env} -f dry-run=false"
    return (how, "", "```", command, "```")


def _approve_rollback_how(env: str, cause: str) -> tuple[str, ...]:
    if cause.startswith(f"held by {HOLD_LABEL}"):
        return approve_lines(env, f"Close the open `{HOLD_LABEL}` issues first; then approve the rollback:")
    return approve_lines(env, "To roll back, approve it:")


def unfinished_how(env: str) -> tuple[str, ...]:
    """What an incident says of a rollback shipmill can't tell was started: it starts none again by itself"""
    return approve_lines(env, "If no run of it shows, approve it; shipmill doesn't start it a second time by itself:")


def failed_text(to: str) -> str:
    """Opens an incident's sentence on a rollback that failed, by which a later pass knows it was said"""
    return f"rollback to {to} failed: "


def failed_how(env: str) -> tuple[str, ...]:
    """What an incident says of a rollback that failed: only a person starts it again (#3835)"""
    return approve_lines(env, "shipmill doesn't start it a second time by itself. To start it again, approve it:")


def plan_rollback(
    policy: Settings, github: OperateHub, seen: Observed, tags: Sequence[Tag], hold: Hold, dry_run: bool
) -> Rollback:
    """A tag environment's rollback, under the rollback autonomy and the hold. One to start now reads as
    proposed until start_rollback did: a pass that dies in between leaves it to a person"""
    to = _last_good(github, seen, tags)
    if to is None:
        return Rollback(None, IncidentState.FAILING, "no rollback: no earlier tag reached success here")
    stage = Stage.rollback()
    level = policy.autonomy.effective(stage, hold)
    env = seen.env
    if level is Autonomy.ACT:
        # a rollback deploys a tag that ran here before, so the at-most-once rule for deploys
        # doesn't apply to it; started once is still the rule
        if (started := _started(github, seen, to.tag)) is not None:
            return Rollback(to, *started_already(env.name, to.tag, started))
        if dry_run:
            return Rollback(to, IncidentState.ROLLED_BACK, f"would roll back: start {env.workflow} with {to.tag}")
        text = f"{ROLLBACK_STARTING}{env.workflow} with {to.tag}"
        return Rollback(to, IncidentState.PROPOSED, text, unfinished_how(env.name), starts=True)
    cause = policy.autonomy.cause(stage, hold)
    if level is Autonomy.PROPOSE:
        how = _approve_rollback_how(env.name, cause)
        return Rollback(to, IncidentState.PROPOSED, f"would roll back to {to.tag}, but {cause}", how)
    return Rollback(to, IncidentState.FAILING, f"would roll back to {to.tag}, but {cause}")


def start_rollback(github: OperateHub, dispatcher: Starts, env: Environment, planned: Rollback) -> Rollback:
    """Start the planned rollback; a refused dispatch is caught, so the incident says so and every
    environment is reported (#3797)"""
    to = planned.to
    assert to is not None  # a rollback to start names its tag
    try:
        url = start_workflow(github, dispatcher, env, to.tag, to.tag)
    except ShipmillError as exc:
        return Rollback(to, IncidentState.FAILING, f"rollback not started: {exc}", refused=str(exc))
    run = f": {url}" if url else ""
    return Rollback(to, IncidentState.ROLLED_BACK, f"rolled back: started {env.workflow} with {to.tag}{run}")


@dataclass(frozen=True, slots=True)
class CommitRollback:
    """What this run did about rolling a push environment back (spec 125)"""

    to: str | None  # the target commit's sha
    state: IncidentState
    text: str  # a sentence for the incident and the summary
    how: tuple[str, ...] = ()  # the approve lines, for a proposed rollback
    refused: str = ""  # GitHub's refusal of the branch move or the dispatch, which ends the run in exit 2
    starts: bool = False  # planned: start_commit_rollback starts it once its incident is on record
    unopened: str = ""  # GitHub's refusal of the incident, which ends the run in exit 2 (#3814)


def _push_previous(github: OperateHub, seen: Observed) -> str | None:
    """The commit a push environment's rollback deploys: the newest deployment before the
    current one, on another sha, that reached success there, whose last health check (if
    shipmill wrote one) didn't fail, and which shipmill didn't mark as rolled back"""
    assert seen.current is not None
    for deployment in seen.deployments:
        if deployment.id >= seen.current.id or deployment.sha == seen.current.sha:
            continue
        statuses = sorted(github.deployment_statuses(deployment.id), key=lambda s: s.id)
        if not any(s.state is DeploymentState.SUCCESS for s in statuses):
            continue
        ours = [s for s in statuses if is_health(s)]
        if (ours and ours[-1].state is DeploymentState.FAILURE) or any(is_rollback(s) for s in statuses):
            continue
        return deployment.sha
    return None


def start_push_rollback(github: OperateHub, dispatcher: Starts, env: Environment, sha: str) -> str | None:
    """Move the rollback branch to the commit and start the environment's workflow on it with
    environment=<env> alone, both with the dispatcher's token (D-141); the run's URL when
    GitHub tells it"""
    branch = rollback_branch(env.name)
    try:
        dispatcher.move_branch(branch, sha)
    except ShipmillError as exc:
        if dispatcher is github:
            fix = f"grant `contents: write` to the job that calls operate.yml in {OPERATE_CALLER}"
        else:
            fix = "give the App in [agents] app_id Contents: write on this repository"
        raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc
    return start_workflow(github, dispatcher, env, branch, None)


def plan_commit_rollback(
    policy: Settings, github: OperateHub, seen: Observed, hold: Hold, dry_run: bool
) -> CommitRollback:
    """A push environment's rollback through its rollback branch (spec 125), under the
    rollback autonomy and the hold, planned as a tag's"""
    to = _push_previous(github, seen)
    if to is None:
        return CommitRollback(None, IncidentState.FAILING, "no rollback: no earlier commit reached success here")
    stage = Stage.rollback()
    level = policy.autonomy.effective(stage, hold)
    env = seen.env
    branch = rollback_branch(env.name)
    if level is Autonomy.ACT:
        if (started := _started(github, seen, to)) is not None:
            return CommitRollback(to, *started_already(env.name, to, started))
        if dry_run:
            text = f"would roll back to {to}: move {branch} to it and start {env.workflow} on {branch}"
            return CommitRollback(to, IncidentState.ROLLED_BACK, text)
        text = f"{ROLLBACK_STARTING}{env.workflow} on {branch}, moved to {to}"
        return CommitRollback(to, IncidentState.PROPOSED, text, unfinished_how(env.name), starts=True)
    cause = policy.autonomy.cause(stage, hold)
    if level is Autonomy.PROPOSE:
        how = _approve_rollback_how(env.name, cause)
        return CommitRollback(to, IncidentState.PROPOSED, f"would roll back to {to}, but {cause}", how)
    return CommitRollback(to, IncidentState.FAILING, f"would roll back to {to}, but {cause}")


def start_commit_rollback(
    github: OperateHub, dispatcher: Starts, env: Environment, planned: CommitRollback
) -> CommitRollback:
    """Start the planned rollback; a refusal of either write is caught, as a tag's (S-125-9)"""
    to = planned.to
    assert to is not None  # a rollback to start names its commit
    branch = rollback_branch(env.name)
    try:
        url = start_push_rollback(github, dispatcher, env, to)
    except ShipmillError as exc:
        return CommitRollback(to, IncidentState.FAILING, f"rollback not started: {exc}", refused=str(exc))
    run = f": {url}" if url else ""
    text = f"rolled back to {to}: moved {branch} to it and started {env.workflow} on {branch}{run}"
    return CommitRollback(to, IncidentState.ROLLED_BACK, text)
