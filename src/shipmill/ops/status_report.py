"""#3967 (spec 009, S-009-37 and after): the facts `shipmill status` read, placed into its answer
(`domain.gate.status_report.Report`), with nothing read here.

Each open issue and pull request goes to exactly one group: `waits_on_you` only when the maintainer can take a step
on it now, `next` when an agent can, `waits_on_others` when it waits on something else, `folded` when its open pull
request stands for it, `unplaced` when no read says. Every state the watch can print has a place in PLACES, which
says what becomes of its row; a state no release knew yet is a notice, so no row is dropped (S-009-13)
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path

from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.gate_records import Action as TickAction
from shipmill.domain.gate.gate_records import InFlight, Running
from shipmill.domain.gate.hand_items import maintainers_merge
from shipmill.domain.gate.item_identity import hand_subject, item_key, subject_key, subjects, whole_number
from shipmill.domain.gate.kept_report import KeptPull
from shipmill.domain.gate.status_report import (
    CommitChecks,
    DefaultBranch,
    Gap,
    GapPart,
    Goal,
    GoalState,
    LastLanded,
    LiveRun,
    Machinery,
    NextWork,
    On,
    OpenWork,
    OthersWait,
    Problem,
    ProblemKind,
    PullHealth,
    Releases,
    Report,
    RunKind,
    StepAction,
    TakenBy,
    UnplacedItems,
    WaitsOnOthers,
    WaitsOnYou,
    Work,
    WorkKind,
    YourStep,
    freed,
    shortened,
)
from shipmill.domain.gate.taken_again import Again, AgainOn
from shipmill.domain.gate.triage_line import TriageIssue, waits_on
from shipmill.domain.gate.walk_order import LANDING
from shipmill.domain.gate.watch_plans import GoalReading, direction_due_goals, goal_readings, plan_tokens
from shipmill.domain.gate.watch_row import ISSUES, WatchRow
from shipmill.domain.grammar import (
    CHECK_WAITS_UNTIL,
    HELD_HEAD,
    HOME_REF,
    NAMED_NUMBER,
    OPEN_LISTED,
    PROJECT_WORK,
    REF,
    WINDOW_UNTIL,
)
from shipmill.domain.items import issue_origin, label_registry
from shipmill.domain.items import label as label_names
from shipmill.domain.items.agent_as_person import NAME as AGENT_AS_PERSON
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.goal_state import passed_since
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.item_rules import (
    GOAL_PROPOSAL_NOTE,
    LABELLED_BLOCKED,
    POOL_REVIEW_NOTE,
    POSTPONED_UNTRIAGED,
    SELF_FOUND_NOTE,
)
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listed
from shipmill.domain.items.step import Step as StepKind
from shipmill.domain.items.triage_states import states
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.reference import ItemRef
from shipmill.ops.host_checks import (
    Check,
    GateState,
    Reason,
    checkout_check,
    failed_check,
    gate_check,
    gate_sessions,
    github,
    github_app_check,
    guarded,
    headless_running,
    job_problems,
    prune_check,
    row_fix,
    saved_edits,
    sessions_check,
    shipmill_check,
)
from shipmill.ops.status_facts import (
    AGENT_DRAFT,
    AGENT_DRAFT_HELD,
    CLOSED_STATES,
    DRAFT,
    TO_MERGE,
    WAITS_ON,
    WITH_PERSON,
    PullPlace,
)
from shipmill.policy.agents import MAINTAINER, Filler
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, Hold, StageKind, StageLevel
from shipmill.policy.gate_job import Gate
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade_issue import Offer

Row = WatchRow
Pull = KeptPull
Issue = TriageIssue

READY_LABEL = label_registry.READY
# D-153: a person's pull request for the maintainer, as triage_state.py's item_roles reads its
# labels case-blind, human counting as role:maintainer (spec 036)
MAINTAINER_LABELS = frozenset({label_names.HUMAN, label_names.ROLE + MAINTAINER})
SPEC_UNSPLIT = "SPEC_UNSPLIT"  # spec 053: watch_state.py's ISSUES row for an approved spec nobody split


class Place(StrEnum):
    """What the answer does with a row of the watch"""

    PROBLEM = "problem"  # a machinery problem: STUCK
    YOURS = "yours"  # a step of the maintainer's, about no open item of this repo or about the ones it names
    ITEM = "item"  # says where the open items it names go
    NEXT = "next"  # work about no open item
    NOTICE = "notice"  # worth knowing, no verdict
    ELSEWHERE = "elsewhere"  # another part of the answer reads it, or a check of the machinery says it


# every state the watch prints: what becomes of its row, and what it says in plain words, None where the row is
# never shown. A test holds this against the watch's own source (#1824)
PLACES: Mapping[str, tuple[Place, str | None]] = {
    # the machinery stands still or delivers something broken
    "BOT_FAILED": (Place.PROBLEM, "the release run failed"),
    "BOT_STALLED": (Place.PROBLEM, "a due release was not cut"),
    "BOT_PLAN_FAILED": (Place.PROBLEM, "the release plan refuses the default branch, so nothing releases"),  # #276
    "WORK_BRANCH_STALE": (Place.PROBLEM, "a release left its work branch behind"),
    "NOT_PUBLISHED": (Place.PROBLEM, "a release is missing from its registry"),
    "OPERATE_FAILED": (Place.PROBLEM, "a deploy run failed"),
    "UNHEALTHY": (Place.PROBLEM, "an environment fails its health check"),
    "INCIDENT_OPEN": (Place.PROBLEM, "an incident is open"),
    # a step only the maintainer can take
    "NEEDS_DECISION": (Place.ITEM, None),
    "HOLD": (Place.ITEM, None),  # D-15: a hold is a person stopping the factory on purpose
    "PLAN_OPEN": (Place.ITEM, None),  # #1680: numbers only, never a plan's text (D-16)
    "PROMOTION_DUE": (Place.YOURS, "a promotion waits for approval"),
    "POSTMORTEM_DUE": (Place.YOURS, "a postmortem is due"),
    "UNTRUSTED": (Place.ITEM, None),
    "BRANCH_DELETE_OFF": (Place.YOURS, "merged branches stay on GitHub"),
    "PLUGIN_SHADOWING": (Place.YOURS, "project installs of the plugin hide the user's own"),  # S-039-6
    "MILESTONE_OVERTAKEN": (Place.YOURS, "a release overtook a milestone"),  # spec 022
    "MILESTONE_RELEASED": (Place.YOURS, "a milestone is released and still open"),  # spec 068
    "CHAIN_NO_GATE": (Place.YOURS, "a blocker is in a repository without a gate"),  # spec 017
    "CHAIN_CYCLE": (Place.YOURS, "items of several repositories wait on each other"),  # spec 041
    "CHAIN_UNREADABLE": (Place.YOURS, "what an item waits on can't be read"),
    "CLASS_CONFLICT": (Place.ITEM, None),  # spec 070
    "FIXED_DATE_AT_RISK": (Place.ITEM, None),
    "FIXED_DATE_NO_DATE": (Place.ITEM, None),
    "DIRECTION_MISSING": (Place.YOURS, "the product's direction is missing"),  # D-34
    "UPSTREAM_ASKED": (Place.YOURS, "an upstream report asks a question"),
    "UPSTREAM_CHILD_UNREADABLE": (Place.YOURS, "an upstream report waits on an issue nobody here can read"),  # D-243
    "UPSTREAM_UNTRUSTED": (Place.YOURS, "an outsider's upstream report waits for a review"),
    # an agent's work
    "UPGRADE_PENDING": (Place.ITEM, None),  # spec 014
    "DIRECTION_PENDING": (Place.ITEM, None),
    "VETOED": (Place.ITEM, None),  # spec 030: closed items too
    "SPEC_DUE": (Place.ITEM, None),  # spec 074
    "FEEDBACK_DUE": (Place.ITEM, None),
    "PLANS": (Place.ITEM, None),  # its goals are work about no item
    "BASE_RED": (Place.NEXT, "the default branch is red"),  # spec 079
    "UPSTREAM_DUE": (Place.NEXT, "upstream reports to route, answer or close"),
    "DIRECTION_DUE": (Place.NEXT, "a goal's direction proposal is due"),  # spec 110, by the weekly retro (D-165)
    "ISSUES": (Place.NEXT, None),  # its issues are triage's rows; an unsplit spec is work of its own (spec 053)
    # the open pull requests' own rows
    "PRS_OPEN": (Place.ITEM, None),
    "PRS_PARKED": (Place.ITEM, None),
    "LAND_DUE": (Place.ITEM, None),
    "LAND_QUEUED": (Place.ITEM, None),
    "AGENT_DRAFT": (Place.ITEM, None),
    "AGENT_DRAFT_HELD": (Place.ITEM, None),
    # worth knowing
    "MILESTONE_WAITING": (Place.NOTICE, "a milestone waits on its specs"),
    "MILESTONE_MISSING": (Place.NOTICE, "no open milestone is above the newest release"),  # spec 068, D-32
    "CHAIN_STALLED": (Place.NOTICE, "nothing has moved for a week on an item others wait on"),  # spec 086
    "DRIFT": (Place.NOTICE, "a delivery measure left its usual range"),  # spec 078
    "GATE_IDLE": (Place.NOTICE, "the gate stopped handing out an item"),  # spec 061
    "GATE_PAUSED": (Place.NOTICE, "the gate starts no session for now"),  # S-089-13
    "GATE_RETRY": (Place.NOTICE, "the gate waits before it tries an item again"),
    "GATE_NO_GITHUB": (Place.NOTICE, "a session never reached GitHub"),  # S-095-9
    "PYPI_WAIT": (Place.NOTICE, "PyPI was not read yet for a new release"),
    "DEPLOYMENTS_FORBIDDEN": (Place.NOTICE, "the environments can't be read"),
    "UPSTREAM_UNREADABLE": (Place.NOTICE, "the upstream reports can't be read"),
    "SKILL_SHADOWED": (Place.NOTICE, "a skill of your own hides the plugin's"),  # #236
    "HOST_UNKNOWN": (Place.NOTICE, "this host's sessions can't be read"),
    # read by the runs, the releases, the goals or a check, or silent on purpose
    "RUNS_ACTIVE": (Place.ELSEWHERE, None),
    "AGENT_SESSION": (Place.ELSEWHERE, None),
    "GOALS": (Place.ELSEWHERE, None),
    "BOT_OK": (Place.ELSEWHERE, None),
    "BOT_NONE": (Place.ELSEWHERE, None),
    "PUBLISHED": (Place.ELSEWHERE, None),
    "PUBLISHING": (Place.ELSEWHERE, None),
    "PREDATES_PUBLISH": (Place.ELSEWHERE, None),
    "NO_REGISTRY": (Place.ELSEWHERE, None),
    "ISSUES_OPEN": (Place.ELSEWHERE, None),  # triage's rows say each
    "ISSUES_IN_PROGRESS": (Place.ELSEWHERE, None),  # S-130-9: data for the gate's wip clause
    "LOOP": (Place.ELSEWHERE, None),
    "TRIAGE_MODE": (Place.ELSEWHERE, None),
    "SHIPMILL_VERSION": (Place.ELSEWHERE, None),
    "SHIPMILL_OUTDATED": (Place.ELSEWHERE, None),  # the shipmill check's, a notice
    "GATE_NO_APP": (Place.ELSEWHERE, None),  # the github app check's
    "GATE_SESSIONS_DEAD": (Place.ELSEWHERE, None),  # #500: the gate check's
    "GATE_CHECKOUT_MISSING": (Place.ELSEWHERE, None),  # #1155: the sessions check's
    "PLAN_FILED": (Place.ELSEWHERE, None),  # #1787: such a plan waits on its open items, not on the maintainer
    "PLAN_STATE": (Place.ELSEWHERE, None),  # #1824: the sweep's (S-149-8)
}
# #4016: what a problem's or a notice's row is about; a state no release knew yet is `other`
KINDS: Mapping[str, ProblemKind] = {
    **dict.fromkeys(
        ("BOT_FAILED", "BOT_STALLED", "BOT_PLAN_FAILED", "WORK_BRANCH_STALE", "NOT_PUBLISHED", "PYPI_WAIT"),
        ProblemKind.RELEASE,
    ),
    **dict.fromkeys(("OPERATE_FAILED", "UNHEALTHY"), ProblemKind.ENVIRONMENT),
    "INCIDENT_OPEN": ProblemKind.INCIDENT,
    "BASE_RED": ProblemKind.DEFAULT_BRANCH,
    **dict.fromkeys(("MILESTONE_WAITING", "MILESTONE_MISSING"), ProblemKind.MILESTONE),
    "CHAIN_STALLED": ProblemKind.STALLED_ITEM,
    "DRIFT": ProblemKind.DELIVERY_MEASURE,
    "GATE_IDLE": ProblemKind.SET_ASIDE_ITEM,
    "GATE_PAUSED": ProblemKind.GATE_PAUSED,
    "GATE_RETRY": ProblemKind.RETRIED_ITEM,
    "GATE_NO_GITHUB": ProblemKind.SESSION_WITHOUT_GITHUB,
    "SKILL_SHADOWED": ProblemKind.SHADOWED_SKILL,
    **dict.fromkeys(("DEPLOYMENTS_FORBIDDEN", "UPSTREAM_UNREADABLE", "HOST_UNKNOWN"), ProblemKind.FAILED_READ),
}
CHECK_KINDS: Mapping[str, ProblemKind] = {  # by the name of `shipmill factory`'s check
    "gate": ProblemKind.GATE,
    "sessions": ProblemKind.SESSIONS,
    "github app": ProblemKind.GITHUB_APP,
    "shipmill": ProblemKind.SHIPMILL_VERSION,
    "checkout": ProblemKind.CHECKOUT,
    "prune": ProblemKind.PRUNE,
}
RELEASE_PROBLEMS = ("BOT_FAILED", "BOT_STALLED", "BOT_PLAN_FAILED", "WORK_BRANCH_STALE", "NOT_PUBLISHED")
TITLED = frozenset({"INCIDENT_OPEN", "POSTMORTEM_DUE"})  # their detail starts with an issue's title (D-16)
CLASS_ROWS = ("CLASS_CONFLICT", "FIXED_DATE_AT_RISK", "FIXED_DATE_NO_DATE")
# the triage states of an issue whose check a session runs
VERIFIED = frozenset({"VERIFY_DUE", "VERIFY_CLOSED"})
LAST_TIER = 7
NO_GOAL_PLAN: Mapping[str, str] = {
    "PLAN_DUE": "{goal} has no plan of work",
    "GOAL_OVERDUE": "{goal} is past its date: review it",
}


@dataclass(frozen=True, slots=True)
class GoalSeen:
    """An open goal of the direction: its id, its outcome or what a measure holds, its horizon as written, and
    whether it is a measure, held for good (spec 105)"""

    id: str
    title: str
    by: str | None = None
    measure: bool = False


@dataclass(frozen=True, slots=True)
class Facts:
    """What `status` read, or this host keeps"""

    repo: str
    rows: Sequence[Row]
    issues: Sequence[Issue]
    pulls: Sequence[Pull]
    main: Main
    gate: Gate
    cli: str  # the installed CLI's version
    now: dt.datetime
    checkout: Path  # the checkout --repo names, which a git fix runs in (D-23)
    command: str  # how a fix names the CLI: cli_command()'s form
    agent_as_person: Flagged | None = None  # spec 012's check, read only with [agents] app_id
    upgrades: Sequence[Offer] = ()  # spec 014's pending upgrades, each with its open issue
    autonomy: AutonomyPolicy = field(default_factory=AutonomyPolicy)  # at origin/HEAD (#3237)
    refused: tuple[RefusedKey, ...] = ()  # spec 052, R-16: the keys the settings refused, from policy.load
    maintainer: tuple[Filler, ...] = ()  # S-094-4: whose assigned items are the maintainer's (#1641)
    released: bool = True  # #3843: whether some read here covers the releases, so their silence means they are ok
    releases_off: bool = False  # #3954: the config's mode = "off", by choice
    stable_releases: bool = True  # #4015: the config cuts releases on the stable lane
    items_read: bool = True  # #4015: some read here covers the open items, the pull requests included
    titles: Mapping[int, str] = field(default_factory=dict)  # the open items' list's
    outsiders: Mapping[int, bool] = field(default_factory=dict)  # #4016: whether an outsider opened each, as it says
    planned: frozenset[int] = frozenset()  # the open items labelled planned: opportunities already accepted
    labelled_asked: frozenset[int] = frozenset()  # #4032: the open items labelled needs-decision, as the list has them
    incidents: frozenset[int] = frozenset()  # #4033: the open items with the incident label, as the list has them
    unplaced: Mapping[int, Kind] = field(default_factory=dict)  # #3235: the open items no kept read has placed
    apart: Mapping[int, PullPlace] = field(default_factory=dict)  # #4040: pull requests placed by their cached facts
    here: bool = False  # #3943: whether a gate of the repo keeps its records on this host
    flight: InFlight | None = None  # #3943: the newest in-flight record the gate kept, with the last landed
    flight_at: dt.datetime | None = None  # #4028: when the gate wrote that record
    launched: tuple[Running, ...] = ()  # #3943: the gate's sessions found running now
    landed_titles: Mapping[int, str] = field(default_factory=dict)  # #3948: as landed.json keeps them
    goals: tuple[GoalSeen, ...] = ()
    goals_read: dt.datetime | None = None  # #3993: when the kept goals' report was read; None: a read of now
    serves: Mapping[int, tuple[str, ...]] | None = None  # the goals each open item serves, as cached; None: unread
    # #3943: since when each question waits, as kept; None: this run reads no dates, as its part prints no question
    asked: Mapping[int, dt.datetime] | None = field(default_factory=dict)
    requests: Mapping[int, Listed] = field(default_factory=dict)  # #3992: the open pull requests as the list has them
    base: BaseHead | None = None  # #3992: the default branch's head, as the same list read it; None: unread
    skipped: tuple[Gap, ...] = ()  # #3992: what this run left out on purpose
    unread: tuple[Gap, ...] = ()  # the parts no read here covers
    oldest: dt.datetime | None = None
    notes: tuple[str, ...] = ()  # what the reads had to say beside the facts


# -- the pull requests' rows ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Parked:
    """The PRS_PARKED rows' pull requests, newest first: a person's, each with whom it waits on
    (#853), under land = "propose" the ones labelled shipmill-ready, to merge (S-061-11), and
    the ones that depend on an open item, each with those items (spec 041, S-160-23)"""

    people: list[tuple[int, str]]
    merge: list[int]
    waits: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)


def parked(rows: Sequence[Row]) -> Parked:
    """The PRS_PARKED rows' pull requests, by their fields (#3818)"""
    people = [(n, " ".join(who)) for r in rows if r.state == "PRS_PARKED" for n, who in r.people]
    merge = {n for r in rows if r.state == "PRS_PARKED" for n in r.to_merge}
    waits = [wait for r in rows if r.state == "PRS_PARKED" for wait in r.waits]
    return Parked(sorted(people, reverse=True), sorted(merge, reverse=True), sorted(waits, reverse=True))


def class_step(row: Row) -> str:
    """What is wrong with an item's class of service, then what the maintainer does about it (spec 070)"""
    fix = row.fix or ""
    return ": ".join(part for part in (row.detail.removesuffix(fix).rstrip(":; "), fix) if part)


def named(rows: Sequence[Row], *found: str) -> frozenset[int]:
    """The items the states' rows are about: those each lists, and the one its subject names"""
    listed = {n for r in rows if r.state in found for n in r.named}
    subjects = {r.subject.removeprefix("#") for r in rows if r.state in found and r.subject.startswith("#")}
    return frozenset(listed | {int(s) for s in subjects if s.isdecimal()})


def land_stage(facts: Facts) -> StageLevel:
    """The land stage as `shipmill autonomy` lists it, under the hold the HOLD rows show (spec 040)"""
    hold = Hold(tuple(r.subject for r in facts.rows if r.state == "HOLD"))
    return next(level for level in facts.autonomy.levels(hold, ()) if level.stage == StageKind.LAND)


def landing_fix(facts: Facts) -> str | None:
    """S-011-13, S-040-11: how to land the pull requests when no session does, with no gate or land =
    "observe"; None when one does"""
    land = f"/shipmill:github-pr-triage {facts.repo}"
    if facts.gate.agents is None:
        return f"add [agents] to {CONFIG_PATH} for a gate to land them, or land it by hand: {land}"
    if land_stage(facts).effective is Autonomy.OBSERVE:
        return f'set land = "propose" or "act" in [autonomy], or land it by hand: {land}'
    return None


# -- where each open item goes --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Yours:
    """The maintainer's step now, and how to take it"""

    action: StepAction
    step: str


@dataclass(frozen=True, slots=True)
class Theirs:
    """What it waits on, and the item, login, date or paths, None when nothing here names it"""

    on: On
    waits_for: str | None = None


@dataclass(frozen=True, slots=True)
class Agents:
    """An agent's work, with the gate's tier that hands it, which orders it"""

    kind: WorkKind
    tier: int = 6


@dataclass(frozen=True, slots=True)
class Folded:
    """Its open pull request, one of into, is counted in its place"""

    into: tuple[int, ...]


class Unplaced:
    """No read has placed it yet, or the one that read it doesn't know who opened it (#4027)"""


NEXT_STABLE = "the next stable release"
REVIEW_OUTSIDER = "review what an outsider opened"
# #4033: no session takes an outsider's issue up though it carries the incident label, so a real incident isn't lost
REVIEW_INCIDENT = (
    "read what an outsider opened with the incident label: no session takes it up, and it may be a real incident"
)
MERGE_READ = "merge it once you have read it"
MERGE_INTO = "merge it into {base} once you have read it"  # #4035: a base that is not the default branch


type Where = Yours | Theirs | Agents | Folded | Unplaced


class Placing:
    """Where each open item of the facts goes"""

    def __init__(self, facts: Facts) -> None:
        self.facts = facts
        self.repo = facts.repo
        self.parked = parked(facts.rows)
        self.pulls = {p.number: p for p in facts.pulls}
        rows = facts.rows
        self.asked = named(rows, "NEEDS_DECISION")
        self.to_land = named(rows, "PRS_OPEN")
        self.untrusted = named(rows, "UNTRUSTED")
        self.fixes = {
            number: (row.state, class_step(row) if state in CLASS_ROWS else row_fix(self.repo, row))
            for state in ("DIRECTION_PENDING", "UPGRADE_PENDING", "INCIDENT_OPEN", *CLASS_ROWS, "PLAN_OPEN", "HOLD")
            for row in rows
            if row.state == state
            for number in named([row], state)
        }  # a later state of the list wins
        self.promoted = {n: row_fix(self.repo, r) for r in rows if r.state == "PROMOTION_DUE" for n in r.named}
        self.plans = {
            int(token[1:]): state for state, token in plan_tokens(rows) if token[1:].isdecimal() and token[0] == "#"
        }
        self.specs, self.feedback = named(rows, "SPEC_DUE"), named(rows, "FEEDBACK_DUE")
        self.vetoed = named(rows, "VETOED")
        self.offered = {offer.issue for offer in self.facts.upgrades}
        entries = [NAMED_NUMBER.findall(e) for r in rows if r.state == "PLAN_FILED" for e in r.detail.split("; ")]
        self.filed = {int(plan): [int(n) for n in items] for plan, *items in entries}  # #1724: a plan's kept items

    def url(self, number: int) -> str:
        return f"{github(self.repo)}/{'pull' if number in self.pulls else 'issues'}/{number}"

    def answer(self, number: int) -> Yours:
        return Yours(StepAction.ANSWER, "answer its question")

    def question(self, number: int) -> str:
        """#4016: the command that prints an item with the question asked on it, whose text no read keeps (S-158-1)"""
        kind = "pr" if number in self.pulls else "issue"
        return f"gh {kind} view {number} -R {self.repo} --json title,body,comments"

    def accept(self, number: int) -> Yours:
        """An opportunity's accept names the goal it serves (spec 106)"""
        return Yours(StepAction.ACCEPT, f"{self.facts.command} opportunity accept {number} G-<n> --by <login>")

    def rowed(self, number: int) -> Where | None:
        """Where a row of the watch puts an issue, None when none names it"""
        found = self.fixes.get(number)
        if found is not None and found[0] == "HOLD":
            return Yours(StepAction.LIFT_HOLD, found[1])
        if found is not None and found[0] == "PLAN_OPEN":
            return Yours(StepAction.ACCEPT, f"{self.facts.command} goal-plan answer {number} accept --by <login>")
        if number in self.promoted:
            return Yours(StepAction.APPROVE_PROMOTION, self.promoted[number])
        if found is not None and found[0] in CLASS_ROWS:
            return Yours(StepAction.DO, found[1])
        if found is not None:  # an incident, an upgrade or the direction's question, each a session's
            return Agents(WorkKind.TRIAGE, {"INCIDENT_OPEN": 1, "UPGRADE_PENDING": 5}.get(found[0], LAST_TIER))
        if number in self.plans or number in self.specs:
            return Agents(WorkKind.PLAN, LAST_TIER)
        return Agents(WorkKind.TRIAGE, LAST_TIER) if number in self.feedback else None

    def issue(self, issue: Issue) -> Where:
        """An open issue, by the first that holds: an outsider's, its question, a row that names it, its pull request"""
        number = issue.number
        if issue.state == "UNTRUSTED":  # #4027: who wrote it comes first, so no row's command is given for it
            return Yours(StepAction.DO, REVIEW_INCIDENT if number in self.facts.incidents else REVIEW_OUTSIDER)
        if issue.state == issue_origin.AUTHOR_UNKNOWN:
            return self.unknown(number)
        if issue.state == "NEEDS_DECISION":
            return self.answer(number)
        found = self.rowed(number)
        if found is not None and not (isinstance(found, Agents) and issue.holder is Holder.MAINTAINER):
            return found  # #4032: a row that hands to a session gives no work of an issue the maintainer holds
        linked = [ref for ref in waits_on(self.repo, issue) if ref.number in self.pulls and self.own(ref)]
        if linked and issue.state in ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"):
            return Folded(tuple(ref.number for ref in linked))
        if number in self.offered and not linked:  # no UPGRADE_PENDING row: it was put off (S-014-10)
            return Theirs(On.PERSON_TAKES_UP)
        return self.by_state(issue)

    def unknown(self, number: int) -> Where:
        """#4032: an issue whose author isn't known, by what doesn't turn on its author: its question, which its
        label stands for where the App's login isn't known (item_rules.question_open), then a hold; else unplaced"""
        if number in self.asked or number in self.facts.labelled_asked:
            return self.answer(number)
        found = self.fixes.get(number)
        if found is not None and found[0] == "HOLD":
            return Yours(StepAction.LIFT_HOLD, found[1])
        return Unplaced()

    def own(self, ref: ItemRef) -> bool:
        return ref.repo.casefold() == self.repo.casefold()

    def by_state(self, issue: Issue) -> Where:
        note = issue.note
        match issue.state:
            case issue_origin.PROPOSED:
                return Yours(StepAction.DO, note or "do what it proposes, or close it to decline it")
            case "UPSTREAM_UNOWNED":
                return Yours(StepAction.DO, "report it where it belongs, then link it")
            case "WITH_PERSON":
                if issue.holder is Holder.MAINTAINER:
                    return Yours(StepAction.DO, "do what it asks, then say so on it")
                return Theirs(On.PERSON, " ".join((*(f"@{p}" for p in issue.assignees), *issue.teams)) or None)
            case "UPSTREAM":
                return self.waiting(issue, On.UPSTREAM)
            case "IN_PROGRESS" | "AGENT_DRAFT_HELD":
                return self.waiting(issue, On.ITEM)
            case "POSTPONED":
                paths = note.removeprefix("waits on ")
                return self.postponed(note) if paths == note else Theirs(On.CHANGE, shortened(paths))
            case "TRIAGED":
                return self.triaged(issue)
            case "BLOCKED":
                return self.blocked(issue)
        state = states().get(issue.state)
        if state is None or state.holder is not Holder.AGENT:
            return Unplaced()
        if issue.state in VERIFIED:
            return Agents(WorkKind.VERIFY)
        kinds = {StepKind.BUILD: WorkKind.BUILD, StepKind.LAND: WorkKind.LAND}
        kind = WorkKind.TRIAGE if state.step is None else kinds.get(state.step, WorkKind.TRIAGE)
        return Agents(kind, LAST_TIER if state.tier is None else state.tier)

    def triaged(self, issue: Issue) -> Where:
        number, note = issue.number, issue.note
        if note.startswith(GOAL_PROPOSAL_NOTE):
            return Yours(StepAction.ACCEPT, "accept or decline the goal it proposes")
        if POOL_REVIEW_NOTE in note:
            return Yours(StepAction.DO, "take or decline each proposal it lists")
        if issue.kept is not None:  # #2266: the maintainer keeps it open until a condition they named
            return Theirs(On.CHANGE, shortened(issue.kept))
        # a goal's plan that waits on the accept is its PLAN_OPEN row's, and an opportunity labelled planned has it
        if issue.proposal and issue.verdict != "plan" and number not in self.facts.planned:
            return self.accept(number)
        if issue.grouped:
            return Theirs(On.ITEM, str(ItemRef(self.repo, issue.grouped[0])))
        if waits_on(self.repo, issue):
            return self.waiting(issue, On.ITEM)
        open_ = {*self.facts.titles, *(i.number for i in self.facts.issues)} - closed_of(self.facts)
        filed = [n for n in self.filed.get(number, ()) if n in open_]
        if filed:
            return Theirs(On.ITEM, str(ItemRef(self.repo, filed[0])))
        return Theirs(On.PERSON_TAKES_UP) if issue.parked is None else Theirs(On.TIME, issue.parked.isoformat())

    def postponed(self, note: str) -> Theirs:
        """#4015: what moves an issue postponed with no condition: the next stable release, which sends it back to
        triage (spec 061), or a person where the repository cuts none, or triage never judged it, since a release
        moves only what a verdict postponed"""
        none = any(r.state == "BOT_NONE" for r in self.facts.rows)
        if not self.facts.stable_releases or none or note.startswith(POSTPONED_UNTRIAGED):
            return Theirs(On.PERSON_TAKES_UP)
        return Theirs(On.TIME, NEXT_STABLE)

    def blocked(self, issue: Issue) -> Where:
        """What holds it: the maintainer's accept alone, its held project, a window's or a check's date, else the
        first item it waits on, else what its note says, such as a veto (#4015)"""
        note = issue.note
        if note == SELF_FOUND_NOTE:
            return Yours(StepAction.ACCEPT, f"{self.facts.command} decision note {issue.number} --by <login> --accept")
        held = HELD_HEAD.match(note.partition("; ")[0])
        if held is not None:
            return Theirs(On.PROJECT, str(ItemRef(self.repo, int(held[1]))))
        due = WINDOW_UNTIL.search(note) or CHECK_WAITS_UNTIL.search(note)
        if due is not None:
            return Theirs(On.TIME, due[1])
        head = PROJECT_WORK.match(note)
        if head is not None:
            return Theirs(On.ITEM, str(ItemRef(self.repo, int(head["head"]))))
        if waits_on(self.repo, issue):
            return self.waiting(issue, On.ITEM)
        named_ = note and note != LABELLED_BLOCKED
        return Theirs(On.CHANGE, shortened(note)) if named_ else Theirs(On.PERSON_TAKES_UP)

    def waiting(self, issue: Issue, on: On) -> Theirs:
        """The first open item it waits on, an own one before another repository's; on where it names none"""
        found = waits_on(self.repo, issue)
        listed = OPEN_LISTED.search(issue.note)
        own = [ref for ref in found if self.own(ref)]
        if own:
            return Theirs(On.ITEM, str(own[0]))
        if found:
            return Theirs(On.UPSTREAM, str(found[0]))
        return Theirs(on, None if listed is None else str(ItemRef(self.repo, int(listed["number"]))))

    def apart(self, p: Pull, place: PullPlace) -> Where:
        """#4040: an open pull request by the row its cached facts give, as `pull` places one a row names"""
        row = place.row
        if row == "NEEDS_DECISION":
            return self.answer(p.number)
        if row == "UNTRUSTED":
            return Yours(StepAction.DO, REVIEW_OUTSIDER)
        if row == TO_MERGE:
            return Yours(StepAction.MERGE, self.merged_into(p))
        if row == WITH_PERSON:
            who = " ".join(place.people)
            if maintainers_merge(p.maintainer, who, [str(f) for f in self.facts.maintainer]):  # D-153
                return Yours(StepAction.MERGE, MERGE_READ)
            return Theirs(On.PERSON, who or None)
        if row == WAITS_ON:
            own = [ref for ref in place.waits if self.own(ref)]
            if own:
                return Theirs(On.ITEM, str(own[0]))
            return Theirs(On.UPSTREAM, str(place.waits[0])) if place.waits else Theirs(On.ITEM)
        if row == AGENT_DRAFT_HELD:
            return Theirs(On.ITEM)
        if row == AGENT_DRAFT:
            return Agents(WorkKind.LAND, 3)
        if row == DRAFT:
            return Theirs(On.PERSON)
        fix = landing_fix(self.facts)  # to land, as a PRS_OPEN row's
        return Agents(WorkKind.LAND, 3) if fix is None else Yours(StepAction.MERGE, fix)

    def pull(self, p: Pull) -> Where:
        """An open pull request by the watch row that names it, as the gate's walk lists it (S-141-4), or by the row
        its cached facts give where they are newer and give another (#4040)"""
        number = p.number
        place = self.facts.apart.get(number)
        if place is not None:
            return self.apart(p, place)
        people, waits = dict(self.parked.people), dict(self.parked.waits)
        if number in self.asked:
            return self.answer(number)
        if number in self.parked.merge:
            return Yours(StepAction.MERGE, self.merged_into(p))
        if number in people:
            who = people[number]
            if maintainers_merge(p.maintainer, who, [str(f) for f in self.facts.maintainer]):  # D-153
                return Yours(StepAction.MERGE, MERGE_READ)
            return Theirs(On.PERSON, who or None)
        if number in waits:
            refs = [ItemRef.parse(ref) for ref in waits[number]]
            own = [ref for ref in refs if self.own(ref)]
            return Theirs(On.ITEM, str(own[0])) if own else Theirs(On.UPSTREAM, str(refs[0]))
        rows = self.facts.rows
        if number in self.untrusted:
            return Yours(StepAction.DO, REVIEW_OUTSIDER)
        if number in self.vetoed:
            return Agents(WorkKind.TRIAGE, 4)
        if number in named(rows, "LAND_DUE"):
            return Agents(WorkKind.LAND, 3)
        if number in named(rows, "LAND_QUEUED"):
            return Theirs(On.TIME, "the land window")
        if number in named(rows, "AGENT_DRAFT"):
            return Agents(WorkKind.LAND, 3)
        if number in self.to_land:
            fix = landing_fix(self.facts)
            return Agents(WorkKind.LAND, 3) if fix is None else Yours(StepAction.MERGE, fix)
        # last: the walk never reads this row again, so a kept one may be older than a row above
        if number in named(rows, "AGENT_DRAFT_HELD"):
            return Theirs(On.ITEM)
        return Theirs(On.PERSON) if p.draft else Unplaced()

    def merged_into(self, p: Pull) -> str:
        """#4035: how to merge a pull request the watch gives the maintainer: naming its base when that is a
        branch other than the default one, such as a release branch or a closed pull request's, as far as a read
        says; an open pull request's branch holds it, so the watch never gives it (`stacked.stacked_on`)"""
        default = self.facts.main.branch if self.facts.base is None else self.facts.base.branch
        return MERGE_READ if not p.base or p.base == default else MERGE_INTO.format(base=p.base)

    def places(self) -> dict[int, Where]:
        """Every open item once, by number"""
        found: dict[int, Where] = {}
        for issue in self.facts.issues:
            if issue.state == "NEEDS_DECISION" or not (issue.closed or issue.state in CLOSED_STATES):
                found[issue.number] = self.issue(issue)  # a closed issue's question still waits (#2455)
        for p in self.facts.pulls:
            found[p.number] = self.pull(p)
        # an issue only a row names, such as a hold's, which triage reads none of
        listed = {*self.fixes, *self.promoted, *self.facts.unplaced}
        for number in listed - found.keys():
            asked = self.answer(number) if number in self.asked else None
            found[number] = asked or self.rowed(number) or Unplaced()
        return found


# -- the groups ------------------------------------------------------------------------------


def waits_of(facts: Facts, places: Mapping[int, Where]) -> dict[ItemRef, tuple[ItemRef, ...]]:
    """What each open item waits on: its relations and marks, its open pull request, its held project's head"""
    found = {ItemRef(facts.repo, i.number): waits_on(facts.repo, i) for i in facts.issues if i.number in places}
    for number, on in parked(facts.rows).waits:
        found[ItemRef(facts.repo, number)] = tuple(ItemRef.parse(ref) for ref in on)
    for number, where in places.items():
        if isinstance(where, Theirs) and where.on in (On.ITEM, On.PROJECT) and where.waits_for is not None:
            ref = ItemRef(facts.repo, number)
            found[ref] = tuple(dict.fromkeys((*found.get(ref, ()), ItemRef.parse(where.waits_for))))
    return found


CHECKED: Mapping[Rollup | None, CommitChecks] = {
    Rollup.SUCCESS: CommitChecks.GREEN,
    Rollup.FAILURE: CommitChecks.RED,
    Rollup.ERROR: CommitChecks.RED,
    Rollup.PENDING: CommitChecks.RUNNING,
    Rollup.EXPECTED: CommitChecks.RUNNING,
    None: CommitChecks.NONE,
}


def health_of(facts: Facts, number: int) -> PullHealth | None:
    """#3992: how the open pull request of number stands, as the open items' list has it; None for an issue"""
    listed = facts.requests.get(number)
    if listed is not None:
        return PullHealth(CHECKED[listed.rollup], listed.conflicts)
    return PullHealth(CommitChecks.UNREAD, None) if any(p.number == number for p in facts.pulls) else None


def served(facts: Facts, places: Mapping[int, Where]) -> tuple[dict[int, tuple[str, ...]], frozenset[int]]:
    """#3992: the goals each item serves, as far as a read says: an issue's by triage's newest verdict, a pull
    request's by its plan, and by the verdicts of the issues folded into it, which it is counted for; and the pull
    requests with a part of that unread, which may serve more"""
    found = dict(facts.serves or {})
    found |= {p.number: p.serves for p in facts.pulls if p.serves is not None}
    partly = set()
    for number, where in places.items():
        if isinstance(where, Folded):
            for pull in where.into:
                if number not in found or pull not in found:
                    partly.add(pull)
                found[pull] = tuple(dict.fromkeys((*found.get(pull, ()), *found.get(number, ()))))
    return found, frozenset(partly)


def serves_of(facts: Facts, places: Mapping[int, Where]) -> dict[int, tuple[str, ...]]:
    """The goals each item serves. One that names none so far while a part of it is unread is left out, as unread"""
    found, partly = served(facts, places)
    return {n: goals for n, goals in found.items() if goals or n not in partly}


def closed_of(facts: Facts) -> frozenset[int]:
    """The closed issues triage still gives a row, such as one closed by a commit that only quoted it"""
    return frozenset(i.number for i in facts.issues if i.closed or i.state in CLOSED_STATES)


def counted_open(facts: Facts, places: Mapping[int, Where]) -> frozenset[int]:
    """The open items a goal's work is counted from, those no read has placed included: an issue folded into its pull
    request is counted as that one, and a closed issue whose question still waits is no open work"""
    closed = closed_of(facts)
    return frozenset(n for n, where in places.items() if n not in closed and not isinstance(where, Folded))


def goals_unread(facts: Facts, places: Mapping[int, Where]) -> frozenset[int]:
    """#4015: the open items whose goals no read says, or not all of them, which a goal's count may miss"""
    found, partly = served(facts, places)
    return frozenset(n for n in counted_open(facts, places) if n not in found or n in partly)


def titles_of(facts: Facts) -> dict[int, str]:
    found = {i.number: i.title for i in facts.issues if i.title is not None}
    found |= {p.number: p.title for p in facts.pulls if p.title is not None}
    return found | dict(facts.titles)


STATE_NAMES = frozenset({*PLACES, *states()})
HANDS = frozenset({"GATE_IDLE", "GATE_RETRY", "GATE_NO_GITHUB"})  # rows whose subject is a hand's key


def row_refs(repo: str, row: Row) -> tuple[ItemRef, ...]:
    """#4016: the items a row is about: those its subject names, a hand's key included, and those of repo it lists"""
    words = [word.strip(",:;()") for word in row.subject.split()]
    subject = [ItemRef.parse(word, repo) for word in words if HOME_REF.fullmatch(word) or REF.fullmatch(word)]
    return tuple(dict.fromkeys((*subject, *(ItemRef(repo, n) for n in row.named))))


def subject_of(row: Row) -> str:
    """A row's subject with no state in it: a hand's key, such as `ISSUES NEW #7`, names those it was handed for"""
    if row.state not in HANDS:
        return row.subject
    return " ".join(word for word in row.subject.split() if not (word.isupper() and word.replace("_", "").isalpha()))


def row_words(state: str) -> str:
    return PLACES.get(state, (Place.NOTICE, None))[1] or f"the watch reports {state}"


def row_said(row: Row) -> str:
    """A row in plain words, with what it is about: never its state's name. A PLUGIN_SHADOWING row's finding is its
    detail without the fix (#3818)"""
    words = row_words(row.state)
    if row.finding:
        return f"{words}: {row.finding}"
    if row.state in TITLED:
        return f"{words}: {subject_of(row)}"
    fix = row.fix
    detail = row.detail if fix is None else row.detail.removesuffix(fix).rstrip("; ")
    subject = "" if row.subject == detail.split(" ")[0] else subject_of(row)  # a cycle's detail starts with it
    about = " ".join(part for part in (subject, detail) if part)
    return shortened(f"{words}: {about}", 400) if about else words


def reason_said(reason: Reason) -> str:
    """A check's reason without the fix its text ends with, which the answer gives beside it"""
    return stateless(reason.text.removesuffix(reason.fix).removesuffix("fix: ").rstrip(":; "))


def stateless(text: str) -> str:
    """#4016: text without the names of the watch's and triage's states in it, such as the gate's own log line has"""
    return shortened(" ".join(word for word in text.split() if word.rstrip(":") not in STATE_NAMES), 400)


def by_fix(kind: ProblemKind, reasons: Sequence[Reason]) -> list[Problem]:
    """A notice per fix: one command that clears several findings is said once"""
    said: dict[str, list[str]] = {}
    for reason in reasons:
        said.setdefault(reason.fix, []).append(reason_said(reason))
    return [Problem(kind, "; ".join(dict.fromkeys(texts)), fix) for fix, texts in said.items()]


def row_steps(facts: Facts, places: Mapping[int, Where]) -> list[YourStep]:
    """The maintainer's steps that are about no open item: a row's, and a check's of this host's machinery"""
    answered = {n for n, where in places.items() if isinstance(where, Yours) and where.action is StepAction.ANSWER}
    found = []
    for r in facts.rows:
        if PLACES.get(r.state, (Place.NOTICE, None))[0] is not Place.YOURS:
            continue
        if r.state == "DIRECTION_MISSING" and any(other.state == "DIRECTION_PENDING" for other in facts.rows):
            continue  # a session's turn: it asks the question, or takes up the answer (spec 034)
        fix = row_fix(facts.repo, r)
        if r.state == "PROMOTION_DUE":
            if not r.named:  # operate opened no proposal issue
                found.append(YourStep(None, row_said(r), StepAction.APPROVE_PROMOTION, fix))
            continue
        if any(fix.endswith(f"/{kind}/{n}") for n in answered for kind in ("issues", "pull")):
            continue  # the direction's question, counted as the item that asks it
        if r.state == "UPSTREAM_ASKED":
            refs = [ItemRef.parse(ref, facts.repo) for ref in r.detail.split()]
            left = [ref for ref in refs if ref.repo.casefold() != facts.repo.casefold() or ref.number not in answered]
            found += [YourStep(None, row_said(r), StepAction.ANSWER, fix)] if left else []
            continue
        found.append(YourStep(None, row_said(r), StepAction.DO, fix))
    for check in host_checks(facts):
        if check.check != "shipmill":  # a newer release is a notice
            found += [YourStep(None, reason_said(reason), StepAction.DO, reason.fix) for reason in check.yours]
    return found


ACTIONS = tuple(StepAction)


def yours_of(facts: Facts, placing: Placing, places: Mapping[int, Where]) -> list[YourStep]:
    """The maintainer's steps: every accept after the others, since work that has started waits on those (#4016); in
    each the one that frees most first, then by the kind of step, then the oldest item"""
    behind, titles = freed(waits_of(facts, places)), titles_of(facts)
    serves = serves_of(facts, places)

    def since(number: int, action: StepAction) -> dt.datetime | None:
        if action is StepAction.MERGE:
            listed = facts.requests.get(number)
            return None if listed is None else listed.opened
        return (facts.asked or {}).get(number) if action is StepAction.ANSWER else None

    found = [
        YourStep(
            ref := ItemRef(facts.repo, n),
            titles.get(n),
            where.action,
            where.step,
            behind.get(ref, 0),
            since(n, where.action),
            health_of(facts, n),
            serves.get(n),
            placing.url(n),
            placing.question(n) if where.action is StepAction.ANSWER else None,
            facts.outsiders.get(n),
        )
        for n, where in places.items()
        if isinstance(where, Yours)
    ]
    found += row_steps(facts, places)

    def order(step: YourStep) -> tuple[bool, int, int, int, str]:
        number = 0 if step.ref is None else step.ref.number
        return step.action is StepAction.ACCEPT, -step.frees, ACTIONS.index(step.action), number, step.title or ""

    return sorted(found, key=order)


def theirs_of(facts: Facts, placing: Placing, places: Mapping[int, Where]) -> list[OthersWait]:
    """What waits on something else: what holds others until a person takes it up (#4015), then the item that holds
    most, then the newest"""
    behind, titles = freed(waits_of(facts, places)), titles_of(facts)
    found = [
        OthersWait(
            ref := ItemRef(facts.repo, n),
            titles.get(n),
            where.on,
            where.waits_for,
            behind.get(ref, 0),
            facts.outsiders.get(n),
            placing.url(n),
        )
        for n, where in places.items()
        if isinstance(where, Theirs)
    ]
    return sorted(found, key=lambda w: (not (w.frees and w.on is On.PERSON_TAKES_UP), -w.frees, -w.ref.number))


GATE_STATE_RESTS: Mapping[GateState, str | None] = {  # #4013: every state placed, None where the gate ticks
    GateState.ON: None,
    GateState.OFF: "the gate's job on this host is not loaded",
    GateState.MISSING: "no launchd job runs the gate on this host",
    GateState.FAILING: None,
    GateState.STALLED: None,
}


def gate_rests(facts: Facts) -> str | None:
    """Why the gate's ticks hand out no work (#3992): no [agents], a hold (D-15), or no loaded job on this host
    (#2592, #4013); None when they do"""
    if facts.gate.agents is None:
        return f"no gate takes work here: {CONFIG_PATH} has no [agents]"
    holds = [r.subject for r in facts.rows if r.state == "HOLD"]
    if holds:
        return f"the gate is on hold: {', '.join(holds)}"
    rests = [GATE_STATE_RESTS[check.state] for check in host_checks(facts) if check.state is not None]
    return next((why for why in rests if why is not None), None)


IDLE_HAND = "the gate stopped handing it out"  # spec 061


LEAST_FIRST = (AgainOn.TIME, AgainOn.UNKNOWN, AgainOn.CHANGE, AgainOn.MAINTAINER, AgainOn.PERSON)


def agains_of(facts: Facts) -> dict[int, Again]:
    """#4028: when the gate takes again each open item it handed out (`taken_again`), by the keys its walk takes them
    under. One it can take under another key, as after a change of state, isn't here; of several, the soonest holds"""
    again = facts.gate.again
    if not again:
        return {}
    found: dict[int, list[Again | None]] = {}
    for issue in facts.issues:
        found.setdefault(issue.number, []).append(again.get(f"{ISSUES} {issue.state} #{issue.number}"))
    for row in facts.rows:
        if row.agent or row.state in LANDING:
            whole = again.get(item_key(row))
            for n in subjects(row) or whole_number(row):
                found.setdefault(n, []).append(again.get(subject_key(row, n), whole))
    soonest = {}
    for n, every in found.items():
        held = [a for a in every if a is not None and a.on is not AgainOn.NOW]
        if len(held) == len(every):
            soonest[n] = min(held, key=lambda a: (LEAST_FIRST.index(a.on), a.at or facts.now))
        elif all(a is not None for a in every):
            soonest[n] = Again(AgainOn.NOW)
    return soonest


GOAL_BY_HAND = "no gate takes a goal's plan or review, so a person starts it"  # D-165
RETRO_WORK = "the weekly retro does it, which no gate runs"  # D-165


def next_of(facts: Facts, placing: Placing, places: Mapping[int, Where], runs: Sequence[LiveRun]) -> list[Work]:
    """What an agent can take: what can be taken now first, in the order the gate's tiers take it, what frees most
    first in each, then the oldest; then what the gate waits to take again, the soonest first (#4036)"""
    behind, titles, repo = freed(waits_of(facts, places)), titles_of(facts), facts.repo
    taken = {ref for run in runs for ref in run.refs}
    rests, serves = gate_rests(facts), serves_of(facts, places)
    gate = TakenBy.GATE if rests is None else TakenBy.NOBODY
    hands = [hand_subject(r.subject) for r in facts.rows if r.state == "GATE_IDLE"]  # #3997: its handed.json key
    idle = {ItemRef(repo, hand[1]) for hand in hands if hand is not None}
    agains = agains_of(facts)

    def by(ref: ItemRef) -> tuple[TakenBy, str | None]:
        """Who takes it, and why nobody does"""
        if ref in taken:
            return TakenBy.SESSION, None
        again = agains.get(ref.number)
        if rests is None and again is not None:  # #4028: what the walk will do with its hand
            waits = again.on is AgainOn.CHANGE
            return (TakenBy.NOBODY, f"{IDLE_HAND}, and takes it again {again.said}") if waits else (gate, None)
        if rests is None and ref in idle:
            return TakenBy.NOBODY, IDLE_HAND
        return gate, rests

    found: list[tuple[int, int, int, Work]] = []

    def add(number: int, kind: WorkKind, tier: int) -> None:
        ref = ItemRef(repo, number)
        who, why = by(ref)
        again = agains.get(number) if rests is None and who is not TakenBy.SESSION else None
        on, at, when = (None, None, None) if again is None else (again.on, again.earliest, again.said)
        opener, url = facts.outsiders.get(number), placing.url(number)
        work = Work(ref, titles.get(number), kind, who, why, serves.get(number), opener, on, at, when, url)
        found.append((tier, -behind.get(ref, 0), number, work))

    for number, where in places.items():
        if isinstance(where, Agents):
            add(number, where.kind, where.tier)
    closed = closed_of(facts)
    for issue in facts.issues:  # a closed issue triage must still look at
        if issue.number in closed - places.keys():
            kind = WorkKind.VERIFY if issue.state in VERIFIED else WorkKind.TRIAGE
            add(issue.number, kind, 4 if issue.state == "VETOED" else 6)
    for number in sorted(named(facts.rows, "VETOED") - places.keys() - closed):
        add(number, WorkKind.TRIAGE, 4)
    for r in facts.rows:
        if r.state == "BASE_RED" and r.agent:  # else a notice: its rerun, repair or question is on its way
            found.append((2, 0, 0, Work(None, row_said(r), WorkKind.BUILD, gate, rests)))
        elif r.state == "DIRECTION_PENDING" and not named([r], r.state):  # no question is open yet
            found.append((LAST_TIER, 0, 0, Work(None, "ask for the product's direction", WorkKind.PLAN, gate, rests)))
        elif r.state == "UPSTREAM_DUE":
            found.append((5, 0, 0, Work(None, row_said(r), WorkKind.TRIAGE, gate, rests)))
        elif r.state == "ISSUES" and r.spec:
            title = f"split spec {r.spec} into build issues"
            found.append((6, 0, 0, Work(None, title, WorkKind.PLAN, gate, rests)))
        elif r.state == "DIRECTION_DUE":  # D-165: the weekly retro's, which no gate tick runs
            due = direction_due_goals(r.detail)
            found.append((LAST_TIER, 0, 0, Work(None, row_said(r), WorkKind.PLAN, TakenBy.NOBODY, RETRO_WORK, due)))
    for goal, said in goal_plans(facts, places).items():  # D-165: a goal's plan or review, no gate tick's
        work = Work(None, said, WorkKind.PLAN, TakenBy.NOBODY, GOAL_BY_HAND, (goal,))
        found.append((LAST_TIER, 0, 0, work))

    def order(entry: tuple[int, int, int, Work]) -> tuple[bool, bool, dt.datetime, int, int, int]:
        """#4036: what can be taken now, in the gate's order; then what waits for a retry, the earliest first"""
        tier, frees, number, work = entry
        at = work.retry_at if work.waits else None
        return work.waits, at is None, at or facts.now, tier, frees, number

    return [work for *_, work in sorted(found, key=order)]


# -- what runs -------------------------------------------------------------------------------

STALE_SHOWN = "stale: "  # how the factory's gate check shows a job past its stale bound (S-009-20)
RUNNING_ACTIONS = frozenset({TickAction.RUNNING.value, TickAction.STALLED.value})  # a tick whose session still runs
SESSION_WORK: Mapping[str, str] = {
    "PRS_OPEN": "landing pull requests",
    "LAND_DUE": "landing a pull request",
    "AGENT_DRAFT": "finishing a draft pull request",
    "ISSUES": "working on issues",
    "UNBLOCKED": "building",
    "NEEDS_PR": "building",
    "INCIDENT_OPEN": "on an incident",
    "UPGRADE_PENDING": "on an upgrade",
    "PLANS": "planning",
    "SPEC_DUE": "writing a spec",
    "FEEDBACK_DUE": "grouping requests",
}


def gate_stale(facts: Facts) -> bool:
    """#3943: whether the factory's gate check finds the gate's launchd job stale, by its own bound (S-009-20),
    so its last tick says nothing of now; never off a Mac or without a loaded job, which has no bound"""
    job = facts.gate.job
    if not facts.gate.launchd or job is None or not job.loaded:
        return False
    problems = job_problems(facts.gate, job, facts.repo, facts.now)
    return any(p.stalled and p.shown.startswith(STALE_SHOWN) for p in problems)


def session_run(facts: Facts, running: Running, at: dt.datetime) -> LiveRun:
    """A session of the gate's: what it does, the items it was handed, and since when, its minutes counted at at"""
    item = running.item or ""
    words = [w for w in item.replace(":", " ").split() if w in SESSION_WORK]
    doing = f", {SESSION_WORK[words[-1]]}" if words else ""
    refs = tuple(dict.fromkeys(ItemRef(facts.repo, int(n)) for n in NAMED_NUMBER.findall(item)))
    since = None if running.minutes is None else at - dt.timedelta(minutes=running.minutes)
    return LiveRun(RunKind.SESSION, f"gate session {running.session[:8]}{doing}", refs, since)


SESSION_WORKS = frozenset({"busy", "working", "blocked"})  # a listed session's status or state until it is over


def works(session: Row) -> bool:
    """Whether a session `claude agents` lists still works: one idle, done or failed doesn't"""
    return bool(SESSION_WORKS & set(session.doing.split("/")))


def running_of(facts: Facts) -> tuple[LiveRun, ...]:
    """#3943: the gate's sessions its last tick says run, else those found running now, and the workflow runs a live
    read saw. A gate that stopped ticking says nothing of now, so none of its sessions is said to run"""
    found: list[LiveRun] = []
    if not gate_stale(facts):
        tick, at = facts.gate.tick, facts.now
        named_: Sequence[Running] = ()
        if tick is not None:
            if tick.live is not None:
                named_, at = [s.running for s in tick.live.sessions], tick.at
            elif tick.action in RUNNING_ACTIONS and tick.running is not None:
                named_, at = [tick.running], tick.at
        if not named_:
            named_, at = facts.launched, facts.now
        found = [session_run(facts, running, at) for running in named_]
        if not found:  # a host whose records name none: the sessions it lists, else the one the gate's log says runs
            found = [
                LiveRun(RunKind.SESSION, f"gate session {r.subject[:8]}") for r in gate_sessions(facts.rows) if works(r)
            ]
        if not found and headless_running(facts.gate) is not None:
            found = [LiveRun(RunKind.SESSION, "gate session")]
    found += [LiveRun(RunKind.WORKFLOW, r.subject, url=r.run or None) for r in facts.rows if r.state == "RUNS_ACTIVE"]
    return tuple(found)


# -- the goals, the releases and what landed --------------------------------------------------


def goal_state(goal: GoalSeen, reading: GoalReading | None, read: dt.datetime | None, now: dt.datetime) -> GoalState:
    """How the read at read found the goal (None: a read of now), and overdue for a goal it found written or
    planned whose date horizon has passed since (#3993), as the fresh read would find it unless a review came
    after that read"""
    if reading is None:
        return GoalState.UNREAD
    if goal.measure:
        return {"met": GoalState.MET, "not met": GoalState.NOT_MET, "no data": GoalState.NO_DATA}.get(
            reading.status, GoalState.UNMEASURED
        )
    if reading.state == "dropped":  # open in the direction again: the read is older than that
        return GoalState.UNREAD
    found = GoalState.WRITTEN if reading.state is None else GoalState(reading.state)
    if found in (GoalState.WRITTEN, GoalState.PLANNED) and read is not None and passed_since(goal.by, read, now):
        return GoalState.OVERDUE
    return found


def goals_of(facts: Facts, places: Mapping[int, Where]) -> tuple[Goal, ...]:
    """The direction's open goals, each with how the last full read of the goals found it, a date passed since
    included (#3993), and the open items that serve it, an issue folded into its pull request as that one
    (#3992), with how many that count may miss. None known, or the open items themselves unread: no count at all,
    never 0 (#4015)"""
    readings = goal_readings(facts.rows)
    serves, open_ = serves_of(facts, places), counted_open(facts, places)
    unread = len(goals_unread(facts, places))
    found = []
    for goal in facts.goals:
        reading = readings.get(goal.id)
        work = None
        if facts.items_read and (not open_ or open_ & serves.keys()):
            serving = sorted((n for n, goals in serves.items() if goal.id in goals and n in open_), reverse=True)
            work = OpenWork(len(serving), tuple(ItemRef(facts.repo, n) for n in serving), unread)
        value = None if reading is None else reading.value
        state = goal_state(goal, reading, facts.goals_read, facts.now)
        found.append(Goal(goal.id, shortened(goal.title), state, value, goal.by, work))
    return tuple(found)


def goal_plans(facts: Facts, places: Mapping[int, Where]) -> dict[str, str]:
    """What each goal the PLANS rows list asks for, once per goal: an overdue goal, as the kept row lists it or as
    goals_of finds it now (#3993), asks for its review alone, and never also for a plan"""
    tokens = [(state, token) for state, token in plan_tokens(facts.rows) if not token.startswith("#")]
    overdue = {token for state, token in tokens if state == "GOAL_OVERDUE"}
    overdue |= {goal.id for goal in goals_of(facts, places) if goal.state is GoalState.OVERDUE}
    said: dict[str, str] = {}
    for state, token in [*tokens, *(("GOAL_OVERDUE", goal) for goal in sorted(overdue))]:
        asked = "GOAL_OVERDUE" if token in overdue else state
        said.setdefault(token, NO_GOAL_PLAN.get(asked, "{goal} needs its plan looked at").format(goal=token))
    return said


def default_of(facts: Facts) -> DefaultBranch:
    """#3992: GitHub's default branch and the checks of its head; the branch the checkout follows, unread, where no
    list of the open items says"""
    if facts.base is None:
        return DefaultBranch(facts.main.branch, CommitChecks.UNREAD)
    return DefaultBranch(facts.base.branch, CHECKED[facts.base.rollup])


def releases_of(facts: Facts) -> Releases:
    """#3954: off by the config's choice, read from the config, so every read agrees; a fault says so all the same"""
    if any(r.state in RELEASE_PROBLEMS for r in facts.rows):
        return Releases.PROBLEM
    if facts.releases_off:
        return Releases.OFF
    if any(r.state == "BOT_NONE" for r in facts.rows):
        return Releases.NONE
    return Releases.OK if facts.released else Releases.UNREAD


def landed_of(facts: Facts) -> LastLanded | None:
    """#3948: the last landed pull request the gate recorded, None without a gate here, or a landing it recorded"""
    landed = None if facts.flight is None else facts.flight.landed
    if landed is None:
        return None
    title = facts.landed_titles.get(landed.number)
    return LastLanded(ItemRef(facts.repo, landed.number), title, landed.at, facts.flight_at)


# -- the machinery ---------------------------------------------------------------------------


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

    def prune() -> Check:
        if gate.prune_error is not None:
            return failed_check("prune", gate.prune_error, command)
        return prune_check(gate.prune, command)

    return [
        guarded("gate", command, lambda: gate_check(gate, facts.repo, facts.now, command)),
        guarded("sessions", command, sessions),
        guarded("github app", command, lambda: github_app_check(gate, facts.repo, command)),
        guarded("shipmill", command, shipmill),
        guarded("checkout", command, lambda: checkout_check(facts.main, facts.checkout)),
        guarded("prune", command, prune),
    ]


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


def questions_room(facts: Facts) -> QuestionsRoom | None:
    """None without [agents] questions"""
    agents = facts.gate.agents
    if agents is None or agents.questions is None:
        return None
    return QuestionsRoom(agents.questions, len(named(facts.rows, "NEEDS_DECISION")))


def hand_item(facts: Facts, key: str) -> ItemRef | None:
    """#4028: the item a hand is of, by its key: the one the key names, or the one whose whole row has it as its
    fingerprint now; None for a fingerprint no row has"""
    subject = hand_subject(key)
    whole = (n for r in facts.rows if item_key(r) == key for n in whole_number(r))
    number = next(whole, None) if subject is None else subject[1]
    return None if number is None else ItemRef(facts.repo, number)


def hand_notice(facts: Facts, state: str, rows: Sequence[Row], work: Mapping[ItemRef, Work]) -> Problem:
    """#4028: the notice of the rows of one state of HAND_ROWS. Each says when the gate takes its item again as `next`
    does, or whom the item waits on by its own row, and nothing of that where neither knows: the hand alone can name a
    time for an item that waits on something else now. A hand of no item, such as a release run's, is in no `next`:
    its own answer says (#4032), and each is named by its number where it has one"""
    said, names, times, timed, sep = [], [], [], True, ", "
    for row in rows:
        ref, again = hand_item(facts, row.subject), facts.gate.again.get(row.subject)
        mine = None if ref is None else work.get(ref)
        when = None if mine is None else mine.retry_when
        if when is None and again is not None and (ref is None or again.on in (AgainOn.MAINTAINER, AgainOn.PERSON)):
            when = again.said
        at = mine.retry_at if mine is not None and mine.retry_on is AgainOn.TIME else None
        at = again.at if ref is None and again is not None else at
        times += [] if at is None else [at]
        timed = timed and at is not None and again is not None and again.at == at
        sep = sep if when is None else "; "
        names.append(subject_of(row) if ref is None else f"#{ref.number}")
        said.append(names[-1] + ("" if when is None else f", and the gate takes it again {when}"))
    found = (hand_item(facts, r.subject) for r in rows)
    refs = tuple(dict.fromkeys(ref for ref in found if ref is not None))
    words = row_words(state) if timed or state != "GATE_RETRY" else "a session ended with an error on an item"
    alone = timed and len(rows) == 1 and state == "GATE_RETRY"
    what = row_said(replace(rows[0], subject=names[0])) if alone else f"{words}: {some(said, sep)}"
    return Problem(KINDS[state], what, refs=refs, retry_at=min(times, default=None))


def row_notices(facts: Facts, work: Sequence[Work]) -> list[Problem]:
    """A notice per state, however many rows it has, so a week's stalled chains are one; a state this release
    doesn't know is one too. work: what `next` has"""
    repo, rows, mine = facts.repo, facts.rows, {w.ref: w for w in work if w.ref is not None}
    listed: dict[str, list[Row]] = {}
    for r in rows:
        if PLACES.get(r.state, (Place.NOTICE, None))[0] is Place.NOTICE or (r.state == "BASE_RED" and not r.agent):
            listed.setdefault(r.state, []).append(r)
    found = []
    for state, of in listed.items():
        if state in HAND_ROWS and any(hand_item(facts, r.subject) is not None for r in of):
            found.append(hand_notice(facts, state, of, mine))
            continue
        fixes = {r.fix for r in of}
        fix = of[0].fix if len(fixes) == 1 else None
        kind = KINDS.get(state, ProblemKind.OTHER)
        refs = tuple(dict.fromkeys(ref for r in of for ref in row_refs(repo, r)))
        if len(of) == 1:
            found.append(Problem(kind, row_said(of[0]), fix, refs))
            continue
        words = row_words(state)
        shown = ", ".join(subject_of(r) for r in of[:3])
        more = f" and {len(of) - 3} more" if len(of) > 3 else ""
        found.append(Problem(kind, f"{words}: {shown}{more}", fix, refs))
    return found


def checkout_notice(branch: str, value: str) -> Problem:
    """The local default branch against GitHub's, the command its check names given as the fix"""
    said, found, command = value.partition(": git ")
    if said.startswith("no local"):
        return Problem(ProblemKind.CHECKOUT, f"the checkout has no local {branch}")
    return Problem(ProblemKind.CHECKOUT, f"the checkout's {branch} is {said}", f"git {command}" if found else None)


def check_notices(facts: Facts) -> list[Problem]:
    """What a check of this host's machinery finds that stops nothing: a newer release (never a verdict), a gate
    its maintainer unloaded, a checkout behind GitHub's branch, a prune that fails"""
    found: list[Problem] = []
    for check in host_checks(facts):
        kind = CHECK_KINDS[check.check]
        if check.check == "shipmill":
            found += by_fix(kind, check.yours)  # a hidden skill is its row's notice
            continue
        if check.state is GateState.OFF:
            found.append(Problem(kind, "the gate's job on this host is not loaded, so it takes no work"))
        elif check.check == "checkout" and check.value != "in sync" and not check.stuck:
            found.append(checkout_notice(facts.main.branch, check.value))
        elif not check.ok and not check.stuck and not check.yours:
            fixes = [*check.fixes, *(d.fix for d in check.details if d.fix is not None)]
            found.append(Problem(kind, f"{check.check}: {stateless(check.value)}", next(iter(fixes), None)))
    return found


HAND_ROWS = frozenset({"GATE_RETRY", "GATE_IDLE"})  # the rows that say when a hand of theirs is taken again


# what `next`'s items wait for, by the kind of their notice: the words before each one's own, the soonest known first
WAIT_NOTICES: Mapping[ProblemKind, tuple[str, tuple[AgainOn, ...]]] = {
    ProblemKind.RETRIED_ITEM: (
        "the gate handed out work that is still open and waits before it takes it again",
        (AgainOn.TIME, AgainOn.UNKNOWN),
    ),
    ProblemKind.SET_ASIDE_ITEM: (
        "the gate stopped handing out work that is still open, and takes it again",
        (AgainOn.CHANGE,),
    ),
}


def waits_notices(facts: Facts, work: Sequence[Work]) -> list[Problem]:
    """#4028: the items of work the gate handed out and waits to take again, a notice per what they wait for, whatever
    its last tick's line says; a hand with a row of its own has its notice there. Without any, a tick that waits says
    what the gate's own check does"""
    told = {hand_item(facts, r.subject) for r in facts.rows if r.state in HAND_ROWS}
    mine = [(w.ref, w) for w in work if w.ref is not None and w.ref not in told]
    found = []
    for kind, (words, kinds) in WAIT_NOTICES.items():
        of = [(ref, w) for ref, w in mine if w.retry_on in kinds]
        of.sort(key=lambda p: (kinds.index(p[1].retry_on), p[1].retry_at or facts.now, p[0].number))
        if of:
            first = of[0][1]
            at = first.retry_at if first.retry_on is AgainOn.TIME else None
            said = some([f"#{ref.number} {w.retry_when}" for ref, w in of])
            found.append(Problem(kind, f"{words}: {said}", refs=tuple(ref for ref, _ in of), retry_at=at))
    gate, held = facts.gate, {*HAND_ROWS, "GATE_PAUSED"}
    if found or not gate.launchd or gate.job is None or gate.agents is None or any(r.state in held for r in facts.rows):
        return found
    # an item's time is `next`'s alone to say, so the line keeps what is on a person and the work on no item
    items = {item_key(r) for r in facts.rows if whole_number(r)}
    people = (AgainOn.MAINTAINER, AgainOn.PERSON)
    again = {k: a for k, a in gate.again.items() if a.on in people or (hand_subject(k) is None and k not in items)}
    waits = (p for p in job_problems(replace(gate, again=again), gate.job, facts.repo, facts.now) if p.waits)
    return [Problem(ProblemKind.GATE, f"the gate is {p.shown}") for p in waits]


def some(said: Sequence[str], sep: str = "; ") -> str:
    return sep.join(said[:3]) + (f" and {len(said) - 3} more" if len(said) > 3 else "")


def machinery_of(facts: Facts, work: Sequence[Work] = ()) -> Machinery:
    """What stops the factory, and what is worth knowing beside it. work: what `next` has"""
    repo = facts.repo
    problems = [
        Problem(KINDS[r.state], row_said(r), row_fix(repo, r), row_refs(repo, r))
        for r in facts.rows
        if PLACES.get(r.state, (Place.NOTICE, None))[0] is Place.PROBLEM
    ]
    for check in host_checks(facts):
        kind = CHECK_KINDS[check.check]
        problems += [
            Problem(kind, reason_said(r), r.fix, tuple(ItemRef(repo, n) for n in r.items)) for r in check.stuck
        ]
    notices = [Problem(ProblemKind.FAILED_READ, note) for note in facts.notes]
    notices += [
        Problem(ProblemKind.CONFIG_KEY, f"the config's {key.what}", key.fix) for key in facts.refused
    ]  # S-052-9
    room = questions_room(facts)
    if room is not None and room.free:  # S-120-9
        notices.append(Problem(ProblemKind.QUESTIONS_LIMIT, room.text()))
    people = facts.agent_as_person
    if people is not None and people.urls:  # S-012-7
        said = f"{AGENT_AS_PERSON}: {people.summary()}"
        about = tuple(dict.fromkeys(r.item for r in people.records if r.item is not None))
        notices.append(Problem(ProblemKind.AGENT_AS_PERSON, said, people.fix(facts.command), about))
    notices += check_notices(facts)
    notices += waits_notices(facts, work)
    edits = saved_edits(facts.gate)  # D-251
    notices += [Problem(ProblemKind.SAVED_EDITS, f"edits the gate set aside: {d.value}") for d in edits]
    for offer in facts.upgrades:  # S-014-15: an offer to the maintainer, no verdict
        link = f"{github(repo)}/issues/{offer.issue}"
        fix = f"{facts.command} upgrade --apply {offer.upgrade.id}" if offer.issue is None else link
        said = f"a config upgrade is offered: {offer.upgrade.id}, {offer.upgrade.changes}"
        refs = () if offer.issue is None else (ItemRef(repo, offer.issue),)
        notices.append(Problem(ProblemKind.CONFIG_UPGRADE, said, fix, refs))
    notices += row_notices(facts, work)
    return Machinery.of(problems, notices)


def left_out(facts: Facts, places: Mapping[int, Where], yours: Sequence[YourStep]) -> tuple[Gap, ...]:
    """What the answer says that it doesn't know: what the run skipped, how many open items a goal's count may miss,
    and how many questions have no date (#4015)"""
    goals = len(goals_unread(facts, places)) if facts.goals else 0
    undated = 0
    if facts.asked is not None:
        undated = sum(1 for step in yours if step.action is StepAction.ANSWER and step.since is None)
    return (
        *facts.skipped,
        *([Gap.of(GapPart.ITEM_GOALS, goals)] if goals else []),
        *([Gap.of(GapPart.QUESTION_DATES, undated)] if undated else []),
    )


def report(facts: Facts) -> Report:
    """The whole answer over the facts, every group with every item"""
    placing = Placing(facts)
    places = placing.places()
    runs, yours = running_of(facts), yours_of(facts, placing, places)
    work = next_of(facts, placing, places, runs)
    return Report(
        facts.repo,
        runs,
        WaitsOnYou.of(yours),
        WaitsOnOthers.of(theirs_of(facts, placing, places)),
        NextWork.of(work),
        goals_of(facts, places),
        landed_of(facts),
        releases_of(facts),
        machinery_of(facts, work),
        facts.unread,
        sum(1 for where in places.values() if isinstance(where, Folded)),
        UnplacedItems.of(ItemRef(facts.repo, n) for n, where in places.items() if isinstance(where, Unplaced)),
        default_of(facts),
        left_out(facts, places, yours),
        facts.oldest,
    )
