"""`shipmill status` (specs 008 and 009, spec 169 slice 20, S-169-31): a short linked summary of the
factory. A heading with the verdict (STUCK, WAITS ON YOU, WORKING, IDLE), then one line per thing
worth knowing, each reason for the verdict among them, and each item a direct link.

`read` takes the settings committed at origin/HEAD through `policy.load` (#3237) and this host's gate and
sections, each read on every run, and the GitHub facts as this host keeps them, naming their age (#3843,
`ops.status_facts`). With `--fresh`, or with no gate here to keep a record, it reads those live, once, in this
process: `state watch`'s rows, `state triage`'s rows and the open pull requests. The verdict and the lines
are worked out from those facts (`report`), with nothing read. This host's machinery is read through the
checks `shipmill factory` prints (spec 044), each on its own, summed up on one `factory` line (D-55).
`--rows` gives the watch's rows alone. It imports nothing of the gate, and reads no worktree (D-55, D-66)"""

import argparse
import dataclasses
import datetime as dt
import importlib.metadata
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import cli_command, ops, policy
from shipmill.commands import arguments
from shipmill.commands.item_read import github_reads
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_triage import read as read_triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.commands.state_watch import read as read_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import watch_host, watch_waits
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.app_tokens import BOT_IDS
from shipmill.domain.gate.checkout import Main as Main  # the gate's catch-up reads the branch the same way (#886)
from shipmill.domain.gate.gate_records import LANDED, Action, InFlight, Running, ago, minutes_between
from shipmill.domain.gate.kept_report import Kept, KeptPull, KeptReport, KeptWalk, Open
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.status_items import IN_NO_ROW, NamedItem, StatusItem, StatusParent, WalkSeen, placed_items
from shipmill.domain.gate.tick_items import ITEMS
from shipmill.domain.gate.triage_line import TriageIssue
from shipmill.domain.gate.triage_line import issue_of as issue_of
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items import label as label_names
from shipmill.domain.items import label_registry
from shipmill.domain.items.agent_as_person import NAME as AGENT_AS_PERSON
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import UPGRADE
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.domain.items.state import WAITING, plan_waits
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.triage_states import ISSUE_BUCKETS, issue_bucket
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.forge import gh_call, person_reads
from shipmill.forge.agent_as_person import read as read_agent_as_person
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.landing_branch import gh_read as gh_read
from shipmill.forge.landing_branch import landing_branch
from shipmill.forge.landing_branch import read_branch as read_branch
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.watch_reads import version_tags
from shipmill.host import checkout, workflow_files
from shipmill.host.claude import inspect
from shipmill.host.disk import mounts
from shipmill.host.gate_checkout import read_main as read_main
from shipmill.host.git import Git
from shipmill.host.launchd import host_run
from shipmill.host.origin_head import state_folder
from shipmill.host.processes import start_time
from shipmill.host.repo_checkout import repo_of, top_of
from shipmill.ops import status_facts
from shipmill.ops.host_checks import (
    CANT,
    CHECKOUT_MISSING,
    checkout_state,
    gate_sessions,
    github,
    headless_running,
    item,
    job_problems,
    line_of,
    said,
    session_values,
    with_fixes,
)
from shipmill.ops.host_checks import HOST_PREFLIGHT as HOST_PREFLIGHT
from shipmill.ops.host_checks import Check as Check
from shipmill.ops.host_checks import Detail as Detail
from shipmill.ops.host_checks import GateState as GateState
from shipmill.ops.host_checks import Reason as Reason
from shipmill.ops.host_checks import Verdict as Verdict
from shipmill.ops.host_checks import checkout_check as checkout_check
from shipmill.ops.host_checks import cli_update as cli_update
from shipmill.ops.host_checks import failed_check as failed_check
from shipmill.ops.host_checks import gate_check as gate_check
from shipmill.ops.host_checks import github_app_check as github_app_check
from shipmill.ops.host_checks import guarded as guarded
from shipmill.ops.host_checks import load_fix as load_fix
from shipmill.ops.host_checks import prune_check as prune_check
from shipmill.ops.host_checks import row_fix as row_fix
from shipmill.ops.host_checks import saved_edits as saved_edits
from shipmill.ops.host_checks import sessions_check as sessions_check
from shipmill.ops.host_checks import shipmill_check as shipmill_check
from shipmill.ops.status_facts import CLOSED_STATES as CLOSED_STATES
from shipmill.policy import requires, role_table
from shipmill.policy.agents import MAINTAINER, AgentsConfig, Filler, Mode, RolesConfig
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, EnvironmentName, Hold, Source, StageKind, StageLevel
from shipmill.policy.gate_job import CHECK_FAILURES as CHECK_FAILURES
from shipmill.policy.gate_job import Gate as Gate
from shipmill.policy.gate_job import Job as Job
from shipmill.policy.gate_job import JobFiles as JobFiles
from shipmill.policy.gate_job import first_line as first_line
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.roles import GATE_MAINTAINER, LoginReader, ResolvedRole, resolve
from shipmill.policy.table import CONFIG_PATH, raw
from shipmill.policy.triage_settings import TriageSettings
from shipmill.policy.upgrade_catalogue import pending
from shipmill.policy.upgrade_issue import Offer, offers
from shipmill.policy.workflows_major import Workflows, WorkflowsMajor
from shipmill.store import watch_host as watch_files
from shipmill.store.app_files import BotIds
from shipmill.store.cache import kept_facts, read_listing, recorded_waits
from shipmill.store.gate_job import DECISION as DECISION
from shipmill.store.gate_job import (
    gate_cli_of,
    gate_of,
    with_tick,
)
from shipmill.store.gate_job import parse_job as parse_job
from shipmill.store.gate_job import parse_waketime as parse_waketime
from shipmill.store.gate_records import HANDED, PRUNE, TICKS, gate_record, in_flight_of, load_prune
from shipmill.store.gates import app_login
from shipmill.store.kept_facts import load_kept, load_open
from shipmill.store.kept_report import load_goals, save_report
from shipmill.store.launches import RECORD, load_launches
from shipmill.store.live_sessions import running_of
from shipmill.store.precheck import load_titles
from shipmill.store.token_files import TokenFiles

NAME = "status"
HELP = "say whether the factory works or is stuck, with a line per thing worth knowing (specs 008, 009)"

type Runner = gh_call.Execute
"""A command's run, as gh_call runs it: a test's stand-in, else the real one"""

