"""`shipmill status` (specs 008 and 009, spec 169 slice 20, S-169-31): a short linked summary of the
factory. A heading with the verdict (STUCK, WAITS ON YOU, WORKING, IDLE), then one line per thing
worth knowing, each reason for the verdict among them, and each item a direct link.

`read` makes every read once, in this process: the settings committed at origin/HEAD through
`policy.load` (#3237), `state watch`'s rows and this host's two sections of them, `state triage`'s
rows, the open pull requests, and this host's gate. The verdict and the lines are worked out from those
facts (`report`), with nothing read. This host's machinery is read through the checks `shipmill
factory` prints (spec 044), each on its own, summed up on one `factory` line (D-55). `--rows` gives the
watch's rows alone. It imports nothing of the gate, and reads no worktree (D-55, D-66)"""

import argparse
import dataclasses
import datetime as dt
import enum
import importlib.metadata
import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill import cli_command, ops, policy
from shipmill.agent_as_person import NAME as AGENT_AS_PERSON
from shipmill.agent_as_person import Flagged
from shipmill.agent_as_person import read as read_agent_as_person
from shipmill.app import Identity, default_key
from shipmill.catch_up import Main as Main  # the gate's catch-up reads the branch the same way (#886)
from shipmill.catch_up import read_main as read_main
from shipmill.claude_auth import FIX as AUTH_FIX
from shipmill.claude_auth import MISSING_FIX
from shipmill.claude_token import FIX_SHAPE as TOKEN_FIX
from shipmill.claude_token import HOST, Credential, KeySource, TokenFs, shown
from shipmill.claude_token import REJECTED as TOKEN_REJECTED
from shipmill.commands import arguments
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_triage import read as read_triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.commands.state_watch import read as read_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import (
    ERROR,
    NO_GITHUB_SHAPE,
    Action,
    LiveRunning,
    PruneRecord,
    TickRecord,
    minutes_between,
    refused_suffix,
    upgrade_fix,
)
from shipmill.domain.gate.gate_records import HOLDS_ON_MAINTAINER as MAINTAINER_PART
from shipmill.domain.gate.start_record import parse_start
from shipmill.domain.gate.triage_line import TriageIssue, kept_of
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import LOGIN, RepoName
from shipmill.domain.items import label as label_names
from shipmill.domain.items import label_registry
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.item_rules import Setup
from shipmill.domain.items.label import Labels
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.triage_states import ISSUE_BUCKETS, issue_bucket
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.forge import gh_call, person_reads
from shipmill.forge.repo_gh import RepoGh
from shipmill.gitrepo import Git
from shipmill.launchd import label
from shipmill.plugin import GateCli
from shipmill.policy import role_table
from shipmill.policy.agents import MAINTAINER, AgentsConfig, Filler, Mode, RolesConfig
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, EnvironmentName, Hold, Source, StageKind, StageLevel
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.roles import GATE_MAINTAINER, LoginReader, ResolvedRole, resolve
from shipmill.policy.table import CONFIG_PATH, raw
from shipmill.store import checkout
from shipmill.store.gate_records import PRUNE, TICK, load_prune, load_tick
from shipmill.store.gates import app_login, for_mode, job_credential, job_key
from shipmill.store.origin_head import state_folder
from shipmill.upgrades import Offer, Proposals, offers, pending

NAME = "status"
HELP = "say whether the factory works or is stuck, with a line per thing worth knowing (specs 008, 009)"

type Runner = gh_call.Execute
"""A command's run, as gh_call runs it: a test's stand-in, else the real one"""

Row = WatchRow  # the watch's row (spec 166 Part 5 step 7): status reads it in this process, never a line
Issue = TriageIssue  # the triage line, under status's old name for it (#3178)
NO_GITHUB_FIX = re.compile(NO_GITHUB_SHAPE)

# the gate log's decision lines (QUIET, LAUNCH, ...), and the lines a failed tick leaves:
# cli.run's "shipmill: <error>", uvx's "error: ...", or a traceback
DECISION = re.compile(r"^[A-Z][A-Z_]*: ")
FAILURE = re.compile(r"^(?:shipmill: |error: |Traceback )")
# spec 113 (S-113-7): the UTC time `shipmill gate` starts each of its text lines with
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00 ")
UV_CAUSE = re.compile(r"^\s+Caused by: (.*)$")  # the chain uv prints under its `error:` line
# #848: uv couldn't reach the index: its fetch failed on DNS or on the connection itself
UV_OFFLINE = re.compile(r"^(?:dns error\b|client error \(Connect\)$)")
# #2492: a PAUSED line of a preflight's pause of the host, as host_pause.PreflightPause.reason writes it
# #2492's preflight pauses, and #2493's that a session's end writes
HOST_PREFLIGHT = re.compile(
    r"^PAUSED: (hooks_failed|claude_auth|github_auth|network|claude_refused): .*? reads GitHub until (.*)$"
)
# spec 100: the fixes the gate writes after "; fix: " for an API key file, as claude_token
# writes them: KEY_REJECTED a key's authentication failure (key_rejected_fix: the preflight's,
# a dead session's, an auth pause's), and KEY_FIX every CLAUDE_AUTH fix a key file brings
KEY_REJECTED_SHAPE = r"the key in (?P<path>.+) was not accepted; create a Console API key and save it to (?P=path)"
KEY_REJECTED = re.compile(KEY_REJECTED_SHAPE)
KEY_FIX = re.compile(
    rf"(?:{KEY_REJECTED_SHAPE}|create a Console API key and save it to .+"
    r"|chown \d+ .+, or save a new Console API key there|create .+, or drop --anthropic-api-key"
    r"|pass that file with --claude-token instead, or create a Console API key and save it to .+"
    r'|set \[agents\] mode = "headless", or drop --anthropic-api-key'
    r"|reinstall the job with shipmill launchd \S+ --sandbox --anthropic-api-key .+)"  # S-100-21
)
NEVER_EXITED = "(never exited)"  # launchctl's last exit code before a job's first run

# watch_state.py's rows by the verdict they bring (S-009-2, S-009-5)
STUCK_ROWS = (
    "BOT_FAILED",
    "BOT_STALLED",
    "BOT_PLAN_FAILED",  # the planner refuses the default branch: no release cuts past it (#276)
    "WORK_BRANCH_STALE",
    "NOT_PUBLISHED",
    "OPERATE_FAILED",
    "UNHEALTHY",
    "INCIDENT_OPEN",
)
# a hold is a person stopping the factory on purpose (D-15): theirs to lift, not a fault. A
# chain's item in a repo without a gate, a cycle through another repo's items (spec 041), or
# a chain walk that fails, waits on a person too (spec 017): none stops this repo's releases,
# and no session can clear it
CHAIN_ROWS = ("CHAIN_NO_GATE", "CHAIN_CYCLE", "CHAIN_UNREADABLE")  # CHAIN_CYCLE: spec 041
# spec 086: a chain's head idle 7 days or more, on its own line; report-only, so no verdict
CHAIN_STALLED = "CHAIN_STALLED"
# spec 022's rows, which watch_state.py reads from `shipmill milestones` (#475): a goal's
# milestone waiting on its specs (no verdict: the build work is the factory's), and one a
# stable tag overtook, renamed to the version the lane cuts next
MILESTONE_WAITING = "MILESTONE_WAITING"
MILESTONE_OVERTAKEN = "MILESTONE_OVERTAKEN"
# spec 068's: an open milestone its release shipped, closed by its fix, and none above the
# newest stable tag, created by its fix, the maintainer's step only (D-32)
MILESTONE_RELEASED = "MILESTONE_RELEASED"
MILESTONE_MISSING = "MILESTONE_MISSING"
PRS_PARKED = "PRS_PARKED"  # #853: a person's open pull requests, each waiting on its assignees
# #1155: a gate job on this host whose WorkingDirectory is gone, from watch_state.py's sessions section
CHECKOUT_MISSING = "GATE_CHECKOUT_MISSING"
# spec 070: an accepted opportunity's class of service that waits on the maintainer's choice
CLASS_ROWS = ("CLASS_CONFLICT", "FIXED_DATE_AT_RISK", "FIXED_DATE_NO_DATE")
# spec 074: the accepted opportunities the spec gate owes, and the requests triage handed to
# intake a day ago or more, each line its issues and the row's fix
INTAKE_LINES = (("spec due", "SPEC_DUE"), ("feedback due", "FEEDBACK_DUE"))
# #1680: watch_state.py's goal plans waiting on the maintainer's answer, `#N ...`, as fleet.py
# queue lists them: each a WAITS ON YOU reason naming its link, on the goal plan line
PLAN_OPEN = "PLAN_OPEN"
PLAN_NUMBERS = re.compile(r"#[1-9]\d*(?: #[1-9]\d*)*")
YOURS_ROWS = (
    "HOLD",
    "PROMOTION_DUE",
    "POSTMORTEM_DUE",
    "UNTRUSTED",
    "BRANCH_DELETE_OFF",
    "PLUGIN_SHADOWING",  # S-039-6: a person removes the keyed installs, with plugin-clean
    MILESTONE_OVERTAKEN,
    MILESTONE_RELEASED,  # spec 068: the close, which a watch pass runs as it does the rename
    *CHAIN_ROWS,
    *CLASS_ROWS,
)
RELEASE_ROWS = ("BOT_OK", "BOT_NONE", "BOT_FAILED", "BOT_STALLED", "BOT_PLAN_FAILED", "WORK_BRANCH_STALE")
TAG_ROWS = ("PUBLISHED", "PUBLISHING", "NOT_PUBLISHED", "PREDATES_PUBLISH", "NO_REGISTRY")
# rows whose facts the summary shows in their own words; any other goes under "other" (S-009-13)
PLACED = {
    *STUCK_ROWS,
    *YOURS_ROWS,
    *RELEASE_ROWS,
    *TAG_ROWS,
    "ISSUES",
    "ISSUES_OPEN",
    "ISSUES_IN_PROGRESS",  # S-130-9: tier 6's under [agents] wip, data for the gate's wip clause
    "PRS_OPEN",
    PRS_PARKED,  # #853: the parked line says it, with whom each waits on
    "NEEDS_DECISION",
    "RUNS_ACTIVE",
    "AGENT_SESSION",
    "LOOP",
    "TRIAGE_MODE",
    "SHIPMILL_VERSION",
    "SHIPMILL_OUTDATED",  # spec 044: the shipmill check's, with SKILL_SHADOWED
    "SKILL_SHADOWED",
    "GATE_NO_APP",  # D-19's row; the github app line says the same
    "GATE_SESSIONS_DEAD",  # #500: the gate line says it, from the same SESSION_DEAD decision
    CHECKOUT_MISSING,  # #1155: the sessions check says it, a reason that waits on you
    "HOST_UNKNOWN",  # the sessions line says it
    "UPGRADE_PENDING",  # spec 014: the upgrade lines say it, each with its issue (S-014-15)
    MILESTONE_WAITING,  # spec 022: the milestone lines say both
    MILESTONE_MISSING,  # spec 068: the milestone lines say it with its create, the maintainer's (D-32)
    CHAIN_STALLED,  # spec 086: the stalled chains line says it, with its fix
    *(state for _, state in INTAKE_LINES),  # spec 074: their own lines, with their fix
    PLAN_OPEN,  # #1680: the goal plan line says it, each plan a reason that waits on you
    # #1787: silent here, never on the goal plan line: such a plan waits on its open items with
    # another parent, not on you, and `items show N` says so (#1724)
    "PLAN_FILED",
    # #1824: the App's held drafts, report-only: the drafts line lists each, and a question-held
    # one is in NEEDS_DECISION too
    "AGENT_DRAFT_HELD",
    # #1824: a row of the sweep's (S-149-8), never in the full report status reads
    "PLAN_STATE",
}
# #1824: watch_state.py's rows shown on the "other" line on purpose, in their own words with
# their fix, since no other line of the summary says them; tests/test_status_placed.py fails
# on a state the watch prints that is in neither this nor PLACED
OTHER_ROWS = frozenset(
    {
        "PLANS",  # an action: a goal's plan needs a product-intake session (PLAN_DUE the weekly retro's, D-165)
        "AGENT_DRAFT",  # an action: a session marks the App's drafts ready and lands them
        "BASE_RED",  # an action: the default branch reads red, with its repair or question
        "DIRECTION_MISSING",  # an action: the direction's answer is the maintainer's (D-34)
        "DIRECTION_PENDING",  # an action: a session asks for the direction or takes up its answer
        "DIRECTION_DUE",  # an action: the weekly retro opens a due goal's Direction proposal (spec 110, D-165)
        "GOALS",  # report-only: each goal's measure reading beside its state (spec 110)
        "LAND_DUE",  # an action: the land window is open for a queued pull request
        "UPSTREAM_DUE",  # an action: the coordinator routes, closes, or checks upstream reports
        "UPSTREAM_ASKED",  # an action: an upstream report's question waits on the maintainer
        "UPSTREAM_UNREADABLE",  # an action: the upstream reports weren't read
        "VETOED",  # an action: a veto to take up, a pull request's on no other line
        "PYPI_WAIT",  # report-only: names the reads this report lacks, with the publish fix
        "DEPLOYMENTS_FORBIDDEN",  # report-only: environments not read, with the App's grant as fix
        "DRIFT",  # report-only: a trend past its baseline, with the trends.py report as fix
        "GATE_IDLE",  # report-only: an item the gate hands no session until it changes
        "GATE_PAUSED",  # report-only: no session starts on the paused credential or host (S-089-13)
        "GATE_RETRY",  # report-only: an item in the gate's backoff, its time and count (S-089-13)
        "GATE_NO_GITHUB",  # report-only: an item whose session never reached GitHub, with its fix (S-095-9)
        "LAND_QUEUED",  # report-only: a pull request queued for the land window, and why it waits
        "UPSTREAM_UNTRUSTED",  # report-only: an outsider's upstream report, an interactive review's
    }
)
# the release rows the repo line names in place of "release ok" (S-009-17)
RELEASE_PROBLEMS = ("BOT_FAILED", "BOT_STALLED", "BOT_PLAN_FAILED", "WORK_BRANCH_STALE", "NOT_PUBLISHED")

