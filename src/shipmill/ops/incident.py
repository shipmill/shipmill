"""The incident issue of an environment that fails its health checks: opened once per environment and bad release,
or a push environment's bad commit (spec 125), with the rollback it made or proposes, then commented on"""

import datetime as dt
import urllib.parse
from collections.abc import Sequence
from dataclasses import replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.incident_issue import (
    CommitIncident,
    Incident,
    commit_incident_title,
    incident_title,
    read_incident,
)
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.release_marks import Cause, IncidentMark, IncidentState
from shipmill.domain.release.tag import Tag
from shipmill.ops.observed import Observed, running
from shipmill.ops.operate_hub import OperateHub, Starts
from shipmill.ops.rollback import CommitRollback, Rollback, push_roll_back, roll_back
from shipmill.policy.autonomy import Hold
from shipmill.policy.settings import Settings


def shown_url(url: str) -> str:
    """The health URL as an incident shows it: no user, password, query, or fragment, which
    may carry a token"""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    return f"{parts.scheme}://{host}{f':{parts.port}' if parts.port else ''}{parts.path}"


def is_web(url: str) -> bool:
    """Whether the address is an http or https one, which a check can ask"""
    return urllib.parse.urlsplit(url).scheme in ("http", "https")


def incidents(policy: Settings, github: OperateHub) -> list[Incident | CommitIncident]:
    """The incidents shipmill opened, a tag's and a commit's, open and closed, newest first"""
    found = (read_incident(i) for i in github.labelled_issues(policy.operate.incident_label))
    return [i for i in found if i is not None]


def _incident_details(policy: Settings, seen: Observed, text: str, how: Sequence[str]) -> list[str]:
    """An incident body's lines after its first sentence: the health check, the last check,
    the body excerpt, the rollback, and what holds the lanes"""
    assert seen.probe is not None and seen.env.health is not None
    env = seen.env.name
    lanes = ", ".join(str(lane) for lane in Lane if lane in policy.blocker_lanes)
    lines = [
        "",
        f"- Health check: `{shown_url(seen.env.health)}`",
        f"- Last check: {seen.probe.detail}",
    ]
    if seen.probe.excerpt:
        lines.append(f"- Body: `{seen.probe.excerpt}`")
    lines += ["", f"**Rollback**: {text}."]
    if how:
        lines += ["", *how]
    lines += [
        "",
        f"While this issue is open, the {lanes} lanes don't release: the `{policy.operate.incident_label}`"
        " label holds them like the blocker label. Close it once resolved, by hand or with a hotfix pull"
        f" request's \"Fixes #N\". shipmill comments here when {env} is healthy again, and doesn't roll back"
        " a second time if the rollback fails its checks too.",
    ]
    return lines


def commit_incident_body(policy: Settings, seen: Observed, rollback: CommitRollback, now: dt.datetime) -> str:
    """A push environment's incident body (spec 125): the full bad sha and the ref it was
    deployed from, then what a tag incident's body says"""
    assert seen.current is not None
    env = seen.env.name
    since = seen.failing_since or now
    lines = [
        IncidentMark(env, rollback.state, commit=seen.current.sha, to_commit=rollback.to).pair(),
        f"**{env}** failed {seen.failed_checks} health checks in a row on commit {seen.current.sha} (deployed"
        f" from {seen.current.ref}), since {since:%Y-%m-%d %H:%M} UTC.",
        *_incident_details(policy, seen, rollback.text, rollback.how),
    ]
    return "\n".join(lines) + "\n"


def incident_body(policy: Settings, seen: Observed, rollback: Rollback, now: dt.datetime) -> str:
    assert seen.tag is not None
    env = seen.env.name
    since = seen.failing_since or now
    lines = [
        IncidentMark(env, rollback.state, tag=seen.tag, to=rollback.to).pair(),
        f"**{env}** failed {seen.failed_checks} health checks in a row on **{seen.tag.tag}**, since"
        f" {since:%Y-%m-%d %H:%M} UTC.",
        *_incident_details(policy, seen, rollback.text, rollback.how),
    ]
    return "\n".join(lines) + "\n"


