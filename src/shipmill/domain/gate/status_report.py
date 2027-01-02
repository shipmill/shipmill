"""#3967 (spec 009, S-009-37): what `shipmill status` answers, as one object: what runs, what waits on the
maintainer with the step to take, what waits on something else, what an agent can take next, how each open goal
stands, and the machinery. `ops.status_report` places every open item once, and the verdict, the summary and the
totals are worked out here from those groups alone, so no two parts of the answer can disagree. The words of each
field are in `domain.gate.status_schema`, the JSON Schema `status --schema` prints.
"""

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from shipmill.domain.gate.taken_again import AgainOn
from shipmill.domain.items.issue_origin import LOGIN_UNREAD
from shipmill.domain.reference import ItemRef

DEFAULT_LIMIT = 5
TITLE_LIMIT = 160  # a goal's outcome is a paragraph in some directions, and its id leads to the whole of it

type Limit = int | None
"""How many items each group prints: 0 for its counts alone, None for all of them"""


class StatusVerdict(StrEnum):
    """The first that holds, in this order"""

    STUCK = "STUCK"
    WAITS_ON_YOU = "WAITS_ON_YOU"
    WORKING = "WORKING"
    READY = "READY"
    IDLE = "IDLE"
    UNKNOWN = "UNKNOWN"


class RunKind(StrEnum):
    SESSION = "session"
    WORKFLOW = "workflow"


class StepAction(StrEnum):
    """A step only the maintainer can take, in the order steps that free as much are listed; an accept comes after
    every other step, whatever it frees (#4016)"""

    ANSWER = "answer"
    MERGE = "merge"
    APPROVE_PROMOTION = "approve_promotion"
    LIFT_HOLD = "lift_hold"
    DO = "do"
    ACCEPT = "accept"


class On(StrEnum):
    """What an item that is nobody's step now waits on"""

    ITEM = "item"
    PERSON = "person"
    PROJECT = "project"
    CHANGE = "change"
    TIME = "time"
    UPSTREAM = "upstream"
    PERSON_TAKES_UP = "person_takes_up"  # #4015: no condition is named that would move it


class WorkKind(StrEnum):
    LAND = "land"
    TRIAGE = "triage"
    BUILD = "build"
    VERIFY = "verify"
    PLAN = "plan"


class TakenBy(StrEnum):
    GATE = "gate"
    SESSION = "session"
    NOBODY = "nobody"


class GoalState(StrEnum):
    WRITTEN = "written"
    PLANNED = "planned"
    OVERDUE = "overdue"
    MET = "met"
    NOT_MET = "not_met"
    NO_DATA = "no_data"
    UNMEASURED = "unmeasured"  # #4015: a standing measure with no measure to read
    UNREAD = "unread"


class Releases(StrEnum):
    OFF = "off"
    NONE = "none"
    OK = "ok"
    PROBLEM = "problem"
    UNREAD = "unread"


class CommitChecks(StrEnum):
    """What the checks of a commit say"""

    GREEN = "green"
    RED = "red"
    RUNNING = "running"
    NONE = "none"
    UNREAD = "unread"


class Section(StrEnum):
    """A part `status --section` prints alone"""

    RUNNING = "running"
    WAITS_ON_YOU = "waits_on_you"
    WAITS_ON_OTHERS = "waits_on_others"
    NEXT = "next"
    GOALS = "goals"
    LAST_LANDED = "last_landed"
    DEFAULT_BRANCH = "default_branch"
    RELEASES = "releases"
    MACHINERY = "machinery"


class GapPart(StrEnum):
    """What an answer can lack (#4016), as `unread` and `skipped` name it. The first two are read on every run that
    needs them, so one that is unread failed"""

    DIRECTION = "direction"
    OPEN_ITEMS = "open_items"
    GOALS_REPORT = "goals_report"
    WATCH_REST = "watch_rest"
    WORKFLOW_RUNS = "workflow_runs"  # #3992: read live alone, and over in minutes, so a kept answer skips them
    ITEM_GOALS = "item_goals"
    QUESTION_DATES = "question_dates"
    ISSUE_AUTHORS = "issue_authors"  # #4027: read on every run, and unread where this host lacks the App's login


