"""Spec 169 slice 18 (S-169-29): the watch's tiers, and the rows of tiers 1 and 2: an incident, a
failed operate, a red default branch (spec 079), a failed release bot, a stale work branch and a tag
missing from PyPI. Lifted from `state/watch.py`. Each rule takes the
facts it reads and the clock; `forge.watch_reads` makes the reads, `domain.gate.watch_landing` has tier 3's
rows.
"""

import datetime as dt
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.gate_records import age
from shipmill.domain.gate.red_base import BaseState
from shipmill.domain.gate.watch_facts import Issue, Job, Run, Tag, WatchRefused, parse_time
from shipmill.domain.gate.watch_row import BASE_RED, BOT_FAILED, WatchRow, made
from shipmill.domain.grammar import RUN_ID
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import STATE_ROWS, Setup, gate_rule
from shipmill.domain.items.label import HOLD
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import PATTERN, TAG_PREFIX, Version

VETOED = "VETOED"  # triage_state.py's state and this script's row for an unanswered veto (spec 030)
LEAD = ("INCIDENT_OPEN", "HOLD")  # the report starts with these, in this order
# spec 160 D3: an open incident whose body opens with no incident pair, as INCIDENT_OPEN notes it
UNREAD_INCIDENT = "no incident pair: shipmill operate doesn't read it (one opened before spec 160 reads so)"
# the statuses of a run that hasn't finished: shipmill's github.ACTIVE_STATUSES, in its order
UNFINISHED = ("queued", "in_progress", "waiting", "pending", "requested")
ACTIVE = set(UNFINISHED)
# gate's headless notifications read. TIERS names watch rows only (S-127-6): its ISSUES rows
# are one per triage state, tier 4's those triage_state.py's STATES places in tier 4
# (DECIDED_STATES) and tier 6's every other. Tiers 5 and 7 and BOT_STALLED are the sweep's: the gate
# reads them from its last --sweep. D-69 (#921) retired tier 8, UNANNOUNCED
TIERS: dict[int, tuple[str, ...]] = {
    1: ("INCIDENT_OPEN", "OPERATE_FAILED"),
    2: (BASE_RED, "BOT_FAILED", "NOT_PUBLISHED", "WORK_BRANCH_STALE", "BOT_STALLED"),  # BASE_RED first (spec 079)
    # LAND_DUE: the land window's queue head (spec 056); AGENT_DRAFT: the App's own draft to resume (D-67)
    # PRS_PARKED: report only, so tier 3 shows what it left out of PRS_OPEN (S-061-11)
    3: ("LAND_DUE", "PRS_OPEN", "AGENT_DRAFT", "NEEDS_DECISION", "PRS_PARKED"),
    4: (VETOED, "ISSUES", "NEEDS_DECISION"),
    5: ("UPGRADE_PENDING", "UPSTREAM_DUE"),
    6: ("ISSUES",),
    # PLANS: read without the goal report, so no goal's PLAN_DUE (D-165); SPEC_DUE and
    # FEEDBACK_DUE: accepted opportunities and handed-over requests (spec 074). D-165 (#2488):
    # DIRECTION_DUE is no gate row; the weekly retro takes it up
    7: ("DIRECTION_PENDING", "PLANS", "SPEC_DUE", "FEEDBACK_DUE"),
}


def run_id(url: str) -> str:
    """The id a run's URL names; a URL that names no run is refused, never guessed"""
    found = RUN_ID.search(url)
    if found is None:
        raise WatchRefused(f"{url!r} is not a workflow run's URL")
    return found.group(1)


def rerun_fix(repo: str, url: str) -> str:
    """The rerun of a failed run's failed jobs, the id read from the run's URL"""
    return f"gh run rerun {run_id(url)} --failed -R {repo}"


def skill_fix(skill: str, repo: str) -> str:
    return f"/shipmill:{skill} {repo}"


@dataclass(frozen=True)
class Due:
    """A release the shipmill planner would cut now: its reason and the lane it names"""

    reason: str
    lane: str


def failed_run(runs: list[Run]) -> Run | None:
    """The newest finished run, newest first, when it failed; a cancelled run is skipped: a
    newer push cancels the settle wait on purpose"""
    finished = [r for r in runs if r.status == "completed" and r.conclusion != "cancelled"]
    return finished[0] if finished and finished[0].conclusion not in {"success", "skipped"} else None


