"""The product's direction, `docs/product.md` (spec 024), read by one reader (spec 169 section 5):
`read` holds the whole grammar, strictly, as `shipmill product check` does, and names every break
with its file, its line and the rule.

A level-one heading names the product, then the five sections come in order, the four list
sections holding only `- <prefix>-<n>: <text>` items. A section may move to its own file under
docs/product/ through a single `See [<section>](product/<file>.md).` line. A goal may carry one
measure line right under it (spec 027) and one serves line under that (spec 071), and its text is a
goal, a standing measure or of neither kind (spec 105); a goal may have ended (spec 106).

The caller gives the files' texts, from a checkout, a commit or GitHub, so this module reads no file
and runs no git. What needs more than the texts stays with the caller, over `DirectionReading.served`:
whether this repo may carry a serves line, and whether the product's home lists the goal it names.

`read_own` adds the first of them, for `product check` and the edits of `ops.direction_edit`"""

import datetime as dt
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import NUMBER
from shipmill.domain.items.goal import END_FORM, GoalEnd
from shipmill.domain.items.goal import GoalKind as GoalKind
from shipmill.domain.items.goal import Horizon as Horizon
from shipmill.policy.agents import ProductConfig
from shipmill.policy.table import CONFIG_PATH

DIRECTION = PurePosixPath("docs/product.md")
_MOVED_DIR = "product"  # moved sections live in docs/product/, linked relative to docs/

