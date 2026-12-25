"""Spec 169 slice 18 (S-169-29): the watch's tiers, and the rows of tiers 1 and 2: an incident, a
failed operate, a red default branch (spec 079), a failed release bot, a stale work branch and a tag
missing from PyPI. Lifted from `state/watch.py`. Each rule takes the
facts it reads and the clock; `forge.watch_reads` makes the reads, `domain.gate.watch_landing` has tier 3's
rows.
"""

import datetime as dt
import json
import shlex
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.gate.gate_records import age
from shipmill.domain.gate.watch_facts import Issue, Run, Tag, WatchRefused, parse_time
from shipmill.domain.gate.watch_row import BASE_RED, WatchRow, made
from shipmill.domain.grammar import RUN_ID, SHORT_OID
from shipmill.domain.items.label import HOLD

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


def rerun_fix(repo: str, url: str) -> str:
    """The rerun of a failed run's failed jobs, the id read from the run's URL"""
    found = RUN_ID.search(url)
    if found is None:
        raise WatchRefused(f"{url!r} is not a workflow run's URL")
    return f"gh run rerun {found.group(1)} --failed -R {repo}"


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


def bot_rows(
    runs: list[Run], due: Due | None, now: dt.datetime, grace: dt.timedelta, name: str, repo: str
) -> list[WatchRow]:
    """Classify the bot from its recent runs, newest first, and a planned due release"""
    rows = []
    failed = failed_run(runs)
    if failed is not None:
        rows.append(made("BOT_FAILED", name, f"{failed.conclusion}: {failed.url}", rerun_fix(repo, failed.url)))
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


def incident_rows(
    issues: list[Issue], label: str, now: dt.datetime, repo: str, paired: Callable[[str], bool]
) -> list[WatchRow]:
    """INCIDENT_OPEN per open issue with the label. One whose body opens with no `incident` pair
    (paired: whether one does) is noted so (spec 160 D3): shipmill operate doesn't read it, so an
    incident it opened before spec 160 neither stops a second incident nor a second rollback; close
    it once resolved"""
    rows = []
    for issue in issues:
        if label not in issue.labels:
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
        rows.append(made("INCIDENT_OPEN", f"#{issue.number}", detail, fix))
    return rows


def hold_rows(issues: list[Issue], now: dt.datetime, repo: str) -> list[WatchRow]:
    """The open holds; the fix is the person's decision to lift one (D-15), never an agent's"""
    return [
        made(
            "HOLD",
            f"#{i.number}",
            f"{i.title}; opened by @{i.author} {age(now - i.created)} ago ({i.created:%Y-%m-%d %H:%M} UTC)",
            f"close #{i.number} when the factory may go on: gh issue close {i.number} -R {repo}",
        )
        for i in issues
        if HOLD in i.labels
    ]


# -- the default branch, red (spec 079) -------------------------------------------------------

BASE_LIMIT = 30  # base_red.py's --limit, which a NO_GREEN row names
BASE_STATES = ("GREEN", "PENDING", "RERUN_DUE", "CULPRIT", "CANDIDATES", "NO_GREEN")
BASE_KEYS = frozenset({"state", "branch", "sha", "failed", "pending", "rerun", "candidates", "repair", "asked"})
LAND_SKILL = "github-pr-triage"  # its ci-failures.md's "A red default branch" says what a session does


@dataclass(frozen=True)
class BaseReading:
    """base_red.py --json's reading, checked: what a BASE_RED row names of it. candidates are
    each candidate's merged pull request number, or None for a commit no pull request merged,
    with its SHA"""

    state: str
    branch: str
    sha: str
    pending: tuple[str, ...]
    rerun: tuple[str, ...]
    candidates: tuple[tuple[str, int | None], ...]
    repair: tuple[int, ...]
    asked: tuple[int, ...]


def base_numbers(data: dict[str, Any], key: str) -> tuple[int, ...]:
    found = data[key]
    if not isinstance(found, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in found):
        raise WatchRefused(f"base_red.py printed {key} {found!r}, not a list of numbers")
    return tuple(found)


def base_urls(items: object, key: str) -> tuple[str, ...]:
    if not isinstance(items, list) or not all(isinstance(u, str) and u.startswith("https://") for u in items):
        raise WatchRefused(f"base_red.py printed {key} {items!r}, not a list of URLs")
    return tuple(items)


def base_reading(text: str, branch: str) -> BaseReading:
    """base_red.py --json's object, refused unless it has every key with the shape it names"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"base_red.py printed {text[:200]!r}, not JSON: {exc}") from None
    if not isinstance(data, dict) or not set(data) >= BASE_KEYS:
        raise WatchRefused(f"base_red.py printed {str(data)[:200]}, not a reading with {', '.join(sorted(BASE_KEYS))}")
    if data["state"] not in BASE_STATES or data["branch"] != branch:
        raise WatchRefused(f"base_red.py read {data['state']!r} of {data['branch']!r}, not a state of {branch}")
    sha = data["sha"]
    if not isinstance(sha, str) or SHORT_OID.fullmatch(sha) is None:
        raise WatchRefused(f"base_red.py printed sha {sha!r}, not a commit")
    pending = data["pending"]
    if not isinstance(pending, list) or not all(isinstance(p, dict) for p in pending):
        raise WatchRefused(f"base_red.py printed pending {pending!r}, not a list of checks")
    candidates = []
    found = data["candidates"]
    if not isinstance(found, list):
        raise WatchRefused(f"base_red.py printed candidates {found!r}, not a list")
    for candidate in found:
        commit = candidate.get("sha") if isinstance(candidate, dict) else None
        pull = candidate.get("pull") if isinstance(candidate, dict) else None
        number = isinstance(pull, int) and not isinstance(pull, bool)
        if not isinstance(commit, str) or SHORT_OID.fullmatch(commit) is None or not (pull is None or number):
            raise WatchRefused(f"base_red.py printed candidate {str(candidate)[:200]}, not a commit and its pull")
        candidates.append((commit, pull))
    return BaseReading(
        data["state"],
        branch,
        sha,
        base_urls([p.get("url") for p in pending], "pending"),
        base_urls(data["rerun"], "rerun"),
        tuple(candidates),
        base_numbers(data, "repair"),
        base_numbers(data, "asked"),
    )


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
        return made(BASE_RED, subject, f"green again, close {numbered(reading.asked)}", fix, needs_agent=acts)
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
    return made(BASE_RED, subject, "; ".join(parts), fix, needs_agent=agent)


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
