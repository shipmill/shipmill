"""One pass of `shipmill operate`: watch each environment in [environments] and move releases along.

Each run reads what runs where from GitHub's deployments, checks each environment's health
URL, records the result as a deployment status (the health history: no state lives outside
GitHub, D-6), and then:

- promotes: an environment with `from` gets the tag its source has run healthily for
  `bake_minutes`, counted from the source deployment's success, every check since passing
- catches a missed deploy: an environment with `lane` that is behind its lane's newest tag
  (land's dispatch failed, say) gets that tag

Either deploy follows the environment's deploy autonomy under the hold: act dispatches its
workflow, propose opens or updates one issue that `--approve <env>` acts on, observe only
reports. A proposal closes once the environment runs its tag or a later one, whoever
deployed it. shipmill deploys a tag to an environment at most once: a deployment of that tag
there, in any state, means it was tried, and so does a run of the environment's workflow on
the tag (still queued, or failed before its deploy job made a deployment).

Health: a GET of `health` answering 2xx within 10 s. When the body is a JSON object with a
string `version`, it must name the deployed release (`1.2.0` or `v1.2.0`), so a stale
instance answering 200 doesn't count as healthy. Statuses are written only when the state
changes: `in_progress` while baking, `success` once baked (or at once when nothing is
promoted from the environment). A failed check writes `failure`, which restarts the bake,
once per check until `[operate] rollback_after` of them stand in a row: those statuses are
the count of failed checks, so a failing stretch writes at most that many.

Rollback and incidents: at `rollback_after` failed checks in a row, operate opens one issue
labelled `[operate] incident_label` per environment and bad tag (found again by a hidden
line holding the environment, the tags, and its state), and rolls the environment back to
the previous tag that reached success there, under the rollback autonomy and the hold: act
starts the environment's workflow on that tag; propose (or act under a hold, D-8) has the
incident say so, and `--approve-rollback <env>` does it once; observe only says so. A
rollback is the one deploy exempt from deploying a tag at most once: its tag ran there
before by definition. It is still started once: a deployment of it after the bad one, or a
run of the workflow on it since the checks began failing, means it was. Later runs comment
on the incident instead of opening another: when the environment is healthy again, and
when the rollback's tag fails its checks too, where shipmill stops rather than guess a
second time. The planner holds the blocker lanes while an incident is open.

Compare (spec 084): an environment that declares probes has its current deployment's answers
compared once with the previous release's, at its first passing check, each probe a GET of
the address the deploy job's `environment: url` recorded. Every counted probe the same writes
a `shipmill compare:` success status, which is not part of the health history. A difference
is explained by a `Changes answers:` line in the body of a pull request merged between the
two tags, which also writes success; an unexplained one opens the incident at once (its
hidden line holding `cause=compare`), rolls back as a failed health check does, writes a
`failure` compare status, and keeps the deployment from promotion and from being a rollback's
target. A compare incident reads healthy again only once another tag passes its check.

A push environment (`deploy = "push"`, spec 125) deploys each push on its own: its current
deployment is a commit, named `<ref>@<sha7>`, whose health is checked and recorded as a
tagged one's, with no `version` compared and no bake. Nothing is promoted to it or caught up.
Its incident names commits (`commit=` on the hidden line), one per environment and bad
commit, and its rollback target is the newest earlier commit that reached success there with
no failed last health status. A rollback moves shipmill's own branch `shipmill/rollback/<env>`
to that commit and starts the environment's workflow on it with `environment=<env>` alone
(D-143), under the same autonomy, hold, and started-once rules as a tag's.

The incident is written before its rollback starts, as `proposed`, and completed with the
rollback's result (#3814), so a run that dies in between leaves one that waits for a person: later
runs start nothing for it, and mark it `rolled-back` once the target's deployment shows. A rollback
whose run or deployment failed is said once on its incident, which goes back to `proposed`, so a
person can start it again with `--approve-rollback`; shipmill never does by itself (#3835). When GitHub
refuses the incident, the rollback starts all the same, marked by a `shipmill rollback:` status on the
bad deployment, which is part of neither the health history nor the compare; the run exits 2, and each
later run opens the missing incident, whatever runs there by then.

When GitHub refuses a rollback, a tag's or a push environment's, the incident opens in state
`failing` naming the refusal, and the run exits 2 once every environment is reported. Later runs
find that incident and start no second rollback.

One environment's failure is its own (#3798). When its deployments, its health history or a pull
request's body its compare needs can't be read, nothing is written for it; when a call fails while
the run acts on it, the run goes no further there. Either way it is reported with the error, the
others get their checks, promotions, rollbacks and incidents, nothing is promoted from it or to it,
and the run exits 2 naming it. What every environment needs (the tags, the hold, the incidents) stops
the whole run when it can't be read."""