_N = rf"(?a:{NUMBER})"  # an id's number: ASCII digits, 18 at most, so a longer one is no item and never raises
_HEADING = re.compile(r"^(?P<hashes>#{1,6})(?:[ \t]+(?P<title>.*))?$")
_ITEM = re.compile(rf"^- (?P<prefix>[A-Za-z]+)-(?P<number>{_N}): (?P<text>\S.*)$")
_ID = re.compile(rf"(?P<prefix>[A-Z])-(?P<number>{_N})")
_SEE = re.compile(r"^See \[")
_MOVED = re.compile(r"^See \[(?P<label>[^\]]+)\]\(product/(?P<file>[A-Za-z0-9][A-Za-z0-9_-]*\.md)\)\.$")
_MEASURE_LIKE = re.compile(r"^\s*measure:")  # any line that tries to be a measure line
_MEASURE_LINE = re.compile(r"^  measure: (?P<text>\S.*)$")
_MEASURE_PARTS = re.compile(r"^(?P<metric>\S+) (?P<comparison>\S+) (?P<target>\S+)$")
_TARGET = re.compile(r"^(?P<number>[0-9]+(?:\.[0-9]+)?)(?P<unit>/week|h|d|%)$")
_MEASURE_FORM = "`  measure: <metric> <comparison> <target>`"
_SERVES_LIKE = re.compile(r"^\s*serves:")  # any line that tries to be a serves line
_SERVES_LINE = re.compile(r"^  serves: (?P<text>\S.*)$")
_SERVES_FORM = "`  serves: G-n[, G-n ...]`"
_GOAL_ID = re.compile(rf"G-{_N}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CHECK, _BY = ". Check: ", ". By: "  # a goal's labels, case-sensitive and spaced as written
_HELD, _THRESHOLD, _SOURCE = "Held: ", ". Threshold: ", ". Source: "  # a measure's
_MET, _DROPPED = ". Met: ", ". Dropped: "  # a goal's end, the maintainer's record (spec 106)


class Unit(StrEnum):
    """The unit a measure's target is held in, the one `script metrics` reports its value in"""

    HOURS = "hours"
    RATIO = "ratio"
    PER_WEEK = "per week"

    @property
    def forms(self) -> str:
        """How a target in this unit is written"""
        return _UNIT_FORMS[self]


_UNIT_FORMS = {Unit.HOURS: "`<n>h` or `<n>d`", Unit.RATIO: "`<n>%`", Unit.PER_WEEK: "`<n>/week`"}
_SUFFIX_UNITS = {"h": Unit.HOURS, "d": Unit.HOURS, "%": Unit.RATIO, "/week": Unit.PER_WEEK}


class Metric(StrEnum):
    """The fixed registry of spec 027: each a value `script metrics` prints and
    `domain/measures/weekly.py` computes. A metric joins only together with the code there that computes it"""

    DEPLOY_FREQUENCY = "deploy_frequency"  # Deploy frequency
    LEAD_TIME_MEDIAN = "lead_time_median"  # Lead time for changes, median
    LEAD_TIME_P90 = "lead_time_p90"  # Lead time for changes, p90
    CHANGE_FAILURE_RATE = "change_failure_rate"  # Change failure rate
    TIME_TO_RESTORE_MEDIAN = "time_to_restore_median"  # Time to restore, median
    ISSUE_TO_RELEASE_MEDIAN = "issue_to_release_median"  # Issue to release, median
    ISSUE_TO_RELEASE_P90 = "issue_to_release_p90"  # Issue to release, p90
    HUMAN_TOUCH = "human_touch"  # Human touch
    AGENT_SHARE = "agent_share"  # Agent share
    # Decided work GitHub credits to its deciders (spec 109)
    DECIDED_CREDITED = "decided_credited"  # Decided work credited
    DECIDED_WRITTEN_AS_DECIDER = "decided_written_as_decider"  # Decided work written as the decider
    # Issue to release by stage (spec 066)
    ISSUE_TO_AGENT_COMMENT_MEDIAN = "issue_to_agent_comment_median"  # Issue to first agent comment
    ISSUE_TO_AGENT_COMMENT_P90 = "issue_to_agent_comment_p90"
    ISSUE_TO_PR_MEDIAN = "issue_to_pr_median"  # Issue to PR opened
    ISSUE_TO_PR_P90 = "issue_to_pr_p90"
    ISSUE_TO_PR_PERSON_MEDIAN = "issue_to_pr_person_median"  # Issue to PR opened, person-filed
    ISSUE_TO_PR_PERSON_P90 = "issue_to_pr_person_p90"
    ISSUE_TO_PR_AGENT_MEDIAN = "issue_to_pr_agent_median"  # Issue to PR opened, agent-filed
    ISSUE_TO_PR_AGENT_P90 = "issue_to_pr_agent_p90"
    PR_TO_MERGE_MEDIAN = "pr_to_merge_median"  # PR opened to merged
    PR_TO_MERGE_P90 = "pr_to_merge_p90"
    MERGE_TO_RELEASE_MEDIAN = "merge_to_release_median"  # Merged to release
    MERGE_TO_RELEASE_P90 = "merge_to_release_p90"
    # Agent quality (spec 078)
    FIRST_PASS_MERGE_RATE = "first_pass_merge_rate"  # First-pass merge rate
    PLAN_MATCH = "plan_match"  # Plan match
    REVIEW_TIME_MEDIAN = "review_time_median"  # Review time, median
    REVIEW_TIME_P90 = "review_time_p90"  # Review time, p90

    @property
    def unit(self) -> Unit:
        return _METRIC_UNITS[self]


_METRIC_UNITS = {
    Metric.DEPLOY_FREQUENCY: Unit.PER_WEEK,
    Metric.LEAD_TIME_MEDIAN: Unit.HOURS,
    Metric.LEAD_TIME_P90: Unit.HOURS,
    Metric.CHANGE_FAILURE_RATE: Unit.RATIO,
    Metric.TIME_TO_RESTORE_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_RELEASE_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_RELEASE_P90: Unit.HOURS,
    Metric.HUMAN_TOUCH: Unit.RATIO,
    Metric.AGENT_SHARE: Unit.RATIO,
    Metric.DECIDED_CREDITED: Unit.RATIO,
    Metric.DECIDED_WRITTEN_AS_DECIDER: Unit.RATIO,
    Metric.ISSUE_TO_AGENT_COMMENT_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_AGENT_COMMENT_P90: Unit.HOURS,
    Metric.ISSUE_TO_PR_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_PR_P90: Unit.HOURS,
    Metric.ISSUE_TO_PR_PERSON_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_PR_PERSON_P90: Unit.HOURS,
    Metric.ISSUE_TO_PR_AGENT_MEDIAN: Unit.HOURS,
    Metric.ISSUE_TO_PR_AGENT_P90: Unit.HOURS,
    Metric.PR_TO_MERGE_MEDIAN: Unit.HOURS,
    Metric.PR_TO_MERGE_P90: Unit.HOURS,
    Metric.MERGE_TO_RELEASE_MEDIAN: Unit.HOURS,
    Metric.MERGE_TO_RELEASE_P90: Unit.HOURS,
    Metric.FIRST_PASS_MERGE_RATE: Unit.RATIO,
    Metric.PLAN_MATCH: Unit.RATIO,
    Metric.REVIEW_TIME_MEDIAN: Unit.HOURS,
    Metric.REVIEW_TIME_P90: Unit.HOURS,
}


class Comparison(StrEnum):
    LESS = "<"
    AT_MOST = "<="
    MORE = ">"
    AT_LEAST = ">="


@dataclass(frozen=True, slots=True)
class Measure:
    """A goal's measure: its metric, the comparison, and the target in the metric's unit
    (`1d` is 24 hours, `20%` a ratio of 0.2); `text` is the line as written after `measure: `"""

    metric: Metric
    comparison: Comparison
    target: float
    text: str

    @property
    def unit(self) -> Unit:
        return self.metric.unit

    @classmethod
    def parse(cls, text: str) -> Measure:
        """`<metric> <comparison> <target>`, single spaces between; refused naming the rule"""
        parts = _MEASURE_PARTS.fullmatch(text)  # `$` alone would let a trailing newline through
        if parts is None:
            raise ShipmillError(f"a measure is `<metric> <comparison> <target>`, single spaces between; got {text!r}")
        known = {m.value for m in Metric}
        if parts["metric"] not in known:
            names = ", ".join(m.value for m in Metric)
            raise ShipmillError(f"`{parts['metric']}` is not a known metric; they are {names}")
        metric = Metric(parts["metric"])
        if parts["comparison"] not in {c.value for c in Comparison}:
            listed = ", ".join(f"`{c.value}`" for c in Comparison)
            raise ShipmillError(f"`{parts['comparison']}` is not a comparison; it is one of {listed}")
        target = _TARGET.match(parts["target"])
        if target is None or _SUFFIX_UNITS[target["unit"]] is not metric.unit:
            raise ShipmillError(
                f"`{metric}` takes a target in {metric.unit.forms}, a non-negative number; got `{parts['target']}`"
            )
        number = float(target["number"])
        if metric.unit is Unit.RATIO and number > 100:
            raise ShipmillError(f"a percentage lies between 0 and 100; got `{parts['target']}`")
        return cls(metric, Comparison(parts["comparison"]), _in_unit(number, target["unit"]), text)

    def __str__(self) -> str:
        return f"  measure: {self.text}"


def _in_unit(number: float, suffix: str) -> float:
    """A target as written, in its metric's unit: days in hours, a percentage as a ratio"""
    match suffix:
        case "d":
            return number * 24
        case "%":
            return number / 100
        case _:
            return number


def parse_end(text: str) -> GoalEnd:
    """A goal's end sentence, `. Met: <date>` or `. Dropped: <date>: <reason>`, the date a valid
    calendar date: the one reader of its grammar, which builds `domain.items.goal.GoalEnd` (M-1)"""
    label = _MET if text.startswith(_MET) else _DROPPED
    rest = text[len(label) :]
    written, reason = rest, ""
    if label == _MET and _DROPPED in rest:
        raise ShipmillError(f"a goal ends met or dropped, not both; a goal ends {END_FORM}")
    if label == _DROPPED:  # `<date>: <reason>`; a date with no reason, colon or not, names none
        written, _, reason = rest.partition(": ")
        written = written.removesuffix(":")
    day = end_day(written)
    if label == _DROPPED and not reason.strip():
        raise ShipmillError(f"a dropped goal names its reason; a goal ends {END_FORM}")
    return GoalEnd(day, reason if label == _DROPPED else None)


def end_day(written: str) -> dt.date:
    """An end's date, `YYYY-MM-DD` and a valid calendar date"""
    if _DATE.fullmatch(written) is None:
        raise ShipmillError(f"`{written}` is no date `YYYY-MM-DD`; a goal ends {END_FORM}")
    try:
        return dt.date.fromisoformat(written)
    except ValueError:
        raise ShipmillError(f"`{written}` is not a calendar date; a goal ends {END_FORM}") from None


# Where a goal's end starts: the first `. Met: ` or `. Dropped: ` right after `. By: <horizon>`,
# so an outcome or a check may hold either label, and a dropped goal's reason any text
_ENDS_AT = re.compile(r"\. By: (?:[0-9]{4}-[0-9]{2}-[0-9]{2}|v?[0-9]+\.[0-9]+\.[0-9]+)(?=\. (?:Met|Dropped): )")
# An end sentence anywhere, with its date: on a text that isn't a goal of kind goal, refused
_ANY_END = re.compile(r"\. (?:Met|Dropped): [0-9]{4}-[0-9]{2}-[0-9]{2}")


def _split_end(text: str) -> tuple[str, GoalEnd | None]:
    """A goal's text before its end sentence, and the end, the sentence right after its horizon;
    refused when it is malformed or names both. Text with no end reads as a whole"""
    found = _ENDS_AT.search(text)
    if found is None:
        return text, None
    return text[: found.end()], parse_end(text[found.end() :])


@dataclass(frozen=True, slots=True)
class GoalForm:
    """A goal of kind goal: `<outcome>. Check: <check>. By: <horizon>`, read by splitting at the
    first `. Check: ` and the last `. By: `, so the outcome and the check may hold a period; it may
    end with one more sentence, `. Met: <date>` or `. Dropped: <date>: <reason>` (spec 106)"""

    outcome: str
    check: str
    by: Horizon
    end: GoalEnd | None = None

    def __post_init__(self) -> None:
        written = f"{self.outcome}{_CHECK}{self.check}{_BY}{self.by}"
        if _kind(written) is not GoalKind.GOAL or _goal_parts(written) != (self.outcome, self.check, self.by.text):
            raise ShipmillError(f"`{written}` doesn't read back as this goal; a goal is {GoalKind.GOAL.form}")
        if _ENDS_AT.search(written) is not None:
            raise ShipmillError(f"`{written}` holds an end before its own; a goal ends {END_FORM}")

    @property
    def kind(self) -> GoalKind:
        return GoalKind.GOAL

    def __str__(self) -> str:
        return f"{self.outcome}{_CHECK}{self.check}{_BY}{self.by}{'' if self.end is None else f'. {self.end}'}"


@dataclass(frozen=True, slots=True)
class MeasureForm:
    """A goal of kind measure: `Held: <statement>. Threshold: <threshold>. Source: <source>`,
    read by splitting at the first `. Threshold: ` and the last `. Source: `"""

    held: str
    threshold: str
    source: str

    def __post_init__(self) -> None:
        written = str(self)
        if _kind(written) is not GoalKind.MEASURE or _measure_parts(written) != (
            self.held,
            self.threshold,
            self.source,
        ):
            raise ShipmillError(f"`{written}` doesn't read back as this measure; a measure is {GoalKind.MEASURE.form}")

    @property
    def kind(self) -> GoalKind:
        return GoalKind.MEASURE

    def __str__(self) -> str:
        return f"{_HELD}{self.held}{_THRESHOLD}{self.threshold}{_SOURCE}{self.source}"


def read_goal(text: str) -> GoalForm | MeasureForm | None:
    """A goal's text read for its kind (spec 105): its goal form, its measure form, or None for a
    text with neither form's labels; refused (ShipmillError) naming what is wrong and the form it
    takes, the rule `product check` gives after the goal's id"""
    head, end = _split_end(text)
    if end is None and _ANY_END.search(text) is not None and _kind(text) is not GoalKind.GOAL:
        raise ShipmillError(f"only a goal of kind goal ends met or dropped; a goal is {GoalKind.GOAL.form}")
    match _kind(head):
        case GoalKind.GOAL:
            outcome, check, horizon = _goal_parts(head)
            try:
                by = Horizon.parse(horizon)
            except ShipmillError as exc:
                raise ShipmillError(f"{exc}; a goal is {GoalKind.GOAL.form}") from None
            return GoalForm(outcome, check, by, end)
        case GoalKind.MEASURE:
            return MeasureForm(*_measure_parts(text))
        case None:
            return None


def _kind(text: str) -> GoalKind | None:
    """The kind a goal's labels give it; refused when it holds both forms' labels"""
    goal = _CHECK in text or _BY in text
    measure = text.startswith(_HELD) or _THRESHOLD in text or _SOURCE in text
    if goal and measure:
        raise ShipmillError(
            "the text holds both a goal's labels (`. Check: `, `. By: `) and a measure's (`Held: `, "
            f"`. Threshold: `, `. Source: `); a goal is {GoalKind.GOAL.form}, a measure is {GoalKind.MEASURE.form}"
        )
    if text.startswith(_HELD):
        return GoalKind.MEASURE
    return GoalKind.GOAL if goal else None


def _goal_parts(text: str) -> tuple[str, str, str]:
    """The outcome, the check, and the horizon as written: split at the first `. Check: ` and
    the last `. By: `, each non-empty"""
    form = GoalKind.GOAL.form
    check_at, by_at = text.find(_CHECK), text.rfind(_BY)
    if check_at < 0:
        raise ShipmillError(f"`. By: ` with no `. Check: ` before it; a goal is {form}")
    if by_at < check_at:
        raise ShipmillError(f"`. Check: ` with no `. By: ` after it; a goal is {form}")
    parts = text[:check_at], text[check_at + len(_CHECK) : by_at], text[by_at + len(_BY) :]
    for name, part in zip(("outcome", "check", "horizon"), parts, strict=True):
        if not part.strip():
            raise ShipmillError(f"its {name} is empty; a goal is {form}")
    return parts


def _measure_parts(text: str) -> tuple[str, str, str]:
    """The statement, the threshold, and the source as written: after `Held: `, split at the
    first `. Threshold: ` and the last `. Source: `, each non-empty"""
    form = GoalKind.MEASURE.form
    threshold_at, source_at = text.find(_THRESHOLD), text.rfind(_SOURCE)
    if threshold_at < 0 or source_at < threshold_at:
        raise ShipmillError(f"`Held: ` with no `. Threshold: ` and then `. Source: ` after it; a measure is {form}")
    parts = (
        text[len(_HELD) : threshold_at],
        text[threshold_at + len(_THRESHOLD) : source_at],
        text[source_at + len(_SOURCE) :],
    )
    for name, part in zip(("statement", "threshold", "source"), parts, strict=True):
        if not part.strip():
            raise ShipmillError(f"its {name} is empty; a measure is {form}")
    return parts


class Prefix(StrEnum):
    """The prefix of an item's id, one per list section"""

    USER = "U"
    GOAL = "G"
    NON_GOAL = "N"
    QUALITY = "Q"


class Section(StrEnum):
    """A level-two heading of the direction, in the file's order; the value is the heading"""

    MISSION = "Mission"
    USERS = "Users"
    GOALS = "Goals"
    NON_GOALS = "Non-goals"
    QUALITY = "Quality bar"

    @property
    def prefix(self) -> Prefix | None:
        """The prefix its items carry; None for Mission, which is prose"""
        return _PREFIXES.get(self)

    @property
    def key(self) -> str:
        """Its key in the JSON of `product show`"""
        return _KEYS[self]

    @property
    def option(self) -> str:
        """How `--section` names it"""
        return _KEYS[self].replace("_", "-")

    @classmethod
    def named(cls, option: str) -> Section:
        for section in cls:
            if section.option == option:
                return section
        names = ", ".join(s.option for s in cls)
        raise ShipmillError(f"a direction section is one of {names}; got {option!r}")

    @property
    def required(self) -> bool:
        """Users, Goals, and Quality bar hold at least one item; Non-goals may be empty"""
        return self in (Section.USERS, Section.GOALS, Section.QUALITY)


_PREFIXES = {
    Section.USERS: Prefix.USER,
    Section.GOALS: Prefix.GOAL,
    Section.NON_GOALS: Prefix.NON_GOAL,
    Section.QUALITY: Prefix.QUALITY,
}
_KEYS = {
    Section.MISSION: "mission",
    Section.USERS: "users",
    Section.GOALS: "goals",
    Section.NON_GOALS: "non_goals",
    Section.QUALITY: "quality",
}
_ORDER = ", ".join(s.value for s in Section)


@dataclass(frozen=True, slots=True, order=True)
class ItemId:
    """An item's id, such as G-3: numbered from 1 within its prefix, never reused"""

    prefix: Prefix
    number: int

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ShipmillError(f"an item id's number starts at 1; got {self.prefix}-{self.number}")

    @classmethod
    def parse(cls, text: str) -> ItemId:
        m = _ID.fullmatch(text)
        known = {p.value for p in Prefix}
        if m is None or m["prefix"] not in known:
            raise ShipmillError(f"an item id is U-n, G-n, N-n, or Q-n with n from 1, such as G-3; got {text!r}")
        return cls(Prefix(m["prefix"]), int(m["number"]))

    def __str__(self) -> str:
        return f"{self.prefix}-{self.number}"


@dataclass(frozen=True, slots=True)
class Serves:
    """The goals of the product's home direction a component goal serves (spec 071): goal
    ids, at least one, none twice, in the order written"""

    goals: tuple[ItemId, ...]

    def __post_init__(self) -> None:
        if not self.goals:
            raise ShipmillError("a serves line names at least one goal id, such as G-2")
        for goal in self.goals:
            if goal.prefix is not Prefix.GOAL:
                raise ShipmillError(f"a serves line names goal ids, G-n; got {goal}")
        seen: set[ItemId] = set()
        for goal in self.goals:
            if goal in seen:
                raise ShipmillError(f"a serves line names {goal} twice; it names each goal once")
            seen.add(goal)

    @classmethod
    def parse(cls, text: str) -> Serves:
        """`G-n[, G-n ...]`, a comma and one space between; refused naming the rule"""
        return cls.of(text.split(", "))

    @classmethod
    def of(cls, ids: Sequence[str]) -> Serves:
        """The goal ids as given, each `G-n`; refused naming the rule"""
        for id in ids:
            if _GOAL_ID.fullmatch(id) is None:
                raise ShipmillError(
                    f"a serves line names goal ids, `G-n` with n from 1, a comma and one space between; got {id!r}"
                )
        return cls(tuple(ItemId.parse(id) for id in ids))

    def ids(self) -> list[str]:
        return [str(goal) for goal in self.goals]

    def __str__(self) -> str:
        return f"  serves: {', '.join(self.ids())}"


@dataclass(frozen=True, slots=True)
class DirectionItem:
    id: ItemId
    text: str
    measure: Measure | None = None  # only a goal carries one (spec 027)
    serves: Serves | None = None  # only a component's goal carries one (spec 071)

    @property
    def form(self) -> GoalForm | MeasureForm | None:
        """A goal's text read for its kind (spec 105); None for a goal of neither kind and for
        every other item, whose text is not read for one. Refused (ShipmillError) for a goal
        `product check` refuses, which a direction that was read never holds"""
        return read_goal(self.text) if self.id.prefix is Prefix.GOAL else None

    def __str__(self) -> str:
        return f"{self.id}: {self.text}"


@dataclass(frozen=True, slots=True)
class Problem:
    """A rule the direction breaks: the file (relative to the repo), its line, and the rule"""

    path: PurePosixPath
    line: int
    rule: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}"