Row = WatchRow  # the watch's row (spec 166 Part 5 step 7): status reads it in this process, never a line
Pull = KeptPull  # the open pull request, under status's old name for it (S-170-9: one Pull per area)
Issue = TriageIssue  # the triage line, under status's old name for it (#3178)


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
# spec 070: an accepted opportunity's class of service that waits on the maintainer's choice
CLASS_ROWS = ("CLASS_CONFLICT", "FIXED_DATE_AT_RISK", "FIXED_DATE_NO_DATE")
# spec 074: the accepted opportunities the spec gate owes, and the requests triage handed to
# intake a day ago or more, each line its issues and the row's fix
INTAKE_LINES = (("spec due", "SPEC_DUE"), ("feedback due", "FEEDBACK_DUE"))
# #1680: watch_state.py's goal plans waiting on the maintainer's answer, `#N ...`, as fleet.py
# queue lists them: each a WAITS ON YOU reason naming its link, on the goal plan line
PLAN_OPEN = "PLAN_OPEN"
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
        "UPSTREAM_CHILD_UNREADABLE",  # an action: a report waits on an outside issue no login reads any more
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
    read: str | None = None  # #3843: how old the facts are, part by part, or why they were read live
    released: bool = True  # #3843: whether some read here covers the releases, so their silence means they are ok
    # #3235: the titles the open items' list gives, the open items no kept read has placed, and what the gate's
    # last walk recorded of each item
    titles: Mapping[int, str] = field(default_factory=dict)
    unplaced: Mapping[int, Kind] = field(default_factory=dict)
    walked: WalkSeen = field(default_factory=WalkSeen)
    # #3943: when each item waiting on a decision was asked, as the item cache keeps it; one it keeps no time of
    # is not in it
    asked: Mapping[int, dt.datetime] = field(default_factory=dict)
    here: bool = False  # #3943: whether a gate of the repo keeps its records on this host
    flight: InFlight | None = None  # #3943: the newest in-flight record the gate kept, with the last landed
    launched: tuple[Running, ...] = ()  # #3943: the gate's sessions found running now (`launched_now`)
    landed_titles: Mapping[int, str] = field(default_factory=dict)  # #3948: as landed.json keeps them
    # #3965: the parts of the facts no read here ever covered, as the `facts` line names them; empty on a live read
    unread: tuple[str, ...] = ()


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
    fields = "number,title,isDraft,mergeStateStatus,baseRefName,labels,headRefName,isCrossRepository"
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
                p.get("title"),
            )
        )
    return pulls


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


def config_at(root: Path, ref: str = checkout.ORIGIN_HEAD) -> Config:
    """The config committed at ref, origin/HEAD for status (#3237), as `autonomy` and `window` read it:
    a checkout behind origin reports origin's autonomy and fixes. A ref the checkout lacks is refused,
    naming the commands that set it; a config `policy.load` can't read is refused, naming the key"""
    text = checkout.text_at(root, ref)
    return Config(None, None) if text is None else Config(text, policy.load(text, f"{CONFIG_PATH} at {ref}"))


def read_upgrades(
    repo: str,
    config: Config,
    run: Runner | None = None,
    workflows: Workflows = dict,
    running: Callable[[], Version] = requires.running,
) -> tuple[Offer, ...]:
    """Spec 014: the config's pending upgrades, less the declined ones, each with its open
    shipmill-upgrade issue; GitHub is read only when one is pending. workflows are the repo's own, at the commit the
    config was read at"""
    tables = config.raw()
    if not tables:
        return ()
    major = WorkflowsMajor.of(running(), workflows)
    if not pending(tables) and (major is None or not major.pending):
        return ()
    cmd = ["gh", *labelled_command(UPGRADE), "-R", repo]
    return offers(tables, parse_labelled(gh_read(cmd, run, "gh issue list")), major)


def hold_of(rows: Sequence[Row]) -> Hold:
    """The open shipmill-hold issues, from watch_state.py's HOLD rows: the hold `shipmill
    autonomy` reads through gh, with no read of its own"""
    return Hold(tuple(r.subject for r in rows if r.state == "HOLD"))


def stage_levels(
    policy: AutonomyPolicy, environments: Sequence[EnvironmentName], rows: Sequence[Row]
) -> tuple[StageLevel, ...]:
    """Every stage as `shipmill autonomy --json` lists it, under the hold the rows show"""
    return policy.levels(hold_of(rows), environments)


def stage_text(level: StageLevel) -> str:
    """S-040-10: a stage and its effective level, marked when the hold lowers it"""
    held = " (held)" if level.source is Source.HOLD else ""
    return f"{level.stage} {level.effective}{held}"


def autonomy_value(levels: Sequence[StageLevel]) -> str:
    return " · ".join(stage_text(level) for level in levels)


def describe(git: Git, rev: str) -> Described:
    """After watch_state.py's fetch of the tags; `git describe --long` prints <tag>-<n>-g<sha>"""
    if not git.ok("describe", "--tags", "--match", "v[0-9]*", rev):
        return Described(None, int(git.run("rev-list", "--count", rev).strip()))
    tag, past, _ = git.run("describe", "--tags", "--long", "--match", "v[0-9]*", rev).strip().rsplit("-", 2)
    return Described(tag, int(past))


# -- the report ----------------------------------------------------------------------------


def numbers(found: Sequence[int]) -> str:
    return " ".join(f"#{n}" for n in found) or "none"


def _row_numbers(rows: Sequence[Row], state: str) -> list[int]:
    """The items the state's rows list (#3818: their named)"""
    return [n for r in rows if r.state == state for n in r.named]


def to_land(rows: Sequence[Row]) -> list[int]:
    """The pull requests the PRS_OPEN row lists (#3818: its named), newest first"""
    return sorted({n for r in rows if r.state == "PRS_OPEN" for n in r.named}, reverse=True)


@dataclass(frozen=True, slots=True)
class Parked:
    """The PRS_PARKED rows' pull requests, newest first: a person's, each with whom it waits on
    (#853), under land = "propose" the ones labelled shipmill-ready, to merge (S-061-11), and
    the ones that depend on an open item, each with those items (spec 041, S-160-23)"""

    people: list[tuple[int, str]]
    merge: list[int]
    waits: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)