# S-009-18, S-127-7: the line each open issue is listed on comes from its state's holder and
# step in triage_state.py's STATES (triage_states.issue_bucket), printed in ISSUE_BUCKETS' order
# read for recently closed issues, not open ones: a close to check, each state on its line
# with what checking it takes (a person's item closed by hand: its ## Check, spec 017)
# spec 111: a closed won't fix whose non-goal the direction no longer lists, to triage again
CLOSED_LINES = (
    ("suspect close", "SUSPECT_CLOSE", ""),
    ("verify close", "VERIFY_CLOSED", ": run its ## Check"),
    ("recheck close", "DECLINE_RECHECK", ": its non-goal is gone"),
)
CLOSED_STATES = {state for _, state, _ in CLOSED_LINES}
# spec 053: watch_state.py's ISSUES row for an approved spec nobody split, `SPEC_UNSPLIT S-NNN <title> (<path>): ...`
SPEC_UNSPLIT = "SPEC_UNSPLIT"
# the needs-decision items share one fix, shown once after the group (S-011-12)
DECISION_FIX = "answer the needs-decision question on each item named"
# spec 040: under land = "propose", github-pr-triage labels a pull request that passes every
# check with it, and a person merges; a repo without the label has no such pull request
READY_LABEL = label_registry.READY
# D-153: a person's pull request for the maintainer, as triage_state.py's item_roles reads its
# labels case-blind, human counting as role:maintainer (spec 036)
MAINTAINER_LABELS = frozenset({label_names.HUMAN, label_names.ROLE + MAINTAINER})
MERGE_FIX = f'merge each pull request named once you have read it, or set land = "act" in [autonomy] in {CONFIG_PATH}'


def said(r: Row) -> str:
    """A row in its own words, `<state> <subject>: <detail>`, as a reason and a line name it"""
    return f"{r.state} {r.subject}: {r.detail}"


class Verdict(enum.IntEnum):
    """Ordered from best to worst; the report shows the worst that applies"""

    IDLE = 0
    WORKING = 1
    WAITS = 2
    STUCK = 3

    @property
    def text(self) -> str:
        return "WAITS ON YOU" if self is Verdict.WAITS else self.name


@dataclass(frozen=True, slots=True)
class Reason:
    """A STUCK or WAITS ON YOU reason: what is wrong, and the fix that clears it, an exact
    command or the decision to make, built from trusted values only (S-011-12)"""

    text: str
    fix: str

    def __post_init__(self) -> None:
        if not self.fix.strip():
            raise ValueError(f"a reason without a fix: {self.text}")


@dataclass(frozen=True, slots=True)
class Pull:
    """An open pull request; merge is GitHub's mergeStateStatus (spec 166 Part 5 step 10: the
    item model's `MergeState`), base its base branch, ready whether it is labelled shipmill-ready
    (spec 040), maintainer whether it is labelled role:maintainer or human, which counts as it
    (spec 036, D-153)"""

    number: int
    draft: bool
    merge: MergeState
    base: str
    ready: bool = False
    maintainer: bool = False
    # spec 130: labelled needs-decision, its head branch (None: not read), and whether that head
    # is in another repo, which the start predicate's stack clause reads
    asked: bool = False
    branch: str | None = None
    fork: bool = False


@dataclass(frozen=True, slots=True)
class Described:
    """The newest version tag a commit descends from, and the commits since; tag None
    without one"""

    tag: str | None
    past: int

    def text(self) -> str:
        if self.tag is None:
            return "no release yet"
        return f"at {self.tag}" if not self.past else f"at {self.tag} +{self.past}"


@dataclass(frozen=True, slots=True)
class JobFiles:
    """Where the gate's launchd job lives, for the fixes that name it: its plist, its log
    (None without a StandardOutPath), and the uid whose gui domain runs it"""

    plist: Path
    log: Path | None
    uid: int


@dataclass(frozen=True, slots=True)
class Job:
    """The gate's launchd job, as its plist, `launchctl print`, and its log show it"""

    interval: dt.timedelta | None
    loaded: bool
    running: bool
    last_exit: str | None
    last_run: dt.datetime | None  # the log's modification time; None without a log
    last: str | None  # the log's last decision line, or the failure after it
    failed: bool  # last is a failed tick's line
    files: JobFiles
    offline: bool = False  # #848: last is uv's `error:` line for a fetch the network refused


@dataclass(frozen=True, slots=True)
class Gate:
    """What drives the agents: [agents], the job on this host, and the App check's answer"""

    agents: AgentsConfig | None  # None: the config has no [agents]
    mode_set: bool  # [agents] names mode (D-20)
    launchd: bool  # this host runs launchd (a Mac)
    job: Job | None  # None: no launchd job for the repo (or no launchd)
    woke: dt.datetime | None  # when this host last woke from sleep; launchd skips the ticks it slept through
    app: Identity | None  # the App check's identity, with [agents] app_id
    app_error: str | None  # the App check's error, when it failed
    app_key: Path | None  # the key the App check would use, when it isn't on this host
    cli: GateCli | None = None  # the version the gate last ran as, with its fix (S-031-17); None: none recorded
    credential: Credential | None = None  # what its sessions authenticate with (spec 035); None: not read
    home: Path | None = None  # the user's home, where status shortens a path to ~/...
    job_error: str | None = None  # spec 044: the launchd job's read failed, the gate check's error
    cli_error: str | None = None  # spec 044: the gate's own CLI's read failed, the shipmill check's error
    prune: PruneRecord | None = None  # the gate's last prune, from prune.json (spec 045); None: none recorded
    prune_error: str | None = None  # spec 045: prune.json's read failed, the prune check's error
    sessions_error: str | None = None  # #745: watch_state.py --host sessions failed, the sessions check's error
    shipmill_error: str | None = None  # #745: watch_state.py --host shipmill failed, the shipmill check's error
    tick: TickRecord | None = None  # the gate's last real tick, from tick.json (spec 048); None: none recorded
    tick_error: str | None = None  # spec 048: tick.json's read failed, the gate check's error
    upgrades: Proposals | None = None  # the last sweep's config-upgrade proposal, from sweep.json (spec 047)
    sweep_error: str | None = None  # spec 047: sweep.json's read failed, the gate check's error

    @property
    def login(self) -> str | None:
        """The App bot's login: whose needs-decision questions are the gate's (spec 005)"""
        return None if self.app is None else self.app.login


@dataclass(frozen=True, slots=True)
class Facts:
    repo: str
    rows: Sequence[Row]
    issues: Sequence[Issue]
    pulls: Sequence[Pull]
    main: Main
    version: Described  # origin's main.branch
    gate: Gate
    cli: str  # the installed CLI's version
    now: dt.datetime
    checkout: Path  # the checkout --repo names, which a git fix runs in (D-23)
    command: str  # how a fix names the CLI: cli_command()'s form
    agent_as_person: Flagged | None = None  # spec 012's check, read only with [agents] app_id
    upgrades: Sequence[Offer] = ()  # spec 014's pending upgrades, each with its open issue
    # spec 040: the config's [autonomy] and the environments [environments] declares, read at
    # origin/HEAD (#3237); the hold comes from the HOLD rows
    autonomy: AutonomyPolicy = field(default_factory=AutonomyPolicy)
    environments: tuple[EnvironmentName, ...] = ()
    refused: tuple[RefusedKey, ...] = ()  # spec 052, R-16: the keys the settings refused, from policy.load
    # S-094-4: spec 036's resolved maintainer role, whose assigned items wait on them (#1641)
    maintainer: tuple[Filler, ...] = ()


@dataclass(frozen=True, slots=True)
class Report:
    """The verdict, its STUCK or WAITS ON YOU reasons with their fixes (each also a line of
    the summary, with its fix, so not printed), what is WORKING or IDLE otherwise, and the
    summary's lines (S-009-16, S-011-12)"""

    verdict: Verdict
    reasons: list[Reason]
    working: list[str]
    lines: list[str]

    def text(self, repo: str) -> str:
        return "\n".join([f"{repo} ({github(repo)}): {self.verdict.text}", *self.lines]) + "\n"


# -- reading -------------------------------------------------------------------------------


def parse_job(
    plist: dict[str, object], printed: str | None, log: str | None, written: dt.datetime | None, files: JobFiles
) -> Job:
    """printed is `launchctl print`'s output (None when the job isn't loaded); log is the log's
    text and written its modification time (both None without a log)"""
    interval = plist.get("StartInterval")
    state = re.search(r"^\tstate = (.+)$", printed or "", re.MULTILINE)
    code = re.search(r"^\tlast exit code = (.+)$", printed or "", re.MULTILINE)
    last, traceback = None, False
    causes: list[str] | None = None  # an `error:` line's `Caused by:` chain, as uv prints it
    for stamped in (log or "").splitlines():
        line = STAMP.sub("", stamped, count=1)  # spec 113: a gate line's time, which no reader matches on
        if DECISION.match(line) or FAILURE.match(line):
            last, traceback = line, line.startswith("Traceback ")
            causes = [line.removeprefix("error: ")] if line.startswith("error: ") else None
        elif causes is not None and (cause := UV_CAUSE.match(line)):
            causes.append(cause.group(1))
        elif traceback and line.strip() and not line[0].isspace():
            last = line  # a traceback's last unindented line is its error
        elif line.strip() and not line[0].isspace():
            causes = None  # the chain ended: whatever printed this line came after uv
    return Job(
        interval=dt.timedelta(seconds=interval) if isinstance(interval, int) else None,
        loaded=printed is not None,
        running=state is not None and state.group(1).strip() == "running",
        last_exit=code.group(1).strip() if code else None,
        last_run=written,
        last=last,
        failed=traceback or (last is not None and FAILURE.match(last) is not None),
        files=files,
        offline=causes is not None and uv_offline(causes),
    )


def uv_offline(causes: Sequence[str]) -> bool:
    """#848: uv's error chain says it couldn't fetch from the index for want of a network:
    `Failed to fetch: <url>` caused by a DNS or a connect error, never an HTTP status"""
    return any(c.startswith("Failed to fetch: ") for c in causes) and any(UV_OFFLINE.match(c) for c in causes)


def parse_waketime(text: str) -> dt.datetime | None:
    """`sysctl -n kern.waketime`: "{ sec = N, usec = M } <date>"; sec 0 before any sleep"""
    found = re.match(r"^\{ sec = (\d+), usec = \d+ \}", text.strip())
    if found is None:
        raise ShipmillError(f"sysctl kern.waketime printed {text.strip()!r}")
    sec = int(found.group(1))
    return dt.datetime.fromtimestamp(sec, tz=dt.UTC) if sec else None


def _checked(proc: subprocess.CompletedProcess[str], what: str) -> str:
    if proc.returncode != 0:
        raise ShipmillError(f"{what} failed (exit {proc.returncode}): {proc.stderr.strip()[-500:]}")
    return proc.stdout


def maintainer_of(roles: Sequence[ResolvedRole]) -> tuple[Filler, ...]:
    """S-094-4: who fills spec 036's maintainer role among the resolved roles, which
    roles.resolve always gives first; none when the roles name no maintainer"""
    return next((r.fillers for r in roles if r.name.value == MAINTAINER), ())


def head_branch(raw: Mapping[str, Any]) -> str | None:
    """A pull request's head branch as gh pr list gave it; None when the read gave none"""
    found = raw.get("headRefName")
    if found is not None and (not isinstance(found, str) or not found):
        raise ShipmillError(f"gh pr list gave #{raw['number']} a headRefName that is no branch: {found!r}")
    return found


def cross_repo(raw: Mapping[str, Any]) -> bool:
    """A pull request whose head is in another repo, as gh pr list gave it; a read that gave none
    reads False, its branch unread too, so no stack branches from it either way"""
    found = raw.get("isCrossRepository", False)
    if not isinstance(found, bool):
        raise ShipmillError(f"gh pr list gave #{raw['number']} an isCrossRepository that is no boolean: {found!r}")
    return found


def gh_read(cmd: list[str], run: Runner | None, what: str, pause: Callable[[float], None] | None = None) -> str:
    """A gh read's output through gh_call, which runs it once more when it fails on a transient
    error (S-011-11), a failure named with its stderr; run stands in for the call (a test's)"""
    return _checked(gh_call.run(cmd, execute=run, pause=pause), what)


def merge_state(raw: Mapping[str, Any]) -> MergeState:
    """A pull request's mergeStateStatus as gh pr list gave it, one of GitHub's (spec 166 Part 5 step 10)"""
    found = raw.get("mergeStateStatus")
    try:
        return MergeState(str(found))
    except ValueError:
        given = f"#{raw['number']} a mergeStateStatus GitHub doesn't give: {found!r}"
        raise ShipmillError(f"gh pr list gave {given}") from None


def read_pulls(repo: str, run: Runner | None = None, pause: Callable[[float], None] | None = None) -> list[Pull]:
    """The open pull requests, with their labels in the same read (spec 040's shipmill-ready,
    D-153's role:maintainer or human, spec 130's needs-decision) and the head the start
    predicate's stack clause reads (spec 130); a head the read gave no branch of is none a stack
    can branch from, so the blocker clause holds what waits on it"""
    fields = "number,isDraft,mergeStateStatus,baseRefName,labels,headRefName,isCrossRepository"
    cmd = ["gh", "pr", "list", "-R", repo, "--json", fields, "-L", "1000"]
    found = json.loads(gh_read(cmd, run, "gh pr list", pause))
    pulls = []
    for p in found:
        labels = Labels.of(str(name["name"]) for name in p["labels"])  # S-151-4: one comparison, case-blind
        pulls.append(
            Pull(
                int(p["number"]),
                bool(p["isDraft"]),
                merge_state(p),
                str(p["baseRefName"]),
                READY_LABEL in labels,
                any(name in labels for name in MAINTAINER_LABELS),
                label_names.NEEDS_DECISION in labels,
                head_branch(p),
                cross_repo(p),
            )
        )
    return pulls


def read_branch(repo: str, run: Runner | None = None, pause: Callable[[float], None] | None = None) -> str:
    cmd = ["gh", "repo", "view", repo, "--json", "defaultBranchRef", "-q", ".defaultBranchRef.name"]
    branch = gh_read(cmd, run, "gh repo view", pause).strip()
    if not branch:
        raise ShipmillError(f"gh repo view {repo} named no default branch")
    return branch


