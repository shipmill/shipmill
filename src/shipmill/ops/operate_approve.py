"""A person's approval of what `shipmill operate` proposed: `--approve <env>` starts the deploy a proposal names, and
`--approve-rollback <env>` the rollback an incident proposes, each once and never under the hold (D-8)"""

from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release import release_marks
from shipmill.domain.release.deployment import Deployment
from shipmill.domain.release.incident_issue import CommitIncident, Incident
from shipmill.domain.release.release_marks import IncidentState
from shipmill.ops.deploy_proposal import deploy_marker
from shipmill.ops.incident_opening import incidents
from shipmill.ops.operate_hub import OperateHub, Starts
from shipmill.ops.release_proposal import app_ids, find_proposal
from shipmill.ops.rollback import rollback_branch, rollback_started, start_push_rollback, start_workflow
from shipmill.policy.autonomy import Hold
from shipmill.policy.environments import Environment
from shipmill.policy.settings import Settings

PUSH_RELEASE = "deploys on push: no release to promote or catch up"  # a push environment's deploy (spec 125)


def approve(policy: Settings, github: OperateHub, name: str, dry_run: bool, dispatcher: Starts | None = None) -> str:
    """Deploy the tag a proposal issue names, once, and close the issue; a person acting, so
    it goes under propose and observe, but never under the hold (D-8). dispatcher, when
    given, starts the deploy (the App's token, #2276)"""
    env = policy.environments.get(name)
    if env is None:
        known = ", ".join(policy.environments) or "none"
        raise ShipmillError(f"no environment {name!r} in [environments]; known: {known}")
    if env.push:
        raise ShipmillError(f"{name} {PUSH_RELEASE}")
    hold = Hold.read(github)
    if hold.on:
        raise ShipmillError(f"{hold.reason}; close it to approve a deploy")
    issue = find_proposal(github, app_ids(policy), deploy_marker(name))
    if issue is None:
        raise ShipmillError(f"no open proposal to deploy to {name}; operate opens one when a deploy waits on approval")
    tag = release_marks.proposed_tag(issue.body)
    if tag is None:
        raise ShipmillError(f"proposal #{issue.number} names no tag; the next operate run rewrites it")
    tried = [d for d in github.deployments(name) if d.ref.removeprefix("refs/tags/") == tag.tag]
    if tried:
        raise ShipmillError(
            f"{tag.tag} was deployed to {name} already (deployment {tried[0].id}); close #{issue.number}"
        )
    running = [r for r in github.workflow_runs(env.workflow, tag.tag) if r.status != "completed"]
    if running:
        raise ShipmillError(
            f"{env.workflow} is running with {tag.tag} already (run {running[0].id}, {running[0].status});"
            f" close #{issue.number} once its deployment shows"
        )
    if dry_run:
        return f"would dispatch {env.workflow} with {tag.tag} to {name} and close #{issue.number}"
    start_workflow(github, dispatcher or github, env, tag.tag, tag.tag)
    github.close_issue(issue.number, f"Approved: started `{env.workflow}` with {tag.tag} for {name}.")
    return f"dispatched {env.workflow} with {tag.tag} to {name}; closed #{issue.number}"


def _deployed_already(
    github: OperateHub, env: Environment, deployments: Sequence[Deployment], bad: Deployment, to: str
) -> str | None:
    """The deployment of the rollback's target after the bad one, unless it failed: a person starts a
    failed rollback again (#3835)"""
    started = rollback_started(github, env, deployments, bad, to, bad.created_at)
    return started.how if started is not None and started.deployed and not started.failure else None