@dataclass(frozen=True, slots=True)
class Direction:
    name: str
    mission: str  # the prose as written, its line breaks kept
    users: tuple[DirectionItem, ...]
    goals: tuple[DirectionItem, ...]
    non_goals: tuple[DirectionItem, ...]
    quality: tuple[DirectionItem, ...]

    def items(self, section: Section) -> tuple[DirectionItem, ...]:
        match section:
            case Section.MISSION:
                raise ShipmillError("Mission is prose; it holds no items")
            case Section.USERS:
                return self.users
            case Section.GOALS:
                return self.goals
            case Section.NON_GOALS:
                return self.non_goals
            case Section.QUALITY:
                return self.quality

    def all_items(self) -> tuple[DirectionItem, ...]:
        return self.users + self.goals + self.non_goals + self.quality


class OutsideRepo(ShipmillError):
    """A file of the direction is a link out of the folder it belongs in: its text is never read,
    so no problem quotes it. A `Text` raises it"""


Text = Callable[[str], str | None]
"""A file's text by its path in the repo, None when there is no such file, `OutsideRepo` for a link
out of its folder"""


@dataclass(frozen=True, slots=True)
class Served:
    """A well-formed serves line and where it is (spec 071), for the checks that need the config
    or the product's home"""

    path: PurePosixPath
    line: int
    serves: Serves