def landing_branch(repo: str, settings: policy.Settings | None, run: Runner | None = None) -> str:
    """The branch releases land on, which the repo line reads: the config's `branch`, as the
    watch fetches it, else GitHub's default branch, read only then (#694)"""
    branch = None if settings is None else settings.set_branch
    return branch if branch is not None else read_branch(repo, run)


@dataclass(frozen=True, slots=True)
class Config:
    """The config committed at origin/HEAD (#3237), never the working tree's: its text and its
    settings, read once through `policy.load`, which refuses a key it doesn't know (D-224); both None
    when origin/HEAD has no config"""

    text: str | None
    settings: policy.Settings | None

    @property
    def agents(self) -> AgentsConfig | None:
        return None if self.settings is None else self.settings.agents

    def raw(self) -> Mapping[str, Any]:
        """Its tables as the file writes them, which spec 014's pending upgrades read"""
        return {} if self.text is None else raw(self.text, str(CONFIG_PATH))

    @property
    def mode_set(self) -> bool:
        """[agents] names mode (D-20)"""
        table = self.raw().get("agents")
        return isinstance(table, Mapping) and "mode" in table

    def watched(self, root: Path) -> WatchConfig | None:
        """As the watch takes the config its caller read"""
        if self.settings is None:
            return None
        agents = self.raw().get("agents")
        return WatchConfig(root / CONFIG_PATH, self.settings, agents if isinstance(agents, Mapping) else None)


ORIGIN_HEAD = "origin/HEAD"


def config_at(root: Path, ref: str = ORIGIN_HEAD) -> Config:
    """The config committed at ref, origin/HEAD for status (#3237), as `autonomy` and `window` read it:
    a checkout behind origin reports origin's autonomy and fixes. A ref the checkout lacks is refused,
    naming the commands that set it; a config `policy.load` can't read is refused, naming the key"""
    found = checkout.git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    if found.returncode != 0:
        fix = f"run `git -C {root} fetch origin` and `git -C {root} remote set-head origin --auto`"
        raise ShipmillError(f"{ref} names no commit in {root}, so no settings to read", fix)
    path = CONFIG_PATH.as_posix()
    listed = checkout.git(root, "ls-tree", "--name-only", "--end-of-options", ref, "--", path)
    if listed.returncode != 0:
        raise ShipmillError(f"git ls-tree {ref} in {root}: {listed.stderr.decode(errors='replace').strip()}")
    if not listed.stdout.strip():
        return Config(None, None)
    shown = checkout.git(root, "show", "--end-of-options", f"{ref}:{path}")
    where = f"{CONFIG_PATH} at {ref}"
    if shown.returncode != 0:
        raise ShipmillError(f"git show {ref}:{path} in {root}: {shown.stderr.decode(errors='replace').strip()}")
    try:
        text = shown.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{where} is not UTF-8 text: {exc}") from None
    return Config(text, policy.load(text, where))


def read_upgrades(repo: str, config: Config, run: Runner | None = None) -> tuple[Offer, ...]:
    """Spec 014: the config's pending upgrades, less the declined ones, each with its open
    shipmill-upgrade issue; GitHub is read only when one is pending"""
    from shipmill.github import UPGRADE_LABEL, labelled_command, parse_labelled

    tables = config.raw()
    if not tables or not pending(tables):
        return ()
    cmd = ["gh", *labelled_command(UPGRADE_LABEL), "-R", repo]
    return offers(tables, parse_labelled(gh_read(cmd, run, "gh issue list")))


def issue_of(row: TriageRow) -> Issue:
    """A triage row as the summary reads an issue: its state and note, whom a WITH_PERSON issue
    waits on, and what an intake or a start record adds; its title is shown text, never compared"""
    parent = None if row.parent is None else ItemRef.parse(row.parent)
    parked = None if row.parked is None else dt.date.fromisoformat(row.parked)
    start = None if row.start is None else parse_start({str(row.number): dict(row.start)})[0][1]
    holder = Holder(row.holder) if row.holder else None
    return Issue(
        row.number,
        row.state,
        row.note,
        tuple(row.assignees or ()),
        row.closed,
        tuple(row.teams or ()),
        row.verdict,
        parent,
        row.proposal,
        tuple(row.grouped or ()),
        row.title,
        parked,
        holder,
        kept_of(row.state, row.verdict, row.proposal, row.note),
        start,
        row.in_flight,
    )


def hold_of(rows: Sequence[Row]) -> Hold:
    """The open shipmill-hold issues, from watch_state.py's HOLD rows: the hold `shipmill
    autonomy` reads through gh, with no read of its own"""
    return Hold(tuple(r.subject for r in rows if r.state == "HOLD"))


def stage_levels(
    policy: AutonomyPolicy, environments: Sequence[EnvironmentName], rows: Sequence[Row]
) -> tuple[StageLevel, ...]:
    """Every stage as `shipmill autonomy --json` lists it, under the hold the rows show"""
    return policy.levels(hold_of(rows), environments)


def stage_text(policy: AutonomyPolicy, level: StageLevel) -> str:
    """S-040-10: a stage and its effective level, marked when the hold lowers it or the
    legacy reading took it from the prompt"""
    held = " (held)" if level.source is Source.HOLD else ""
    prompt = " (from the prompt)" if level.stage in policy.from_prompt else ""
    return f"{level.stage} {level.effective}{held}{prompt}"


def autonomy_value(policy: AutonomyPolicy, levels: Sequence[StageLevel]) -> str:
    return " · ".join(stage_text(policy, level) for level in levels)


def autonomy_fix(policy: AutonomyPolicy, command: str) -> str | None:
    """A stage read from the prompt is written into [autonomy] by spec 040's upgrade"""
    return f"{command} upgrade --apply agent-autonomy" if policy.from_prompt else None


def describe(git: Git, rev: str) -> Described:
    """After watch_state.py's fetch of the tags; `git describe --long` prints <tag>-<n>-g<sha>"""
    if not git.ok("describe", "--tags", "--match", "v[0-9]*", rev):
        return Described(None, int(git.run("rev-list", "--count", rev).strip()))
    tag, past, _ = git.run("describe", "--tags", "--long", "--match", "v[0-9]*", rev).strip().rsplit("-", 2)
    return Described(tag, int(past))


def _plist_path(repo: str, home: Path) -> Path:
    return home / "Library" / "LaunchAgents" / f"{label(repo)}.plist"


def launchctl_printed(repo: str, uid: int, run: Runner) -> str | None:
    """`launchctl print` of the repo's gate job: its output, or None when the job isn't loaded"""
    proc = run(["launchctl", "print", f"gui/{uid}/{label(repo)}"])
    return proc.stdout if proc.returncode == 0 else None


def load_fix(uid: int, plist: Path) -> str:
    """The command that loads an installed gate job"""
    return f"launchctl bootstrap gui/{uid} {shlex.quote(str(plist))}"


def _plist(path: Path) -> dict[str, object]:
    with path.open("rb") as handle:
        plist = plistlib.load(handle)
    if not isinstance(plist, dict):
        raise ShipmillError(f"{path} is not a launchd job")
    return plist


def gate_of(
    repo: str,
    agents: AgentsConfig | None,
    mode_set: bool,
    home: Path,
    platform: str,
    run: Runner,
    app: Callable[[int, Path], Identity] | None,
    uid: int,
    fs: TokenFs = HOST,
) -> Gate:
    """The gate of [agents] (None: the config has none), mode_set whether it names mode (D-20); on a
    Mac, the gate's launchd job, its log, and the last wake; with an app_id, the App check, with the
    key the job passes the gate (`--app-key`), else the App's default key, unless that key isn't on
    this host; app None runs no App check, as `shipmill factory --only gate` reads nothing of GitHub
    (#2592). With [agents], the credential file the gate would read: the job's --anthropic-api-key
    (spec 100), refused as the tick refuses it on an interactive gate or, unopened, on a job without
    --sandbox (S-100-23), else its --claude-token, else the default token file (spec 035), read with
    fs as the gate's user, uid"""
    launchd = platform == "darwin"
    job, key, woke = None, None, None
    job_args: list[str] | None = None
    job_error = None
    plist_path = _plist_path(repo, home)
    if agents is not None and launchd and plist_path.is_file():
        try:  # spec 044: a job that can't be read is the gate check's error, never the report's end
            plist = _plist(plist_path)
            key = job_key(plist)
            found_args = plist.get("ProgramArguments")
            job_args = [str(a) for a in found_args] if isinstance(found_args, list) else None
            printed = launchctl_printed(repo, uid, run)
            log_path = plist.get("StandardOutPath")
            log = Path(log_path) if isinstance(log_path, str) else None
            files = JobFiles(plist_path, log, uid)
            if log is not None and log.is_file():
                written = dt.datetime.fromtimestamp(log.stat().st_mtime, tz=dt.UTC)
                job = parse_job(plist, printed, log.read_text(errors="replace"), written, files)
            else:
                job = parse_job(plist, printed, None, None, files)
            woke = parse_waketime(_checked(run(["sysctl", "-n", "kern.waketime"]), "sysctl kern.waketime"))
        except CHECK_FAILURES as exc:
            job, key, job_args, woke, job_error = None, None, None, None, first_line(exc)
    identity, error, absent = None, None, None
    if app is not None and agents is not None and agents.app_id is not None:
        path = key if key is not None else default_key(agents.app_id, home)
        if not path.is_file():
            absent = path
        else:
            try:
                identity = app(agents.app_id, path)
            except ShipmillError as exc:  # the check's failure is the report's finding (S-009-4)
                error = str(exc)
    credential = None if agents is None else for_mode(job_credential(job_args, home, repo, fs, uid), agents.mode)
    return Gate(
        agents,
        mode_set,
        launchd,
        job,
        woke,
        identity,
        error,
        absent,
        credential=credential,
        home=home,
        job_error=job_error,
    )


# -- the report ----------------------------------------------------------------------------

WIDTH = 14  # the widest label, "needs decision"


def ago(span: dt.timedelta) -> str:
    minutes = int(span.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 0)} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // (24 * 60)} days"


def numbers(found: Sequence[int]) -> str:
    return " ".join(f"#{n}" for n in found) or "none"


def github(repo: str) -> str:
    return f"https://github.com/{repo}"


def item(repo: str, number: int, pull: bool) -> str:
    """An issue or pull request as its number and its own link, never a search (S-009-18)"""
    return f"#{number} {github(repo)}/{'pull' if pull else 'issues'}/{number}"


def _row_numbers(rows: Sequence[Row], state: str) -> list[int]:
    return [int(n) for r in rows if r.state == state for n in re.findall(r"#(\d+)", r.detail)]


def to_land(rows: Sequence[Row]) -> list[int]:
    """The pull requests in the PRS_OPEN row, newest first; its detail is only `#N` tokens"""
    for r in rows:
        if r.state == "PRS_OPEN" and re.fullmatch(r"#\d+(?: #\d+)*", r.detail) is None:
            raise ShipmillError(f"watch_state.py's PRS_OPEN row is unreadable: {r.detail!r}")
    return sorted(set(_row_numbers(rows, "PRS_OPEN")), reverse=True)


PARKED_PULL = re.compile(r" #(\d+) \((@[^()]+)\)")
PARKED_MERGE = re.compile(r"TO_MERGE((?: #\d+)+)")
# spec 041 (#1645): a pull request that depends on items still open (S-160-23), and those items
PARKED_WAIT = re.compile(r" #(\d+) \(([\w.-]+/[\w.-]+#\d+(?: [\w.-]+/[\w.-]+#\d+)*)\)")
PARKED_PARTS = ("WITH_PERSON ", "TO_MERGE ", "WAITS_ON ")  # the order watch_state.py writes them in


@dataclass(frozen=True, slots=True)
class Parked:
    """The PRS_PARKED rows' pull requests, newest first: a person's, each with whom it waits on
    (#853), under land = "propose" the ones labelled shipmill-ready, to merge (S-061-11), and
    the ones that depend on an open item, each with those items (spec 041, S-160-23)"""

    people: list[tuple[int, str]]
    merge: list[int]
    waits: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)


def parked(rows: Sequence[Row]) -> Parked:
    """The PRS_PARKED rows as watch_state.py writes them: `WITH_PERSON #N (@login ...) ...`,
    `TO_MERGE #N ...`, and `WAITS_ON #N (owner/repo#M ...) ...`, each at most once, in that
    order, joined by `; `, and nothing else"""
    people: list[tuple[int, str]] = []
    merge: list[int] = []
    waits: list[tuple[int, tuple[str, ...]]] = []
    for r in rows:
        if r.state != PRS_PARKED:
            continue
        parts = r.detail.split("; ")
        kinds = [next((i for i, k in enumerate(PARKED_PARTS) if part.startswith(k)), -1) for part in parts]
        if -1 in kinds or kinds != sorted(set(kinds)):
            raise ShipmillError(f"watch_state.py's {PRS_PARKED} row is unreadable: {r.detail!r}")
        for part in parts:
            if (to_merge := PARKED_MERGE.fullmatch(part)) is not None:
                merge += [int(n) for n in re.findall(r"#(\d+)", to_merge.group(1))]
                continue
            if part.startswith("WAITS_ON "):
                rest = part.removeprefix("WAITS_ON")
                held = PARKED_WAIT.findall(rest)
                if not held or "".join(f" #{n} ({on})" for n, on in held) != rest:
                    raise ShipmillError(f"watch_state.py's {PRS_PARKED} row is unreadable: {r.detail!r}")
                waits += [(int(n), tuple(on.split(" "))) for n, on in held]
                continue
            rest = part.removeprefix("WITH_PERSON")
            pulls = PARKED_PULL.findall(rest)
            named = all(p[:1] == "@" and LOGIN.fullmatch(p[1:]) for _, who in pulls for p in who.split(" "))
            if rest == part or not pulls or "".join(f" #{n} ({p})" for n, p in pulls) != rest or not named:
                raise ShipmillError(f"watch_state.py's {PRS_PARKED} row is unreadable: {r.detail!r}")
            people += [(int(n), who) for n, who in pulls]
    return Parked(sorted(people, reverse=True), sorted(set(merge), reverse=True), sorted(waits, reverse=True))