STEPS_AND_WAITS = (Section.WAITS_ON_YOU, Section.WAITS_ON_OTHERS, Section.NEXT)
# each part's words, a counted one's for one and for several, and the sections it leaves incomplete
GAPS: Mapping[GapPart, tuple[str, str, tuple[Section, ...]]] = {
    GapPart.DIRECTION: ("the direction, docs/product.md", "", (Section.NEXT, Section.GOALS)),
    GapPart.OPEN_ITEMS: ("the open items' list", "", (*STEPS_AND_WAITS, Section.GOALS, Section.DEFAULT_BRANCH)),
    GapPart.GOALS_REPORT: ("goals and plans", "", (*STEPS_AND_WAITS, Section.GOALS)),
    GapPart.WATCH_REST: (
        "stalled chains, environments, milestones and the rest",
        "",
        (*STEPS_AND_WAITS, Section.RELEASES, Section.MACHINERY),
    ),
    GapPart.WORKFLOW_RUNS: ("the workflow runs", "", (Section.RUNNING,)),
    GapPart.ITEM_GOALS: (
        "the goals of {} open item",
        "the goals of {} open items",
        (Section.WAITS_ON_YOU, Section.NEXT, Section.GOALS),
    ),
    GapPart.QUESTION_DATES: (
        "since when {} question waits",
        "since when {} questions wait",
        (Section.WAITS_ON_YOU,),
    ),
    GapPart.ISSUE_AUTHORS: (
        f"who opened {{}} open issue: {LOGIN_UNREAD}",
        f"who opened {{}} open issues: {LOGIN_UNREAD}",
        STEPS_AND_WAITS,
    ),
}


@dataclass(frozen=True, slots=True)
class Gap:
    """One thing the answer lacks: which, the sections it leaves incomplete, how many of a counted one, and the words"""

    part: GapPart
    sections: tuple[Section, ...]
    count: int | None
    what: str

    @classmethod
    def of(cls, part: GapPart, count: int | None = None) -> Gap:
        one, several, sections = GAPS[part]
        if (count is None) is bool(several) or count == 0:
            raise ValueError(f"{part.value} is counted exactly when its words say a number: {count!r}")
        return cls(part, sections, count, one if count is None else (one if count == 1 else several).format(count))


@dataclass(frozen=True, slots=True)
class LiveRun:
    what: RunKind
    title: str
    refs: tuple[ItemRef, ...] = ()
    since: dt.datetime | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class PullHealth:
    """Whether a pull request can be merged, as far as its commits say"""

    checks: CommitChecks
    conflicts: bool | None


@dataclass(frozen=True, slots=True)
class DefaultBranch:
    name: str
    ci: CommitChecks


@dataclass(frozen=True, slots=True)
class YourStep:
    ref: ItemRef | None
    title: str | None
    action: StepAction
    step: str
    frees: int = 0
    since: dt.datetime | None = None
    pull_request: PullHealth | None = None
    serves: tuple[str, ...] | None = None
    url: str | None = None
    question: str | None = None
    outsider: bool | None = None

    def __post_init__(self) -> None:
        if not self.step.strip():
            raise ValueError(f"a step the maintainer takes says how: {self.ref or self.title}")
        if self.ref is None and not self.title:
            raise ValueError("a step about no item says in its title what it is about")