def parked(rows: Sequence[Row]) -> Parked:
    """The PRS_PARKED rows' pull requests (#3818: their people, to_merge and waits): each person's with
    whom it waits on as @login, the ones to merge, and the ones that wait on open items"""
    people = [(n, " ".join(who)) for r in rows if r.state == PRS_PARKED for n, who in r.people]
    merge = {n for r in rows if r.state == PRS_PARKED for n in r.to_merge}
    waits = [wait for r in rows if r.state == PRS_PARKED for wait in r.waits]
    return Parked(sorted(people, reverse=True), sorted(merge, reverse=True), sorted(waits, reverse=True))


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
        if r.state == PLAN_OPEN:  # #3818: the plans it lists, its named
            found += [(n, row_fix(facts.repo, r)) for n in r.named if n not in asked]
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
    TO_MERGE (S-061-11). One it lists in PRS_OPEN with the label is one the merge gate reads
    UNREVIEWED, so a session's to review, not yours to merge (#2857). None under observe, act, or
    without [agents]"""
    if facts.gate.agents is None or land_stage(facts).effective is not Autonomy.PROPOSE:
        return []
    return sorted(parked(facts.rows).merge, reverse=True)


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
    listed, each = f"pull request {numbers(found)}", tuple(found)
    if facts.gate.agents is None and fix is not None:
        said = f"{listed} wait to land: no gate lands pull requests (no [agents] in the config)"
        return [Reason(said, fix, items=each)], []
    if fix is not None:
        said = f"{listed} wait to land: [autonomy] land is observe, so no session lands them"
        return [Reason(said, fix, items=each)], []
    rest = [n for n in found if n not in merge]
    asks = f"pull request {numbers(merge)} labelled {READY_LABEL} wait on you to merge"
    yours = [Reason(asks, MERGE_FIX, items=tuple(merge))]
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


def row_items(repo: str, r: Row) -> tuple[int, ...]:
    """#3948: the repo's own items a row is about: the one its subject names, then those it lists (#3818), never a
    number read out of its detail"""
    found = list(r.named)
    try:
        subject = ItemRef.parse(r.subject, repo)
    except ShipmillError:  # a workflow, a tag, an environment: no item
        return tuple(dict.fromkeys(found))
    if subject.repo.casefold() == repo.casefold():
        found.insert(0, subject.number)
    return tuple(dict.fromkeys(found))


def verdict(facts: Facts) -> tuple[Verdict, list[Reason], list[str]]:
    """The worst verdict that applies with every reason for it, worst first, each with its
    fix (S-011-12); for WORKING or IDLE, what is going on instead"""
    rows, repo = facts.rows, facts.repo
    checks = host_checks(facts)  # S-044-3: the host's reasons, read through the factory checks
    # #3235: a stuck row an agent's session is started on is the agent's, any other the maintainer's
    stuck = [
        Reason(said(r), row_fix(repo, r), Holder.AGENT if r.agent else Holder.MAINTAINER, row_items(repo, r))
        for r in rows
        if r.state in STUCK_ROWS
    ]
    stuck += [r for c in checks for r in c.stuck]
    wait = waiting(facts)
    yours = []
    if wait.issues:
        yours.append(
            Reason(f"issue {numbers(wait.issues)} waits on your decision", DECISION_FIX, items=tuple(wait.issues))
        )
    if wait.pulls:
        asks = f"pull request {numbers(wait.pulls)} waits on your decision"
        yours.append(Reason(asks, DECISION_FIX, items=tuple(wait.pulls)))
    plans = open_plans(facts)
    yours += [Reason(f"goal plan {item(repo, n, False)} waits on your answer", f, items=(n,)) for n, f in plans]
    yours += [r for c in checks if c.check in GATE_CHECKS for r in c.yours]
    yours += [Reason(said(r), row_fix(repo, r), items=row_items(repo, r)) for r in rows if r.state in YOURS_ROWS]
    yours += [r for c in checks if c.check not in GATE_CHECKS for r in c.yours]
    land_yours, land_working = landing_reasons(facts)
    yours += land_yours
    working = [said(r) for r in rows if r.agent and r.state not in STUCK_ROWS]
    working += land_working
    working += [f"session {r.subject}: {r.detail}" for r in gate_sessions(rows)]  # #3818: by its holder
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
    if facts.unread:  # #3965: a part no read here covered may hold work, so the idle claims only what was read
        return Verdict.IDLE, [], [f"nothing to do in what was read; {facts.command} status --fresh reads the rest"]
    return Verdict.IDLE, [], ["nothing to do"]


def _group(label_: str, values: Sequence[str]) -> list[str]:
    """One value per line, the label on the first; nothing when there are none (S-009-23)"""
    return [line_of(label_ if i == 0 else "", v) for i, v in enumerate(values)]


def _fixed(label_: str, values: Sequence[tuple[str, str | None]]) -> list[str]:
    """A group whose values may carry a fix: each fix on an indented `fix:` line aligned with
    the values, after the last of the run of values sharing it, and not when the line before
    already says it (S-011-12)"""
    lines = []
    for i, (value, fix) in enumerate(values):
        lines.append(line_of(label_ if i == 0 else "", value))
        shared = i + 1 < len(values) and values[i + 1][1] == fix
        if fix is not None and not shared and fix not in lines[-1]:
            lines.append(line_of("", f"fix: {fix}"))
    return lines


def reason_fix(repo: str, r: Row) -> str | None:
    """The fix a summary line shows for a row it places: a row that is a reason always has
    one; any other only shows its own, under `other`"""
    return row_fix(repo, r) if r.state in STUCK_ROWS or r.state in YOURS_ROWS else None


def repo_lines(facts: Facts) -> list[str]:
    """S-009-17: the default branch against GitHub's, its version, and the release's state,
    then the fix of each release problem that is a reason"""
    fixes = [f for r in facts.rows if r.state in RELEASE_PROBLEMS if (f := reason_fix(facts.repo, r)) is not None]
    return with_fixes(repo_line(facts), fixes)


class ReleaseState(StrEnum):
    """#3235: how the releases stand, as the repo line says it"""

    OK = "ok"
    PROBLEM = "problem"  # a release row is a fault, each in the release's problems
    NO_WORKFLOW = "no_workflow"  # no release workflow or policy, so no release to call ok; no verdict reason
    UNREAD = "unread"  # no kept read covers the releases yet, so their silence says nothing


@dataclass(frozen=True, slots=True)
class ReleaseProblem:
    """A release row that is a fault: its state, and the failed run or what it is about"""

    state: str
    on: str


@dataclass(frozen=True, slots=True)
class Release:
    """#3235: the repo line's release as fields: the newest version tag origin's branch descends from, None before
    the first, the commits since it (all of them before the first), how the releases stand, and each fault"""

    version: str | None
    commits_since: int
    state: ReleaseState
    problems: tuple[ReleaseProblem, ...] = ()


def release_of(facts: Facts) -> Release:
    # #3818: a BOT_FAILED row's failed run
    problems = tuple(ReleaseProblem(r.state, r.run or r.subject) for r in facts.rows if r.state in RELEASE_PROBLEMS)
    if problems:
        state = ReleaseState.PROBLEM
    elif any(r.state == "BOT_NONE" for r in facts.rows):
        state = ReleaseState.NO_WORKFLOW
    else:
        state = ReleaseState.OK if facts.released else ReleaseState.UNREAD
    return Release(facts.version.tag, facts.version.past, state, problems)


def repo_line(facts: Facts) -> str:
    state = checkout_state(facts.main, facts.checkout)
    found = release_of(facts)
    problems = ["no release workflow"] if any(r.state == "BOT_NONE" for r in facts.rows) else []
    problems += [f"{p.state} {p.on}" for p in found.problems]
    at = f" {facts.version.text()}" if facts.version.tag is not None else f", {facts.version.text()}"
    silent = "release not read yet" if found.state is ReleaseState.UNREAD else "release ok"
    return line_of("repo", f"{state}{at}, {'; '.join(problems) or silent}")


def _subject_item(repo: str, r: Row) -> str:
    """A row whose subject is an issue, "#N", as its link"""
    found = re.fullmatch(r"#(\d+)", r.subject)
    return item(repo, int(found.group(1)), False) if found else f"{r.subject} {r.detail}"


def _promotion(repo: str, r: Row) -> str:
    """The environment, and the proposal issue's link when operate opened one (#3818: its named)"""
    return f"{r.subject} {item(repo, r.named[0], False)}" if r.named else f"{r.subject}: {r.detail}"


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


def asked_value(facts: Facts, number: int, pull: bool) -> str:
    """S-009-18: an item waiting on a decision, its own link, and #3943: how long its question has waited, when the
    item cache keeps its time. Never its title or its question (S-011-18, D-16)"""
    shown = item(facts.repo, number, pull)
    at = facts.asked.get(number)
    return shown if at is None else f"{shown}, asked {ago(facts.now - at)} ago"