def parked_pulls(rows: Sequence[Row]) -> list[tuple[int, str]]:
    """#853: the PRS_PARKED row's person's pull requests, newest first, each with whom it waits
    on as watch_state.py names them"""
    return parked(rows).people


def open_plans(facts: Facts) -> list[tuple[int, str]]:
    """#1680: the goal plans watch_state.py's PLAN_OPEN rows name, each with its fix, the
    maintainer's answer; numbers only, never a plan's text (D-16). A plan that also waits on a
    needs-decision question is that question's alone, as fleet.py queue lists it (S-069-6)"""
    asked = set(waiting(facts).issues)
    found = []
    for r in facts.rows:
        if r.state == PLAN_OPEN:
            if PLAN_NUMBERS.fullmatch(r.detail) is None:
                raise ShipmillError(f"watch_state.py's {PLAN_OPEN} row is unreadable: {r.detail!r}")
            numbers = (int(n) for n in re.findall(r"#(\d+)", r.detail))
            found += [(n, row_fix(facts.repo, r)) for n in numbers if n not in asked]
    return found


def land_stage(facts: Facts) -> StageLevel:
    """The land stage as `shipmill autonomy` lists it, under the hold (spec 040)"""
    for level in stage_levels(facts.autonomy, facts.environments, facts.rows):
        if level.stage == StageKind.LAND:
            return level
    raise ValueError("AutonomyPolicy.levels lists no land stage")


def to_merge(facts: Facts) -> list[int]:
    """S-040-11: under land = "propose", with a gate, the pull requests to land that are
    labelled shipmill-ready: a person's to merge, which watch_state.py lists in PRS_PARKED as
    TO_MERGE (S-061-11). None under observe, act, or without [agents]"""
    if facts.gate.agents is None or land_stage(facts).effective is not Autonomy.PROPOSE:
        return []
    ready = {p.number for p in facts.pulls if p.ready}
    return sorted({*(n for n in to_land(facts.rows) if n in ready), *parked(facts.rows).merge}, reverse=True)


def landing_fix(facts: Facts) -> str | None:
    """S-011-13, S-040-11: with pull requests waiting and nothing landing them, no gate or
    land = "observe", how to land them; None when the gate's work or none waiting"""
    if not to_land(facts.rows):
        return None
    land = f"/shipmill:github-pr-triage {facts.repo}"
    if facts.gate.agents is None:
        return f"add [agents] to {CONFIG_PATH} for a gate to land them, or land them by hand: {land}"
    if land_stage(facts).effective is Autonomy.OBSERVE:
        return f'set land = "propose" or "act" in [autonomy], or land them by hand: {land}'
    return None


def landing_reasons(facts: Facts) -> tuple[list[Reason], list[str]]:
    """The open pull requests by [autonomy] land (S-009-26, S-040-11): waiting on you when no
    gate or land = "observe"; under propose, those labelled shipmill-ready waiting on you to
    merge and the rest the gate's work; under act, all the gate's work"""
    found = to_land(facts.rows)
    merge = to_merge(facts)
    if not found and not merge:
        return [], []
    fix = landing_fix(facts)
    listed = f"pull request {numbers(found)}"
    if facts.gate.agents is None and fix is not None:
        return [Reason(f"{listed} wait to land: no gate lands pull requests (no [agents] in the config)", fix)], []
    if fix is not None:
        return [Reason(f"{listed} wait to land: [autonomy] land is observe, so no session lands them", fix)], []
    rest = [n for n in found if n not in merge]
    yours = [Reason(f"pull request {numbers(merge)} labelled {READY_LABEL} wait on you to merge", MERGE_FIX)]
    working = [f"pull request {numbers(rest)} to land"]
    return (yours if merge else []), (working if rest else [])


@dataclass(frozen=True, slots=True)
class Waiting:
    """The items waiting on a decision, told apart: the NEEDS_DECISION row's pull requests
    are those in the open pull request list; triage_state.py names the issues"""

    issues: list[int]
    pulls: list[int]


def waiting(facts: Facts) -> Waiting:
    pulls = {p.number for p in facts.pulls}
    named = _row_numbers(facts.rows, "NEEDS_DECISION")
    issues = sorted({i.number for i in facts.issues if i.state == "NEEDS_DECISION"}, reverse=True)
    return Waiting(issues, sorted({n for n in named if n in pulls}, reverse=True))


@dataclass(frozen=True, slots=True)
class QuestionsRoom:
    """Spec 120 (S-120-9): the repo's [agents] questions limit against the items that wait on the
    maintainer's answer, counted as the gate's walk counts them: the numbers of watch_state.py's
    NEEDS_DECISION rows, issues and pull requests alike"""

    limit: int
    waiting: int

    @property
    def free(self) -> int:
        """How many answers bring the waiting items under the limit; 0 below it"""
        return max(self.waiting - self.limit + 1, 0)

    def text(self) -> str:
        waits = "1 waits" if self.waiting == 1 else f"{self.waiting} wait"
        found = f"{waits} on your answer, the limit is {self.limit}"
        if self.free == 0:
            return found
        answered = "1 is answered" if self.free == 1 else f"{self.free} are answered"
        return f"{found}: the gate starts no build work until {answered}"

    def record(self) -> dict[str, object]:
        return {"limit": self.limit, "waiting": self.waiting, "free": self.free}


def questions_room(facts: Facts) -> QuestionsRoom | None:
    """None without [agents] questions, so every output without the key is as it was"""
    agents = facts.gate.agents
    if agents is None or agents.questions is None:
        return None
    return QuestionsRoom(agents.questions, len(set(_row_numbers(facts.rows, "NEEDS_DECISION"))))


@dataclass(frozen=True, slots=True)
class JobProblem:
    """Something wrong with, or waiting at, the gate's launchd job: the verdict it brings
    (None: the row behind it brings its own), its reason, and how the gate line shows it in
    place of OK (S-009-20), with the fix for it (S-011-14), None on a HELD line"""

    verdict: Verdict | None
    reason: str
    shown: str
    fix: str | None
    stalled: bool = False  # #2592: the gate isn't moving (a STALLED tick, a stale job), its state's `stalled`


class GateState(enum.StrEnum):
    """#2592: the gate check's `state` in factory's --json, from the facts job_problems reads"""

    ON = "on"  # a loaded job none of whose problems brings a verdict
    OFF = "off"  # a job installed but not loaded
    MISSING = "missing"  # no launchd job for the repo on this Mac
    FAILING = "failing"  # a loaded job whose first problem with a verdict isn't a stall
    STALLED = "stalled"  # a loaded job whose first problem with a verdict is a stall


def job_state(job: Job, problems: Sequence[JobProblem]) -> GateState:
    """#2592: the job's state; the first problem with a verdict decides, in the gate line's order
    (the tick's own cause first, S-048-13)"""
    if not job.loaded:
        return GateState.OFF
    for p in problems:
        if p.verdict is not None:
            return GateState.STALLED if p.stalled else GateState.FAILING
    return GateState.ON


def _log_fix(job: Job, repo: str) -> str:
    """Where a failed run or tick left its error: the log, else launchd's own record"""
    if job.files.log is None:
        return f"launchctl print gui/{job.files.uid}/{label(repo)}"
    return f"tail -n 50 {shlex.quote(str(job.files.log))}"


FAILING_EXIT = 2  # a failing tick's exit code (spec 048, cli._gate_exit)
# spec 048: a failing tick's decisions that wait on the maintainer; ERROR, a ReleaseError, is STUCK
TICK_WAITS = frozenset({Action.CLAUDE_AUTH.value, Action.GITHUB_AUTH.value, Action.HOOKS_FAILED.value})
# #2602: an UNCHANGED walk's part naming what each hand waits on when every one holds on the maintainer
HOLDS_ON_MAINTAINER = re.compile(rf"; ({re.escape(MAINTAINER_PART)}: [^;]+)")


def current_tick(record: TickRecord | None, job: Job) -> TickRecord | None:
    """S-048-12: tick.json when it is the tick behind the log's last decision or failure line,
    else None. parse_job drops the UTC time a line starts with (spec 113), so the record is
    current when that line is its own: `<action>: <reason>` for a decision, `shipmill: <reason>`
    for ERROR. A later tick that
    wrote none (a shipmill before spec 048, or a crash, S-048-10) left another line, so the
    record is older than it and the log reads as spec 009 does. A reason with a newline in it
    (GitHub's answer body in GITHUB_AUTH's) is printed over several lines, the first of which is
    the log's decision line. A decision line ends with the record's refused keys (S-052-10)"""
    if record is None or job.last is None:
        return None
    own = f"shipmill: {record.reason}" if record.action == ERROR else f"{record.action}: {record.reason}"
    first, newline, _ = own.partition("\n")
    if newline:
        return record if job.last == first else None
    last = job.last.removesuffix(refused_suffix(record.refused)) if record.refused else job.last
    return record if last == own or last.startswith(f"{own} as ") else None


def _without_fix(reason: str, fix: str | None) -> str:
    """A decision's reason without the `; fix: <fix>` it ends with, which the line shows after it"""
    end = f"; fix: {fix}"
    return reason.removesuffix(end) if fix is not None else reason


def running_shown(record: TickRecord, now: dt.datetime) -> str | None:
    """Spec 048: a RUNNING tick's session as the gate line names it, `running: <item>, <ran
    for>, log grew <ago>` (headless) or without the log (interactive), aged from the tick to
    now; a session the gate didn't launch by its id. None without the record's session"""
    found = record.running
    if found is None:
        return None
    if found.minutes is None:
        return f"running: session {found.session}"
    since = minutes_between(record.at, now)
    parts = [found.item or "item not recorded", f"{found.minutes + since} min"]
    if found.log_grew is not None:
        parts.append(f"log grew {found.log_grew + since} min ago")
    return f"running: {', '.join(parts)}"


def tick_problem(record: TickRecord, job: Job, repo: str, now: dt.datetime) -> JobProblem | None:
    """Spec 048: the current tick.json's own line on the gate line. A failing tick's cause, `failing
    since <since> (<count> ticks): <action>: <reason>` with the record's fix (S-048-11),
    waiting on the maintainer for CLAUDE_AUTH, GITHUB_AUTH, and HOOKS_FAILED and STUCK for
    ERROR (S-048-13); STALLED's line, STUCK, its fix the one its reason ends with; RUNNING's
    session, no problem; QUIET's in-flight part, the gate's own line for it aged to now, no
    problem (S-048-26). None for any other tick"""
    if record.failing is not None:
        since = record.failing.since.isoformat(timespec="minutes")
        reason = _without_fix(record.reason, record.fix).partition("\n")[0]  # the line the log holds
        cause = f"{record.action}: {reason}"
        shown = f"failing since {since} ({record.failing.count} ticks): {cause}"
        verdict = Verdict.WAITS if record.action in TICK_WAITS else Verdict.STUCK
        return JobProblem(verdict, f"the gate: {shown}", shown, record.fix or _log_fix(job, repo))
    if record.action == Action.STALLED.value:
        line, _, fix = record.reason.rpartition("; fix: ")
        shown = f"stalled: {line or record.reason}"
        fix = fix if line else _log_fix(job, repo)
        return JobProblem(Verdict.STUCK, f"the gate: {shown}", shown, fix, stalled=True)
    if record.action == Action.RUNNING.value and (running := running_shown(record, now)) is not None:
        return JobProblem(None, "", running, None)
    if record.action == Action.QUIET.value and record.in_flight is not None:
        return JobProblem(None, "", f"quiet: {record.in_flight.line(now)}", None)
    return None


def offline_shown(job: Job, now: dt.datetime) -> str:
    """#848: the gate line for a run whose uvx couldn't reach the index, with when launchd runs
    it next, as far as the job's interval and the log's last write tell"""
    if job.interval is None or job.last_run is None:
        return "offline at last tick"
    due = job.last_run + job.interval
    return f"offline at last tick, next in {ago(due - now)}" if due > now else "offline at last tick, next run due now"