@dataclass(frozen=True, slots=True)
class OthersWait:
    ref: ItemRef
    title: str | None
    on: On
    waits_for: str | None = None
    frees: int = 0
    outsider: bool | None = None
    # #4036: the item's own page, by its kind; worked out from ref and that kind, so no part of what it is equal by
    url: str | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class Work:
    ref: ItemRef | None
    title: str | None
    kind: WorkKind
    taken_by: TakenBy
    why: str | None = None
    serves: tuple[str, ...] | None = None
    outsider: bool | None = None
    retry_on: AgainOn | None = None  # #4028: what the gate waits for before it takes it again; None: never handed out
    retry_at: dt.datetime | None = None  # and the time, or the one before which it doesn't (`Again.earliest`)
    retry_when: str | None = None  # the same in words (`Again.said`)
    url: str | None = field(default=None, compare=False)  # #4036: as OthersWait's

    @property
    def waits(self) -> bool:
        """#4036: whether the gate, which handed it out before, waits before it takes it again"""
        return self.retry_on not in (None, AgainOn.NOW)

    def __post_init__(self) -> None:
        if (self.taken_by is TakenBy.NOBODY) is not bool(self.why):
            raise ValueError(f"work says why exactly when nobody takes it: {self.ref or self.title}, {self.why!r}")
        if self.retry_on in (AgainOn.MAINTAINER, AgainOn.PERSON):
            raise ValueError(f"an agent's work never waits for a person's step: {self.ref}")
        if (self.retry_on is None) is not (self.retry_when is None):
            raise ValueError(f"work says in words exactly what it waits for: {self.ref}, {self.retry_when!r}")
        if self.retry_on is AgainOn.TIME and self.retry_at is None:
            raise ValueError(f"work taken again at a time has it: {self.ref}")
        if self.retry_at is not None and self.retry_on in (None, AgainOn.NOW):
            raise ValueError(f"only work the gate waits to take again has a time: {self.ref}")
        by = TakenBy.NOBODY if self.retry_on is AgainOn.CHANGE else TakenBy.GATE
        if self.retry_on is not None and self.taken_by is not by:
            raise ValueError(f"{self.retry_on} goes with {by}, got {self.taken_by}: {self.ref}")
        if self.ref is None and not self.title:
            raise ValueError("work about no item says in its title what it is about")


def split[T, K: StrEnum](found: Sequence[T], kinds: type[K], of: Callable[[T], K]) -> dict[str, int]:
    """How many of found each kind has, in the kinds' order, none for a kind without one"""
    counted = {kind.value: sum(1 for one in found if of(one) is kind) for kind in kinds}
    return {kind: n for kind, n in counted.items() if n}


@dataclass(frozen=True, slots=True)
class WaitsOnYou:
    total: int
    by_action: Mapping[str, int]
    items: tuple[YourStep, ...]

    @classmethod
    def of(cls, found: Sequence[YourStep]) -> WaitsOnYou:
        return cls(len(found), split(found, StepAction, lambda s: s.action), tuple(found))


@dataclass(frozen=True, slots=True)
class WaitsOnOthers:
    total: int
    by_on: Mapping[str, int]
    items: tuple[OthersWait, ...]

    @classmethod
    def of(cls, found: Sequence[OthersWait]) -> WaitsOnOthers:
        return cls(len(found), split(found, On, lambda w: w.on), tuple(found))


@dataclass(frozen=True, slots=True)
class NextWork:
    """#4036: now and waits_for_retry split the total as by_kind does: what can be taken now, and what the gate waits
    to take again, which comes after it"""

    total: int
    by_kind: Mapping[str, int]
    now: int
    waits_for_retry: int
    items: tuple[Work, ...]

    @classmethod
    def of(cls, found: Sequence[Work]) -> NextWork:
        waiting = sum(1 for work in found if work.waits)
        kinds = split(found, WorkKind, lambda w: w.kind)
        return cls(len(found), kinds, len(found) - waiting, waiting, tuple(found))


@dataclass(frozen=True, slots=True)
class OpenWork:
    """The open items that serve a goal: an issue by triage's verdict, a pull request by its plan; and how many open
    items total may miss, since no read says all their goals (#4015)"""

    total: int
    refs: tuple[ItemRef, ...]
    unread: int = 0


