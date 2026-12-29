"""What an earlier pass left unfinished of an environment's incidents (#3814), brought up to date before this pass
acts on them: a rollback marked with no incident gets one, one started by a pass that died says so, and one that
failed says so and waits for a person (#3835)"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.deployment import Deployment, tag_of
from shipmill.domain.release.incident_issue import (
    ROLLBACK_STARTING,
    CommitIncident,
    Incident,
    commit_incident_title,
    compare_incident_title,
    incident_title,
    rollback_lines,
)
from shipmill.domain.release.release_marks import Cause, IncidentMark, IncidentState
from shipmill.domain.release.rollback_mark import RollbackMark
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.incident_opening import bad_release, holds_line, refusal
from shipmill.ops.observed import Observed
from shipmill.ops.operate_hub import OperateHub
from shipmill.ops.rollback import failed_how, failed_text, rollback_started, started_already, unfinished_how
from shipmill.policy.settings import Settings


@dataclass(frozen=True, slots=True)
class Late:
    """What opening the missing incidents did. `missing`: why each is still not open. `current`: one is about
    the release that runs, or the rollback that does, so this pass takes no other step on it: the next one
    reads the incident from GitHub"""

    did: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    current: bool = False


def _release(seen: Observed, deployment: Deployment, tags: Sequence[Tag]) -> Version | str:
    """What the marked deployment ran: its tag, or a push environment's commit"""
    if seen.env.push:
        return deployment.sha
    tag = tag_of(deployment, tags)
    if tag is None:
        raise ShipmillError(f"deployment {deployment.id} is marked as rolled back, and names no release tag")
    return tag


def _title(env: str, bad: Version | str, mark: RollbackMark) -> str:
    if isinstance(bad, str):
        return commit_incident_title(env, bad)
    if mark.cause is Cause.COMPARE:  # the release it was compared with is the one it was rolled back to
        return compare_incident_title(env, bad, Version.of_tag(mark.to))
    return incident_title(env, bad)


def _body(
    policy: Settings, env: str, bad: Version | str, mark: RollbackMark, state: IncidentState, how: Sequence[str]
) -> str:
    """The body of an incident opened after its rollback: what its mark and the deployments still tell"""
    if isinstance(bad, str):
        pair = IncidentMark(env, state, commit=bad, to_commit=mark.to)
        name, passing = f"commit {bad}", f"when {env} is healthy again"
    else:
        pair = IncidentMark(env, state, tag=bad, to=Version.of_tag(mark.to), cause=mark.cause)
        name = f"**{bad.tag}**"
        compared = mark.cause is Cause.COMPARE
        passing = f"once {env} runs a tag other than {bad.tag}" if compared else f"when {env} is healthy again"
    if mark.cause is Cause.COMPARE:
        what = f"**{env}** answered differently on {name} than on **{mark.to}**, the release before it"
    else:
        what = f"**{env}** failed its health checks in a row on {name}"
    return "\n".join(
        [
            pair.pair(),
            f"{what}. GitHub refused this incident when shipmill rolled {env} back, {mark.at:%Y-%m-%d %H:%M} UTC,"
            " so it opens after its rollback.",
            "",
            *how,
            "",
            holds_line(policy, f"{passing}, and doesn't roll back a second time by itself."),
            "",
        ]
    )


def _answered(mark: RollbackMark, env: str, bad: Version | str, known: Sequence[Incident | CommitIncident]) -> bool:
    """Whether an incident tells of the marked rollback: one of its release, unless a person closed it
    before the mark, which makes it an earlier failure's"""
    return any(
        i.env == env and bad_release(i) == bad and not (i.issue.closed_at is not None and i.issue.closed_at < mark.at)
        for i in known
    )