def job_problems(gate: Gate, job: Job, repo: str, now: dt.datetime) -> list[JobProblem]:
    if not job.loaded:
        load = load_fix(job.files.uid, job.files.plist)
        return [JobProblem(Verdict.STUCK, "the gate's launchd job is installed but not loaded", "not loaded", load)]
    found = []
    record = current_tick(gate.tick, job)
    ticked = None if record is None else tick_problem(record, job, repo, now)
    if ticked is not None:  # S-048-13: the tick's own cause comes first
        found.append(ticked)
    failing = record is not None and record.failing is not None
    code = re.match(r"^-?\d+", job.last_exit or "")  # launchctl may add a name: "78: EX_CONFIG"
    exited = code is not None and int(code.group()) != 0
    offline = exited and job.offline  # #848: uvx found no network, so shipmill never started
    # S-048-11: a failing tick's exit 2 is the cause above, shown once
    if exited and code is not None and not offline and not (failing and int(code.group()) == FAILING_EXIT):
        reason = f"the gate's last run exited {job.last_exit}"
        found.append(JobProblem(Verdict.STUCK, reason, f"failed: exit {job.last_exit}", _log_fix(job, repo)))
    if job.interval is not None and job.last_run is not None and not job.running:
        since = max(job.last_run, gate.woke) if gate.woke is not None else job.last_run
        if now - since > 2 * job.interval:
            age = ago(now - job.last_run)
            reason = f"the gate last ran {age} ago, every {ago(job.interval)}"
            kick = f"launchctl kickstart gui/{job.files.uid}/{label(repo)}"
            found.append(JobProblem(Verdict.STUCK, reason, f"stale: last run {age} ago", kick, stalled=True))
    if ticked is not None:  # the record shows the log's last line, its own, with its cause and fix
        return found
    last = job.last or ""
    if offline:  # transient: the next run retries by itself, and stale fires if it never comes
        kick = f"launchctl kickstart gui/{job.files.uid}/{label(repo)}"
        found.append(JobProblem(None, "", offline_shown(job, now), kick))
    elif job.failed:
        found.append(
            JobProblem(Verdict.STUCK, f"the gate's last tick failed: {last}", f"failed: {last}", _log_fix(job, repo))
        )
    elif last.startswith("UNCHANGED") and (holds := HOLDS_ON_MAINTAINER.search(last)) is not None:
        found.append(JobProblem(None, "", holds.group(1), None))  # #2602: read as a QUIET tick, no session to read
    elif last.startswith("UNCHANGED"):
        when = re.search(r"retried after (\S+)", last)
        retry = when.group(1) if when else last
        shown = f"cooldown: same findings, retry {retry}"
        session = re.search(r"session ([\w-]+)", last)
        read = f"claude --resume {session.group(1)}" if session else _log_fix(job, repo)
        after = f"after session {session.group(1)}" if session else "after the last session"
        fix = f"the same findings came back {after}: read it ({read}), or wait for the retry"
        reason = f"the gate found the same work and won't retry yet: {last}"
        found.append(JobProblem(Verdict.STUCK, reason, shown, fix))
    elif last.startswith("WAITING"):
        attach = re.search(r"claude attach [\w-]+", last)
        shown = f"waiting on you: {attach.group() if attach else last}"
        found.append(
            JobProblem(Verdict.WAITS, f"the gate: {last}", shown, attach.group() if attach else _log_fix(job, repo))
        )
    elif last.startswith("HOOKS_FAILED"):  # spec 026: no headless session starts until the hooks' self-test passes
        fix = last.partition("until the self-test passes: ")[2] or _log_fix(job, repo)
        found.append(JobProblem(Verdict.WAITS, f"the gate: {last}", "paused: the hooks' self-test failed", fix))
    elif last.startswith("CLAUDE_AUTH"):  # #500: no session starts until Claude Code can authenticate
        shown = "paused: Claude Code can't authenticate"
        named = last.rpartition("; fix: ")[2]  # spec 035, spec 100: a token or key file's fix names the file
        passed = named == MISSING_FIX or TOKEN_FIX.fullmatch(named) or KEY_FIX.fullmatch(named)
        fix = named if passed else AUTH_FIX
        found.append(JobProblem(Verdict.WAITS, f"the gate: {last}", shown, fix))
    elif last.startswith("PAUSED: auth"):  # spec 089: a refused credential starts no session until a person acts
        named = last.rpartition("; fix: ")[2]  # the gate writes its fix last
        passed = named == AUTH_FIX or TOKEN_REJECTED.fullmatch(named) or KEY_REJECTED.fullmatch(named)
        fix = named if passed else AUTH_FIX
        found.append(
            JobProblem(Verdict.WAITS, f"the gate: {last}", "paused: Claude Code's credential was refused", fix)
        )
    elif last.startswith("PAUSED: disk"):  # spec 095: a full disk starts no session until space is back
        named = last.rpartition("; fix: ")[2]  # the gate writes its fix last
        found.append(
            JobProblem(Verdict.WAITS, f"the gate: {last}", "paused: the disk is full", named or _log_fix(job, repo))
        )
    elif shown_preflight := HOST_PREFLIGHT.match(last):  # #2492: a preflight's pause of the host
        lifts = shown_preflight.group(2).rpartition("; fix: ")[0] or shown_preflight.group(2)
        named = last.rpartition("; fix: ")[2]  # the gate writes its fix last
        shown = f"paused on this host by {shown_preflight.group(1)} until {lifts}"
        found.append(JobProblem(Verdict.WAITS, f"the gate: {last}", shown, named or _log_fix(job, repo)))
    elif last.startswith("SESSION_DEAD"):  # #500: the gate's sessions end right after they start
        named = last.rpartition("; fix: ")[2]  # the gate writes its fix last, after the log's line
        gates = (
            named == AUTH_FIX
            or TOKEN_REJECTED.fullmatch(named)  # spec 035: a token's authentication failure
            or KEY_REJECTED.fullmatch(named)  # S-100-12: a key's
            or re.fullmatch(r"tail -n 20 \S+\.log|claude logs [\w-]+", named)
            or NO_GITHUB_FIX.fullmatch(named)  # S-095-9: the gate's allowlist, sandbox, or token
        )
        fix = named if gates else _log_fix(job, repo)  # claude logs: an interactive session leaves no log
        shown = "sessions never reach GitHub" if NO_GITHUB_FIX.fullmatch(named) else "sessions end dead"
        found.append(JobProblem(Verdict.STUCK, f"the gate: {last}", shown, fix))
    elif last.startswith("HELD"):  # the HOLD row brings the verdict, its own line, and the fix
        held = [item(repo, int(n), False) for n in re.findall(r"#(\d+)", last.partition(": no session")[0])]
        found.append(JobProblem(None, "", f"held by {', '.join(held) or last}", None))
    return found


def app_fix(gate: Gate, repo: str, command: str) -> str | None:
    """S-011-14: a failed App check's fix checks the App's install; with no App, D-19's
    setup step; None when the App is fine, or can't be checked here"""
    if gate.agents is None:
        return None
    if gate.agents.app_id is None:
        return f"{command} app-create, then set app_id under [agents] in {CONFIG_PATH} (shipmill-setup's App step)"
    if gate.app_error is not None:
        return f"{command} app-install {repo}"
    return None


def no_job_fix(repo: str, command: str) -> str:
    return f"{command} launchd {repo}"


def launchd_reasons(gate: Gate, repo: str, now: dt.datetime, command: str) -> tuple[list[Reason], list[Reason]]:
    """The gate's launchd job's stuck reasons and its waits-on-you reasons (S-009-3, S-009-5)"""
    stuck: list[Reason] = []
    yours: list[Reason] = []
    if gate.agents is None or not gate.launchd:
        return stuck, yours
    if gate.job is None:  # another host may run it: the report reads only this one
        launch = no_job_fix(repo, command)
        yours.append(Reason(f"no launchd job runs the gate on this host: {launch}", launch))
        return stuck, yours
    for p in job_problems(gate, gate.job, repo, now):
        if p.verdict is None:
            continue
        if p.fix is None:
            raise ValueError(f"the gate problem {p.reason!r} has no fix")
        (stuck if p.verdict is Verdict.STUCK else yours).append(Reason(p.reason, p.fix))
    return stuck, yours


def latest_shipmill(rows: Sequence[Row]) -> tuple[str | None, str]:
    """shipmill's latest release and the plugin installs, from the SHIPMILL_VERSION row"""
    for r in rows:
        if r.state == "SHIPMILL_VERSION":
            found = re.match(r"^latest (\S+); plugin: (.*)$", r.detail)
            if found is None:
                raise ShipmillError(f"watch_state.py's SHIPMILL_VERSION row is unreadable: {r.detail!r}")
            plugin = re.sub(r" \([^)]*\)", "", found.group(2))  # the project folders, for one line
            return found.group(1), plugin
    return None, "not read"


def cli_outdated(cli: str, latest: str | None) -> bool:
    return latest is not None and Version.parse(cli) < Version.of_tag(latest)


def cli_update(command: str) -> str:
    """S-011-15: the update for the form installed (#238): a `uv tool install` puts a bare
    `shipmill` on PATH (cli_command()); without one, the uvx form runs, so install it"""
    return "uv tool upgrade shipmill" if command == "shipmill" else "uv tool install shipmill"


def row_fix(repo: str, r: Row) -> str:
    """The fix of a row that is a reason: watch_state.py's own (spec 011's `fix`), or from a
    watch_state.py without the field, the fix a SHIPMILL_OUTDATED detail carries, else the
    watch, whose report gives each row's repair"""
    if r.fix is not None:
        return r.fix
    if r.state == "SHIPMILL_OUTDATED" and "; " in r.detail:
        return r.detail.partition("; ")[2]
    return f"/shipmill:github-ship-watch {repo}"


def headless_running(gate: Gate) -> str | None:
    """The gate's last decision when it says its session runs: a headless one isn't in
    `claude agents` (D-17)"""
    last = None if gate.job is None else gate.job.last
    return last if last is not None and last.startswith(("RUNNING", "LAUNCH")) else None


def verdict(facts: Facts) -> tuple[Verdict, list[Reason], list[str]]:
    """The worst verdict that applies with every reason for it, worst first, each with its
    fix (S-011-12); for WORKING or IDLE, what is going on instead"""
    rows, repo = facts.rows, facts.repo
    checks = host_checks(facts)  # S-044-3: the host's reasons, read through the factory checks
    stuck = [Reason(said(r), row_fix(repo, r)) for r in rows if r.state in STUCK_ROWS]
    stuck += [r for c in checks for r in c.stuck]
    wait = waiting(facts)
    yours = []
    if wait.issues:
        yours.append(Reason(f"issue {numbers(wait.issues)} waits on your decision", DECISION_FIX))
    if wait.pulls:
        yours.append(Reason(f"pull request {numbers(wait.pulls)} waits on your decision", DECISION_FIX))
    yours += [Reason(f"goal plan {item(repo, n, False)} waits on your answer", f) for n, f in open_plans(facts)]
    yours += [r for c in checks if c.check in GATE_CHECKS for r in c.yours]
    yours += [Reason(said(r), row_fix(repo, r)) for r in rows if r.state in YOURS_ROWS]
    yours += [r for c in checks if c.check not in GATE_CHECKS for r in c.yours]
    land_yours, land_working = landing_reasons(facts)
    yours += land_yours
    working = [said(r) for r in rows if r.agent and r.state not in STUCK_ROWS]
    working += land_working
    working += [
        f"session {r.subject}: {r.detail}" for r in rows if r.state == "AGENT_SESSION" and r.detail.startswith("gate ")
    ]
    running = headless_running(facts.gate)
    if running is not None:
        working.append(f"the gate: {running}")
    active = [r for r in rows if r.state == "RUNS_ACTIVE"]
    if active:
        working.append(f"{len(active)} workflow run(s) active")
    if stuck:
        return Verdict.STUCK, stuck + yours, []
    if yours:
        return Verdict.WAITS, yours, []
    if working:
        return Verdict.WORKING, [], working
    return Verdict.IDLE, [], ["nothing to do"]


def _line(label_: str, value: str) -> str:
    return f"  {label_:<{WIDTH}} {value}"


def _group(label_: str, values: Sequence[str]) -> list[str]:
    """One value per line, the label on the first; nothing when there are none (S-009-23)"""
    return [_line(label_ if i == 0 else "", v) for i, v in enumerate(values)]


def _fixed(label_: str, values: Sequence[tuple[str, str | None]]) -> list[str]:
    """A group whose values may carry a fix: each fix on an indented `fix:` line aligned with
    the values, after the last of the run of values sharing it, and not when the line before
    already says it (S-011-12)"""
    lines = []
    for i, (value, fix) in enumerate(values):
        lines.append(_line(label_ if i == 0 else "", value))
        shared = i + 1 < len(values) and values[i + 1][1] == fix
        if fix is not None and not shared and fix not in lines[-1]:
            lines.append(_line("", f"fix: {fix}"))
    return lines


def _after(line: str, fixes: Sequence[str]) -> list[str]:
    """A line and the fixes of what it clears, each once, but none the line already says"""
    return [line, *(_line("", f"fix: {f}") for f in dict.fromkeys(fixes) if f not in line)]


def reason_fix(repo: str, r: Row) -> str | None:
    """The fix a summary line shows for a row it places: a row that is a reason always has
    one; any other only shows its own, under `other`"""
    return row_fix(repo, r) if r.state in STUCK_ROWS or r.state in YOURS_ROWS else None


def repo_lines(facts: Facts) -> list[str]:
    """S-009-17: the default branch against GitHub's, its version, and the release's state,
    then the fix of each release problem that is a reason"""
    fixes = [f for r in facts.rows if r.state in RELEASE_PROBLEMS if (f := reason_fix(facts.repo, r)) is not None]
    return _after(repo_line(facts), fixes)


def checkout_state(m: Main, checkout: Path) -> str:
    """The local branch releases land on against GitHub's, as the repo line and the checkout
    check read it"""
    if m.local is None:
        return f"no local {m.branch}"
    if m.ahead and m.behind:
        return f"diverged ({m.ahead} ahead, {m.behind} behind)"
    if m.behind:  # S-011-16: the pull names the checkout, so it works from any folder (D-23)
        at = shlex.quote(str(checkout))
        # off the branch, a pull would pull the branch checked out: fast-forward the default one
        catch_up = "pull --ff-only" if m.checked_out else f"fetch origin {shlex.quote(f'{m.branch}:{m.branch}')}"
        return f"{m.behind} behind: git -C {at} {catch_up}"
    return f"{m.ahead} ahead" if m.ahead else "in sync"


def repo_line(facts: Facts) -> str:
    state = checkout_state(facts.main, facts.checkout)
    # BOT_NONE: no release workflow or policy, so no release to call ok; no verdict reason
    problems = ["no release workflow"] if any(r.state == "BOT_NONE" for r in facts.rows) else []
    for r in facts.rows:
        if r.state in RELEASE_PROBLEMS:
            run = re.search(r"https://\S+", r.detail) if r.state == "BOT_FAILED" else None
            problems.append(f"{r.state} {run.group() if run else r.subject}")
    at = f" {facts.version.text()}" if facts.version.tag is not None else f", {facts.version.text()}"
    return _line("repo", f"{state}{at}, {'; '.join(problems) or 'release ok'}")


def _subject_item(repo: str, r: Row) -> str:
    """A row whose subject is an issue, "#N", as its link"""
    found = re.fullmatch(r"#(\d+)", r.subject)
    return item(repo, int(found.group(1)), False) if found else f"{r.subject} {r.detail}"


def _promotion(repo: str, r: Row) -> str:
    """The environment, and the proposal issue's link when operate opened one"""
    proposal = re.match(r"#(\d+) ", r.detail)
    return f"{r.subject} {item(repo, int(proposal.group(1)), False)}" if proposal else f"{r.subject}: {r.detail}"


