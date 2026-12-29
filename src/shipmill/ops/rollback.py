"""Rolling an environment back, once, under the rollback autonomy and the hold: a tag's environment to the last tag
that ran there healthily, a push environment to the last such commit, through shipmill's own branch (spec 125)"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import OPERATE_NAME, DeploymentState, is_health
from shipmill.domain.release.release_marks import IncidentState
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.observed import Observed, previous_release, started_run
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
    """What this run did about rolling an environment back"""

    to: Version | None
    state: IncidentState
    text: str  # a sentence for the incident and the summary
    how: tuple[str, ...] = ()  # the approve lines, for a proposed rollback
    refused: str = ""  # GitHub's refusal of the dispatch, which ends the run in exit 2


def _last_good(github: OperateHub, seen: Observed, tags: Sequence[Tag]) -> Version | None:
    """The tag a rollback deploys: the previous release's"""
    found = previous_release(github, seen, tags)
    return found.tag if found is not None else None


def _rolled_back(github: OperateHub, seen: Observed, to: Version) -> str | None:
    """How the rollback to the tag shows it was started: a deployment of it after the bad
    one, or a run of the workflow on it since the checks began failing (still queued, say)"""
    assert seen.current is not None
    newer = [d for d in seen.deployments if d.id > seen.current.id and d.ref.removeprefix("refs/tags/") == to.tag]
    if newer:
        return f"deployment {newer[0].id}"
    started = started_run(github, seen.env, to, seen.failing_since or seen.current.created_at)
    return f"run {started.id}, {started.status}" if started is not None else None


def _approve_rollback_how(env: str, cause: str) -> tuple[str, ...]:
    command = f"gh workflow run {OPERATE_NAME} -f approve-rollback={env} -f dry-run=false"
    if cause.startswith(f"held by {HOLD_LABEL}"):
        how = f"Close the open `{HOLD_LABEL}` issues first; then approve the rollback:"
    else:
        how = "To roll back, approve it:"
    return (how, "", "```", command, "```")


def roll_back(
    policy: Settings,
    github: OperateHub,
    dispatcher: Starts,
    seen: Observed,
    tags: Sequence[Tag],
    hold: Hold,
    dry_run: bool,
) -> Rollback:
    """A tag environment's rollback, under the rollback autonomy and the hold; a refused dispatch is
    caught, so the incident still opens and every environment is reported (#3797)"""
    to = _last_good(github, seen, tags)
    if to is None:
        return Rollback(None, IncidentState.FAILING, "no rollback: no earlier tag reached success here")
    stage = Stage.rollback()
    level = policy.autonomy.effective(stage, hold)
    env = seen.env
    if level is Autonomy.ACT:
        # a rollback deploys a tag that ran here before, so the at-most-once rule for deploys
        # doesn't apply to it; started once is still the rule
        if (started := _rolled_back(github, seen, to)) is not None:
            return Rollback(to, IncidentState.ROLLED_BACK, f"rollback to {to.tag} started already ({started})")
        if dry_run:
            return Rollback(to, IncidentState.ROLLED_BACK, f"would roll back: start {env.workflow} with {to.tag}")
        try:
            url = start_workflow(github, dispatcher, env, to.tag, to.tag)
        except ShipmillError as exc:
            return Rollback(to, IncidentState.FAILING, f"rollback not started: {exc}", refused=str(exc))
        run = f": {url}" if url else ""
        return Rollback(to, IncidentState.ROLLED_BACK, f"rolled back: started {env.workflow} with {to.tag}{run}")
    cause = policy.autonomy.cause(stage, hold)
    if level is Autonomy.PROPOSE:
        how = _approve_rollback_how(env.name, cause)
        return Rollback(to, IncidentState.PROPOSED, f"would roll back to {to.tag}, but {cause}", how)
    return Rollback(to, IncidentState.FAILING, f"would roll back to {to.tag}, but {cause}")