# -- a failed release run whose land pushed its tag (#2393) ----------------------------------------

# land.yml's jobs that need land: a rerun of a run's failed jobs reruns them alone, never land
AFTER_LAND = frozenset({"close-proposal", "cleanup", "upgrade", "milestone"})
PUBLISHED = "PUBLISHED"
PUBLISHING = "PUBLISHING"
# how much earlier than its run a tag may read, the runner's clock behind GitHub's; land tags minutes
# after its run starts, so a tag older than this is never the run's
CLOCK_SKEW = dt.timedelta(minutes=1)


@dataclass(frozen=True)
class LandSteps:
    """What land publishes for a tag, from its lane's rule in the policy: the branch it starts workflows on,
    the GitHub release's title and whether it is a pre-release (None on a lane that makes no GitHub
    release), the lane's dispatch and after_publish workflows, and its environments' deploys, each its
    environment's name and workflow, which land starts on the tag after the dispatch workflows"""

    branch: str
    release: tuple[str, bool] | None
    dispatch: tuple[str, ...]
    after_publish: tuple[str, ...]
    deploys: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class LandedReads:
    """What a failed release run's BOT_FAILED fix reads once a version tag may be its own: tags, the version
    tags the report fetched, each with its commit's parent; publish, its publish rows by tag; jobs, a run's
    jobs by its id, with its head commit (None when GitHub hides them), asked only when a tag was created
    since the run started; released, whether a tag has a GitHub release; runs_on, the runs on a tag, as
    publish_row reads them; steps, what land publishes for a tag (None when no lane the policy enables cuts
    it); the last three asked only for a tag that is the run's"""

    tags: Sequence[Tag]
    publish: Mapping[str, WatchRow]
    jobs: Callable[[int], list[Job] | None]
    released: Callable[[str], bool]
    runs_on: Callable[[str], list[Run]]
    steps: Callable[[str], LandSteps | None]


def tag_lanes(tag: str) -> tuple[Lane, ...]:
    """The lanes that cut a version tag: a .devN the dev lane, a pre-release the rc lane, and a stable
    version the stable lane or a hotfix"""
    version = Version.of_tag(tag)
    if version.dev is not None:
        return (Lane.DEV,)
    if version.pre is not None:
        return (Lane.RC,)
    return (Lane.STABLE, Lane.HOTFIX)


def since_started(failed: Run, tags: Sequence[Tag]) -> list[Tag]:
    """The version tags created since the failed run started, CLOCK_SKEW early, each naming a version land
    cuts (a tag such as v2.0.0-beta.1 is none): the only ones its land can have pushed, so a run with none
    keeps its rerun and reads nothing more (G-15)"""
    return [
        t
        for t in tags
        if t.created >= failed.created - CLOCK_SKEW and PATTERN.fullmatch(t.name.removeprefix(TAG_PREFIX))
    ]


def run_head(jobs: list[Job] | None) -> str:
    """The run's head commit, as each of its jobs carries it; empty when its jobs are unread or carry none"""
    return next((j.head_sha for j in jobs or [] if j.head_sha), "")


def landed_tag(candidates: Sequence[Tag], jobs: list[Job] | None) -> Tag | None:
    """The version tag the failed run's land pushed, of candidates (since_started): the one whose release
    commit land made on the run's head commit, its first parent being the base prepare stamped, which is
    the commit the run started on; never by the order runs started in or their clocks. A run whose head
    no tag's parent matches tagged none, unless a candidate's parent is unread; with the head unread, the
    oldest candidate, as jobs it can't read give the landed fix. None when its release never reached
    origin"""
    head = run_head(jobs)
    found = list(candidates)
    if head:
        found = [t for t in candidates if t.parent == head] or [t for t in candidates if not t.parent]
    return min(found, key=lambda t: t.created) if found else None


def only_after_land(jobs: list[Job] | None) -> bool:
    """Whether a failed release run's failed jobs are all land.yml's jobs after land, named `<caller job> /
    <job>`; jobs unread (None), or none failed, is never a guess that they are"""
    if jobs is None:
        return False
    failed = [j for j in jobs if j.conclusion not in {"success", "skipped", "neutral"}]
    return bool(failed) and all(j.name.rpartition(" / ")[2] in AFTER_LAND for j in failed)