def session_values(rows: Sequence[Row], gate: Gate | None, now: dt.datetime) -> list[str]:
    """The gate's sessions, counted: those `claude agents` lists, and each live one tick.json
    names above max_sessions 1 (S-116-17), else the headless one the gate's log says runs; or
    why the sessions weren't read"""
    unknown = [f"not read: {r.detail}" for r in rows if r.state == "HOST_UNKNOWN"]
    gates = [r for r in rows if r.state == "AGENT_SESSION" and r.detail.startswith("gate ")]
    shown = [f"{r.detail.split(',')[0]} ({r.subject})" for r in gates]
    tick = None if gate is None else gate.tick
    if tick is not None and tick.live is not None:
        shown += [live_session_shown(s, minutes_between(tick.at, now)) for s in tick.live.sessions]
    else:
        running = None if gate is None else headless_running(gate)
        if not gates and running is not None:
            shown.append(f"gate log {running}")
    return [*unknown, *([f"{len(shown)}: {'; '.join(shown)}"] if shown else [])]


def live_session_shown(live: LiveRunning, since: int) -> str:
    """S-116-17: a live gate session, `gate session <id8> on <item>, running <m> min, worktree
    <path>`, its minutes aged by since, the minutes from its tick to now, as running_shown ages
    them; a session that started in the gate's checkout names no worktree"""
    found = live.running
    parts = [f"gate session {found.session[:8]} on {found.item or 'item not recorded'}"]
    if found.minutes is not None:
        parts.append(f"running {found.minutes + since} min")
    if live.worktree is not None:
        parts.append(f"worktree {live.worktree}")
    return ", ".join(parts)


def issue_value(repo: str, issue: Issue) -> str:
    """An issue on its line with what acting on it needs, from triage_state.py's note, never
    its title (S-011-18): an in-progress issue's open pull requests, and why a parked one is
    parked"""
    shown = item(repo, issue.number, False)
    if issue.closed:  # a closed issue's VETOED line (spec 030)
        return f"{shown} (closed)"
    if issue.state == "IN_PROGRESS":
        opened = [int(n) for n in re.findall(r"(?<![\w/])#(\d+):open\b", issue.note)]
        return f"{shown} → {', '.join(item(repo, n, True) for n in opened)}" if opened else shown
    if issue.state in ("AGENT_DRAFT", "AGENT_DRAFT_HELD"):  # #914: the App's drafts, `#N:draft`
        drafts = [int(n) for n in re.findall(r"(?<![\w/])#(\d+):draft\b", issue.note)]
        return f"{shown} → {', '.join(f'{item(repo, n, True)} (draft)' for n in drafts)}" if drafts else shown
    if issue.state == "BLOCKED":
        # A hold may carry a mark, (native) or (child), and a parent's note starts with
        # "children K/N closed" (spec 017)
        waits = re.findall(r"([\w.-]+/[\w.-]+#\d+):(\w+)(?:\((\w+)\))?", issue.note)
        if waits:
            named = ", ".join(f"{ref} ({state}{f', {mark}' if mark else ''})" for ref, state, mark in waits)
            children = re.match(r"children \d+/\d+ closed\b", issue.note)
            progress = f"; {children.group()}" if children else ""
            when = "it closes or merges" if len(waits) == 1 else "they close or merge"
            return f"{shown} waits on {named}{progress}; unblocks when {when}"
        if issue.note == "labelled blocked":
            remove = f"gh issue edit {issue.number} -R {repo} --remove-label blocked"
            return f"{shown} labelled blocked: {remove} once it can go on"
        return shown
    if issue.state == "TRIAGED" and issue.verdict is not None:  # S-088-8: what it was triaged as
        return f"{shown} triaged: {issue.verdict}"
    if issue.state in ("POSTPONED", "TRIAGED"):
        return f"{shown} {issue.state.lower()}"
    if issue.state == "WITH_PERSON":  # the logins and teams it waits on, never the note's text (D-16)
        return f"{shown} ({' '.join([*(f'@{p}' for p in issue.assignees), *issue.teams])})"
    return shown


CHAIN_ITEM = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>[1-9]\d*)")


def chain_item(subject: str) -> str:
    """A chain row's item, owner/repo#N (which may be another repo's), with its link"""
    found = CHAIN_ITEM.fullmatch(subject)
    return f"{subject} {github(found['repo'])}/issues/{found['number']}" if found else subject


def chain_value(r: Row) -> str:
    """A CHAIN_NO_GATE, CHAIN_CYCLE, or CHAIN_UNREADABLE row in its own words, its item
    (owner/repo#N, which may be another repo's; a cycle's first) with its link"""
    return f"{r.state} {chain_item(r.subject)}: {r.detail}"


def milestone_value(r: Row) -> str:
    """A milestone row in its own words: a waiting goal's reasons each name the milestone"""
    return f"{r.state} {r.detail}" if r.state == MILESTONE_WAITING else said(r)


def pull_value(facts: Facts, number: int) -> str:
    """A pull request to land, with what GitHub says keeps it from merging (S-011-17)"""
    shown = item(facts.repo, number, True)
    for p in facts.pulls:
        if p.number == number and p.merge == "BEHIND":
            return f"{shown} behind {p.base}: gh pr update-branch {number} -R {facts.repo}"
        if p.number == number and p.merge == "DIRTY":
            return f"{shown} conflicts with {p.base}: needs a rebase"
    return shown


def upgrade_value(facts: Facts, offer: Offer) -> tuple[str, str]:
    """S-014-15: a pending upgrade and its fix, the open issue's link, else the --apply
    command; an offer to the maintainer, not a reason for the verdict"""
    upgrade = offer.upgrade
    value = f"{upgrade.id} (shipmill {upgrade.version}): {upgrade.changes}"
    if offer.issue is None:
        return value, f"{facts.command} upgrade --apply {upgrade.id}"
    return value, f"{github(facts.repo)}/issues/{offer.issue}"


def item_lines(facts: Facts) -> list[str]:
    """The lines shown only when they hold something, between repo and open issues"""
    repo, rows = facts.repo, facts.rows
    pulls = {p.number for p in facts.pulls}

    def of(*states: str) -> list[Row]:
        return [r for r in rows if r.state in states]

    def fixed(r: Row) -> str | None:
        return reason_fix(repo, r)

    wait = waiting(facts)
    decide = [*(item(repo, n, False) for n in wait.issues), *(item(repo, n, True) for n in wait.pulls)]
    lines = _fixed("needs decision", [(v, DECISION_FIX) for v in decide])
    room = questions_room(facts)  # S-120-9: only with [agents] questions
    lines += [] if room is None else [_line("questions", room.text())]
    lines += _fixed("goal plan", [(item(repo, n, False), f) for n, f in open_plans(facts)])  # #1680
    lines += _fixed("hold", [(_subject_item(repo, r), fixed(r)) for r in of("HOLD")])
    lines += _fixed("incident", [(_subject_item(repo, r), fixed(r)) for r in of("INCIDENT_OPEN")])
    lines += _fixed("postmortem", [(_subject_item(repo, r), fixed(r)) for r in of("POSTMORTEM_DUE")])
    lines += _fixed("promotion", [(_promotion(repo, r), fixed(r)) for r in of("PROMOTION_DUE")])
    lines += _fixed("operate", [(f"{r.subject} {r.detail}", fixed(r)) for r in of("OPERATE_FAILED", "UNHEALTHY")])
    untrusted = [(r, int(n)) for r in of("UNTRUSTED") for n in re.findall(r"#(\d+)", r.detail)]
    lines += _fixed("untrusted", [(item(repo, n, n in pulls), fixed(r)) for r, n in untrusted])
    lines += _fixed("chain", [(chain_value(r), fixed(r)) for r in of(*CHAIN_ROWS)])
    # spec 086: each head idle a week or more, its subject and detail, and its chains.py show
    lines += _fixed("stalled chains", [(f"{chain_item(r.subject)}: {r.detail}", r.fix) for r in of(CHAIN_STALLED)])
    # spec 068: a missing milestone is no reason for the verdict, but its line keeps its create
    marked = of(MILESTONE_WAITING, MILESTONE_OVERTAKEN, MILESTONE_RELEASED, MILESTONE_MISSING)
    lines += _fixed(
        "milestone", [(milestone_value(r), r.fix if r.state == MILESTONE_MISSING else fixed(r)) for r in marked]
    )
    # spec 070: each opportunity whose class waits on you, with its link
    lines += _fixed("class", [(f"{r.state} {_subject_item(repo, r)}: {r.detail}", fixed(r)) for r in of(*CLASS_ROWS)])
    for name, state, check in CLOSED_LINES:
        closed = sorted((i.number for i in facts.issues if i.state == state), reverse=True)
        lines += _group(name, [f"{item(repo, n, False)}{check}" for n in closed])
    lines += _fixed("branches", [("merged branches kept", fixed(r)) for r in of("BRANCH_DELETE_OFF")][:1])
    # S-039-6: the project- and local-scope installs that shadow the user install, with plugin-clean
    lines += _fixed("plugin", [(r.detail.partition("; ")[0], fixed(r)) for r in of("PLUGIN_SHADOWING")])
    lines += _fixed("upgrade", [upgrade_value(facts, o) for o in facts.upgrades])
    # spec 053: an approved spec nobody split, an ISSUES row of its own that triage_state.py doesn't read
    unsplit = [r for r in of("ISSUES") if r.detail.startswith(f"{SPEC_UNSPLIT} ")]
    lines += _fixed("to split", [(f"{r.detail.split(' ')[1]} {r.subject}", r.fix) for r in unsplit])
    for name, state in INTAKE_LINES:  # spec 074: each issue's link, never its text (D-16)
        listed = [(r, int(n)) for r in of(state) for n in re.findall(r"#(\d+)", r.detail)]
        lines += _fixed(name, [(item(repo, n, False), r.fix) for r, n in listed])
    # an upgrade's issue is github-ship-watch's, listed on its upgrade line, never as triage's work
    owned = {o.issue for o in facts.upgrades if o.issue is not None}
    for name in ISSUE_BUCKETS:  # S-127-7: by the state table's holder and step; a closed one is on its own line
        found = sorted(
            (
                i
                for i in facts.issues
                if i.state not in CLOSED_STATES and issue_bucket(i.state) == name and i.number not in owned
            ),
            key=lambda i: i.number,
            reverse=True,
        )
        values = [issue_value(repo, i) for i in found]
        if name == "parked":  # #853: a person's pull requests wait on their assignees, as an issue does
            values += [f"{item(repo, n, True)} ({people})" for n, people in parked_pulls(rows)]
            # spec 041 (#1645): a pull request that depends on an item still open (S-160-23)
            values += [f"{item(repo, n, True)} (waits on {', '.join(on)})" for n, on in parked(rows).waits]
        lines += _group(name, values)
        if name == "in progress":  # S-009-24: the pull requests waiting to land follow the work
            merge = to_merge(facts)  # S-040-11: shipmill-ready ones under propose are yours to merge
            land = [pull_value(facts, n) for n in to_land(rows) if n not in merge]
            # without [agents] there is no landing line, so the fix follows the pull requests
            fix = landing_fix(facts) if facts.gate.agents is None else None
            lines += _fixed("to land", [(v, fix) for v in land])
            lines += _fixed("to merge", [(pull_value(facts, n), MERGE_FIX) for n in merge])
    drafts = sorted((p.number for p in facts.pulls if p.draft), reverse=True)
    ready = [f"{item(repo, n, True)}: gh pr ready {n} -R {repo} once it is ready" for n in drafts]
    lines += _group("drafts", ready)  # S-011-19
    lines += _group("sessions", session_values(facts.rows, facts.gate, facts.now))
    runs = of("RUNS_ACTIVE")
    # the run's link, before the "; " that starts what its jobs do (#1014)
    shown = ", ".join(f"{r.subject} {r.detail.partition('; ')[0].rsplit(', ', 1)[-1]}" for r in runs)
    lines += _group("runs", [f"{len(runs)}: {shown}"] if runs else [])
    other = [(f"{r.state} {r.subject} {r.detail}", r.fix) for r in rows if r.state not in PLACED]
    lines += _fixed("other", other)
    return lines


def count_line(label_: str, count: int, link: str) -> str:
    """S-009-19: the count and the list's link, or none"""
    return _line(label_, f"{count} {link}" if count else "none")


def landing_value(land: StageLevel) -> str:
    """S-009-25 by [autonomy] land (spec 040), never [agents] prs: what a session does with a
    pull request at land's effective level"""
    if land.effective is Autonomy.ACT:
        return "act: the gate merges pull requests on green CI"
    if land.effective is Autonomy.PROPOSE:
        held = " (held)" if land.source is Source.HOLD else ""
        return f"propose{held}: the gate reviews and labels {READY_LABEL}, a person merges"
    return "observe: the gate reviews in its session only and lands nothing"


def autonomy_lines(facts: Facts) -> list[str]:
    """S-040-10: every stage's effective level, after the repo line, always shown; a stage
    read from the prompt brings the upgrade that writes it into [autonomy]"""
    levels = stage_levels(facts.autonomy, facts.environments, facts.rows)
    fix = autonomy_fix(facts.autonomy, facts.command)
    return _after(_line("autonomy", autonomy_value(facts.autonomy, levels)), [] if fix is None else [fix])


def agents_lines(facts: Facts) -> list[str]:
    """S-009-21, S-009-25: with [agents], the gate's mode and whether it lands pull requests"""
    agents = facts.gate.agents
    if agents is None:
        return []
    mode = str(agents.mode) if facts.gate.mode_set else f"{Mode.INTERACTIVE} (not set)"
    land = landing_fix(facts)
    landing = _line("landing", landing_value(land_stage(facts)))
    return [_line("mode", mode), *_after(landing, [] if land is None else [land])]


# -- the factory's checks (spec 044) -------------------------------------------------------

# a check that fails to run: a gh, git, launchctl, or claude failure, a file it can't read,
# or a malformed answer
CHECK_FAILURES = (
    ShipmillError,
    OSError,
    subprocess.SubprocessError,
    json.JSONDecodeError,
    plistlib.InvalidFileException,
)
CANT = "can't check here"
GATE_CHECKS = ("gate", "sessions", "github app")  # their waits-on-you reasons come before the rows'


def first_line(error: BaseException) -> str:
    lines = str(error).strip().splitlines()
    return lines[0] if lines else type(error).__name__


@dataclass(frozen=True, slots=True)
class Detail:
    """A line printed after a check's own, such as a stale worktree or the claude auth line,
    with its fix"""

    label: str
    value: str
    fix: str | None = None