def rollback_branch(env: str) -> str:
    """shipmill's own branch a push environment's rollback moves and deploys (D-143)"""
    return f"shipmill/rollback/{env}"


@dataclass(frozen=True, slots=True)
class CommitRollback:
    """What this run did about rolling a push environment back (spec 125)"""

    to: str | None  # the target commit's sha
    state: IncidentState
    text: str  # a sentence for the incident and the summary
    how: tuple[str, ...] = ()  # the approve lines, for a proposed rollback
    refused: str = ""  # GitHub's refusal of the branch move or the dispatch, which ends the run in exit 2


def _push_previous(github: OperateHub, seen: Observed) -> str | None:
    """The commit a push environment's rollback deploys: the newest deployment before the
    current one, on another sha, that reached success there and whose last health check (if
    shipmill wrote one) didn't fail"""
    assert seen.current is not None
    for deployment in seen.deployments:
        if deployment.id >= seen.current.id or deployment.sha == seen.current.sha:
            continue
        statuses = sorted(github.deployment_statuses(deployment.id), key=lambda s: s.id)
        if not any(s.state is DeploymentState.SUCCESS for s in statuses):
            continue
        ours = [s for s in statuses if is_health(s)]
        if ours and ours[-1].state is DeploymentState.FAILURE:
            continue
        return deployment.sha
    return None


def _push_rolled_back(github: OperateHub, seen: Observed, to: str) -> str | None:
    """How a push environment's rollback to the commit shows it was started: a deployment of
    it after the bad one, or a run of the workflow on the rollback branch since the checks
    began failing (still queued, say)"""
    assert seen.current is not None
    newer = [d for d in seen.deployments if d.id > seen.current.id and d.sha == to]
    if newer:
        return f"deployment {newer[0].id}"
    since = seen.failing_since or seen.current.created_at
    branch = rollback_branch(seen.env.name)
    runs = [r for r in github.workflow_runs(seen.env.workflow, branch) if r.created_at >= since]
    return f"run {runs[0].id}, {runs[0].status}" if runs else None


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


def push_roll_back(
    policy: Settings, github: OperateHub, dispatcher: Starts, seen: Observed, hold: Hold, dry_run: bool
) -> CommitRollback:
    """A push environment's rollback through its rollback branch (spec 125), under the
    rollback autonomy and the hold, as a tag's; a refusal of either write is caught, so the
    incident still opens and every environment is reported"""
    to = _push_previous(github, seen)
    if to is None:
        return CommitRollback(None, IncidentState.FAILING, "no rollback: no earlier commit reached success here")
    stage = Stage.rollback()
    level = policy.autonomy.effective(stage, hold)
    env = seen.env
    branch = rollback_branch(env.name)
    if level is Autonomy.ACT:
        if (started := _push_rolled_back(github, seen, to)) is not None:
            return CommitRollback(to, IncidentState.ROLLED_BACK, f"rollback to {to} started already ({started})")
        if dry_run:
            text = f"would roll back to {to}: move {branch} to it and start {env.workflow} on {branch}"
            return CommitRollback(to, IncidentState.ROLLED_BACK, text)
        try:
            url = start_push_rollback(github, dispatcher, env, to)
        except ShipmillError as exc:
            return CommitRollback(to, IncidentState.FAILING, f"rollback not started: {exc}", refused=str(exc))
        run = f": {url}" if url else ""
        text = f"rolled back to {to}: moved {branch} to it and started {env.workflow} on {branch}{run}"
        return CommitRollback(to, IncidentState.ROLLED_BACK, text)
    cause = policy.autonomy.cause(stage, hold)
    if level is Autonomy.PROPOSE:
        how = _approve_rollback_how(env.name, cause)
        return CommitRollback(to, IncidentState.PROPOSED, f"would roll back to {to}, but {cause}", how)
    return CommitRollback(to, IncidentState.FAILING, f"would roll back to {to}, but {cause}")