def approve_rollback(
    policy: Settings, github: OperateHub, name: str, dry_run: bool, dispatcher: Starts | None = None
) -> str:
    """Start the rollback an incident proposes, once; a person acting, so it goes under
    propose and observe, but never under the hold (D-8). dispatcher, when given, starts the
    rollback (the App's token, #2276)"""
    env = policy.environments.get(name)
    if env is None:
        known = ", ".join(policy.environments) or "none"
        raise ShipmillError(f"no environment {name!r} in [environments]; known: {known}")
    hold = Hold.read(github)
    if hold.on:
        raise ShipmillError(f"{hold.reason}; close it to approve a rollback")
    if env.push:
        return _approve_push_rollback(policy, github, env, dry_run, dispatcher or github)
    proposed = [
        i
        for i in incidents(policy, github)
        if isinstance(i, Incident) and i.env == name and not i.issue.closed and i.state is IncidentState.PROPOSED
    ]
    if not proposed:
        raise ShipmillError(
            f"no open incident proposes a rollback of {name}; operate proposes one under propose or a hold"
        )
    incident = proposed[0]
    assert incident.to is not None  # a proposed rollback names its tag
    to = incident.to
    deployments = github.deployments(name)
    bad = [d for d in deployments if d.ref.removeprefix("refs/tags/") == incident.tag.tag]
    if bad and (deployed := _deployed_already(github, env, deployments, bad[0], to.tag)) is not None:
        raise ShipmillError(f"{to.tag} was deployed to {name} after {incident.tag.tag} already ({deployed})")
    running = [r for r in github.workflow_runs(env.workflow, to.tag) if r.status != "completed"]
    if running:
        raise ShipmillError(
            f"{env.workflow} is running with {to.tag} already (run {running[0].id}, {running[0].status})"
        )
    if dry_run:
        return f"would dispatch {env.workflow} with {to.tag} to {name}, rolling back for incident #{incident.number}"
    url = start_workflow(github, dispatcher or github, env, to.tag, to.tag)
    run = f": {url}" if url else ""
    now = incident.told(IncidentState.ROLLED_BACK, f"approved, started {env.workflow} with {to.tag}{run}")
    github.update_issue(incident.number, incident.issue.title, now.issue.body)
    github.comment_issue(incident.number, f"Approved: rolled back, started `{env.workflow}` with {to.tag}{run}.")
    return f"dispatched {env.workflow} with {to.tag} to {name}; rolled back for incident #{incident.number}"


def _approve_push_rollback(
    policy: Settings, github: OperateHub, env: Environment, dry_run: bool, dispatcher: Starts
) -> str:
    """Start the rollback a push environment's incident proposes, once (spec 125): move its
    rollback branch to the incident's target commit and start its workflow there"""
    name = env.name
    proposed = [
        i
        for i in incidents(policy, github)
        if isinstance(i, CommitIncident) and i.env == name and not i.issue.closed and i.state is IncidentState.PROPOSED
    ]
    if not proposed:
        raise ShipmillError(
            f"no open incident proposes a rollback of {name}; operate proposes one under propose or a hold"
        )
    incident = proposed[0]
    assert incident.to is not None  # a proposed rollback names its commit
    to = incident.to
    deployments = github.deployments(name)
    bad = [d for d in deployments if d.sha == incident.commit]
    if bad and (deployed := _deployed_already(github, env, deployments, bad[0], to)) is not None:
        raise ShipmillError(f"{to} was deployed to {name} after {incident.commit} already ({deployed})")
    branch = rollback_branch(name)
    running = [r for r in github.workflow_runs(env.workflow, branch) if r.status != "completed"]
    if running:
        raise ShipmillError(f"{env.workflow} is running on {branch} already (run {running[0].id}, {running[0].status})")
    if dry_run:
        return (
            f"would move {branch} to {to} and start {env.workflow} on it, rolling back {name} for incident"
            f" #{incident.number}"
        )
    url = start_push_rollback(github, dispatcher, env, to)
    run = f": {url}" if url else ""
    text = f"approved, moved {branch} to {to} and started {env.workflow} on it{run}"
    github.update_issue(
        incident.number, incident.issue.title, incident.told(IncidentState.ROLLED_BACK, text).issue.body
    )
    github.comment_issue(
        incident.number, f"Approved: rolled back, moved `{branch}` to {to} and started `{env.workflow}` on it{run}."
    )
    return (
        f"moved {branch} to {to} and started {env.workflow} on it; rolled back {name} for incident #{incident.number}"
    )
