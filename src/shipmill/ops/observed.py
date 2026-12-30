"""One environment as a pass of `shipmill operate` finds it: what runs there, its health now and the history its
deployment statuses hold, and the releases that ran there before"""

import datetime as dt
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from shipmill.domain.release.deployment import (
    Deployment,
    DeploymentState,
    DeploymentStatus,
    StartedRun,
    differed,
    is_compare,
    is_health,
    is_rollback,
    tag_of,
)
from shipmill.domain.release.health import Http, Probe, probe
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.operate_hub import OperateHub
from shipmill.policy.environments import Environment


@dataclass(frozen=True, slots=True)
class Observed:
    """One environment as this run found it"""

    env: Environment
    deployments: tuple[Deployment, ...]  # newest first
    current: Deployment | None  # the newest deployment that reached success
    statuses: tuple[DeploymentStatus, ...]  # the current deployment's, oldest first
    tag: Version | None
    probe: Probe | None  # None: no health URL, or nothing to check
    bake_start: dt.datetime | None  # when the current healthy stretch began
    failing_since: dt.datetime | None  # when the current run of failed checks began
    failed_checks: int  # failed checks in a row, this run's included; 0 while healthy or unchecked

    def healthy_for(self, now: dt.datetime) -> dt.timedelta | None:
        """How long the current deployment has been healthy; None while it isn't. Without a
        health URL, the time since it succeeded"""
        if self.bake_start is None or (self.probe is not None and not self.probe.healthy):
            return None
        return now - self.bake_start

    def tried(self, tag: Version) -> Deployment | None:
        """The newest deployment of the tag here, in any state"""
        hits = [d for d in self.deployments if d.ref.removeprefix("refs/tags/") == tag.tag]
        return hits[0] if hits else None


def observe(github: OperateHub, http: Http, env: Environment, tags: Sequence[Tag], now: dt.datetime) -> Observed:
    deployments = tuple(github.deployments(env.name))
    for deployment in deployments:
        statuses = tuple(github.deployment_statuses(deployment.id))
        succeeded = [s for s in statuses if s.state is DeploymentState.SUCCESS]
        if succeeded:
            break
    else:
        return Observed(env, deployments, None, (), None, None, None, None, 0)
    # a push environment's deployment is its commit, whatever its ref (spec 125): no release
    tag = None if env.push else tag_of(deployment, tags)
    checked = probe(http, env.health, tag) if env.health and (tag is not None or env.push) else None
    ours = [s for s in statuses if is_health(s)]
    failures = [s for s in ours if s.state is DeploymentState.FAILURE]
    bake_start: dt.datetime | None = succeeded[0].created_at
    if failures:  # a failed check restarts the bake: it counts from the first passing one after
        recovered = [s for s in ours if s.id > failures[-1].id]
        bake_start = recovered[0].created_at if recovered else now
    failing_since = None
    failed_checks = 0
    if checked is not None and not checked.healthy:
        bake_start = None
        # each failed check writes a failure status (up to rollback_after): the ones that end
        # the history are the checks failed in a row before this one, the first of them its start
        trailing = 0
        health = [s for s in statuses if not (is_compare(s) or is_rollback(s))]
        for status in reversed(health):
            if not (is_health(status) and status.state is DeploymentState.FAILURE):
                break
            trailing += 1
        failing_since = health[-trailing].created_at if trailing else now
        failed_checks = trailing + 1
    return Observed(env, deployments, deployment, statuses, tag, checked, bake_start, failing_since, failed_checks)


def running(seen: Observed) -> str:
    """What the environment runs, as a report names it: its tag, or a push environment's
    `<ref>@<sha7>` (spec 125)"""
    if seen.current is not None and seen.env.push:
        return f"{seen.current.ref}@{seen.current.sha[:7]}"
    return seen.tag.tag if seen.tag else (seen.current.ref if seen.current else "-")


@dataclass(frozen=True, slots=True)
class Previous:
    """The release before the current one in an environment: its tag and its statuses"""

    tag: Version
    statuses: tuple[DeploymentStatus, ...]  # oldest first


def earlier(github: OperateHub, seen: Observed, tags: Sequence[Tag]) -> Iterator[Previous]:
    """The deployments before the current one that reached success there, on another tag,
    newest first"""
    assert seen.current is not None and seen.tag is not None  # only a checked deployment has one
    for deployment in seen.deployments:
        tag = tag_of(deployment, tags)
        if deployment.id >= seen.current.id or tag is None or tag == seen.tag:
            continue
        statuses = github.deployment_statuses(deployment.id)
        if any(s.state is DeploymentState.SUCCESS for s in statuses):
            yield Previous(tag, tuple(sorted(statuses, key=lambda s: s.id)))


def previous_release(github: OperateHub, seen: Observed, tags: Sequence[Tag]) -> Previous | None:
    """The newest deployment before the current one that reached success there, on another
    tag, whose last health check (if shipmill wrote one) didn't fail, whose answers didn't
    differ from the release before it (spec 084), and which shipmill didn't mark as rolled back"""
    for found in earlier(github, seen, tags):
        ours = [s for s in found.statuses if is_health(s)]
        if ours and ours[-1].state is DeploymentState.FAILURE:
            continue
        if differed(found.statuses) or any(is_rollback(s) for s in found.statuses):
            continue
        return found
    return None


def started_run(github: OperateHub, env: Environment, tag: Version, since: dt.datetime) -> StartedRun | None:
    """The newest run of the environment's workflow on the tag started since then"""
    runs = [r for r in github.workflow_runs(env.workflow, tag.tag) if r.created_at >= since]
    return runs[0] if runs else None