Line = tuple[int, str]  # a line number from 1 and the line, trailing whitespace stripped


@dataclass(slots=True)
class Body:
    """A section's lines, in the file a moved one moved to"""

    path: PurePosixPath
    heading: int  # the line of its level-two heading
    lines: list[Line]  # blank ones included

    def filled(self) -> list[Line]:
        return [(n, line) for n, line in self.lines if line]

    def line_of(self, id: ItemId) -> int | None:
        """The number of the item's line in its file; None when the section doesn't hold it"""
        for number, line in self.filled():
            m = _ITEM.match(line)
            if m is not None and int(m["number"]) == id.number:
                return number
        return None


@dataclass(frozen=True, slots=True)
class DirectionReading:
    """What `read` found: the direction, None when it breaks a rule, every break in the order
    read, the serves lines, and each section's lines, for an edit"""

    direction: Direction | None
    problems: tuple[Problem, ...]
    served: tuple[Served, ...]
    bodies: Mapping[Section, Body]


def read(text: Text, at: str | None = None) -> DirectionReading:
    """The direction whose files `text` gives, moved sections followed, with every rule it breaks;
    a break never raises. `at` names the commit or ref the files are from, for the refusal of a
    missing one; None for a working tree"""
    parser = _Parser(text, at)
    direction = parser.direction()
    return DirectionReading(
        None if parser.problems else direction, tuple(parser.problems), tuple(parser.served), parser.bodies
    )