@dataclass(frozen=True, slots=True)
class UnplacedItems:
    """#4040 (S-009-68): the open items no read here places, all of them whatever the limit, the newest first"""

    total: int
    refs: tuple[ItemRef, ...]

    def __post_init__(self) -> None:
        if self.total != len(self.refs):
            raise ValueError(f"unplaced names each item it counts: {self.total} and {len(self.refs)} refs")

    @classmethod
    def of(cls, refs: Iterable[ItemRef]) -> UnplacedItems:
        found = tuple(sorted(dict.fromkeys(refs), key=lambda ref: -ref.number))
        return cls(len(found), found)


@dataclass(frozen=True, slots=True)
class Goal:
    id: str
    title: str
    state: GoalState
    reading: str | None
    by: str | None
    open_work: OpenWork | None


@dataclass(frozen=True, slots=True)
class LastLanded:
    ref: ItemRef
    title: str | None
    at: dt.datetime
    recorded_at: dt.datetime | None = None  # #4028: when the gate wrote the record it comes from


class ProblemKind(StrEnum):
    """What a problem or a notice is about (#4016)"""

    RELEASE = "release"
    ENVIRONMENT = "environment"
    INCIDENT = "incident"
    DEFAULT_BRANCH = "default_branch"
    MILESTONE = "milestone"
    STALLED_ITEM = "stalled_item"
    SET_ASIDE_ITEM = "set_aside_item"
    RETRIED_ITEM = "retried_item"
    SESSION_WITHOUT_GITHUB = "session_without_github"
    GATE = "gate"
    GATE_PAUSED = "gate_paused"
    SESSIONS = "sessions"
    GITHUB_APP = "github_app"
    SHIPMILL_VERSION = "shipmill_version"
    CHECKOUT = "checkout"
    PRUNE = "prune"
    SAVED_EDITS = "saved_edits"
    CONFIG_UPGRADE = "config_upgrade"
    CONFIG_KEY = "config_key"
    QUESTIONS_LIMIT = "questions_limit"
    AGENT_AS_PERSON = "agent_as_person"
    SHADOWED_SKILL = "shadowed_skill"
    DELIVERY_MEASURE = "delivery_measure"
    FAILED_READ = "failed_read"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Problem:
    kind: ProblemKind
    what: str
    fix: str | None = None
    refs: tuple[ItemRef, ...] = ()
    retry_at: dt.datetime | None = None  # #4028: when the first of refs is tried again


@dataclass(frozen=True, slots=True)
class Machinery:
    ok: bool
    problems: tuple[Problem, ...]
    notices: tuple[Problem, ...]

    @classmethod
    def of(cls, problems: Iterable[Problem], notices: Iterable[Problem]) -> Machinery:
        """Each problem and notice once"""
        found, beside = tuple(dict.fromkeys(problems)), tuple(dict.fromkeys(notices))
        return cls(not found, found, beside)


def shortened(text: str, limit: int = TITLE_LIMIT) -> str:
    """text on one line, cut at a word when it is longer than limit"""
    line = " ".join(text.split())
    return line if len(line) <= limit else f"{line[: limit - 1].rsplit(' ', 1)[0]}…"


SAID_ACTION: Mapping[StepAction, str] = {
    StepAction.ANSWER: "to answer",
    StepAction.MERGE: "to merge",
    StepAction.APPROVE_PROMOTION: "to promote",
    StepAction.LIFT_HOLD: "to lift",
    StepAction.DO: "to do",
    StepAction.ACCEPT: "to accept",
}
SAID_WORK: Mapping[WorkKind, str] = {
    WorkKind.LAND: "to land",
    WorkKind.TRIAGE: "to triage",
    WorkKind.BUILD: "to build",
    WorkKind.VERIFY: "to verify",
    WorkKind.PLAN: "to plan",
}


def counted[K: StrEnum](found: Mapping[str, int], said: Mapping[K, str]) -> str:
    return ", ".join(f"{found[kind.value]} {words}" for kind, words in said.items() if kind.value in found)