def land_never_ran(jobs: list[Job] | None) -> bool:
    """Whether the run's jobs show its land never ran (skipped, as when prepare or CI failed, or absent), so
    it pushed no tag, whichever run's head the tag was made on; jobs unread (None) is never a guess that"""
    if jobs is None:
        return False
    return not any(j.name.rpartition(" / ")[2] == "land" and j.conclusion not in {"", "skipped"} for j in jobs)


def started(workflows: Sequence[str], branch: str, tag: str, repo: str) -> list[str]:
    """The commands that start workflows on branch with -f tag=<tag>, as land starts them"""
    return [f"gh workflow run {name} --ref {branch} -f tag={tag} -R {repo}" for name in workflows]


def publish_steps(repo: str, tag: str, row: WatchRow | None, steps: LandSteps, reads: LandedReads) -> list[str]:
    """What is left of the tag's publish: nothing once PyPI lists it, a wait while its publish may still run
    (the publish grace period), else the rerun of the failed run on the tag publish_row finds, else the
    lane's dispatch workflows started again"""
    if not steps.dispatch or (row is not None and row.state == PUBLISHED):
        return []
    if row is not None and row.state == PUBLISHING:
        return [f"wait for its {' and '.join(steps.dispatch)} run to finish ({row.detail})"]
    failed = failed_run(reads.runs_on(tag))
    if failed is not None:
        return [rerun_fix(repo, failed.url)]
    return started(steps.dispatch, steps.branch, tag, repo)


def deployed(deploys: Sequence[tuple[str, str]], tag: str, repo: str) -> list[str]:
    """The commands that start each environment's deploy workflow on the tag, as land starts them"""
    return [
        f"gh workflow run {workflow} --ref {tag} -f tag={tag} -f environment={name} -R {repo}"
        for name, workflow in deploys
    ]


def landed_fix(repo: str, url: str, tag: str, reads: LandedReads) -> str:
    """BOT_FAILED's fix for a release run whose land pushed tag and then failed: land refuses a rerun once
    the tag is on origin, so the fix names what is left in land's order: the GitHub release when the tag has
    none, the tag's publish, the lane's environment deploys, and then its after_publish workflows"""
    number = run_id(url)
    row = reads.publish.get(tag)
    steps = reads.steps(tag)
    left: list[str] = []
    if steps is None:
        left.append(
            f"rerun its failed publish run or start the lane's dispatch workflows with -f tag={tag}, its"
            f" environments' deploy workflows on {tag}, then its after_publish workflows"
        )
    else:
        if steps.release is not None and not reads.released(tag):
            title, pre = steps.release
            notes = f"{tag}-notes.md"
            create = f"gh release create {tag} -R {repo} --verify-tag --title {shlex.quote(title)} --notes-file {notes}"
            left.append(f"shipmill notes --version {tag[1:]} > {notes}, then {create}{' --prerelease' if pre else ''}")
            if row is None or row.state != PUBLISHED:
                left += started(steps.dispatch, steps.branch, tag, repo)  # land stopped before it started them
            left += deployed(steps.deploys, tag, repo)
        else:
            left += publish_steps(repo, tag, row, steps, reads)
            # land got past the release, so it may have started a deploy before it failed
            left += [
                f"unless a {workflow} run on {tag} deployed {name} already, {command}"
                for (name, workflow), command in zip(steps.deploys, deployed(steps.deploys, tag, repo), strict=True)
            ]
        after = started(steps.after_publish, steps.branch, tag, repo)
        left += [f"once {tag} is published, {after[0]}", *after[1:]] if after else []
    log = f"gh run view {number} --log-failed -R {repo}"
    return (
        f"{tag} is on origin already, so land refuses a rerun of run {number}; finish the release instead: "
        + "; ".join([*left, f"{log} shows where land stopped"])
    )


def bot_failed_fix(failed: Run, repo: str, landed: LandedReads | None) -> str:
    """The rerun of the failed run, unless a version tag is its own and land or a job before it failed: then
    what is left of the release (landed_fix). Its jobs, which carry its head commit, are read only when a
    tag was created since it started; when only jobs after land failed, the rerun reruns them alone and
    stays the fix. Without landed (the sweep, which reads no tag) the rerun"""
    candidates = [] if landed is None else since_started(failed, landed.tags)
    if landed is None or not candidates:
        return rerun_fix(repo, failed.url)
    jobs = landed.jobs(int(run_id(failed.url)))
    tag = None if only_after_land(jobs) or land_never_ran(jobs) else landed_tag(candidates, jobs)
    if tag is None:
        return rerun_fix(repo, failed.url)
    return landed_fix(repo, failed.url, tag.name, landed)