def item_lines(facts: Facts) -> list[str]:
    """The lines shown only when they hold something, between repo and open issues"""
    repo, rows = facts.repo, facts.rows
    pulls = {p.number for p in facts.pulls}

    def of(*states: str) -> list[Row]:
        return [r for r in rows if r.state in states]

    def fixed(r: Row) -> str | None:
        return reason_fix(repo, r)

    wait = waiting(facts)
    decide = [
        *(asked_value(facts, n, False) for n in wait.issues),
        *(asked_value(facts, n, True) for n in wait.pulls),
    ]
    lines = _fixed("needs decision", [(v, DECISION_FIX) for v in decide])
    room = questions_room(facts)  # S-120-9: only with [agents] questions
    lines += [] if room is None else [line_of("questions", room.text())]
    lines += _fixed("goal plan", [(item(repo, n, False), f) for n, f in open_plans(facts)])  # #1680
    lines += _fixed("hold", [(_subject_item(repo, r), fixed(r)) for r in of("HOLD")])
    lines += _fixed("incident", [(_subject_item(repo, r), fixed(r)) for r in of("INCIDENT_OPEN")])
    lines += _fixed("postmortem", [(_subject_item(repo, r), fixed(r)) for r in of("POSTMORTEM_DUE")])
    lines += _fixed("promotion", [(_promotion(repo, r), fixed(r)) for r in of("PROMOTION_DUE")])
    lines += _fixed("operate", [(f"{r.subject} {r.detail}", fixed(r)) for r in of("OPERATE_FAILED", "UNHEALTHY")])
    untrusted = [(r, n) for r in of("UNTRUSTED") for n in r.named]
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
    lines += _fixed("plugin", [(r.finding, fixed(r)) for r in of("PLUGIN_SHADOWING")])  # #3818: its finding
    lines += _fixed("upgrade", [upgrade_value(facts, o) for o in facts.upgrades])
    # spec 053: an approved spec nobody split, an ISSUES row of its own that triage_state.py doesn't read
    # (#3818: its spec)
    lines += _fixed("to split", [(f"{r.spec} {r.subject}", r.fix) for r in of("ISSUES") if r.spec])
    for name, state in INTAKE_LINES:  # spec 074: each issue's link, never its text (D-16); #3818: its named
        listed = [(r, n) for r in of(state) for n in r.named]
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
    shown = ", ".join(f"{r.subject} {r.run}" for r in runs)  # each run's link (#1014; #3818: its run)
    lines += _group("runs", [f"{len(runs)}: {shown}"] if runs else [])
    other = [(f"{r.state} {r.subject} {r.detail}", r.fix) for r in rows if r.state not in PLACED]
    lines += _fixed("other", other)
    return lines


NOT_RECORDED = "not recorded here: no gate of this repo runs on this host"
RUNNING_ACTIONS = frozenset({Action.RUNNING.value, Action.STALLED.value})  # a tick whose session still runs
NAMED_PULLS = 5  # the open pull requests the `now` line names before it counts the rest


def running_values(facts: Facts) -> list[str]:
    """#3943: the sessions the gate's last tick says run, each with its item and how long, aged from the tick to
    now: its live sessions above max_sessions 1 (S-116-16), else a RUNNING or STALLED tick's session. A tick that
    names none, as the one that launched a session does, leaves it to those found running now"""
    tick = facts.gate.tick
    found: Sequence[Running] = ()
    since = 0
    if tick is not None:
        since = minutes_between(tick.at, facts.now)
        if tick.live is not None:
            found = [s.running for s in tick.live.sessions]
        elif tick.action in RUNNING_ACTIONS and tick.running is not None:
            found = [tick.running]
    if not found:
        found, since = facts.launched, 0  # their minutes are as of now
    shown = []
    for running in found:
        took = "" if running.minutes is None else f", {running.minutes + since} min"
        shown.append(f"session {running.session[:8]} on {running.item or 'an item not recorded'}{took}")
    return shown


def open_pulls_value(facts: Facts) -> str:
    """#3943: the open pull requests, newest first, the first NAMED_PULLS named and the rest counted"""
    found = sorted((p.number for p in facts.pulls), reverse=True)
    if not found:
        return "no open pull request"
    more = f" and {len(found) - NAMED_PULLS} more" if len(found) > NAMED_PULLS else ""
    word = "pull request" if len(found) == 1 else "pull requests"
    return f"open {word} {numbers(found[:NAMED_PULLS])}{more}"


STALE_SHOWN = "stale: "  # how the factory's gate check shows a job past its stale bound (S-009-20)


def gate_stale(facts: Facts) -> bool:
    """#3943: whether the factory's gate check finds the gate's launchd job stale, by its own bound (S-009-20),
    so its last tick says nothing of now; never off a Mac or without a loaded job, which has no bound"""
    job = facts.gate.job
    if not facts.gate.launchd or job is None or not job.loaded:
        return False
    problems = job_problems(facts.gate, job, facts.repo, facts.now)
    return any(p.stalled and p.shown.startswith(STALE_SHOWN) for p in problems)


def now_value(facts: Facts) -> str:
    """#3943: what runs now, from the gate's records: its sessions, or `nothing running`, the open pull requests,
    and how old the tick that says so is; a gate the factory calls stale has not ticked since, so no session is
    said to run; with no gate here, that nothing records it"""
    if not facts.here:
        return NOT_RECORDED
    tick = facts.gate.tick
    if tick is not None and gate_stale(facts):
        stopped = f"the gate has not ticked for {ago(facts.now - tick.at)}, so nothing is known to run"
        return f"{stopped}; {open_pulls_value(facts)}"
    found = [*(running_values(facts) or ["nothing running"]), open_pulls_value(facts)]
    if tick is not None:
        found.append(f"as of {ago(facts.now - tick.at)} ago")
    return "; ".join(found)


def last_value(facts: Facts) -> str:
    """#3943: the last landed pull request and how long ago, as the gate's change check last recorded it (spec
    048); with no gate here, that nothing records it"""
    if not facts.here:
        return NOT_RECORDED
    if facts.flight is None:
        return "no landed pull request recorded yet"
    landed = facts.flight.landed
    if landed is None:
        return f"no landed pull request in the last {LANDED} commits"
    return f"{item(facts.repo, landed.number, True)} landed {ago(facts.now - landed.at)} ago"


@dataclass(frozen=True, slots=True)
class LastLanded:
    """#3948: the last landed pull request, as the `last` line gives it, and its title, None when the gate kept none
    of it"""

    number: int
    at: dt.datetime
    title: str | None


def landed_of(facts: Facts) -> LastLanded | None:
    landed = None if facts.flight is None else facts.flight.landed
    if landed is None:
        return None
    return LastLanded(landed.number, landed.at, facts.landed_titles.get(landed.number))


def work_lines(facts: Facts) -> list[str]:
    """#3943: what runs now and what landed last, after the work lines"""
    return [line_of("now", now_value(facts)), line_of("last", last_value(facts))]


def facts_lines(facts: Facts) -> list[str]:
    """#3843's `facts` line, #3943: at the end, after the lines it qualifies"""
    return [] if facts.read is None else [line_of("facts", facts.read)]


def count_line(label_: str, count: int, link: str) -> str:
    """S-009-19: the count and the list's link, or none"""
    return line_of(label_, f"{count} {link}" if count else "none")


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
    """S-040-10: every stage's effective level, always shown; #3943: after the work lines"""
    levels = stage_levels(facts.autonomy, facts.environments, facts.rows)
    return with_fixes(line_of("autonomy", autonomy_value(levels)), [])


def agents_lines(facts: Facts) -> list[str]:
    """S-009-21, S-009-25: with [agents], the gate's mode and whether it lands pull requests"""
    agents = facts.gate.agents
    if agents is None:
        return []
    mode = str(agents.mode) if facts.gate.mode_set else f"{Mode.INTERACTIVE} (not set)"
    land = landing_fix(facts)
    landing = line_of("landing", landing_value(land_stage(facts)))
    return [line_of("mode", mode), *with_fixes(landing, [] if land is None else [land])]


# -- the factory's checks (spec 044) -------------------------------------------------------

GATE_CHECKS = ("gate", "sessions", "github app")  # their waits-on-you reasons come before the rows'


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
    return with_fixes(line_of("factory", factory_value(checks, facts.command)), fixes)


def saved_edits_lines(facts: Facts) -> list[str]:
    """D-251: after the factory line, each copy of tracked changes the gate set aside, until it is deleted; its
    path alone, never what it holds"""
    return [line_of(d.label, d.value) for d in saved_edits(facts.gate)]