@dataclass(frozen=True, slots=True)
class Report:
    """The whole answer, its groups with every item. `cut` gives the one that is printed"""

    repo: str
    running: tuple[LiveRun, ...]
    waits_on_you: WaitsOnYou
    waits_on_others: WaitsOnOthers
    next: NextWork
    goals: tuple[Goal, ...]
    last_landed: LastLanded | None
    releases: Releases
    machinery: Machinery
    unread: tuple[Gap, ...]
    folded: int
    unplaced: UnplacedItems
    default_branch: DefaultBranch
    skipped: tuple[Gap, ...] = ()  # left out on purpose, so no part of unread
    oldest_fact_at: dt.datetime | None = field(default=None, compare=False)

    @property
    def complete(self) -> bool:
        return not self.unread and not self.unplaced.total

    @property
    def verdict(self) -> StatusVerdict:
        if self.machinery.problems:
            return StatusVerdict.STUCK
        if self.waits_on_you.total:
            return StatusVerdict.WAITS_ON_YOU
        if self.running:
            return StatusVerdict.WORKING
        if self.next.total:
            return StatusVerdict.READY
        return StatusVerdict.IDLE if self.complete else StatusVerdict.UNKNOWN

    @property
    def summary(self) -> str:
        """The verdict's reason in one line"""
        yours = counted(self.waits_on_you.by_action, SAID_ACTION)
        match self.verdict:
            case StatusVerdict.STUCK:
                first, more = shortened(self.machinery.problems[0].what), len(self.machinery.problems) - 1
                return f"{first}; and {more} more" if more else first
            case StatusVerdict.WAITS_ON_YOU:
                return yours
            case StatusVerdict.WORKING:
                run, more = self.running[0], len(self.running) - 1
                on = f" on {', '.join(map(str, run.refs))}" if run.refs else ""
                return f"{run.title}{on}; and {more} more" if more else f"{run.title}{on}"
            case StatusVerdict.READY:
                return counted(self.next.by_kind, SAID_WORK)
            case StatusVerdict.IDLE:
                return "nothing to do"
            case StatusVerdict.UNKNOWN:
                parts = [gap.what for gap in self.unread]
                unplaced = self.unplaced.total
                parts += [f"{unplaced} open items not placed"] if unplaced else []
                return f"nothing to do in what was read; not read: {', '.join(parts)}"

    @property
    def action(self) -> bool:
        """Whether something waits to be done, by the maintainer or an agent, which sets exit 1"""
        return bool(self.machinery.problems or self.waits_on_you.total or self.next.total)

    def cut(self, limit: Limit) -> Report:
        """The answer with at most limit items in each group, every total as it was"""
        if limit is not None and limit < 0:
            raise ValueError(f"a limit is 0 or more, got {limit}")

        def works(goal: Goal) -> Goal:
            work = goal.open_work
            return goal if work is None else replace(goal, open_work=replace(work, refs=work.refs[:limit]))

        return replace(
            self,
            waits_on_you=replace(self.waits_on_you, items=self.waits_on_you.items[:limit]),
            waits_on_others=replace(self.waits_on_others, items=self.waits_on_others.items[:limit]),
            next=replace(self.next, items=self.next.items[:limit]),
            goals=tuple(works(goal) for goal in self.goals),
        )


def freed(waits: Mapping[ItemRef, Iterable[ItemRef]]) -> dict[ItemRef, int]:
    """How many of the open items wait behind each item, through any number of links: waits gives what each open item
    waits on. An item in a loop counts the others of the loop, never itself"""
    behind: dict[ItemRef, set[ItemRef]] = {}
    for ref, on in waits.items():
        for target in on:
            if target != ref:
                behind.setdefault(target, set()).add(ref)
    found = {}
    for start in behind:
        seen: set[ItemRef] = set()
        todo = list(behind[start])
        while todo:
            ref = todo.pop()
            if ref != start and ref not in seen:
                seen.add(ref)
                todo.extend(behind.get(ref, ()))
        found[start] = len(seen)
    return found