def open_missing(
    policy: Settings,
    github: OperateHub,
    seen: Observed,
    tags: Sequence[Tag],
    known: Sequence[Incident | CommitIncident],
    dry_run: bool,
) -> Late:
    """Open the incident of each rollback marked with none, whatever the environment runs now. It starts
    nothing: a rollback that shows no run or deployment waits for a person, since it may have started"""
    env = seen.env
    by_id = {d.id: d for d in seen.deployments}
    did: list[str] = []
    missing: list[str] = []
    told: set[Version | str] = set()
    current = False
    running = None if seen.current is None else (seen.current.sha if env.push else seen.tag)
    for mark in github.rollback_marks(env.name):
        deployment = by_id.get(mark.deployment)
        if deployment is None:
            continue
        bad = _release(seen, deployment, tags)
        if bad in told or _answered(mark, env.name, bad, known):
            continue
        told.add(bad)
        current |= running in (bad, mark.to if env.push else Version.of_tag(mark.to))
        name = bad.tag if isinstance(bad, Version) else bad[:7]
        if dry_run:
            did.append(f"would open an incident for {name}, rolled back with none")
            continue
        started = rollback_started(github, env, seen.deployments, deployment, mark.to, deployment.created_at)
        if started is not None:
            state, text, how = started_already(env.name, mark.to, started)
        else:
            state, text = IncidentState.PROPOSED, f"no run of the rollback to {mark.to} shows"
            how = unfinished_how(env.name)
        body = _body(policy, env.name, bad, mark, state, rollback_lines(text, how))
        try:
            number = github.create_issue(_title(env.name, bad, mark), body, (policy.operate.incident_label,))
        except ShipmillError as exc:
            missing.append(refusal(exc))
            did.append(f"incident for {name} still not opened")
        else:
            did.append(f"opened incident #{number} for {name}; {text}")
    return Late(tuple(did), tuple(missing), current)


def _due(seen: Observed, incident: Incident | CommitIncident, running: Version | str | None) -> bool:
    """Whether the incident may have something new to say of its rollback: an open one of the release that
    runs, started or waiting on an approval, unless this pass finds the environment healthy again"""
    if incident.env != seen.env.name or incident.issue.closed or bad_release(incident) != running:
        return False
    if incident.state not in (IncidentState.PROPOSED, IncidentState.ROLLED_BACK):
        return False
    compared = isinstance(incident, Incident) and incident.cause is Cause.COMPARE
    return compared or seen.probe is None or not seen.probe.healthy


def record_rollback(
    github: OperateHub, seen: Observed, known: Sequence[Incident | CommitIncident], dry_run: bool
) -> tuple[list[Incident | CommitIncident], str | None]:
    """The incidents with the running release's brought up to date, and what that did. One that waits on an
    approval while its target's deployment shows here has its rollback under way, whoever started it; one
    whose rollback failed waits on an approval, says why once, and starts nothing (#3835)"""
    current = seen.current
    if current is None:
        return list(known), None
    running = current.sha if seen.env.push else seen.tag
    for at, i in enumerate(known):
        if i.to is None or not _due(seen, i, running):
            continue
        to = i.to.tag if isinstance(i.to, Version) else i.to
        # a rollback for answers that differ started while the health check passed, or before it failed
        compared = isinstance(i, Incident) and i.cause is Cause.COMPARE
        since = current.created_at if compared or seen.failing_since is None else seen.failing_since
        started = rollback_started(github, seen.env, seen.deployments, current, to, since)
        if started is None:
            continue
        waits = i.state is IncidentState.PROPOSED
        if started.failure:
            # a run alone isn't enough for one never seen started: a shared workflow's may be another environment's
            ours = not waits or started.deployed or seen.env.push or i.says(ROLLBACK_STARTING)
            if not ours or i.says(failed_text(to)):
                continue
            state, text, how = IncidentState.PROPOSED, f"{failed_text(to)}{started.failure}", failed_how(seen.env.name)
        elif waits and started.deployed:
            state, text, how = IncidentState.ROLLED_BACK, f"rollback to {to} started ({started.how})", ()
        else:
            continue
        now = i.told(state, text, how)
        if now.issue.body == i.issue.body:  # an older shipmill's, with no paragraph to say it in: never twice
            continue
        if not dry_run:  # the state first: a comment that fails is lost, never said twice
            github.update_issue(i.number, i.issue.title, now.issue.body)
            github.comment_issue(i.number, "\n".join([f"The {text}.", *(("", *how) if how else ())]))
        did = f"{'would mark' if dry_run else 'marked'} incident #{i.number} {state}: {text}"
        return [*known[:at], now, *known[at + 1 :]], did
    return list(known), None