@dataclass(frozen=True, slots=True)
class Check:
    """One check of this host's machinery for the repo (spec 044): its line's value, whether
    it finds no problem, the fixes after its line, the lines after those, and the STUCK and
    WAITS ON YOU reasons it gives `shipmill status`'s verdict (S-044-3)"""

    check: str
    ok: bool
    value: str
    fixes: tuple[str, ...] = ()
    details: tuple[Detail, ...] = ()
    stuck: tuple[Reason, ...] = ()
    yours: tuple[Reason, ...] = ()
    state: GateState | None = None  # #2592: the gate check's, when it read a launchd job's facts

    def lines(self) -> list[str]:
        found = _after(_line(self.check, self.value), self.fixes)
        for d in self.details:
            found += _after(_line(d.label, d.value), [] if d.fix is None else [d.fix])
        return found

    def record(self) -> dict[str, object]:
        """S-044-10: --json's entry, every fix the check prints among its fixes; `state` only on a
        check that has one (#2592), so every other entry keeps its four keys"""
        fixes = [*self.fixes, *(d.fix for d in self.details if d.fix is not None)]
        found: dict[str, object] = {
            "check": self.check,
            "ok": self.ok,
            "value": self.value,
            "fixes": list(dict.fromkeys(fixes)),
        }
        if self.state is not None:
            found["state"] = self.state.value
        return found


def failed_check(check: str, error: str, command: str) -> Check:
    """S-044-4, S-044-8: a check that failed to run, `ERROR: <the error's first line>`, which
    makes the status verdict STUCK; `shipmill factory` prints the check's lines"""
    reason = Reason(f"the factory check {check} failed to run: {error}", f"{command} factory")
    return Check(check, False, f"ERROR: {error}", stuck=(reason,))


def guarded(check: str, command: str, build: Callable[[], Check]) -> Check:
    """A check built on its own: one that fails to run is its error, and the next still runs"""
    try:
        return build()
    except CHECK_FAILURES as exc:
        return failed_check(check, first_line(exc), command)


def gate_check(gate: Gate, repo: str, now: dt.datetime, command: str) -> Check:
    """S-009-20 as the gate line, with what the gate's sessions authenticate with (S-035-15);
    off a Mac `can't check here: no launchd`, no problem (S-044-11). The job's tick.json, when
    current, names a failing tick's cause and fix, STALLED, RUNNING's session, or what QUIET
    says is in flight (spec 048); a
    tick.json that can't be read is the check's error. A failed config-upgrade proposal that
    sweep.json records is a problem, with its error and fix, that changes no verdict (S-047-9,
    D-56); a sweep.json that can't be read is the check's error"""
    if gate.agents is None:
        return Check("gate", True, "none: no [agents] in the config")
    if gate.job_error is not None:
        return failed_check("gate", gate.job_error, command)
    if gate.tick_error is not None and gate.job is not None:  # spec 048: read beside the job, only for it
        return failed_check("gate", gate.tick_error, command)
    if gate.sweep_error is not None:
        return failed_check("gate", gate.sweep_error, command)
    stuck, yours = launchd_reasons(gate, repo, now, command)
    fixes: list[str] = []
    state = None
    if not gate.launchd:
        value = f"{CANT}: no launchd"
    elif gate.job is None:
        value = "no launchd job on this Mac"
        fixes.append(no_job_fix(repo, command))
        state = GateState.MISSING
    else:
        job = gate.job
        problems = job_problems(gate, job, repo, now)
        state = job_state(job, problems)
        fixes += [p.fix for p in problems if p.fix is not None]
        schedule = f"launchd every {ago(job.interval)}" if job.interval else "launchd"
        value = f"{'; '.join(p.shown for p in problems) or 'OK'}, {schedule}"
    auth = auth_detail(gate)
    details = [] if auth is None else [auth]
    failed = None if gate.upgrades is None else gate.upgrades.error
    if failed is not None:  # S-047-9: the last sweep's proposal failed
        value += "; upgrade proposal failed"
        details.append(Detail("upgrades", f"proposal failed: {failed}", upgrade_fix(repo)))
    refused = gate.credential is not None and gate.credential.refused is not None
    ok = not stuck and not yours and not refused and failed is None
    return Check("gate", ok, value, tuple(fixes), tuple(details), tuple(stuck), tuple(yours), state)


def sessions_check(rows: Sequence[Row], gate: Gate | None, now: dt.datetime) -> Check:
    """The gate's live sessions, counted, or none; or why they weren't read; above max_sessions
    1 each with its item, minutes, and worktree, aged to now (S-116-17). A gate job on
    this host whose checkout is gone (#1155), this repo's or another's, is a problem that waits
    on you, with the row's fix: launchd stops it before the gate runs, so nothing else says it"""
    values = session_values(rows, gate, now)
    missing = [r for r in rows if r.state == CHECKOUT_MISSING and r.fix is not None]
    if missing:
        jobs = "gate job without its checkout" if len(missing) == 1 else "gate jobs without their checkout"
        values.append(f"{len(missing)} {jobs}")
    details = tuple(Detail("checkout gone", f"{r.subject}: {r.detail}", r.fix) for r in missing)
    yours = tuple(Reason(f"gate job {r.subject}: {r.detail}", r.fix) for r in missing if r.fix is not None)
    return Check("sessions", not missing, "; ".join(values) or "none", details=details, yours=yours)


def github_app_check(gate: Gate, repo: str, command: str) -> Check:
    """S-009-21, S-009-4: the App check; a key missing on this host is no problem"""
    agents = gate.agents
    if agents is None:
        return Check("github app", True, "none: no [agents] in the config")
    fix = app_fix(gate, repo, command)
    fixes = () if fix is None else (fix,)
    if agents.app_id is None and fix is not None:
        no_app = Reason("the gate has no App: sessions write as your gh login", fix)
        return Check("github app", False, "not active", fixes, yours=(no_app,))
    if gate.app_key is not None:
        return Check("github app", True, f"{CANT}: no key at {gate.app_key}")
    if gate.app is not None:
        return Check("github app", True, "active")
    if gate.app_error is not None and fix is not None:
        fails = Reason(f"the App check fails: {gate.app_error}", fix)
        return Check("github app", False, f"not connected: {gate.app_error}", fixes, stuck=(fails,))
    raise ShipmillError("the App check gave neither an identity nor an error")


def shipmill_check(
    rows: Sequence[Row], cli: str, gate_cli: GateCli | None, cli_error: str | None, repo: str, command: str
) -> Check:
    """S-009-22: the CLI's version, the plugin's when it differs, and the updates, each the
    fix for its install (S-011-15): each SHIPMILL_OUTDATED row's (S-031-15, S-031-16), this
    CLI's, and the gate's own CLI's when it lags (S-031-17); then each SKILL_SHADOWED row's
    fix (spec 044). gate_cli is the version the gate last ran as, cli_error why it wasn't read"""
    if cli_error is not None:
        return failed_check("shipmill", cli_error, command)
    latest, plugin = latest_shipmill(rows)
    parts = [cli]
    if any(v != cli for v in re.findall(r"\d+\.\d+\.\d+[^\s,;]*", plugin)):
        parts.append(f"plugin {plugin}")
    outdated = [r for r in rows if r.state == "SHIPMILL_OUTDATED"]
    yours = [Reason(said(r), row_fix(repo, r)) for r in outdated]
    fixes = list(dict.fromkeys(r.detail.partition("; ")[2] for r in outdated))
    # S-031-29: the shipmill on PATH row and this CLI's own lag may name the same upgrade, once
    if cli_outdated(cli, latest):
        yours.append(Reason(f"the shipmill CLI {cli} is older than {latest}", cli_update(command)))
        if cli_update(command) not in fixes:
            fixes.append(cli_update(command))
    after = [row_fix(repo, r) for r in outdated]
    if latest is not None and gate_cli is not None and gate_cli.owes(Version.of_tag(latest)):  # S-031-17, #597
        yours.append(Reason(gate_cli.line(Version.of_tag(latest)), gate_cli.fix))
        parts.append(f"gate {gate_cli.version}" + ("" if gate_cli.floating is None else " on @v0"))
        if gate_cli.fix not in fixes:
            fixes.append(gate_cli.fix)
            after.append(gate_cli.fix)
    if fixes:
        parts.append(f"update available: {'; '.join(fixes)}")
    else:
        parts.append("up to date" if latest is not None else "latest not read")
    shadowed = [row_fix(repo, r) for r in rows if r.state == "SKILL_SHADOWED"]
    value = ", ".join(parts)
    shown = tuple(f for f in dict.fromkeys([*after, *shadowed]) if f not in _line("shipmill", value))
    return Check("shipmill", not fixes and not shadowed, value, shown, yours=tuple(yours))


def checkout_check(main: Main, checkout: Path) -> Check:
    """The local branch releases land on against GitHub's, as the repo line reads it; a
    diverged branch is a person's to sort out"""
    return Check("checkout", not (main.ahead and main.behind), checkout_state(main, checkout))


def prune_check(record: PruneRecord | None, command: str) -> Check:
    """S-045-10: the gate's last prune; one failing is a problem whose fix is the prune run by
    hand, and changes no verdict, as the gate still works (S-045-11)"""
    if record is None:
        return Check("prune", True, "never ran here")
    if record.failing_since is None:
        return Check("prune", True, f"last ran {record.at.isoformat(timespec='minutes')}, removed {record.removed}")
    since = record.failing_since.isoformat(timespec="minutes")
    return Check("prune", False, f"failing since {since}: {record.error}", (f"{command} worktrees --prune",))


def gate_prune_check(gate: Gate, command: str) -> Check:
    if gate.prune_error is not None:
        return failed_check("prune", gate.prune_error, command)
    return prune_check(gate.prune, command)


def host_checks(facts: Facts) -> list[Check]:
    """The checks `shipmill status` reads from its facts, each on its own: every check of
    `shipmill factory` but the worktrees (S-044-5), the prune among them (S-045-11). A host
    section whose rows weren't read is its check's error, its rows' read first as factory's
    shipmill check reads them before the gate's CLI (#745)"""
    command, gate = facts.command, facts.gate

    def sessions() -> Check:
        if gate.sessions_error is not None:
            return failed_check("sessions", gate.sessions_error, command)
        return sessions_check(facts.rows, gate, facts.now)

    def shipmill() -> Check:
        cli_error = gate.cli_error if gate.shipmill_error is None else gate.shipmill_error
        return shipmill_check(facts.rows, facts.cli, gate.cli, cli_error, facts.repo, command)

    return [
        guarded("gate", command, lambda: gate_check(gate, facts.repo, facts.now, command)),
        guarded("sessions", command, sessions),
        guarded("github app", command, lambda: github_app_check(gate, facts.repo, command)),
        guarded("shipmill", command, shipmill),
        guarded("checkout", command, lambda: checkout_check(facts.main, facts.checkout)),
        guarded("prune", command, lambda: gate_prune_check(gate, command)),
    ]


def factory_value(checks: Sequence[Check], command: str) -> str:
    """S-044-2: OK, or the problems counted with the first; `can't check here` when no check
    found a problem and one had nothing to check on this host (S-044-11)"""
    problems = [c for c in checks if not c.ok]
    if problems:
        first = problems[0]
        return f"{len(problems)} problem(s): {first.check} {first.value}; {command} factory"
    cant = [c.value for c in checks if c.value.startswith(CANT)]
    return cant[0] if cant else "OK"


def factory_lines(facts: Facts) -> list[str]:
    """S-044-1: the one factory line, after landing, then the fix of each reason it gives"""
    checks = host_checks(facts)
    fixes = [r.fix for c in checks for r in (*c.stuck, *c.yours)]
    return _after(_line("factory", factory_value(checks, facts.command)), fixes)


def auth_detail(gate: Gate) -> Detail | None:
    """S-035-15: what the gate's sessions authenticate with, `token file <path>`, `login`, or
    the refused file with its fix; S-100-17: `API key file <path>` for a key file its launchd
    job names, or its refusal with its fix; never the token or the key"""
    found = gate.credential
    if found is None:
        return None
    path = found.source.path if gate.home is None else shown(found.source.path, gate.home)
    kind = "API key file" if isinstance(found.source, KeySource) else "token file"
    if found.refused is not None:
        return Detail("claude auth", f"{kind} {path}: {found.refused.reason}", found.refused.fix)
    return Detail("claude auth", "login" if found.token is None else f"{kind} {path}")


def agent_as_person_lines(facts: Facts) -> list[str]:
    """S-012-7: a WARN row when agent-marked items went out under a person's login, its fix on
    an indented `fix:` line (S-011-12); a warning beside the verdict, not a reason for it"""
    found = facts.agent_as_person
    if found is None or not found.urls:
        return []
    return _after(_line("WARN", f"{AGENT_AS_PERSON}: {found.summary()}"), [found.fix(facts.command)])


def refused_lines(facts: Facts) -> list[str]:
    """S-052-9: a FAIL row for each refused key the config sets, its catalogue entry's fix on
    an indented `fix:` line (S-011-12); beside the verdict, as the key stops only its feature"""
    return [line for r in facts.refused for line in _after(_line("FAIL", f"refused: {r.what}"), [r.fix])]


def report(facts: Facts) -> Report:
    found, reasons, working = verdict(facts)
    open_ = sum(1 for i in facts.issues if i.state not in CLOSED_STATES and not i.closed)
    lines = [
        *repo_lines(facts),
        *autonomy_lines(facts),
        *item_lines(facts),
        count_line("open issues", open_, f"{github(facts.repo)}/issues"),
        count_line("pull requests", len(facts.pulls), f"{github(facts.repo)}/pulls"),
        *agents_lines(facts),
        *factory_lines(facts),
        *refused_lines(facts),
        *agent_as_person_lines(facts),
    ]
    return Report(found, reasons, working, lines)


# -- this host's gate records ---------------------------------------------------------------