def bot_rows(
    runs: list[Run],
    due: Due | None,
    now: dt.datetime,
    grace: dt.timedelta,
    name: str,
    repo: str,
    landed: LandedReads | None = None,
) -> list[WatchRow]:
    """Classify the bot from its recent runs, newest first, and a planned due release; landed, what a failed
    run whose tag landed takes its fix from (#2393)"""
    rows = []
    failed = failed_run(runs)
    if failed is not None:
        fix = bot_failed_fix(failed, repo, landed)
        rows.append(made(BOT_FAILED, name, f"{failed.conclusion}: {failed.url}", fix, run=failed.url))  # #3818
    if due is not None:
        active = any(r.status in ACTIVE for r in runs)
        recent = bool(runs) and now - runs[0].created < grace
        if not active and not recent:
            start = f"gh workflow run {name} -R {repo} -f lane={due.lane} -f dry-run=false"
            rows.append(made("BOT_STALLED", name, f"due and not running: {due.reason}", start))
    return rows or [made("BOT_OK", name, "")]


def work_branch_rows(branches: dict[str, str], runs: list[Run], workflow: str, repo: str) -> list[WatchRow]:
    """Each work branch on origin (name to commit) while none of the workflow's unfinished
    runs (fetch_unfinished) is queued or in progress: no run owns it, so it stops every
    later run. Its fix is the watch's repair, which checks the owners again before it
    deletes the branch: never a bare delete"""
    if any(r.status in ACTIVE for r in runs):
        return []
    return [
        made(
            "WORK_BRANCH_STALE",
            name,
            f"at {sha[:12]}, and no run of {workflow} is queued or in progress",
            skill_fix("github-ship-watch", repo),
        )
        for name, sha in sorted(branches.items())
    ]


def first_upload(project: object, package: str) -> dt.datetime | None:
    """The earliest upload time across every file of every release in a project's PyPI
    JSON; None when PyPI holds no file of it. A malformed answer stops the watch"""
    releases = project.get("releases") if isinstance(project, dict) else None
    if not isinstance(releases, dict):
        raise WatchRefused(f"PyPI {package}: the project JSON has no releases table")
    times = []
    for version, files in releases.items():
        if not isinstance(files, list):
            raise WatchRefused(f"PyPI {package}: release {version} lists no files")
        for file in files:
            uploaded = file.get("upload_time_iso_8601") if isinstance(file, dict) else None
            if not isinstance(uploaded, str):
                raise WatchRefused(f"PyPI {package}: a file of {version} has no upload_time_iso_8601")
            times.append(parse_time(uploaded))
    return min(times) if times else None


def publish_row(
    tag: Tag,
    package: str | None,
    listed: bool | None,
    now: dt.datetime,
    grace: dt.timedelta,
    first: dt.datetime | None = None,
    *,
    repo: str,
    runs_on: Callable[[str], list[Run]],
) -> WatchRow:
    """A version tag against PyPI; first is the package's earliest upload there, and a tag
    created before it was cut before the repo published, so its absence needs no repair.
    runs_on reads the runs on a tag, newest first, only for a NOT_PUBLISHED row's fix"""
    if package is None or listed is None:
        return made("NO_REGISTRY", tag.name, "")
    if listed:
        return made("PUBLISHED", tag.name, f"{package} {tag.name[1:]} on PyPI")
    if first is not None and tag.created < first:
        return made("PREDATES_PUBLISH", tag.name, f"{package} {tag.name[1:]} tagged before the first PyPI upload")
    if now - tag.created < grace:
        return made("PUBLISHING", tag.name, f"tagged {int((now - tag.created).total_seconds() // 60)} min ago")
    fix = publish_fix(repo, tag.name, runs_on(tag.name))
    return made("NOT_PUBLISHED", tag.name, f"{package} {tag.name[1:]} missing from PyPI", fix)