def unserved(product: ProductConfig | None) -> str | None:
    """Why this repo's goals can't carry a serves line, by its [product] section (S-071-2); None in a
    component, which names its product's home (spec 038)"""
    if product is not None and product.component:
        return None
    if product is not None:  # [product] repos: the home itself
        return (
            "a serves line names the product goals a component's goal serves; this repo is the product's home "
            f"([product] repos in {CONFIG_PATH}), which serves no product above it"
        )
    return (
        f"a serves line names the product goals a component's goal serves; {CONFIG_PATH} sets no "
        "[product] home, so this repo is in no product"
    )


def misplaced(reading: DirectionReading, product: Callable[[], ProductConfig | None]) -> tuple[Problem, ...]:
    """S-071-2: each serves line of a repo that may carry none; product, the config's [product], is
    read only when a goal carries one"""
    reason = unserved(product()) if reading.served else None
    return (
        () if reason is None else tuple(Problem(s.path, s.line, f"{reason}; delete the line") for s in reading.served)
    )


def read_own(text: Text, product: Callable[[], ProductConfig | None], at: str | None = None) -> DirectionReading:
    """`read` for the repo's own direction, each serves line it may not carry a problem too (S-071-2)"""
    found = read(text, at)
    more = misplaced(found, product)
    return replace(found, direction=None, problems=(*found.problems, *more)) if more else found