def agent_as_person_lines(facts: Facts) -> list[str]:
    """S-012-7: a WARN row when agent-marked items went out under a person's login, its fix on
    an indented `fix:` line (S-011-12); a warning beside the verdict, not a reason for it"""
    found = facts.agent_as_person
    if found is None or not found.urls:
        return []
    return with_fixes(line_of("WARN", f"{AGENT_AS_PERSON}: {found.summary()}"), [found.fix(facts.command)])


def refused_lines(facts: Facts) -> list[str]:
    """S-052-9: a FAIL row for each refused key the config sets, its catalogue entry's fix on
    an indented `fix:` line (S-011-12); beside the verdict, as the key stops only its feature"""
    return [line for r in facts.refused for line in with_fixes(line_of("FAIL", f"refused: {r.what}"), [r.fix])]


# -- the items as fields (#3235) -------------------------------------------------------------

# the rows that name the one open issue they are about, by its subject, `#N`
ISSUE_ROWS = ("HOLD", "INCIDENT_OPEN", "UPGRADE_PENDING", "DIRECTION_PENDING")
# the rows that name a pull request beside PRS_OPEN and PRS_PARKED, and who holds one there
PULL_ROWS: Mapping[str, tuple[Holder, str]] = {
    "UNTRUSTED": (WAITING["UNTRUSTED"], "opened by an author the gate doesn't trust"),
    "VETOED": (Holder.AGENT, "a veto to take up"),
    "LAND_DUE": (Holder.AGENT, "the land window is open for it"),
    "LAND_QUEUED": (WAITING["LAND_QUEUED"], "waits for the land window"),
    "AGENT_DRAFT": (Holder.AGENT, "the App's draft, to mark ready and land"),
}
DRAFT_HELD = "AGENT_DRAFT_HELD"


def row_names(r: Row, number: int) -> bool:
    return number in r.named or r.subject == f"#{number}"


def merge_said(p: Pull) -> str:
    """What GitHub says keeps a pull request from merging (S-011-17)"""
    return {MergeState.BEHIND: f", behind {p.base}", MergeState.DIRTY: f", conflicts with {p.base}"}.get(p.merge, "")


def pull_named(facts: Facts, p: Pull) -> NamedItem:
    """An open pull request by the watch row that names it, as the gate's walk lists it (S-141-4)"""
    left = parked(facts.rows)
    people, waits = dict(left.people), dict(left.waits)

    def named(state: str | None, holder: Holder, why: str, on: tuple[ItemRef, ...] = ()) -> NamedItem:
        return NamedItem(p.number, Kind.PULL, p.title, state, holder, f"{state}: {why}" if state else why, on)

    if p.number in waiting(facts).pulls:
        return named("NEEDS_DECISION", WAITING["NEEDS_DECISION"], "waits on your decision")
    if p.number in left.merge:
        row = "PRS_PARKED TO_MERGE"
        return named(row, WAITING[row], f"labelled {READY_LABEL}, waits on you to merge")
    if p.number in people:
        row, who = "PRS_PARKED WITH_PERSON", people[p.number]
        mine = {str(f).removeprefix("@").casefold() for f in facts.maintainer}
        yours = p.maintainer and any(w.removeprefix("@").casefold() in mine for w in who.split())
        return named(row, Holder.MAINTAINER if yours else WAITING[row], f"waits on {who}")  # D-153
    if p.number in waits:
        row, on = "PRS_PARKED WAITS_ON", tuple(ItemRef.parse(ref) for ref in waits[p.number])
        elsewhere = any(ref.repo.casefold() != facts.repo.casefold() for ref in on)
        return named(row, Holder.ELSEWHERE if elsewhere else WAITING[row], f"waits on {', '.join(map(str, on))}", on)
    for r in facts.rows:
        if r.state in PULL_ROWS and row_names(r, p.number):
            return named(r.state, *PULL_ROWS[r.state])
    if p.number in to_land(facts.rows):
        fix = landing_fix(facts)
        if fix is None:
            return named("PRS_OPEN", Holder.AGENT, f"to land{merge_said(p)}")
        return named("PRS_OPEN", Holder.MAINTAINER, f"waits to land, no session lands it{merge_said(p)}")
    # last: the walk never reads this row again, so a kept one may be older than a row above
    if any(r.state == DRAFT_HELD and row_names(r, p.number) for r in facts.rows):
        return named(DRAFT_HELD, WAITING[DRAFT_HELD], "the App's draft, held by what it waits on")
    if p.draft:
        return named("DRAFT", WAITING["DRAFT"], f"a draft {IN_NO_ROW}")
    return named(None, Holder.NOBODY, IN_NO_ROW)


def issues_named(facts: Facts, plans: Sequence[int]) -> list[NamedItem]:
    """The open issues a watch row is about: a hold, an incident, an upgrade, the direction's question and a goal
    plan"""
    found = [
        NamedItem(n, Kind.ISSUE, facts.titles.get(n), PLAN_OPEN, Holder.MAINTAINER, f"{PLAN_OPEN}: {plan_waits(None)}")
        for n in plans
    ]
    for r in facts.rows:
        if r.state in ISSUE_ROWS and r.subject.removeprefix("#").isdecimal():
            n = int(r.subject.removeprefix("#"))
            holder = Holder.AGENT if r.agent else Holder.MAINTAINER
            found.append(NamedItem(n, Kind.ISSUE, facts.titles.get(n), r.state, holder, said(r)))
    return found


def items_of(facts: Facts) -> tuple[StatusItem, ...]:
    """#3235: every open issue and pull request, and each closed issue triage still has to look at, with its
    state, who holds it and why"""
    plans = [n for n, _ in open_plans(facts)]
    named = [*(pull_named(facts, p) for p in facts.pulls), *issues_named(facts, plans)]
    unplaced = {n: (kind, facts.titles.get(n)) for n, kind in facts.unplaced.items()}
    found = placed_items(facts.repo, facts.issues, named, CLOSED_STATES, unplaced, facts.walked, facts.now)
    parents = parents_of(facts)
    return tuple(
        dataclasses.replace(i, asked_at=facts.asked.get(i.number), parent=parents.get(i.number)) for i in found
    )


def parents_of(facts: Facts) -> dict[int, StatusParent]:
    """#3948: each issue's open parent, as the triage read gives it, titled when it is one of this repo's open items"""
    titles = {i.number: i.title for i in facts.issues if i.title is not None} | dict(facts.titles)
    found = {}
    for issue in facts.issues:
        if issue.parent is not None:
            up = issue.parent
            own = up.repo.casefold() == facts.repo.casefold()
            found[issue.number] = StatusParent(up.repo, up.number, titles.get(up.number) if own else None)
    return found


def report(facts: Facts) -> Report:
    found, reasons, working = verdict(facts)
    open_ = sum(1 for i in facts.issues if i.state not in CLOSED_STATES and not i.closed)
    lines = [  # #3943: the work first, then what runs and landed, the settings, the host, and the facts' age
        *repo_lines(facts),
        *item_lines(facts),
        count_line("open issues", open_, f"{github(facts.repo)}/issues"),
        count_line("pull requests", len(facts.pulls), f"{github(facts.repo)}/pulls"),
        *work_lines(facts),
        *autonomy_lines(facts),
        *agents_lines(facts),
        *factory_lines(facts),
        *saved_edits_lines(facts),
        *refused_lines(facts),
        *agent_as_person_lines(facts),
        *facts_lines(facts),
    ]
    return Report(found, reasons, working, lines)