import datetime as dt
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.release.deployment import (
    DESCRIPTION_LIMIT,
    STATUS_PREFIX,
    DeploymentState,
    differed,
    is_compare,
    is_rollback,
)
from shipmill.domain.release.health import Http
from shipmill.domain.release.incident_issue import CommitIncident, Incident
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.tag import Tag
from shipmill.ops.compare_incident import Compared, mark_compared
from shipmill.ops.deploy_proposal import Wanted, act, close_deployed
from shipmill.ops.incident import push_incident, tag_incident
from shipmill.ops.incident_late import Late, open_missing, record_rollback
from shipmill.ops.incident_opening import incidents
from shipmill.ops.observed import Observed, observe, running, started_run
from shipmill.ops.operate_approve import PUSH_RELEASE
from shipmill.ops.operate_hub import OperateHub, ReleaseGit, Starts
from shipmill.ops.release_proposal import ProposalHub
from shipmill.ops.rollback import CommitRollback, Rollback
from shipmill.policy.autonomy import Hold
from shipmill.policy.environments import Environment
from shipmill.policy.settings import Settings
from shipmill.reconcile.compare_answers import compare

MISSED_GRACE = dt.timedelta(minutes=30)  # land dispatches right after tagging; give that deploy time to show
_PUSH_HINT = '; set deploy = "push" in [environments.{name}] if its workflow deploys on push'


@dataclass(frozen=True, slots=True)
class Report:
    environment: str
    tag: str
    health: str
    action: str


@dataclass(frozen=True, slots=True)
class Pass:
    """`not_started`: each rollback GitHub refused, `<env>: rollback not started: <why>`. The pass reports every
    environment first (S-125-9, #3797). `failed`: each environment that couldn't be read, `<env>: not read: <why>`,
    or whose turn an error ended, `<env>: stopped: <why>` (#3798), and each incident GitHub refused,
    `<env>: incident not opened: <why>` (#3814)"""

    reports: tuple[Report, ...]
    not_started: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()