class _Parser:
    def __init__(self, text: Text, at: str | None) -> None:
        self.text = text
        self.at = at
        self.problems: list[Problem] = []
        self.seen: dict[ItemId, str] = {}  # the file:line each id first appears on, for a duplicate's message
        self.bodies: dict[Section, Body] = {}  # each section's lines, in the file a moved one moved to
        self.served: list[Served] = []  # each well-formed serves line and where (spec 071)

    def fail(self, path: PurePosixPath, line: int, rule: str) -> None:
        self.problems.append(Problem(path, line, rule))

    def direction(self) -> Direction | None:
        try:
            text = self.text(DIRECTION.as_posix())
        except OutsideRepo:
            self.fail(DIRECTION, 1, f"a symlink out of {DIRECTION.parent}/; the direction is a file in the repo")
            return None
        if text is None:
            if self.at is None:
                self.fail(DIRECTION, 1, f"no such file; the direction is {DIRECTION}, in the grammar of spec 024")
            else:
                self.fail(DIRECTION, 1, f"no {DIRECTION} at {self.at}")
            return None
        name, bodies = self._sections(_split(text))
        parts: dict[Section, str | tuple[DirectionItem, ...]] = {}
        for section in Section:
            body = self._resolve(section, bodies[section]) if section in bodies else None
            if body is not None:
                self.bodies[section] = body
                parts[section] = self._section(section, body)
        if self.problems or name is None:
            return None
        mission = parts[Section.MISSION]
        assert isinstance(mission, str)
        items = {s: p for s, p in parts.items() if isinstance(p, tuple)}
        return Direction(
            name=name,
            mission=mission,
            users=items[Section.USERS],
            goals=items[Section.GOALS],
            non_goals=items[Section.NON_GOALS],
            quality=items[Section.QUALITY],
        )

    def _sections(self, lines: list[Line]) -> tuple[str | None, dict[Section, Body]]:
        """The product's name and each section's lines; headings out of the grammar are problems"""
        name: str | None = None
        bodies: dict[Section, Body] = {}
        order: list[tuple[int, Section]] = []
        current: Body | None = None
        skipping = False  # under a heading already reported, whose lines say nothing more
        unnamed = False  # the missing `# <product name>` is reported
        for number, line in lines:
            heading = _HEADING.match(line)
            if heading is not None:
                level, title = len(heading["hashes"]), (heading["title"] or "").strip()
                if level == 1:
                    if name is not None or bodies:
                        self.fail(DIRECTION, number, "a second level-one heading; the file has one, the product's name")
                    elif not title:
                        self.fail(DIRECTION, number, "the level-one heading names the product; it is empty")
                    else:
                        name = title
                    continue
                if name is None and not unnamed:
                    self.fail(DIRECTION, number, "the file starts with a level-one heading, `# <product name>`")
                    unnamed = True
                if level != 2:
                    self.fail(DIRECTION, number, f"{_quote(line)}: the direction has only its five level-two headings")
                    continue
                section = _section_named(title)
                if section is None:
                    self.fail(DIRECTION, number, f"{_quote(line)} is not a direction heading; they are {_ORDER}")
                    current, skipping = None, True
                    continue
                if section in bodies:
                    first = bodies[section].heading
                    self.fail(DIRECTION, number, f"`## {section.value}` again; it is already on line {first}")
                    current, skipping = None, True
                    continue
                current, skipping = Body(DIRECTION, number, []), False
                bodies[section] = current
                order.append((number, section))
                continue
            if current is not None:
                current.lines.append((number, line))  # blank lines too: they part Mission's paragraphs
                continue
            if not line or skipping:
                continue
            if name is None:
                if not unnamed:
                    self.fail(DIRECTION, number, "the file starts with a level-one heading, `# <product name>`")
                    unnamed = True
            else:
                self.fail(DIRECTION, number, "text before `## Mission`; the sections come right after the name")
                skipping = True
        if name is None and not unnamed:
            self.fail(DIRECTION, 1, "the file starts with a level-one heading, `# <product name>`")
        self._order(order, bodies, lines)
        return name, bodies

    def _order(self, order: list[tuple[int, Section]], bodies: dict[Section, Body], lines: list[Line]) -> None:
        sections = list(Section)
        latest: Section | None = None
        for number, section in order:
            if latest is not None and sections.index(section) < sections.index(latest):
                self.fail(
                    DIRECTION,
                    number,
                    f"`## {section.value}` comes after `## {latest.value}`; the sections go {_ORDER}",
                )
            elif latest is None or sections.index(section) > sections.index(latest):
                latest = section
        end = lines[-1][0] if lines else 1
        for index, section in enumerate(sections):
            if section in bodies:
                continue
            later = [bodies[s].heading for s in sections[index + 1 :] if s in bodies]
            self.fail(DIRECTION, later[0] if later else end, f"missing `## {section.value}`; the sections go {_ORDER}")

    def _resolve(self, section: Section, body: Body) -> Body | None:
        """The section's own lines, or those of the file it moved to; None when the link is broken"""
        filled = body.filled()
        if not any(_SEE.match(line) for _, line in filled):
            return body
        number, line = next((n, x) for n, x in filled if _SEE.match(x))
        if len(filled) > 1:
            self.fail(
                body.path, number, f"a moved section holds only its `See [...]` line; `## {section.value}` holds more"
            )
            return None
        moved = _MOVED.match(line)
        if moved is None:
            self.fail(
                body.path,
                number,
                f"a moved section's line is `See [{section.value}](product/<file>.md).`; got {_quote(line)}",
            )
            return None
        if moved["label"] != section.value:
            self.fail(body.path, number, f"the link names `{moved['label']}`; under `## {section.value}` it names it")
            return None
        relative = DIRECTION.parent / _MOVED_DIR / moved["file"]
        try:
            text = self.text(relative.as_posix())
        except OutsideRepo:
            self.fail(
                body.path, number, f"{relative} is a symlink out of {relative.parent}/; a moved section is a file there"
            )
            return None
        if text is None:
            at = "" if self.at is None else f" at {self.at}"
            self.fail(body.path, number, f"`## {section.value}` moved to {relative}, which doesn't exist{at}")
            return None
        return self._moved(section, relative, _split(text))

    def _moved(self, section: Section, path: PurePosixPath, lines: list[Line]) -> Body | None:
        body: Body | None = None
        for number, line in lines:
            if not line:
                if body is not None:
                    body.lines.append((number, line))
                continue
            heading = _HEADING.match(line)
            if body is None:
                if heading is None or len(heading["hashes"]) != 2 or _section_named(heading["title"]) is not section:
                    self.fail(path, number, f"a file `## {section.value}` moved to starts with it; got {_quote(line)}")
                    return None
                body = Body(path, number, [])
            elif heading is not None:
                self.fail(path, number, f"{_quote(line)}: a moved section's file holds only its own heading")
            elif _SEE.match(line):
                self.fail(path, number, "a moved section moves no further; its items sit in this file")
            else:
                body.lines.append((number, line))
        if body is None:
            self.fail(path, 1, f"the file is empty; a file `## {section.value}` moved to starts with it")
            return None
        return body

    def _section(self, section: Section, body: Body) -> str | tuple[DirectionItem, ...]:
        prefix = section.prefix
        if prefix is None:
            if not body.filled():
                self.fail(
                    body.path, body.heading, f"`## {section.value}` holds no text; it says what the product is for"
                )
            return "\n".join(line for _, line in body.lines).strip("\n")
        items: list[DirectionItem] = []
        broken = False  # a line failed, so an empty section says nothing more
        previous = _Previous.START
        for number, line in body.lines:
            if not line:
                previous = _Previous.BLANK
                continue
            if _MEASURE_LIKE.match(line):
                previous = self._measure(section, body, number, line, previous, items)
                continue
            if _SERVES_LIKE.match(line):
                previous = self._serves(section, body, number, line, previous, items)
                continue
            previous = _Previous.BROKEN
            m = _ITEM.match(line)
            broken = broken or m is None or m["prefix"] != prefix.value
            if m is None:
                self.fail(body.path, number, f"not an item of the form `- {prefix}-<n>: <text>`: {_quote(line)}")
                continue
            if m["prefix"] != prefix.value:
                self.fail(
                    body.path,
                    number,
                    f"`## {section.value}` holds {prefix}-n items; got {m['prefix']}-{m['number']}",
                )
                continue
            item = DirectionItem(ItemId(prefix, int(m["number"])), m["text"])
            first = self.seen.get(item.id)
            if first is not None:
                self.fail(body.path, number, f"{item.id} again; it is already on {first}")
                continue
            self.seen[item.id] = f"{body.path}:{number}"
            try:
                if prefix is Prefix.GOAL:  # S-105-2: a goal's text read for its kind, refused when malformed
                    read_goal(item.text)
            except ShipmillError as exc:
                self.fail(body.path, number, f"{item.id}: {exc}")
                broken = True
                continue
            items.append(item)
            previous = _Previous.ITEM
        if section.required and not items and not broken:
            self.fail(body.path, body.heading, f"`## {section.value}` holds no item; it needs at least one")
        return tuple(items)

    def _measure(
        self, section: Section, body: Body, number: int, line: str, previous: _Previous, items: list[DirectionItem]
    ) -> _Previous:
        """A measure line (spec 027): only right under a goal's item line, one per goal; the
        goal it measures gets it. Returns what the next line follows"""
        if section is not Section.GOALS:
            self.fail(body.path, number, f"a measure line sits only under a goal; `## {section.value}` holds none")
            return _Previous.BROKEN
        if previous is _Previous.BROKEN:  # under a line already reported
            return _Previous.BROKEN
        if previous is _Previous.MEASURED:
            self.fail(body.path, number, f"a second measure line under {items[-1].id}; a goal carries at most one")
            return _Previous.BROKEN
        if previous is _Previous.SERVED:
            self.fail(
                body.path,
                number,
                f"a measure line sits right under its goal's item line, above {items[-1].id}'s serves line",
            )
            return _Previous.BROKEN
        if previous is not _Previous.ITEM:
            where = "after a blank line" if previous is _Previous.BLANK else "before any goal"
            self.fail(body.path, number, f"a measure line sits right under its goal's item line; this one is {where}")
            return _Previous.BROKEN
        goal = items[-1]
        if isinstance(goal.form, GoalForm):
            self.fail(
                body.path,
                number,
                f"{goal.id} is a goal, which ends on its check, so it carries no measure line; a metric held for "
                f"good is a measure, {GoalKind.MEASURE.form}: rewrite {goal.id} as one, or delete the line",
            )
            return _Previous.MEASURED
        written = _MEASURE_LINE.match(line)
        if written is None:
            self.fail(
                body.path, number, f"a measure line is {_MEASURE_FORM}, indented by two spaces; got {_quote(line)}"
            )
            return _Previous.MEASURED
        try:
            measure = Measure.parse(written["text"])
        except ShipmillError as exc:
            self.fail(body.path, number, str(exc))
            return _Previous.MEASURED
        items[-1] = replace(items[-1], measure=measure)
        return _Previous.MEASURED

    def _serves(
        self, section: Section, body: Body, number: int, line: str, previous: _Previous, items: list[DirectionItem]
    ) -> _Previous:
        """A serves line (spec 071): only right under a goal's item line or its measure line,
        one per goal; the goal gets it. Returns what the next line follows"""
        if section is not Section.GOALS:
            self.fail(body.path, number, f"a serves line sits only under a goal; `## {section.value}` holds none")
            return _Previous.BROKEN
        if previous is _Previous.BROKEN:  # under a line already reported
            return _Previous.BROKEN
        if previous is _Previous.SERVED:
            self.fail(body.path, number, f"a second serves line under {items[-1].id}; a goal carries at most one")
            return _Previous.BROKEN
        if previous not in (_Previous.ITEM, _Previous.MEASURED):
            where = "after a blank line" if previous is _Previous.BLANK else "before any goal"
            self.fail(
                body.path,
                number,
                f"a serves line sits right under its goal's item line or its measure line; this one is {where}",
            )
            return _Previous.BROKEN
        written = _SERVES_LINE.match(line)
        if written is None:
            self.fail(body.path, number, f"a serves line is {_SERVES_FORM}, indented by two spaces; got {_quote(line)}")
            return _Previous.SERVED
        try:
            serves = Serves.parse(written["text"])
        except ShipmillError as exc:
            self.fail(body.path, number, str(exc))
            return _Previous.SERVED
        items[-1] = replace(items[-1], serves=serves)
        self.served.append(Served(body.path, number, serves))
        return _Previous.SERVED


class _Previous(StrEnum):
    """What the line before a list section's line was, for where a measure or serves line may sit"""

    START = "start"
    BLANK = "blank"
    ITEM = "item"
    MEASURED = "measured"  # a measure line, well formed or not
    SERVED = "served"  # a serves line, well formed or not (spec 071)
    BROKEN = "broken"  # a line already reported, or one no measure or serves line may follow


def _split(text: str) -> list[Line]:
    return [(n, line.rstrip()) for n, line in enumerate(text.splitlines(), start=1)]


def _section_named(title: str | None) -> Section | None:
    for section in Section:
        if section.value == title:
            return section
    return None


def _quote(line: str) -> str:
    return f"`{line}`" if "`" not in line else repr(line)


def edits(files: Iterable[str]) -> list[str]:
    """The files that edit the product's direction, docs/product.md or one under docs/product/, which only
    the maintainer changes (D-34)"""
    moved = f"{DIRECTION.with_suffix('')}/"
    return [file for file in files if file == DIRECTION.as_posix() or file.startswith(moved)]