def _compare_ended(seen: Observed, known: Sequence[Incident]) -> Incident | None:
    """The environment's open compare incident that the current tag, not its bad one, ends"""
    ended = [
        i
        for i in known
        if i.env == seen.env.name
        and i.cause is Cause.COMPARE
        and i.tag != seen.tag
        and not i.issue.closed
        and i.state is not IncidentState.HEALTHY
    ]
    return ended[0] if ended else None


def _healthy_again(
    github: OperateHub, seen: Observed, incident: Incident | CommitIncident, detail: str, dry_run: bool
) -> str:
    """Comment that the environment is healthy again and mark the incident so"""
    if not dry_run:
        github.comment_issue(incident.number, f"{seen.env.name} is healthy again on {running(seen)} ({detail}).")
        github.update_issue(incident.number, incident.issue.title, incident.healed())
    return f"{'would ' if dry_run else ''}comment on incident #{incident.number}: healthy again"


def push_incident(
    policy: Settings,
    github: OperateHub,
    dispatcher: Starts,
    seen: Observed,
    known: Sequence[CommitIncident],
    hold: Hold,
    now: dt.datetime,
    dry_run: bool,
) -> CommitRollback | str | None:
    """Open, comment on, or roll back for a push environment's incident, by commit (spec 125),
    as tag_incident does for a tag; what it did, or the rollback of an incident it opened or
    commented on, whose refusal ends the run in exit 2 once every environment is reported"""
    if seen.current is None or seen.env.health is None or seen.probe is None:
        return None
    env = seen.env.name
    sha = seen.current.sha
    since = seen.failing_since
    mine = [
        i
        for i in known
        if i.env == env
        and sha in (i.commit, i.to)
        and not (since is not None and i.issue.closed_at is not None and i.issue.closed_at < since)
    ]
    incident = mine[0] if mine else None
    would = "would " if dry_run else ""
    if seen.probe.healthy:
        if incident is None or incident.issue.closed or incident.state is IncidentState.HEALTHY:
            return None
        return _healthy_again(github, seen, incident, seen.probe.detail, dry_run)
    if seen.failed_checks < policy.operate.rollback_after:
        return None
    if incident is not None and incident.issue.closed:
        return (
            f"incident #{incident.number} for {incident.commit[:7]} was closed while it failed; shipmill opens"
            " another only if it fails again after recovering"
        )
    if incident is None:
        rollback = push_roll_back(policy, github, dispatcher, seen, hold, dry_run)
        if dry_run:
            return replace(rollback, text=f"would open an incident; {rollback.text}")
        fix = f"grant `issues: write` to the job that calls operate.yml in {OPERATE_CALLER}"
        try:
            number = github.create_issue(
                commit_incident_title(env, sha),
                commit_incident_body(policy, seen, rollback, now),
                (policy.operate.incident_label,),
            )
        except ShipmillError as exc:
            raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc
        return replace(rollback, text=f"opened incident #{number}; {rollback.text}")
    if incident.commit == sha:
        if incident.state is not IncidentState.HEALTHY:
            return f"incident #{incident.number} open ({incident.state})"
        rollback = push_roll_back(policy, github, dispatcher, seen, hold, dry_run)
        if not dry_run:
            text = [f"{env} fails its health checks again on {running(seen)} ({seen.probe.detail}).", ""]
            text += [f"**Rollback**: {rollback.text}.", *(("", *rollback.how) if rollback.how else ())]
            github.comment_issue(incident.number, "\n".join(text))
            github.update_issue(incident.number, incident.issue.title, incident.moved(rollback.state, rollback.to))
        return replace(rollback, text=f"{would}comment on incident #{incident.number}: failing again; {rollback.text}")
    # the environment runs the rollback's commit, and that fails its checks too
    if incident.state is IncidentState.STOPPED:
        return f"incident #{incident.number}: the rollback to {sha} fails too; waiting for a person"
    if not dry_run:
        stop = (
            f"{sha}, the rollback, fails its health checks too ({seen.probe.detail}). shipmill doesn't"
            f" roll {env} back a second time: a second automatic guess is worse than waiting for a person."
        )
        github.comment_issue(incident.number, stop)
        github.update_issue(incident.number, incident.issue.title, incident.moved(IncidentState.STOPPED, incident.to))
    return f"{would}comment on incident #{incident.number}: the rollback to {sha} fails too; no second rollback"