# -- this host's gate records ---------------------------------------------------------------


def host_gate(
    repo: str, config: Config, host: Host, state: Path | None, check: Callable[[int, Path], Identity]
) -> Gate:
    """The gate as the picture reads it: [agents] of the config at origin/HEAD, the job on this
    host, the App check, the gate's own CLI against the latest release (S-031-17), its last prune
    (S-045-11), tick and sweep (S-048-13); each part that can't be read is its check's error"""
    gate = gate_of(
        repo,
        config.agents,
        config.mode_set,
        host.home,
        host.platform,
        host.run,
        check,
        host.uid,
        partial(inspect, uid=host.uid),
    )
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


def settle(top: Path, repo: str) -> person_reads.PersonReads:
    return person_reads.settled(top, repo, state_folder(top), os.environ, Path.home(), TokenFiles())


def app_checks(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
    """The App check the picture reads as (spec 005) and the App bot's login, each signed at the call
    (#694) and reading the gate's cached bot ids (#1034)"""
    from shipmill.domain.gate.app_tokens import BOT_IDS
    from shipmill.forge.app_api import UrllibApi
    from shipmill.forge.app_installation import app_check, app_login
    from shipmill.host.app_key import Openssl
    from shipmill.store.app_files import BotIds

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


def open_items(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    """The open items' list read (spec 123), with the waits the item cache records (D-242)"""
    return github_reads(top, lambda: None).listing(repo, recorded)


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
    listing: Callable[[str, Path, Mapping[int, RecordedWaits]], Listing] = open_items
    mounts: Callable[[], str] = mounts
    triage: Callable[[TriageAsked, Path, dt.datetime], Triage] = read_triage
    gate_cli: Callable[[str, Path | None, Path], GateCli | None] = gate_cli_of
    cli: Callable[[], str] = lambda: importlib.metadata.version("shipmill")
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    run: Runner = host_run
    gh: Runner | None = None  # what runs every gh call in the place of gh (#3141); None: gh itself
    git_env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Status(ops.Result):
    """The picture (spec 009, D-201): the verdict, STUCK, WAITS ON YOU, WORKING or IDLE, whether every
    part of the facts it stands on was read and the names of those never read (#3965), with its
    reasons and their fixes or what is going on instead, the summary's lines, whether a row needs
    action, which sets exit 1 (S-169-31, S-009-14), the watch's rows and this host's, every stage's
    level, this host's checks, what the reads had to say beside them, and the config's refused keys"""

    repo: str
    verdict: str
    complete: bool
    unread: tuple[str, ...]
    action: bool
    reasons: tuple[Reason, ...]
    working: tuple[str, ...]
    lines: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]
    autonomy: tuple[Mapping[str, object], ...]
    checks: tuple[Mapping[str, object], ...]
    notes: tuple[str, ...]
    # #3843: when each part of the facts was read, at null for a part this host has no record of; and how
    # old they are in words, null on a live read
    facts: tuple[Mapping[str, object], ...] = ()
    age: str | None = None
    refused: tuple[Mapping[str, str], ...] = ()  # S-052-11: the config's refused keys, as autonomy gives them
    saved_edits: tuple[str, ...] = ()  # D-251: the folders of tracked changes the gate set aside, until deleted
    # #3235: the items and the release line as fields, so no reader parses the lines
    items: tuple[StatusItem, ...] = ()
    release: Release | None = None
    landed: LastLanded | None = None  # #3948: None without a gate here, or a landing it recorded

    @property
    def heading(self) -> str:
        said = f"{self.repo} ({github(self.repo)}): {self.verdict}"
        return said if self.age is None else f"{said}, from {self.age}"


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
    """What one status run is asked: the repo, owner/name, else the checkout's GitHub origin,
    whether it gives the watch's rows alone, and whether it reads everything live (#3843)"""

    repo: str | None = None
    rows: bool = False
    fresh: bool = False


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


@dataclass(frozen=True, slots=True)
class Found:
    """What the picture is drawn from, read live or put together from what this host keeps (#3843): the
    watch's rows without this host's sections, triage's rows, the open pull requests, the items an agent
    wrote as a person, the `facts` line, each part's time, and the age the heading says, None on a live read"""

    rows: tuple[WatchRow, ...]
    issues: Sequence[TriageRow]
    pulls: Sequence[Pull]
    people: Flagged | None
    line: str
    parts: tuple[Mapping[str, object], ...]
    age: str | None = None
    unplaced: tuple[int, ...] = ()  # #3235: the open items no kept read has placed yet


NO_GATE = "read live: no gate of this repo keeps a record on this host"
NO_RECORD = "read live: this host's gate has kept no read of the issues yet"
FRESH = "read live, as --fresh asks"


def gate_here(gate: Gate, state: Path | None) -> bool:
    """Whether a gate of the repo runs on this host and keeps its record: its last tick's, and on a Mac its
    launchd job, one that can't be read included, since that is the gate check's error (S-044-4)"""
    if state is None or (gate.tick is None and gate.tick_error is None):
        return False
    return not gate.launchd or gate.job_error is not None or (gate.job is not None and gate.job.loaded)


def dead_sessions(repo: str, gate: Gate) -> tuple[WatchRow, ...]:
    """GATE_SESSIONS_DEAD (#500) as the full report reads it, from the gate's log as it is now"""
    log = None if gate.job is None else gate.job.files.log
    if log is None or not log.is_file():
        return ()
    text = log.read_text(encoding="utf-8", errors="replace")
    return tuple(watch_host.dead_rows(watch_host.gate_label(repo), text, str(log), os.getuid()))


RETRY_HOURS = 24  # [agents] retry_hours' default, for a repo without [agents]


def gate_waits(repo: str, gate: Gate, state: Path, host: Host, now: dt.datetime) -> tuple[WatchRow, ...]:
    """What this host's own files say the gate waits on, as the full report reads them: its idle hands
    (spec 061), the pauses of its credential and of the host (specs 089 and 095), and its hands in backoff or
    without GitHub. An ended hand not yet marked idle isn't here: that takes a GitHub read (#2085)"""
    plist = watch_files.gate_plist(repo, host.home)
    args = plist.get("ProgramArguments") if plist else None
    job = [str(a) for a in args] if isinstance(args, list) else []
    pauses = watch_files.pauses_folder(watch_files.gate_environ(plist, gh_call.environ()), host.home)
    key, named = watch_files.key_file(job), watch_files.token_named(job)
    token = watch_files.token_file(job, host.home) if key is None else key
    credential = watch_files.credential_name(token, named, key is not None)
    hands, last = watch_files.hands_of(state / HANDED), watch_files.launch_record(state / "gate.json")
    days, retry = (0, RETRY_HOURS) if gate.agents is None else (gate.agents.idle_days, gate.agents.retry_hours)
    paused: list[WatchRow] = []
    if credential is not None:
        found = watch_files.pause_record(pauses / f"{credential}.json")
        paused = watch_waits.paused_rows(credential, found, token, retry, now, key=key is not None)
    hosted = watch_files.host_pauses(pauses.parent.parent / watch_files.HOST_PAUSES)
    return (
        *watch_waits.idle_rows(hands, now, days, {}),
        *paused,
        *watch_waits.host_paused_rows(hosted),
        *(watch_waits.retry_rows(hands, last, now) if hands else []),
        *watch_waits.no_github_rows(hands, last, state),
    )


def checked_tag(git: Git, top: Path, walk: KeptWalk | None) -> str | None:
    """The newest version tag there was at the walk, the one it looked for on PyPI"""
    if walk is None:
        return None
    tags = version_tags(lambda argv, _: git.run(*argv[1:]), top)
    return next((tag.name for tag in tags if tag.created <= walk.at), None)


def with_open(kept: Kept, repo: str, top: Path, state: Path, gate: Gate, host: Host, notes: list[str]) -> Kept:
    """kept with the open items' list, read once from GitHub when the item cache keeps none (D-211), as after a
    write, which drops it, and kept there for the next reader. A read that fails is a note: the rest still answers"""
    if kept.open is not None:
        return kept
    began = host.now()
    try:
        recorded = recorded_waits(state, repo, gate.login)
        found = read_listing(state, repo, gate.login, lambda: host.listing(repo, top, recorded), host.now, host.mounts)
    except ShipmillError as exc:
        notes.append(f"the open items weren't listed, so one closed since may still show: {first_line(exc)}")
        return kept
    try:
        listed = load_open(state, repo, host.mounts)
    except ShipmillError as exc:  # the list was read all the same, and answers this run
        notes.append(f"the item cache can't be read, so each run lists the open items again: {first_line(exc)}")
        listed = None
    return dataclasses.replace(kept, open=listed or Open(began, found.listing, {}))


JOURNAL_TAIL = 256 * 1024  # #3943: the bytes at the end of ticks.jsonl read for the newest in-flight record


def kept_flight(gate: Gate, state: Path | None) -> InFlight | None:
    """#3943: the newest in-flight record the gate kept (spec 048), with the last landed pull request: tick.json's,
    else that of the newest ticks.jsonl line within its last JOURNAL_TAIL bytes that holds one, as `shipmill
    history` reads each tick; None without one. A line this release can't read is passed over: the journal is the
    gate's, and a cut first line is the tail's edge"""
    if gate.tick is not None and gate.tick.in_flight is not None:
        return gate.tick.in_flight
    path = None if state is None else state / TICKS
    if path is None or not path.is_file():
        return None
    with path.open("rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(size - JOURNAL_TAIL, 0))
        lines = handle.read().decode("utf-8", errors="replace").splitlines()
    for line in reversed(lines[1:] if size > JOURNAL_TAIL else lines):
        try:
            data = json.loads(line)
            found = in_flight_of(data.get("in_flight")) if isinstance(data, dict) else None
        except ValueError:  # json.JSONDecodeError is one, and so is a record of another form
            continue
        if found is not None:
            return found
    return None


SESSION_WORKS = frozenset({"busy", "working", "blocked"})  # a listed session's status or state until it is over


def launched_now(state: Path, rows: Sequence[Row], now: dt.datetime) -> tuple[Running, ...]:
    """#3943: the gate's sessions running now, for a tick that names none: gate.json's headless launches whose
    process runs (D-17), else its sessions `claude agents` lists as busy, working or blocked, each with the item
    and the minutes of the newest launch when that is its own"""
    launches = load_launches(state / RECORD)
    every = () if launches is None else (launches.newest, *launches.others)
    headless = tuple(running_of(launch, state, now) for launch in every if launch.runs(start_time))
    if headless:
        return headless
    ours = {launch.session: Running(launch.session, launch.item, launch.minutes(now), None) for launch in every}
    working = [r.subject for r in gate_sessions(rows) if SESSION_WORKS & set(r.doing.split("/"))]
    return tuple(ours.get(session, Running(session, None, None, None)) for session in working)


def known_bot(gate: Gate, agents: AgentsConfig | None, state: Path | None, home: Path) -> str | None:
    """#3943: the App bot's login a question is read by: the App check's, else `<slug>[bot]` from the slug the gate's
    bot-id cache keeps for [agents] app_id (#1034), as the App check reads that cache, with no GitHub call; None
    without an app_id or a slug kept for it, or with a cache that can't be read, which the App check reports"""
    if gate.login is not None:
        return gate.login
    app_id = None if agents is None else agents.app_id
    if app_id is None:
        return None
    try:
        kept = BotIds((state or home) / BOT_IDS, write=False).load().get(app_id)
    except ShipmillError:
        return None
    return None if kept is None else f"{kept[0]}[bot]"


@dataclass(frozen=True, slots=True)
class Ages:
    """#3943: what `asked_ages` found: each waiting item's question's time, and why the item cache couldn't be read"""

    asked: Mapping[int, dt.datetime]
    error: str | None = None


def asked_ages(state: Path | None, repo: str, numbers: Sequence[int], bot: str | None, host: Host) -> Ages:
    """#3943: when each item of numbers was asked its open question, from the item cache with no GitHub read (D-211);
    an item it keeps no facts or no time of is left out. A cache that can't be read is the answer's error"""
    if not numbers or state is None:
        return Ages({})
    kept = kept_facts(state, [ItemRef(repo, n) for n in numbers], host.mounts())
    found = {}
    for ref, facts in kept.facts.items():
        at = status_facts.asked_at(facts, bot)
        if at is not None:
            found[ref.number] = at
    return Ages(found, kept.error)


def from_kept(repo: str, kept: Kept, now: dt.datetime, loop: Sequence[WatchRow], tag: str | None) -> Found:
    """#3843: the picture's facts from what this host keeps. loop: the rows of the gate's own files, read now;
    tag: `checked_tag`"""
    shown = status_facts.together(repo, kept, tag)
    line, parts = shown.value(now, cli_command()), tuple(part.record() for part in shown.parts)
    age = shown.age(now)
    return Found((*shown.rows, *loop), shown.issues, shown.pulls, shown.people, line, parts, age, shown.unplaced)


def walked_here(repo: str, gate: Gate, state: Path) -> WalkSeen:
    """#3235: what the gate here recorded of its last walk, as `items show` reads it (`gate_record`), with the
    state of each issue and the row of each pull request that walk read it in"""
    record = gate_record(state, repo, True)  # refuses an item record it can't read
    records = [] if gate.tick is None or gate.tick.items is None else gate.tick.items.get(ITEMS)
    states: dict[int, str | None] = {}
    for r in records if isinstance(records, list) else []:
        read_in = r.get("row") if r.get("kind") == Kind.PULL else r.get("state")
        states[int(r["number"])] = read_in if isinstance(read_in, str) else None
    retry = RETRY_HOURS if gate.agents is None else gate.agents.retry_hours
    return WalkSeen(record, states, dt.timedelta(hours=retry))


def read(asked: Asked, root: Path, host: Host | None = None) -> Status | StatusRows:
    """The picture of the checkout at root's repo, or with `rows` the watch's rows alone, always read live.
    #3843: the picture's GitHub facts are what this host keeps (the last full read, the gate's walk, sweep and
    triage readings, the item cache), each with its age, unless `fresh` asks for the full live read or no gate
    here keeps a record; a live read is kept for the next run where a gate runs. The settings are read once, at
    origin/HEAD (#3237), and the roles from them as the gate's reads take them (S-036-5); every GitHub read is
    run as `host.settle` says (spec 112). Each part of this host's machinery is read on every run, and one that
    can't be read is its check's error, never the report's end (D-55)"""
    host = host or Host()
    top, git = top_of(root, host.git_env, NAME)
    repo = repo_of(top, git, asked.repo, NAME)
    config = config_at(top)
    login = host.login or RepoGh(top).login
    agents = config.agents
    resolved = resolve(RolesConfig() if agents is None else agents.roles, login, host.maintainer)
    reads = host.settle(top, repo)
    if reads.line is not None:  # S-112-20: they fell back to the host, one line on stderr, as `goals report` says it
        print(reads.line, file=sys.stderr)
    notes: list[str] = []
    now = host.now()
    state = state_folder(top)
    check, login_of = host.apps(repo, state, host.home)
    flags = tuple(r.value for r in resolved)

    def bot_of(gate: Gate | None) -> str | None:
        """#311: --rows, or a failed check, still count the App's questions"""
        known = None if gate is None else gate.login
        return bot_login(repo, agents, host, login_of, notes) if known is None else known

    def watched(bot: str | None, no_host: bool) -> Watched:
        asked_watch = WatchAsked(repo, bot_login=bot, role=flags, no_host=no_host)
        found = host.watch(asked_watch, top, now, config.watched(top))
        notes.extend(found.notes)
        return found

    def live(gate: Gate, why: str) -> Found:
        """Every GitHub read, as each run made them before #3843"""
        bot = bot_of(gate)
        rows = watched(bot, True).rows
        app_id = None if agents is None else agents.app_id  # S-012-7, S-012-8: only as an App
        people = None if app_id is None else read_agent_as_person(repo, gh_call.run, now, app_id)
        roles_table = role_table.parsed(list(flags)) if flags else None
        setup = TriageSettings.of(config.settings).setup(repo, bot, roles_table)
        issues = host.triage(TriageAsked(repo, setup, roles=flags), top, now).rows
        parts = ({"part": "everything", "at": now.isoformat()},)
        return Found(rows, issues, read_pulls(repo), people, why, parts)

    with gh_call.environment(reads.env), gh_call.executing(host.gh):
        if asked.rows:
            found_rows = watched(bot_of(None), False)
            return StatusRows(NAME, repo, found_rows.action, found_rows.rows, tuple(notes))
        gate = host_gate(repo, config, host, state, check)
        here = gate_here(gate, state)
        kept = Kept() if state is None or not here or asked.fresh else load_kept(state, repo, host.mounts)
        if state is not None and kept.answers:  # #3920: the goals' report the last full watch kept
            kept = dataclasses.replace(kept, goals=load_goals(state))
        if kept.answers and state is not None:
            kept = with_open(kept, repo, top, state, gate, host, notes)
            loop = dead_sessions(repo, gate)
            try:
                loop += gate_waits(repo, gate, state, host, now)
            except ShipmillError as exc:
                notes.append(f"what the gate waits on wasn't read: {first_line(exc)}")
            found = from_kept(repo, kept, now, loop, checked_tag(git, top, kept.walk))
        else:
            found = live(gate, FRESH if asked.fresh else NO_RECORD if here else NO_GATE)
            if here and state is not None:
                pulls, issues = tuple(found.pulls), tuple(found.issues)
                try:
                    save_report(state, KeptReport(now, found.rows, issues, pulls, found.people))
                except ShipmillError as exc:  # a cache (N-2): the read still answers
                    notes.append(f"this read isn't kept for the next run: {first_line(exc)}")
        walked = WalkSeen()
        if here and state is not None:
            try:
                walked = walked_here(repo, gate, state)
            except CHECK_FAILURES as exc:  # a record of another release's form: the items' states still answer
                notes.append(f"the gate's last walk wasn't read, so no item says what it did: {first_line(exc)}")
        titled: Mapping[int, str] = {}
        if here and state is not None:
            try:
                titled = load_titles(state)
            except (ShipmillError, OSError) as exc:
                notes.append(f"the landed titles weren't read, so the last landed has none: {first_line(exc)}")
        listed = {} if kept.open is None else kept.open.listing.items
        rows = found.rows + host_rows(repo, top, now, host)
        failed = {section: error for section, error in host_failures(rows)}
        gate = dataclasses.replace(gate, sessions_error=failed.get("sessions"), shipmill_error=failed.get("shipmill"))
        rows = tuple(r for r in rows if r.state != FAILED_SECTION)
        launched: tuple[Running, ...] = ()
        if here and state is not None:
            try:
                launched = launched_now(state, rows, now)
            except ShipmillError as exc:
                notes.append(f"the gate's launches weren't read, so a new session isn't named: {first_line(exc)}")
        flight = None
        if here:
            try:
                flight = kept_flight(gate, state)
            except CHECK_FAILURES as exc:  # D-55: a record that can't be read is said, never the report's end
                notes.append(f"the gate's journal wasn't read, so no landed pull request is named: {first_line(exc)}")
        settings = config.settings
        main = read_main(git, landing_branch(repo, settings))
        facts = Facts(
            repo=repo,
            rows=rows,
            issues=[issue_of(r) for r in found.issues],
            pulls=found.pulls,
            main=main,
            version=describe(git, main.remote),
            gate=gate,
            cli=host.cli(),
            now=now,
            checkout=top,
            command=cli_command(),
            agent_as_person=found.people,
            upgrades=read_upgrades(repo, config, workflows=partial(workflow_files.at_origin_head, root)),
            autonomy=AutonomyPolicy() if settings is None else settings.autonomy,
            environments=() if settings is None else tuple(EnvironmentName(name) for name in settings.environments),
            refused=() if settings is None else settings.refused,  # S-052-9, R-16: as policy.load refused them
            maintainer=maintainer_of(resolved),
            read=found.line,
            released=found.age is None or kept.report is not None,
            titles={n: i.title for n, i in listed.items()},
            unplaced={n: listed[n].kind for n in found.unplaced},
            walked=walked,
            here=here,
            flight=flight,
            launched=launched,
            landed_titles=titled,
            unread=tuple(str(part["part"]) for part in found.parts if part["at"] is None),
        )
    wait = waiting(facts)
    bot = known_bot(gate, agents, state, host.home)
    ages = asked_ages(state, repo, [*wait.issues, *wait.pulls], bot, host)
    if ages.error is not None:
        notes.append(f"the item cache can't be read, so no question says how long it has waited: {ages.error}")
    facts = dataclasses.replace(facts, asked=ages.asked)
    said = report(facts)
    levels = stage_levels(facts.autonomy, facts.environments, facts.rows)
    return Status(
        NAME,
        repo,
        said.verdict.text,
        not facts.unread,
        facts.unread,
        any(r.action for r in rows),
        tuple(said.reasons),
        tuple(said.working),
        tuple(said.lines),
        tuple(r.json() for r in rows),
        tuple(level.record() for level in levels),
        tuple(c.record() for c in host_checks(facts)),
        tuple(notes),
        found.parts,
        found.age,
        tuple(key.record() for key in facts.refused),
        tuple(str(path) for path in facts.gate.saved_edits),
        items_of(facts),
        release_of(facts),
        landed_of(facts),
    )


FAILED_SECTION = "HOST_SECTION_FAILED"  # a host section that failed to read, never printed: its check's error


def host_rows(repo: str, top: Path, now: dt.datetime, host: Host) -> tuple[WatchRow, ...]:
    """#745: this host's sections, each read on its own, as factory reads them, the repo's
    PLUGIN_SHADOWING alone (#764): one that fails to read is its check's error (S-044-4), carried as a
    FAILED_SECTION row the picture takes off"""
    found: list[WatchRow] = []
    for section in HOST_SECTIONS:
        try:
            found += host.watch(WatchAsked(repo, host=section), top, now, None).rows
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
    parser.add_argument(
        "--rows", action="store_true", help="print the watch's rows, this host's included, instead, read live"
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="read everything live from GitHub, which takes minutes on a large repo, and keep it for the next run"
        " (default: what this host's gate keeps, with its age)",
    )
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
    return read(Asked(args.slug, args.rows, args.fresh), args.repo, host)