def publish_fix(repo: str, tag: str, runs: list[Run]) -> str:
    """The rerun of the newest finished run on the tag when it failed; else where to look"""
    failed = failed_run(runs)
    if failed is not None:
        return rerun_fix(repo, failed.url)
    return f"find the publish run for {tag}: gh run list -R {repo} --branch {tag}"


def operate_rows(runs: list[Run], caller: str, repo: str) -> list[WatchRow]:
    failed = failed_run(runs)
    if failed is not None:
        return [made("OPERATE_FAILED", caller, f"{failed.conclusion}: {failed.url}", rerun_fix(repo, failed.url))]
    return []


type Reading = Callable[[Issue], tuple[str, str] | None]
"""The state and note the triage read's gate gives an issue before any other rule, None where it gives none: who
wrote it (issue_origin.origin) and an open question on it (item_rules.gate_rule)"""


def gate_reading(facts: Callable[[Issue], ItemFacts], setup: Setup, label: str) -> Reading:
    """The triage read's gate over an issue's facts, as the rules setup sets them and with label, the incident label
    the watch reads, so the watch, `state triage`, `items show` and `status` read one issue alike (#4033)"""

    def read(issue: Issue) -> tuple[str, str] | None:
        found = facts(issue)
        answerers = setup.answerers()
        return gate_rule(found, setup.bot_login, setup.trusted_only, setup.home, answerers, label, setup.app_unread)

    return read


def incident_rows(
    issues: list[Issue], label: str, now: dt.datetime, repo: str, paired: Callable[[str], bool], read: Reading
) -> list[WatchRow]:
    """INCIDENT_OPEN per open issue with the label that a session may take up: one the triage read's gate (read)
    gives no state, or a state whose holder is an agent, as it does shipmill's incident and a trusted person's. One
    it gives to the maintainer (an outsider's, or one with an open question) or to nobody (an author that isn't
    known) has no row: triage, `items show` and `status` say who holds it (D-16, D-267, #4033). One whose body
    opens with no `incident` pair (paired: whether one does) is noted so (spec 160 D3): shipmill operate doesn't
    read it, so an incident it opened before spec 160 neither stops a second incident nor a second rollback; close
    it once resolved"""
    rows = []
    for issue in issues:
        if label not in issue.labels:
            continue
        gated = read(issue)
        if gated is not None and Holder(STATE_ROWS[gated[0]].holder) is not Holder.AGENT:
            continue
        prs = " ".join(f"#{n}" for n in issue.closing_prs)
        linked = f"PR {prs} links it" if prs else "no PR links it"
        detail = f"{issue.title}; open {age(now - issue.created)}, {linked}"
        if not paired(issue.body):
            detail += f"; {UNREAD_INCIDENT}"
        if issue.closing_prs:
            hotfix = " or ".join(f"{repo}#{n}" for n in issue.closing_prs)
            fix = f"land the hotfix pull request linked to it: {hotfix}"
        else:
            fix = f"{skill_fix('github-issue-resolve', repo)}#{issue.number}"
        rows.append(made("INCIDENT_OPEN", f"#{issue.number}", detail, fix, named=tuple(issue.closing_prs)))
    return rows


def hold_fix(number: int, repo: str) -> str:
    return f"close #{number} when the factory may go on: gh issue close {number} -R {repo}"


def hold_rows(issues: list[Issue], now: dt.datetime, repo: str) -> list[WatchRow]:
    """The open holds; the fix is the person's decision to lift one (D-15), never an agent's"""
    return [
        made(
            "HOLD",
            f"#{i.number}",
            f"{i.title}; opened by @{i.author} {age(now - i.created)} ago ({i.created:%Y-%m-%d %H:%M} UTC)",
            hold_fix(i.number, repo),
        )
        for i in issues
        if HOLD in i.labels
    ]


# -- the default branch, red (spec 079) -------------------------------------------------------

BASE_LIMIT = 30  # `script base-red`'s --limit, which a NO_GREEN row names
LAND_SKILL = "github-pr-triage"  # its ci-failures.md's "A red default branch" says what a session does


@dataclass(frozen=True)
class BaseReading:
    """`script base-red`'s reading: what a BASE_RED row names of it. candidates are
    each candidate's merged pull request number, or None for a commit no pull request merged,
    with its SHA"""

    state: BaseState
    branch: str
    sha: str
    pending: tuple[str, ...]
    rerun: tuple[str, ...]
    candidates: tuple[tuple[str, int | None], ...]
    repair: tuple[int, ...]
    asked: tuple[int, ...]