def _minutes(span: dt.timedelta) -> int:
    return int(span.total_seconds() // 60)


def _bake_target(env: Environment, environments: Mapping[str, Environment]) -> int:
    """The longest bake any environment promoted from this one waits for; 0 when none is"""
    return max((e.bake_minutes for e in environments.values() if e.source == env.name), default=0)


def _health_text(seen: Observed, target: int, rollback_after: int, now: dt.datetime) -> str:
    if seen.current is None:
        return "no deployment"
    if not seen.env.health:
        return "no health URL"
    if seen.probe is None:  # a tag environment's deployment is checked only when it names a release
        return "not checked"
    if not seen.probe.healthy:
        since = f", failing for {_minutes(now - seen.failing_since)} min" if seen.failing_since else ""
        count = f", {min(seen.failed_checks, rollback_after)} of {rollback_after} failed checks to roll back"
        return f"unhealthy: {seen.probe.detail}{since}{count}"
    healthy = seen.healthy_for(now) or dt.timedelta()
    if target and _minutes(healthy) < target:
        return f"healthy ({seen.probe.detail}), baking {_minutes(healthy)} of {target} min"
    return f"healthy ({seen.probe.detail})"


def _status(seen: Observed, target: int, rollback_after: int, now: dt.datetime) -> tuple[DeploymentState, str] | None:
    """The status the current deployment should carry, when it differs from its latest. A
    failed check is written each time until rollback_after stand in a row: they count them"""
    if seen.current is None or seen.probe is None:
        return None
    if not seen.probe.healthy:
        if seen.failed_checks > rollback_after:
            return None
        return DeploymentState.FAILURE, f"{STATUS_PREFIX}: {seen.probe.detail}"[:DESCRIPTION_LIMIT]
    healthy = seen.healthy_for(now) or dt.timedelta()
    if _minutes(healthy) >= target:
        wanted = (DeploymentState.SUCCESS, f"{STATUS_PREFIX}: baked" if target else f"{STATUS_PREFIX}: healthy")
    else:
        wanted = (DeploymentState.IN_PROGRESS, f"{STATUS_PREFIX}: baking for {target} min")
    health = [s for s in seen.statuses if not (is_compare(s) or is_rollback(s))]
    if health and health[-1].state is wanted[0]:
        return None
    return wanted[0], wanted[1][:DESCRIPTION_LIMIT]


def _lane_versions(lane: Lane, tags: Sequence[Tag]) -> list[Tag] | None:
    """The tags a lane releases; None for hotfix, whose tags look like stable ones"""
    if lane is Lane.DEV:
        return [t for t in tags if t.version.dev is not None]
    if lane is Lane.RC:
        return [t for t in tags if t.version.pre is not None and t.version.dev is None]
    if lane is Lane.STABLE:
        return [t for t in tags if t.version.is_stable]
    return None


def _wanted(
    seen: Observed,
    observed: Mapping[str, Observed],
    tags: Sequence[Tag],
    now: dt.datetime,
    differing: frozenset[str],
    failed: Collection[str],
) -> Wanted | str:
    """The deploy this environment waits for, or why none; differing names the environments
    whose current deployment answers differently from its previous release (spec 084), and
    failed those this run couldn't read or stopped on, which nothing is promoted from"""
    env = seen.env
    if env.push:
        return PUSH_RELEASE
    if env.source is not None:
        if env.source in failed:
            return f"{env.source} failed this run: nothing is promoted from it"
        source = observed[env.source]
        if source.current is None:
            return f"{env.source} has no deployment to promote"
        if source.tag is None:
            return f"{env.source}'s deployment ref {source.current.ref!r} names no release tag"
        if seen.tag is not None and seen.tag >= source.tag:
            return f"on {seen.tag.tag}" if seen.tag == source.tag else f"ahead of {env.source} ({source.tag.tag})"
        if env.source in differing:
            return f"{env.source} answers differently on {source.tag.tag}"
        healthy = source.healthy_for(now)
        if healthy is None:
            return f"{env.source} is unhealthy on {source.tag.tag}"
        if _minutes(healthy) < env.bake_minutes:
            return f"{source.tag.tag} baking on {env.source}: {_minutes(healthy)} of {env.bake_minutes} min"
        why = f"healthy on {env.source} for the {env.bake_minutes} min bake"
        # the source's own run of a shared workflow made its deployment, so it started before it
        return Wanted(source.tag, why, promote=True, since=source.current.created_at)
    assert env.lane is not None  # an environment takes a lane or a source
    released = _lane_versions(env.lane, tags)
    if released is None:
        return "up to date (hotfix tags aren't told from stable ones, so a missed hotfix deploy isn't caught)"
    newest = max(released, key=lambda t: t.version) if released else None
    if newest is None:
        return f"no {env.lane} release yet"
    if seen.current is None:
        return f"no deployment yet; {newest.name} is the newest {env.lane} release"
    if seen.tag is None:
        hint = _PUSH_HINT.format(name=env.name) if _branch(seen.current.ref, tags) else ""
        return f"deployment ref {seen.current.ref!r} names no release tag{hint}"
    if seen.tag >= newest.version:
        return "up to date"
    if now - newest.date < MISSED_GRACE:
        return f"{newest.name} just landed; its deploy may still be starting"
    why = f"the newest {env.lane} release, which its deploy missed"
    return Wanted(newest.version, why, promote=False, since=newest.date)


def _branch(ref: str, tags: Sequence[Tag]) -> bool:
    """Whether a deployment's ref names a branch: not a sha, and no tag of the repository"""
    if ref.startswith("refs/tags/") or SHA.fullmatch(ref):
        return False
    return ref.removeprefix("refs/heads/") not in {t.name for t in tags}


def _sources_first(environments: Mapping[str, Environment]) -> list[str]:
    """The environments in the order the run acts on them: each after the one it is promoted
    from, so a source whose turn stopped is known before its target's promotion is weighed
    (#3798); otherwise in the config's order, which the report keeps"""
    order: list[str] = []

    def place(name: str) -> None:
        if name in order:
            return
        source = environments[name].source
        if source is not None and source in environments:
            place(source)
        order.append(name)

    for name in environments:
        place(name)
    return order


def _told(name: str, did: Rollback | CommitRollback | str, refused: list[str], unopened: list[str]) -> str:
    """What an incident's step did, for the report; a rollback GitHub refused is added to refused, and an
    incident it refused to unopened"""
    if isinstance(did, str):
        return did
    if did.refused:
        refused.append(f"{name}: rollback not started: {did.refused}")
    if did.unopened:
        unopened.append(f"{name}: incident not opened: {did.unopened}")
    return did.text


def operate(
    policy: Settings,
    git: ReleaseGit,
    github: OperateHub,
    http: Http,
    now: dt.datetime,
    dry_run: bool,
    proposer: ProposalHub | None = None,
    dispatcher: Starts | None = None,
) -> Pass:
    """One run over every environment; git is operate's checkout, which holds the release tags.
    proposer, when given, opens and updates the deploy proposals (the App's token, so the
    maintainer queue trusts them, #1371); dispatcher, when given, starts every deploy and
    rollback (the App's token, so a deploy guard can admit it, #2276); github does everything
    else"""
    starts = dispatcher or github
    environments = policy.environments
    tags = git.tags()
    hold = Hold.read(github) if environments else Hold()
    rollback_after = policy.operate.rollback_after
    observed: dict[str, Observed] = {}
    compares: dict[str, Compared | str | None] = {}
    failures: dict[str, str] = {}  # why this run couldn't read an environment, or stopped on it (#3798)
    # every read and compare before any write: a promotion sees a difference found now, and an
    # environment with a failed read, a pull request's body included, has nothing written for it
    for name, env in environments.items():
        try:
            seen = observe(github, http, env, tags, now)
            compares[name] = compare(git, github, http, seen, tags)
        except ShipmillError as exc:
            failures[name] = f"not read: {exc}"
        else:
            observed[name] = seen
    failed = {
        name
        for name, found in compares.items()
        if isinstance(found, Compared) and found.state is DeploymentState.FAILURE
    }
    differing = frozenset(failed | {name for name, seen in observed.items() if differed(seen.statuses)})
    checked = any(seen.probe is not None for seen in observed.values())
    # without a health check, a compared environment's deployment success may end its compare incident
    unchecked = any(s.env.health is None and s.env.probes and s.current is not None for s in observed.values())
    # a rollback's mark is answered by the incidents, whatever the environment runs now (#3814)
    marked = any((s.env.health or s.env.probes) and s.current is not None for s in observed.values())
    found = incidents(policy, github) if checked or failed or unchecked or marked else []
    reports: dict[str, Report] = {}
    refused: list[str] = []  # GitHub's refusals of a rollback, by environment (S-125-9, #3797)
    unopened: list[str] = []  # and of an incident, whose rollback started all the same (#3814)
    for name in _sources_first(environments):
        if name not in observed:
            reports[name] = Report(name, "-", "not read", failures[name])
            continue
        seen = observed[name]
        target = _bake_target(seen.env, environments)
        actions: list[str] = []
        try:
            status = _status(seen, target, rollback_after, now)
            # what an earlier run left unfinished comes first, so this one acts on what it did
            late = Late()
            if (seen.env.health or seen.env.probes) and seen.current is not None:
                late = open_missing(policy, github, seen, tags, found, dry_run)
                actions += late.did
                unopened += [f"{name}: incident not opened: {why}" for why in late.missing]
            all_known, caught_up = record_rollback(github, seen, found, dry_run)
            if caught_up is not None:
                actions.append(caught_up)
            known = [i for i in all_known if isinstance(i, Incident)]
            commits = [i for i in all_known if isinstance(i, CommitIncident)]
            # the incident before the status: if nothing of it can be written, the next run still
            # counts this check, and tries again
            incident: Rollback | CommitRollback | str | None = None
            if not late.current:
                incident = (
                    push_incident(policy, github, starts, seen, commits, hold, now, dry_run)
                    if seen.env.push
                    else tag_incident(policy, github, starts, seen, tags, known, hold, now, dry_run)
                )
            if incident is not None:  # told before the next write, whose failure would lose it
                actions.append(_told(name, incident, refused, unopened))
            if status is not None:
                assert seen.current is not None  # a status is only wanted for a current deployment
                if not dry_run:
                    github.create_deployment_status(seen.current.id, *status)
                actions.insert(0, f"{'would mark' if dry_run else 'marked'} {status[0]}")
            # after the health status: the compare follows a check this run passed
            compared = compares[name]
            if isinstance(compared, Compared) and not late.current:
                did = mark_compared(policy, github, starts, seen, compared, tags, known, hold, dry_run)
                actions.append(_told(name, did, refused, unopened))
            elif isinstance(compared, str):
                actions.append(compared)
            wanted = _wanted(seen, observed, tags, now, differing, failures)
            waits = False  # a deploy waits: its proposal is updated, not closed
            if isinstance(wanted, str):
                actions.append(wanted)
            elif (tried := seen.tried(wanted.tag)) is not None:
                states = github.deployment_statuses(tried.id)
                state = states[-1].state if states else DeploymentState.PENDING
                actions.append(
                    f"{wanted.tag.tag} was deployed here already ({state}); shipmill doesn't deploy it again"
                )
            elif (started := started_run(github, seen.env, wanted.tag, wanted.since)) is not None:
                # a deploy job makes its deployment only when it starts, after the jobs it needs and
                # a wait for a runner: until then the run is the only sign the tag was dispatched
                actions.append(
                    f"{seen.env.workflow} already ran with {wanted.tag.tag} ({started.status}, run {started.id});"
                    " shipmill doesn't deploy it again"
                )
            else:
                waits = True
                actions.append(act(policy, github, proposer or github, starts, seen.env, wanted, hold, dry_run))
            if not waits and (closed := close_deployed(policy, github, seen, dry_run)) is not None:
                actions.append(closed)
        except ShipmillError as exc:
            failures[name] = f"stopped: {exc}"
            actions.append(failures[name])
        health = _health_text(seen, target, rollback_after, now)
        reports[name] = Report(name, running(seen), health, "; ".join(actions))
    told = tuple(f"{name}: {failures[name]}" for name in environments if name in failures)
    return Pass(tuple(reports[name] for name in environments), tuple(refused), (*unopened, *told))


def _cell(text: str) -> str:
    """The text as one table cell: on one line, with no bar"""
    return " ".join(text.split()).replace("|", "/")


def summary(reports: Sequence[Report], dry_run: bool) -> str:
    if not reports:
        return "No [environments] in the config: nothing to operate.\n"
    lines = [
        f"### shipmill operate{' (dry run)' if dry_run else ''}",
        "",
        "| Environment | Tag | Health | Action |",
        "|---|---|---|---|",
    ]
    lines += [f"| {r.environment} | {r.tag} | {_cell(r.health)} | {_cell(r.action)} |" for r in reports]
    return "\n".join(lines) + "\n"