def with_tick(gate: Gate, state: Path | None) -> Gate:
    """Spec 048: the gate's last real tick, tick.json in its state folder, and spec 047: its last
    sweep's config-upgrade proposal, from sweep.json, for the gate check; one that can't be read is
    that check's error, never the report's end (D-55). A folder outside git keeps neither"""
    if state is None:
        return gate
    from shipmill.walk import SWEEP, Swept  # sweep.json's reader, the walk's; removed by 4.3, the gate

    try:
        gate = dataclasses.replace(gate, tick=load_tick(state / TICK))
    except CHECK_FAILURES as exc:
        gate = dataclasses.replace(gate, tick_error=first_line(exc))
    try:
        swept = Swept.load(state / SWEEP)
    except CHECK_FAILURES as exc:
        return dataclasses.replace(gate, sweep_error=first_line(exc))
    return dataclasses.replace(gate, upgrades=None if swept is None else swept.upgrades)


def gate_cli_of(repo: str, state: Path | None, home: Path) -> GateCli | None:
    """S-031-17: the version the repo's gate last ran as (None before one recorded it), with the
    fix for its install: its launchd job's, else uv's"""
    from shipmill.launchd import gate_cli, read_job
    from shipmill.plugin import CLI_RECORD, load_cli

    if state is None:
        return None
    version = load_cli(state / CLI_RECORD)
    return None if version is None else gate_cli(version, read_job(repo, home), repo)


def host_gate(
    repo: str, config: Config, host: Host, state: Path | None, check: Callable[[int, Path], Identity]
) -> Gate:
    """The gate as the picture reads it: [agents] of the config at origin/HEAD, the job on this
    host, the App check, the gate's own CLI against the latest release (S-031-17), its last prune
    (S-045-11), tick and sweep (S-048-13); each part that can't be read is its check's error"""
    gate = gate_of(repo, config.agents, config.mode_set, host.home, host.platform, host.run, check, host.uid)
    try:
        gate = dataclasses.replace(gate, cli=host.gate_cli(repo, state, host.home))
    except CHECK_FAILURES as exc:  # S-044-4: the shipmill check's error, not the report's end
        gate = dataclasses.replace(gate, cli_error=first_line(exc))
    try:
        gate = dataclasses.replace(gate, prune=None if state is None else load_prune(state / PRUNE))
    except CHECK_FAILURES as exc:
        gate = dataclasses.replace(gate, prune_error=first_line(exc))
    return with_tick(gate, state)


# -- the command ----------------------------------------------------------------------------


type Settle = Callable[[Path, str], person_reads.PersonReads]
"""Whose the GitHub reads of a checkout's command are (spec 112)"""


def host_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """launchctl and sysctl, run with this process's own environment, never a read token (S-112-17)"""
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def settle(top: Path, repo: str) -> person_reads.PersonReads:
    return person_reads.settled(top, repo, state_folder(top), os.environ, Path.home())


def app_checks(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
    """The App check the picture reads as (spec 005) and the App bot's login, each signed at the call
    (#694) and reading the gate's cached bot ids (#1034)"""
    from shipmill.app import BOT_IDS, BotIds, Openssl, UrllibApi, app_check, app_login

    api, signer = UrllibApi(), Openssl()

    def check(app_id: int, key: Path) -> Identity:
        bots = BotIds((state or home) / BOT_IDS, write=False)
        return app_check(repo, key, home, signer, api, bots=bots)(app_id)

    return check, app_login(signer, api)


type LoginOf = Callable[[int, Path], str | None]
"""The App bot's login, given the App's id and key"""

type Watch = Callable[[WatchAsked, Path, dt.datetime, WatchConfig | None], Watched]
"""`state watch`'s read in this process, with the config status read"""


def watch(asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
    """The watch's report, or one host section, read with the config status read at origin/HEAD (#3237)"""
    return read_watch(asked, top, now, configured=lambda _: config)


HOST_SECTIONS = ("sessions", "shipmill")  # #745: this host's rows, a check each, read on their own


@dataclass(frozen=True)
class Host:
    """What status reads besides the checkout, each a parameter a test passes (D-208): the home
    folder, the platform, the user's id, the host's login and the gate's SHIPMILL_MAINTAINER for the
    roles (S-036-5, #1314), whose reads they are (spec 112), the App's checks, the reads it makes in
    this process (the watch, its host sections, triage), the gate's CLI record, the installed CLI's
    version, the clock, and the runner of the launchd and sysctl reads"""

    home: Path = field(default_factory=Path.home)
    platform: str = sys.platform
    uid: int = field(default_factory=os.getuid)
    login: LoginReader | None = None
    maintainer: str = field(default_factory=lambda: os.environ.get(GATE_MAINTAINER, ""))
    settle: Settle = settle
    apps: Callable[[str, Path | None, Path], tuple[Callable[[int, Path], Identity], LoginOf]] = app_checks
    watch: Watch = watch
    triage: Callable[[TriageAsked, Path, dt.datetime], Triage] = read_triage
    gate_cli: Callable[[str, Path | None, Path], GateCli | None] = gate_cli_of
    cli: Callable[[], str] = lambda: importlib.metadata.version("shipmill")
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    run: Runner = host_run
    gh: Runner | None = None  # what runs every gh call in the place of gh (#3141); None: gh itself
    git_env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Status(ops.Result):
    """The picture (spec 009, D-201): the verdict, STUCK, WAITS ON YOU, WORKING or IDLE, with its
    reasons and their fixes or what is going on instead, the summary's lines, whether a row needs
    action, which sets exit 1 (S-169-31, S-009-14), the watch's rows and this host's, every stage's
    level, this host's checks, what the reads had to say beside them, and the config's refused keys"""

    repo: str
    verdict: str
    action: bool
    reasons: tuple[Reason, ...]
    working: tuple[str, ...]
    lines: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]
    autonomy: tuple[Mapping[str, object], ...]
    checks: tuple[Mapping[str, object], ...]
    notes: tuple[str, ...]
    refused: tuple[Mapping[str, str], ...] = ()  # S-052-11: the config's refused keys, as autonomy gives them

    @property
    def heading(self) -> str:
        return f"{self.repo} ({github(self.repo)}): {self.verdict}"


@dataclass(frozen=True, slots=True)
class StatusRows(ops.Result):
    """`--rows`: the watch's rows, this host's included, as `state watch` prints them, whether one
    needs action, and what the read had to say beside them"""

    repo: str
    action: bool
    rows: tuple[Mapping[str, object], ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Asked:
    """What one status run is asked: the repo, owner/name, else the checkout's GitHub origin, and
    whether it gives the watch's rows alone"""

    repo: str | None = None
    rows: bool = False


def top_of(root: Path, env: Mapping[str, str]) -> tuple[Path, Git]:
    """S-008-9: the checkout's top folder, before any other read"""
    git = Git(root)
    git.env.update(env)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ShipmillError(f"{root} is not a git checkout; run status in a checkout of the repo, or pass --repo PATH")
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    found = Git(top)
    found.env.update(env)
    return top, found


def repo_of(top: Path, git: Git, given: str | None) -> str:
    """The repo the checkout's origin names, or given, checked against it"""
    if given is None:
        found = checkout.origin(top)
        if found is None:
            raise ShipmillError(f"{top}'s origin isn't a GitHub repo; name the repo, such as owner/name")
        return found
    repo = str(RepoName(given))
    origin = git.run("remote", "get-url", "origin").strip()
    if not re.search(rf"[:/]{re.escape(repo)}(\.git)?/?$", origin, re.IGNORECASE):
        raise ShipmillError(f"{git.root}'s origin is {origin}, not {repo}", f"run status in a checkout of {repo}")
    return repo


def bot_login(repo: str, agents: AgentsConfig | None, host: Host, login: LoginOf, notes: list[str]) -> str | None:
    """#311: the App bot's login for a read the App check gave none (`--rows`, or a failed check),
    as `store.gates.app_login` reads it by the config's app_id; one that can't be read is a note, and
    the questions read unanswered"""

    def read(app_id: int, key: Path) -> str | None:
        try:
            return login(app_id, key)
        except ShipmillError as exc:
            notes.append(f"the App's bot login is unknown, so its questions read unanswered: {exc}")
            return None

    return app_login(repo, None if agents is None else agents.app_id, host.home, host.platform, read)


def read(asked: Asked, root: Path, host: Host | None = None) -> Status | StatusRows:
    """The picture of the checkout at root's repo, or with `rows` the watch's rows alone. The settings
    are read once, at origin/HEAD (#3237), and the roles from them as the gate's reads take them
    (S-036-5); every GitHub read is run as `host.settle` says (spec 112). Each part of this host's
    machinery that can't be read is its check's error, never the report's end (D-55)"""
    host = host or Host()
    top, git = top_of(root, host.git_env)
    repo = repo_of(top, git, asked.repo)
    config = config_at(top)
    login = host.login or RepoGh(top).login
    agents = config.agents
    resolved = resolve(RolesConfig() if agents is None else agents.roles, login, host.maintainer)
    reads = host.settle(top, repo)
    if reads.line is not None:  # S-112-20: whose reads they are, one line on stderr, as `goals report` says it
        print(reads.line, file=sys.stderr)
    notes: list[str] = []
    now = host.now()
    state = state_folder(top)
    check, login_of = host.apps(repo, state, host.home)
    with gh_call.environment(reads.env), gh_call.executing(host.gh):
        gate = None if asked.rows else host_gate(repo, config, host, state, check)
        bot = None if gate is None else gate.login
        if bot is None:  # #311: --rows, or a failed check, still count the App's questions
            bot = bot_login(repo, config.agents, host, login_of, notes)
        flags = tuple(r.value for r in resolved)
        asked_watch = WatchAsked(repo, bot_login=bot, role=flags, no_host=not asked.rows)
        watched = host.watch(asked_watch, top, now, config.watched(top))
        notes += watched.notes
        if gate is None:
            return StatusRows(NAME, repo, watched.action, watched.rows, tuple(notes))
        rows = tuple(WatchRow.of(r) for r in watched.rows) + host_rows(repo, top, now, host)
        failed = {section: error for section, error in host_failures(rows)}
        gate = dataclasses.replace(gate, sessions_error=failed.get("sessions"), shipmill_error=failed.get("shipmill"))
        rows = tuple(r for r in rows if r.state != FAILED_SECTION)
        app_id = None if gate.agents is None else gate.agents.app_id  # S-012-7, S-012-8: only as an App
        people = None if app_id is None else read_agent_as_person(repo, gh_call.run, now, app_id)
        main = read_main(git, landing_branch(repo, config.settings))
        roles_table = role_table.parsed(list(flags)) if flags else None
        triage = host.triage(TriageAsked(repo, Setup(bot_login=bot, roles=roles_table), roles=flags), top, now)
        settings = config.settings
        facts = Facts(
            repo=repo,
            rows=rows,
            issues=[issue_of(r) for r in triage.rows],
            pulls=read_pulls(repo),
            main=main,
            version=describe(git, main.remote),
            gate=gate,
            cli=host.cli(),
            now=now,
            checkout=top,
            command=cli_command(),
            agent_as_person=people,
            upgrades=read_upgrades(repo, config),
            autonomy=AutonomyPolicy() if settings is None else settings.autonomy,
            environments=() if settings is None else tuple(EnvironmentName(name) for name in settings.environments),
            refused=() if settings is None else settings.refused,  # S-052-9, R-16: as policy.load refused them
            maintainer=maintainer_of(resolved),
        )
    found = report(facts)
    levels = stage_levels(facts.autonomy, facts.environments, facts.rows)
    return Status(
        NAME,
        repo,
        found.verdict.text,
        any(r.action for r in rows),
        tuple(found.reasons),
        tuple(found.working),
        tuple(found.lines),
        tuple(r.json() for r in rows),
        tuple(level.record() for level in levels),
        tuple(c.record() for c in host_checks(facts)),
        tuple(notes),
        tuple(key.record() for key in facts.refused),
    )


FAILED_SECTION = "HOST_SECTION_FAILED"  # a host section that failed to read, never printed: its check's error


def host_rows(repo: str, top: Path, now: dt.datetime, host: Host) -> tuple[WatchRow, ...]:
    """#745: this host's sections, each read on its own, as factory reads them, the repo's
    PLUGIN_SHADOWING alone (#764): one that fails to read is its check's error (S-044-4), carried as a
    FAILED_SECTION row the picture takes off"""
    found: list[WatchRow] = []
    for section in HOST_SECTIONS:
        try:
            found += (WatchRow.of(r) for r in host.watch(WatchAsked(repo, host=section), top, now, None).rows)
        except CHECK_FAILURES as exc:
            found.append(WatchRow(FAILED_SECTION, section, first_line(exc), False))
    return tuple(found)


def host_failures(rows: Sequence[WatchRow]) -> list[tuple[str, str]]:
    return [(r.subject, r.detail) for r in rows if r.state == FAILED_SECTION]


def dropped(args: argparse.Namespace) -> str | None:
    """S-161-17, D-205: the refusal of a dropped flag, naming what to run instead; None for none"""
    cmd = cli_command()
    named = "" if args.slug is None else f" -R {args.slug}"
    if args.item is not None:
        goal = re.fullmatch(r"G-[1-9][0-9]*", args.item.strip(), re.ASCII)
        number = re.search(r"([1-9][0-9]*)/?$", args.item.strip(), re.ASCII)
        item_ = args.item.strip() if goal else (number.group(1) if number else "N")
        return f"status --item is dropped (spec 161): run `{cmd} items show {item_}{named}`"
    if args.summary or args.full:
        return f"status --summary is dropped (spec 161): run `{cmd} status`, whose verdict and summary say it"
    return None


def run(argv: Sequence[str], host: Host | None = None) -> Status | StatusRows:
    parser = arguments(
        NAME,
        f"{HELP[0].upper()}{HELP[1:]}. Exit 1 when a row needs action. The settings are read at origin/HEAD.",
    )
    parser.add_argument(
        "slug", nargs="?", metavar="owner/name", help="the GitHub repo (default: origin's); --repo is its checkout"
    )
    parser.add_argument("--rows", action="store_true", help="print the watch's rows, this host's included, instead")
    # S-161-17: dropped (D-205), each refused naming what to run instead
    parser.add_argument("--item", metavar="REF", help=argparse.SUPPRESS)
    parser.add_argument("--summary", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--full", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    gone = dropped(args)
    if gone is not None:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, gone)
    if args.rows and args.json:
        parser.error("--rows goes without --json: it prints the watch's rows, as JSON off a terminal")
    return read(Asked(args.slug, args.rows), args.repo, host)