def numbered(numbers: Sequence[int]) -> str:
    return " ".join(f"#{n}" for n in numbers)


def base_row(reading: BaseReading, level: str, repo: str) -> WatchRow | None:
    """The BASE_RED row of a reading (S-079-6): for every state but GREEN, its detail the state
    in words and the numbers it names, then the repair or question open; for GREEN with the
    question issue still open, `green again, close #Q`; else none. An agent's row only under
    [autonomy] revert propose or act, and then for green again, or a reading with neither a
    repair nor a question open (with one, it is tier 3's or tier 4's), save PENDING, a rerun
    still running, which has nothing for a session to do yet"""
    subject = f"{reading.branch}@{reading.sha[:7]}"
    acts = level in ("propose", "act")
    if reading.state == "GREEN":
        if not reading.asked:
            return None
        said = shlex.quote(f"{subject} is green again")
        fix = "; ".join(f"shipmill gh issue close {n} -R {repo} --comment {said}" for n in reading.asked)
        return made(
            BASE_RED,
            subject,
            f"green again, close {numbered(reading.asked)}",
            fix,
            needs_agent=acts,
            named=tuple(reading.asked),
        )
    names = " ".join(f"#{pull}" if pull is not None else sha[:7] for sha, pull in reading.candidates)
    words = {
        "PENDING": "rerun running",
        "RERUN_DUE": "rerun due",
        "CULPRIT": f"culprit {names}",
        "CANDIDATES": f"candidates {names}",
        "NO_GREEN": f"no green in the last {BASE_LIMIT} commits",
    }[reading.state]
    parts = [words]
    parts += [f"repair open: {numbered(reading.repair)}"] if reading.repair else []
    parts += [f"asked in {numbered(reading.asked)}"] if reading.asked else []
    if reading.repair:
        fix = skill_fix(LAND_SKILL, repo)  # land the repair (D-75)
    elif reading.asked:
        fix = f"answer the needs-decision question on {repo} {numbered(reading.asked)}"
    elif reading.state == "RERUN_DUE":
        fix = "; ".join(rerun_fix(repo, url) for url in reading.rerun)
    elif reading.state == "PENDING":
        fix = f"wait for the rerun: {' '.join(reading.pending)}"
    else:
        fix = skill_fix(LAND_SKILL, repo)
    agent = acts and reading.state != "PENDING" and not reading.repair and not reading.asked
    culprits = [
        pull for _, pull in reading.candidates if pull is not None and reading.state in ("CULPRIT", "CANDIDATES")
    ]
    about = tuple(dict.fromkeys((*culprits, *reading.repair, *reading.asked)))
    return made(BASE_RED, subject, "; ".join(parts), fix, needs_agent=agent, named=about)


def ordered(rows: list[WatchRow]) -> list[WatchRow]:
    """Incidents and holds first, the rest in the order found"""
    return sorted(rows, key=lambda r: LEAD.index(r.state) if r.state in LEAD else len(LEAD))


# the rows the gate reads every sweep_hours, no tier's own read (spec 046)
SWEPT = (
    "BOT_STALLED",
    "UPGRADE_PENDING",
    "UPSTREAM_DUE",
    "DIRECTION_PENDING",
    "PLANS",
    "SPEC_DUE",
    "FEEDBACK_DUE",
)
# #2494: the one read each swept state comes from, which --sweep runs
# and nothing else: no triage, pull request, tag or PyPI, milestone, incident, or hold read (D-58).
# A state added to SWEPT needs its read here (tests/test_sweep_reads.py)
SWEPT_READS: dict[str, str] = {
    "BOT_STALLED": "release",  # the release workflow's runs, and shipmill plan's due release
    "UPGRADE_PENDING": "upgrades",  # the open shipmill-upgrade issues
    "UPSTREAM_DUE": "upstream",  # `state upstream`, only with [product] repos
    "DIRECTION_PENDING": "direction",  # the direction's state, only with [agents]
    "PLANS": "intake",  # `state intake`, without the goal triggers (D-165)
    "SPEC_DUE": "intake",
    "FEEDBACK_DUE": "intake",
}