def tag_incident(
    policy: Settings,
    github: OperateHub,
    dispatcher: Starts,
    seen: Observed,
    tags: Sequence[Tag],
    known: Sequence[Incident],
    hold: Hold,
    now: dt.datetime,
    dry_run: bool,
) -> Rollback | str | None:
    """Open, comment on, or roll back for this environment's incident; what it did, or the
    rollback of an incident it opened or commented on, whose refusal ends the run in exit 2
    once every environment is reported"""
    if seen.current is None or seen.tag is None:
        return None
    if seen.env.health is None:
        # no health check: no health incident, but a compare incident still ends once another
        # tag's deployment reached success, the signal the compare itself waits for here (#1451)
        ended = _compare_ended(seen, known)
        if ended is None:
            return None
        detail = f"its deployment reached success; {seen.env.name} has no health check"
        return _healthy_again(github, seen, ended, detail, dry_run)
    if seen.probe is None:
        return None
    env = seen.env.name
    # an incident closed before the current stretch of failed checks began is history: the
    # person closed that failure, not this one, which opens another
    since = seen.failing_since
    mine = [
        i
        for i in known
        if i.env == env
        and seen.tag in (i.tag, i.to)
        and not (since is not None and i.issue.closed_at is not None and i.issue.closed_at < since)
    ]
    incident = mine[0] if mine else None
    would = "would " if dry_run else ""
    if seen.probe.healthy:
        if incident is not None and incident.cause is Cause.COMPARE and incident.tag == seen.tag:
            return None  # its answers differ: passing the health check on the bad tag doesn't end it
        if incident is None or incident.issue.closed or incident.state is IncidentState.HEALTHY:
            # a compare incident ends once the environment runs another tag that passes
            incident = _compare_ended(seen, known)
            if incident is None:
                return None
        return _healthy_again(github, seen, incident, seen.probe.detail, dry_run)
    if seen.failed_checks < policy.operate.rollback_after:
        return None
    if incident is not None and incident.issue.closed:
        return (
            f"incident #{incident.number} for {incident.tag.tag} was closed while it failed; shipmill opens"
            " another only if it fails again after recovering"
        )
    if incident is None:
        rollback = roll_back(policy, github, dispatcher, seen, tags, hold, dry_run)
        if dry_run:
            return replace(rollback, text=f"would open an incident; {rollback.text}")
        fix = f"grant `issues: write` to the job that calls operate.yml in {OPERATE_CALLER}"
        try:
            number = github.create_issue(
                incident_title(env, seen.tag),
                incident_body(policy, seen, rollback, now),
                (policy.operate.incident_label,),
            )
        except ShipmillError as exc:
            raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc
        return replace(rollback, text=f"opened incident #{number}; {rollback.text}")
    if incident.tag == seen.tag:
        if incident.state is not IncidentState.HEALTHY:
            return f"incident #{incident.number} open ({incident.state})"
        rollback = roll_back(policy, github, dispatcher, seen, tags, hold, dry_run)
        if not dry_run:
            text = [f"{env} fails its health checks again on {seen.tag.tag} ({seen.probe.detail}).", ""]
            text += [f"**Rollback**: {rollback.text}.", *(("", *rollback.how) if rollback.how else ())]
            github.comment_issue(incident.number, "\n".join(text))
            moved = incident.moved(rollback.state, rollback.to)
            github.update_issue(incident.number, incident.issue.title, moved)
        return replace(rollback, text=f"{would}comment on incident #{incident.number}: failing again; {rollback.text}")
    # the environment runs the rollback's tag, and that fails its checks too
    if incident.state is IncidentState.STOPPED:
        return f"incident #{incident.number}: the rollback to {seen.tag.tag} fails too; waiting for a person"
    if not dry_run:
        stop = (
            f"{seen.tag.tag}, the rollback, fails its health checks too ({seen.probe.detail}). shipmill doesn't"
            f" roll {env} back a second time: a second automatic guess is worse than waiting for a person."
        )
        github.comment_issue(incident.number, stop)
        stopped = incident.moved(IncidentState.STOPPED, incident.to)
        github.update_issue(incident.number, incident.issue.title, stopped)
    return (
        f"{would}comment on incident #{incident.number}: the rollback to {seen.tag.tag} fails too; no second rollback"
    )
