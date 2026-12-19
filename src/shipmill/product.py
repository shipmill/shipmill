"""The product's direction, docs/product.md (spec 024): the mission, users, goals, non-goals,
and quality bar the agents work toward. Its grammar is fixed so code reads it without a model:
a level-one heading naming the product, then the five sections in order, the four list
sections holding only `- <prefix>-<n>: <text>` items. A section may move to its own file
under docs/product/ through a single `See [<section>](product/<file>.md).` line. A goal may
carry one measure on the line right after it, `  measure: <metric> <comparison> <target>`
(spec 027), and in a component repo one serves line naming the product goals it serves,
`  serves: G-n[, G-n ...]`, right under its item line or its measure line (spec 071). Only
the maintainer merges a change to it (D-34); the edit commands at the end write one item
line, or a goal's measure or serves line, in the working tree, never a commit. `check` and
`read` also read it as committed at a git ref (spec 034), so the watch checks the default
branch's direction rather than whatever the checkout holds. A goal's text is of one of two
kinds (spec 105), a goal, `<outcome>. Check: <check>. By: <horizon>`, or a standing measure,
`Held: <statement>. Threshold: <threshold>. Source: <source>`, or of neither, as written
before spec 105"""

import datetime as dt
import posixpath
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from shipmill import cli_command
from shipmill.agents import ProductConfig
from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.gitrepo import Git
from shipmill.lineedit import Document, LineText, history_numbers

DIRECTION = Path("docs/product.md")
_MOVED_DIR = "product"  # moved sections live in docs/product/, linked relative to docs/

_HEADING = re.compile(r"^(?P<hashes>#{1,6})(?:[ \t]+(?P<title>.*))?$")
_ITEM = re.compile(r"^- (?P<prefix>[A-Za-z]+)-(?P<number>[1-9][0-9]*): (?P<text>\S.*)$")
_ID = re.compile(r"^(?P<prefix>[A-Z])-(?P<number>[1-9][0-9]*)$")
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
_GOAL_ID = re.compile(r"G-[1-9][0-9]*")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RELEASE = re.compile(r"v?(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
_CHECK, _BY = ". Check: ", ". By: "  # a goal's labels, case-sensitive and spaced as written
_HELD, _THRESHOLD, _SOURCE = "Held: ", ". Threshold: ", ". Source: "  # a measure's
_MET, _DROPPED = ". Met: ", ". Dropped: "  # a goal's end, the maintainer's record (spec 106)


class Unit(StrEnum):
    """The unit a measure's target is held in, the one metrics.py reports its value in"""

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
    """The fixed registry of spec 027: each a value skills/github-ship-watch/scripts/metrics.py
    computes. A metric joins only together with the metrics.py code that computes it"""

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
            raise ReleaseError(f"a measure is `<metric> <comparison> <target>`, single spaces between; got {text!r}")
        known = {m.value for m in Metric}
        if parts["metric"] not in known:
            names = ", ".join(m.value for m in Metric)
            raise ReleaseError(f"`{parts['metric']}` is not a known metric; they are {names}")
        metric = Metric(parts["metric"])
        if parts["comparison"] not in {c.value for c in Comparison}:
            listed = ", ".join(f"`{c.value}`" for c in Comparison)
            raise ReleaseError(f"`{parts['comparison']}` is not a comparison; it is one of {listed}")
        target = _TARGET.match(parts["target"])
        if target is None or _SUFFIX_UNITS[target["unit"]] is not metric.unit:
            raise ReleaseError(
                f"`{metric}` takes a target in {metric.unit.forms}, a non-negative number; got `{parts['target']}`"
            )
        number = float(target["number"])
        if metric.unit is Unit.RATIO and number > 100:
            raise ReleaseError(f"a percentage lies between 0 and 100; got `{parts['target']}`")
        return cls(metric, Comparison(parts["comparison"]), _in_unit(number, target["unit"]), text)

    def record(self) -> dict[str, str | float]:
        return {
            "metric": self.metric.value,
            "comparison": self.comparison.value,
            "target": self.target,
            "unit": self.unit.value,
            "text": self.text,
        }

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


class GoalKind(StrEnum):
    """What a goal of the direction is (spec 105): a goal, which ends when its check passes, or a
    standing measure, held at its threshold for good. A goal written in neither form has none"""

    GOAL = "goal"
    MEASURE = "measure"

    @property
    def form(self) -> str:
        """How a goal of this kind is written, as the refusals name it"""
        return _KIND_FORMS[self]


_KIND_FORMS = {
    GoalKind.GOAL: "`<outcome>. Check: <check>. By: <YYYY-MM-DD or X.Y.Z>`",
    GoalKind.MEASURE: "`Held: <statement>. Threshold: <threshold>. Source: <source>`",
}
_HORIZON_FORM = "a date, `YYYY-MM-DD`, or a release, `X.Y.Z` with an optional `v`, with nothing after it"


@dataclass(frozen=True, slots=True)
class Horizon:
    """When a goal is due (spec 105): a calendar date, or a release; `text` is as written, a
    release's `v` included. Built by `parse`"""

    text: str
    date: dt.date | None  # None for a release

    def __post_init__(self) -> None:
        if self.date is None and _RELEASE.fullmatch(self.text) is None:
            raise ReleaseError(f"a horizon is {_HORIZON_FORM}; got `{self.text}`")
        if self.date is not None and self.text != self.date.isoformat():
            raise ReleaseError(f"a date horizon is written `{self.date.isoformat()}`; got `{self.text}`")

    @classmethod
    def parse(cls, text: str) -> Horizon:
        """`YYYY-MM-DD`, a valid calendar date, or `X.Y.Z` with an optional `v`; refused naming the form"""
        if _DATE.fullmatch(text) is None:
            return cls(text, None)
        try:
            day = dt.date.fromisoformat(text)
        except ValueError:
            raise ReleaseError(f"a horizon is {_HORIZON_FORM}; `{text}` is not a calendar date") from None
        return cls(text, day)

    @property
    def release(self) -> str | None:
        """The release, as written; None for a date"""
        return self.text if self.date is None else None

    def past(self, today: dt.date) -> bool | None:
        """For a date, whether it has ended by `today` in UTC, so false on the date itself; None
        for a release, whose passing the consumer reads from the forge's tags"""
        return None if self.date is None else today > self.date

    def record(self) -> dict[str, str]:
        return {"release": self.text} if self.date is None else {"date": self.text}

    def __str__(self) -> str:
        return self.text


_END_FORM = "`. Met: <YYYY-MM-DD>` or `. Dropped: <YYYY-MM-DD>: <reason>`, after its horizon"


@dataclass(frozen=True, slots=True)
class GoalEnd:
    """How a goal of kind goal ended (spec 106): met on a date, or dropped on a date for a
    reason; the maintainer's record in the direction (D-34). Built by `parse`, or by
    `product met` and `product drop`"""

    on: dt.date
    reason: str | None  # None for met; a dropped goal's, one non-empty line

    def __post_init__(self) -> None:
        if self.reason is not None and (not self.reason.strip() or "\n" in self.reason):
            raise ReleaseError(f"a dropped goal's reason is one non-empty line; a goal ends {_END_FORM}")

    @property
    def state(self) -> str:
        """`met` or `dropped`, as `product show --json` gives it"""
        return "met" if self.reason is None else "dropped"

    @classmethod
    def parse(cls, text: str) -> GoalEnd:
        """`. Met: <date>` or `. Dropped: <date>: <reason>`, the date a valid calendar date"""
        label = _MET if text.startswith(_MET) else _DROPPED
        rest = text[len(label) :]
        written, reason = rest, ""
        if label == _MET and _DROPPED in rest:
            raise ReleaseError(f"a goal ends met or dropped, not both; a goal ends {_END_FORM}")
        if label == _DROPPED:  # `<date>: <reason>`; a date with no reason, colon or not, names none
            written, _, reason = rest.partition(": ")
            written = written.removesuffix(":")
        day = cls.day(written)
        if label == _DROPPED and not reason.strip():
            raise ReleaseError(f"a dropped goal names its reason; a goal ends {_END_FORM}")
        return cls(day, reason if label == _DROPPED else None)

    @staticmethod
    def day(written: str) -> dt.date:
        """An end's date, `YYYY-MM-DD` and a valid calendar date"""
        if _DATE.fullmatch(written) is None:
            raise ReleaseError(f"`{written}` is no date `YYYY-MM-DD`; a goal ends {_END_FORM}")
        try:
            return dt.date.fromisoformat(written)
        except ValueError:
            raise ReleaseError(f"`{written}` is not a calendar date; a goal ends {_END_FORM}") from None

    def __str__(self) -> str:
        if self.reason is None:
            return f"{_MET}{self.on.isoformat()}"
        return f"{_DROPPED}{self.on.isoformat()}: {self.reason}"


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
    return text[: found.end()], GoalEnd.parse(text[found.end() :])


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
            raise ReleaseError(f"`{written}` doesn't read back as this goal; a goal is {GoalKind.GOAL.form}")
        if _ENDS_AT.search(written) is not None:
            raise ReleaseError(f"`{written}` holds an end before its own; a goal ends {_END_FORM}")

    @property
    def kind(self) -> GoalKind:
        return GoalKind.GOAL

    def __str__(self) -> str:
        return f"{self.outcome}{_CHECK}{self.check}{_BY}{self.by}{'' if self.end is None else self.end}"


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
            raise ReleaseError(f"`{written}` doesn't read back as this measure; a measure is {GoalKind.MEASURE.form}")

    @property
    def kind(self) -> GoalKind:
        return GoalKind.MEASURE

    def __str__(self) -> str:
        return f"{_HELD}{self.held}{_THRESHOLD}{self.threshold}{_SOURCE}{self.source}"


def read_goal(text: str) -> GoalForm | MeasureForm | None:
    """A goal's text read for its kind (spec 105): its goal form, its measure form, or None for a
    text with neither form's labels; refused (ReleaseError) naming what is wrong and the form it
    takes, the rule `product check` gives after the goal's id"""
    head, end = _split_end(text)
    if end is None and _ANY_END.search(text) is not None and _kind(text) is not GoalKind.GOAL:
        raise ReleaseError(f"only a goal of kind goal ends met or dropped; a goal is {GoalKind.GOAL.form}")
    match _kind(head):
        case GoalKind.GOAL:
            outcome, check, horizon = _goal_parts(head)
            try:
                by = Horizon.parse(horizon)
            except ReleaseError as exc:
                raise ReleaseError(f"{exc}; a goal is {GoalKind.GOAL.form}") from None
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
        raise ReleaseError(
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
        raise ReleaseError(f"`. By: ` with no `. Check: ` before it; a goal is {form}")
    if by_at < check_at:
        raise ReleaseError(f"`. Check: ` with no `. By: ` after it; a goal is {form}")
    parts = text[:check_at], text[check_at + len(_CHECK) : by_at], text[by_at + len(_BY) :]
    for name, part in zip(("outcome", "check", "horizon"), parts, strict=True):
        if not part.strip():
            raise ReleaseError(f"its {name} is empty; a goal is {form}")
    return parts


def _measure_parts(text: str) -> tuple[str, str, str]:
    """The statement, the threshold, and the source as written: after `Held: `, split at the
    first `. Threshold: ` and the last `. Source: `, each non-empty"""
    form = GoalKind.MEASURE.form
    threshold_at, source_at = text.find(_THRESHOLD), text.rfind(_SOURCE)
    if threshold_at < 0 or source_at < threshold_at:
        raise ReleaseError(f"`Held: ` with no `. Threshold: ` and then `. Source: ` after it; a measure is {form}")
    parts = (
        text[len(_HELD) : threshold_at],
        text[threshold_at + len(_THRESHOLD) : source_at],
        text[source_at + len(_SOURCE) :],
    )
    for name, part in zip(("statement", "threshold", "source"), parts, strict=True):
        if not part.strip():
            raise ReleaseError(f"its {name} is empty; a measure is {form}")
    return parts


def _form_record(form: GoalForm | MeasureForm | None, today: dt.date) -> dict[str, Any]:
    """The fields `product show --json` gives every goal (S-105-4), the other kinds' null, and
    its `state` (`met`, `dropped`, or null) and `ended` (that date, or null, S-106-2)"""
    keys = ("kind", "outcome", "check", "by", "past", "held", "threshold", "source", "state", "ended")
    record: dict[str, Any] = dict.fromkeys(keys)
    if form is not None:
        record["kind"] = form.kind.value
    match form:
        case GoalForm():
            record |= {
                "outcome": form.outcome,
                "check": form.check,
                "by": form.by.record(),
                "past": form.by.past(today),
            }
            if form.end is not None:
                record |= {"state": form.end.state, "ended": form.end.on.isoformat()}
        case MeasureForm():
            record |= {"held": form.held, "threshold": form.threshold, "source": form.source}
    return record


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
        """Its key in the JSON record"""
        return _KEYS[self]

    @property
    def option(self) -> str:
        """How `--section` names it"""
        return _KEYS[self].replace("_", "-")

    @property
    def required(self) -> bool:
        """Users, Goals, and Quality bar hold at least one item; Non-goals may be empty"""
        return self in (Section.USERS, Section.GOALS, Section.QUALITY)

    @classmethod
    def named(cls, option: str) -> Section:
        for section in cls:
            if section.option == option:
                return section
        names = ", ".join(s.option for s in cls)
        raise ReleaseError(f"a direction section is one of {names}; got {option!r}")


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
            raise ReleaseError(f"an item id's number starts at 1; got {self.prefix}-{self.number}")

    @classmethod
    def parse(cls, text: str) -> ItemId:
        m = _ID.match(text)
        known = {p.value for p in Prefix}
        if m is None or m["prefix"] not in known:
            raise ReleaseError(f"an item id is U-n, G-n, N-n, or Q-n with n from 1, such as G-3; got {text!r}")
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
            raise ReleaseError("a serves line names at least one goal id, such as G-2")
        for goal in self.goals:
            if goal.prefix is not Prefix.GOAL:
                raise ReleaseError(f"a serves line names goal ids, G-n; got {goal}")
        seen: set[ItemId] = set()
        for goal in self.goals:
            if goal in seen:
                raise ReleaseError(f"a serves line names {goal} twice; it names each goal once")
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
                raise ReleaseError(
                    f"a serves line names goal ids, `G-n` with n from 1, a comma and one space between; got {id!r}"
                )
        return cls(tuple(ItemId.parse(id) for id in ids))

    def ids(self) -> list[str]:
        return [str(goal) for goal in self.goals]

    def __str__(self) -> str:
        return f"  serves: {', '.join(self.ids())}"


@dataclass(frozen=True, slots=True)
class Item:
    id: ItemId
    text: str
    measure: Measure | None = None  # only a goal carries one (spec 027)
    serves: Serves | None = None  # only a component's goal carries one (spec 071)

    @property
    def form(self) -> GoalForm | MeasureForm | None:
        """A goal's text read for its kind (spec 105); None for a goal of neither kind and for
        every other item, whose text is not read for one. Refused (ReleaseError) for a goal
        `product check` refuses, which a direction that was read never holds"""
        return read_goal(self.text) if self.id.prefix is Prefix.GOAL else None

    def record(self, *, today: dt.date) -> dict[str, Any]:
        """A goal's record has a `measure` key, null without one, and a `serves` list, empty
        without one; other items have neither. A goal's record also has its kind's fields
        (spec 105), those of the other kinds null; `past` reads its date horizon against
        `today`, the date in UTC"""
        record: dict[str, Any] = {"id": str(self.id), "text": self.text}
        if self.id.prefix is Prefix.GOAL:
            record["measure"] = None if self.measure is None else self.measure.record()
            record["serves"] = [] if self.serves is None else self.serves.ids()
            record |= _form_record(self.form, today)
        return record

    def lines(self) -> str:
        """The item as the file writes it: its line, its measure line, then its serves line"""
        written = [f"- {self}"]
        if self.measure is not None:
            written.append(str(self.measure))
        if self.serves is not None:
            written.append(str(self.serves))
        return "\n".join(written)

    def __str__(self) -> str:
        return f"{self.id}: {self.text}"


@dataclass(frozen=True, slots=True)
class Problem:
    """A rule the direction breaks: the file (relative to the repo), its line, and the rule"""

    path: Path
    line: int
    rule: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}"


@dataclass(frozen=True, slots=True)
class Direction:
    name: str
    mission: str  # the prose as written, its line breaks kept
    users: tuple[Item, ...]
    goals: tuple[Item, ...]
    non_goals: tuple[Item, ...]
    quality: tuple[Item, ...]

    def items(self, section: Section) -> tuple[Item, ...]:
        match section:
            case Section.MISSION:
                raise ReleaseError("Mission is prose; it holds no items")
            case Section.USERS:
                return self.users
            case Section.GOALS:
                return self.goals
            case Section.NON_GOALS:
                return self.non_goals
            case Section.QUALITY:
                return self.quality

    def all_items(self) -> tuple[Item, ...]:
        return self.users + self.goals + self.non_goals + self.quality

    def record(self, sections: Sequence[Section] = (), *, today: dt.date) -> dict[str, Any]:
        """The JSON shape of spec 024: the whole direction, or only the sections given; a goal's
        `past` reads against `today`, the date in UTC (spec 105)"""
        if not sections:
            return {"name": self.name} | self._record(Section, today)
        return self._record(sections, today)

    def _record(self, sections: Iterable[Section], today: dt.date) -> dict[str, Any]:
        record: dict[str, Any] = {}
        for section in _ordered(sections):
            if section is Section.MISSION:
                record[section.key] = self.mission
            else:
                record[section.key] = [item.record(today=today) for item in self.items(section)]
        return record

    def render(self, sections: Sequence[Section] = ()) -> str:
        """The direction as Markdown, moved sections inline; only the sections given, if any"""
        blocks = [] if sections else [f"# {self.name}"]
        for section in _ordered(sections or tuple(Section)):
            if section is Section.MISSION:
                body = self.mission
            else:
                body = "\n".join(item.lines() for item in self.items(section))
            blocks.append(f"## {section.value}\n\n{body}" if body else f"## {section.value}")
        return "\n\n".join(blocks) + "\n"


def _ordered(sections: Iterable[Section]) -> list[Section]:
    wanted = set(sections)
    return [s for s in Section if s in wanted]


@dataclass(frozen=True, slots=True)
class GitRef:
    """A git ref of the checkout, as given, and the commit it resolved to (spec 034)"""

    name: str
    commit: str

    @classmethod
    def resolve(cls, root: Path, name: str) -> GitRef:
        """The ref's commit; refused (exit 2) when git can't resolve it to one, which is never
        read as a direction absent at it"""
        if not name or name.startswith("-") or name != name.strip():
            raise ReleaseError(f"a git ref names a commit, such as origin/main; got {name!r}")
        git = Git(root)
        if not git.ok("rev-parse", "--git-dir"):
            raise ReleaseError(
                f"{root} is not a git checkout, so it holds no ref {name}; run it in a checkout of the repo, "
                "or pass --repo PATH"
            )
        if not git.ok("rev-parse", "--verify", "-q", f"{name}^{{commit}}"):
            raise ReleaseError(
                f"git can't resolve {name} to a commit in {root}; fetch it, or name a branch, tag, or commit it holds"
            )
        return cls(name, git.sha(name))

    def __str__(self) -> str:
        return self.name


def check(root: Path, at: GitRef | None = None, home: Callable[[], Inherited] | None = None) -> tuple[Problem, ...]:
    """Every rule docs/product.md and the files its sections moved to break; none when well
    formed. A missing docs/product.md is a problem too. Read from the working tree, or from
    the commit `at` names. A serves line is a problem in a repo whose config sets no
    `[product] home` (spec 071); the config is read only when a goal carries one. With home,
    the product's direction, a well-formed serves line naming a goal its Goals don't list is a
    problem too; home is called only when a goal carries one (S-071-3, S-071-4)"""
    parser = _Parser(_tree(root, at))
    parser.direction()
    parser.place(root)
    if home is not None:
        parser.listed(home)
    return tuple(parser.problems)


def read(root: Path, at: GitRef | None = None) -> Direction:
    """The direction, moved sections resolved; refused (exit 2) when it isn't well formed"""
    direction, problems = _parse(root, _tree(root, at))
    if problems:
        listed = "\n".join(f"  {p}" for p in problems)
        raise ReleaseError(
            f"{DIRECTION} is not well formed; fix it, then run `{cli_command()} product check`:\n{listed}"
        )
    assert direction is not None  # no problems means every part parsed
    return direction


Line = tuple[int, str]  # a line number from 1 and the line, trailing whitespace stripped


@dataclass(slots=True)
class _Body:
    path: Path
    heading: int  # the line of its level-two heading
    lines: list[Line]  # blank ones included

    def filled(self) -> list[Line]:
        return [(n, line) for n, line in self.lines if line]


class _Tree(Protocol):
    """Where the direction's files are read: the working tree, or the tree of a commit"""

    @property
    def ref(self) -> GitRef | None: ...

    def is_file(self, relative: Path) -> bool: ...

    def contained(self, relative: Path, under: Path) -> bool:
        """Whether the file, symlinks resolved, stays under the repo's `under` directory, so a
        link never reads, and a problem never quotes, a file outside it"""
        ...

    def lines(self, relative: Path) -> list[Line]: ...


@dataclass(frozen=True, slots=True)
class _WorkTree:
    root: Path
    ref: None = None

    def is_file(self, relative: Path) -> bool:
        return (self.root / relative).is_file()

    def contained(self, relative: Path, under: Path) -> bool:
        return (self.root / relative).resolve().is_relative_to((self.root / under).resolve()) and (
            self.root / under
        ).resolve().is_relative_to(self.root.resolve())

    def lines(self, relative: Path) -> list[Line]:
        path = self.root / relative
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ReleaseError(f"{path} is not UTF-8 text: {exc}") from None
        return _split(text)


@dataclass(frozen=True, slots=True)
class _Pending:
    """The working tree with one file's edit applied but not yet written: what `check` would
    read once it is, so an edit that breaks the grammar is refused before a byte is written"""

    root: Path
    path: Path  # relative to the repo, as the parser names it
    text: str
    ref: None = None

    def is_file(self, relative: Path) -> bool:
        return _WorkTree(self.root).is_file(relative)

    def contained(self, relative: Path, under: Path) -> bool:
        return _WorkTree(self.root).contained(relative, under)

    def lines(self, relative: Path) -> list[Line]:
        return _split(self.text) if relative == self.path else _WorkTree(self.root).lines(relative)


_SYMLINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target
_MAX_LINKS = 40  # symlinks followed for one path before it reads as missing, as the kernel's ELOOP


@dataclass(frozen=True, slots=True)
class _Entry:
    mode: str
    kind: str  # blob, tree, or commit (a submodule)
    object: str


@dataclass(slots=True)
class _RefTree:
    """The tree of the commit a ref names (spec 034): the files as committed there, symlinks
    followed inside that tree by the same containment rules as the working tree's"""

    git: Git
    ref: GitRef
    _entries: dict[PurePosixPath, _Entry | None] = field(default_factory=dict)

    def is_file(self, relative: Path) -> bool:
        path = self._resolve(relative)
        if path is None:
            return False
        if _outside(path):
            return True  # a link out of the repo; contained() refuses it, its target never read
        entry = self._entry(path)
        return entry is not None and entry.kind == "blob"

    def contained(self, relative: Path, under: Path) -> bool:
        path, directory = self._resolve(relative), self._resolve(under)
        if path is None or directory is None or _outside(path) or _outside(directory):
            return False
        return path.is_relative_to(directory)

    def lines(self, relative: Path) -> list[Line]:
        path = self._resolve(relative)
        entry = None if path is None or _outside(path) else self._entry(path)
        if entry is None or entry.kind != "blob":
            raise ReleaseError(f"{self.ref}:{relative} is not a file")
        try:
            text = self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReleaseError(f"{self.ref}:{relative} is not UTF-8 text: {exc}") from None
        return _split(text)

    def _entry(self, path: PurePosixPath) -> _Entry | None:
        """The commit tree's entry at path, None when there is none; path holds no symlink"""
        if path not in self._entries:
            out = self.git.run_bytes("ls-tree", "-z", "--full-tree", self.ref.commit, "--", path.as_posix())
            found = None
            for record in out.decode("utf-8", errors="replace").split("\0"):
                meta, _, name = record.partition("\t")
                if name == path.as_posix():
                    mode, kind, obj = meta.split(" ")
                    found = _Entry(mode, kind, obj)
            self._entries[path] = found
        return self._entries[path]

    def _resolve(self, relative: Path) -> PurePosixPath | None:
        """The path with each symlink in it followed within the commit's tree; None when a part
        is missing or the links loop. A link out of the repo gives a path outside it"""
        done = PurePosixPath()
        parts = list(PurePosixPath(relative.as_posix()).parts)
        links = 0
        while parts:
            current = done / parts.pop(0)
            entry = self._entry(current)
            if entry is None:
                return None
            if entry.mode != _SYMLINK:
                done = current
                continue
            links += 1
            if links > _MAX_LINKS:
                return None
            target = self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8", errors="replace")
            if target.startswith("/"):
                return PurePosixPath(target)
            joined = PurePosixPath(posixpath.normpath(posixpath.join(done.as_posix(), target)))
            if _outside(joined):
                return joined
            parts = [p for p in joined.parts if p != "."] + parts
            done = PurePosixPath()
        return done


def _outside(path: PurePosixPath) -> bool:
    """Whether a path resolved at a ref leaves the repo"""
    return path.is_absolute() or path.parts[:1] == ("..",)


def _tree(root: Path, at: GitRef | None) -> _Tree:
    return _WorkTree(root) if at is None else _RefTree(Git(root), at)


Fetch = Callable[[str], str | None]  # a file's text on the home's default branch, None when it has none


@dataclass(slots=True)
class _HomeTree:
    """The product's home direction as GitHub gives it on the home's default branch (spec 071):
    each file read once, through fetch, by its path in the home repo. GitHub follows no link
    out of the repo, so every file read stays in it"""

    fetch: Fetch
    ref: None = None
    _texts: dict[Path, str | None] = field(default_factory=dict)

    def is_file(self, relative: Path) -> bool:
        return self._text(relative) is not None

    def contained(self, relative: Path, under: Path) -> bool:
        return True

    def lines(self, relative: Path) -> list[Line]:
        text = self._text(relative)
        if text is None:
            raise ReleaseError(f"{relative} is not a file")
        return _split(text)

    def _text(self, relative: Path) -> str | None:
        if relative not in self._texts:
            self._texts[relative] = self.fetch(relative.as_posix())
        return self._texts[relative]


_INHERITED = (Section.GOALS, Section.NON_GOALS)  # what a component takes from its product's direction


@dataclass(frozen=True, slots=True)
class Inherited:
    """The product's direction as a component reads it (spec 071): the home repo, owner/name,
    and its direction, of which a component shows the goals and the non-goals"""

    home: str
    direction: Direction

    @staticmethod
    def wanted(sections: Sequence[Section]) -> tuple[Section, ...]:
        """The product's sections `product show` adds for the sections asked: its goals with
        goals, its non-goals with non-goals, both when none is asked"""
        return tuple(s for s in _INHERITED if not sections or s in sections)

    def record(self, sections: Sequence[Section], *, today: dt.date) -> dict[str, Any]:
        """The `product` key of `product show --json` (S-071-5), its goals read for their kind as
        this repo's are (spec 105)"""
        record: dict[str, Any] = {"home": self.home, "name": self.direction.name}
        for section in self.wanted(sections):
            record[section.key] = [item.record(today=today) for item in self.direction.items(section)]
        return record

    def render(self, sections: Sequence[Section]) -> str:
        """`## Product goals (<owner/home>)` and `## Product non-goals (<owner/home>)`, each item
        as `- <owner/home> G-n: <text>` (S-071-5); empty when neither is asked"""
        blocks = []
        for section in self.wanted(sections):
            heading = f"## Product {section.value.lower()} ({self.home})"
            body = "\n".join(f"- {self.home} {item}" for item in self.direction.items(section))
            blocks.append(f"{heading}\n\n{body}" if body else heading)
        return "\n\n".join(blocks) + "\n" if blocks else ""


def home_refusal(home: str, why: str, fix: str) -> ReleaseError:
    """S-071-7: the product's direction can't be read; the refusal names the home, why, and the
    fix, and says how to go on without the home"""
    return ReleaseError(
        f"{home}'s product direction can't be read, so nothing of this component's is given either: {why}; "
        f"fix: {fix}, or pass --local to read only this checkout's {DIRECTION} (spec 071)"
    )


def read_home(home: str, fetch: Fetch) -> Inherited:
    """The product's direction, docs/product.md on the home's default branch and the files under
    docs/product/ its moved sections link, parsed by the same grammar (spec 071). A home without
    docs/product.md, or whose direction breaks the grammar, exits 2 naming the home and the fix
    (S-071-7); the home serves no product above it, so a serves line there breaks it too"""
    tree = _HomeTree(fetch)
    if not tree.is_file(DIRECTION):
        raise home_refusal(
            home,
            f"GitHub has no {DIRECTION} on {home}'s default branch",
            f"ask the maintainer to write {home}'s {DIRECTION} (spec 024)",
        )
    parser = _Parser(tree)
    direction = parser.direction()
    for path, number, _ in parser.served:
        parser.fail(path, number, "a serves line names a component's product goals; the product's home serves none")
    if parser.problems or direction is None:
        listed = "".join(f"\n  {home}:{p}" for p in parser.problems)
        refused = home_refusal(
            home,
            f"its {DIRECTION} on its default branch breaks the grammar of spec 024",
            f"ask the maintainer to fix it (`{cli_command()} product check` in {home}'s checkout names each line)",
        )
        raise ReleaseError(f"{refused}:{listed}")
    return Inherited(home, direction)


def read_direction(repo: str, fetch: Fetch) -> Direction | None:
    """S-161 section 8: repo's own direction, docs/product.md on its default branch and the
    files under docs/product/ its moved sections link, as GitHub gives them through fetch and
    parsed by the grammar `product show` reads (spec 024), for the goals the item cache keeps.
    None when the default branch has no docs/product.md; refused naming each line when it breaks
    the grammar. A serves line stays as read: whether this repo may carry one is `product
    check`'s question in its checkout, not this read's"""
    tree = _HomeTree(fetch)
    if not tree.is_file(DIRECTION):
        return None
    parser = _Parser(tree)
    direction = parser.direction()
    if parser.problems or direction is None:
        listed = "".join(f"\n  {repo}:{p}" for p in parser.problems)
        raise ReleaseError(
            f"{repo}'s {DIRECTION} on its default branch breaks the grammar of spec 024; "
            f"`{cli_command()} product check` in its checkout names each line:{listed}"
        )
    return direction


def read_checkout(root: Path, name: str = "origin/HEAD") -> Direction:
    """#3096: the checkout's own direction as committed at name, its default branch by default,
    read in-process by read_direction from the commit git resolves name to in root, never from
    the current folder's. Refused naming the read when name resolves to no commit, the commit has
    no docs/product.md, or it breaks the grammar"""
    try:
        at = GitRef.resolve(root, name)
    except ReleaseError as exc:
        raise ReleaseError(f"the direction of {root} can't be read: {exc}") from exc
    git = Git(root)
    found = read_direction(str(root), lambda path: git.show(at.commit, path))
    if found is None:
        raise ReleaseError(f"{root} has no {DIRECTION} at {name} ({at.commit[:12]}), so its direction can't be read")
    return found


class _Parser:
    def __init__(self, tree: _Tree) -> None:
        self.tree = tree
        self.problems: list[Problem] = []
        self.seen: dict[ItemId, str] = {}  # the file:line each id first appears on, for a duplicate's message
        self.bodies: dict[Section, _Body] = {}  # each section's lines, in the file a moved one moved to
        self.served: list[tuple[Path, int, Serves]] = []  # each well-formed serves line and where (spec 071)

    def fail(self, path: Path, line: int, rule: str) -> None:
        self.problems.append(Problem(path, line, rule))

    def place(self, root: Path) -> None:
        """S-071-2: a serves line only in a component; the config is read only when one is there"""
        if not self.served:
            return
        reason = _unserved(root)
        if reason is not None:
            for path, number, _ in self.served:
                self.fail(path, number, f"{reason}; delete the line")

    def listed(self, home: Callable[[], Inherited]) -> None:
        """S-071-3: each id a serves line names is a goal of the product's home direction, read
        only when this direction is well formed and a goal carries a serves line (S-071-4)"""
        if self.problems or not self.served:
            return
        inherited = home()
        goals = {item.id for item in inherited.direction.goals}
        for path, number, serving in self.served:
            for goal in serving.goals:
                if goal not in goals:
                    self.fail(
                        path,
                        number,
                        f"{goal} is not a goal of the product's direction, {inherited.home}:{DIRECTION} on its "
                        f"default branch; name a goal its Goals list, or remove {goal}",
                    )

    def direction(self) -> Direction | None:
        if not self.tree.is_file(DIRECTION):
            ref = self.tree.ref
            if ref is None:
                self.fail(DIRECTION, 1, f"no such file; the direction is {DIRECTION}, in the grammar of spec 024")
            else:
                self.fail(DIRECTION, 1, f"no {DIRECTION} at {ref}")
            return None
        if not self.tree.contained(DIRECTION, DIRECTION.parent):
            self.fail(DIRECTION, 1, f"a symlink out of {DIRECTION.parent}/; the direction is a file in the repo")
            return None
        name, bodies = self._sections(self.tree.lines(DIRECTION))
        parts: dict[Section, str | tuple[Item, ...]] = {}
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

    def _sections(self, lines: list[Line]) -> tuple[str | None, dict[Section, _Body]]:
        """The product's name and each section's lines; headings out of the grammar are problems"""
        name: str | None = None
        bodies: dict[Section, _Body] = {}
        order: list[tuple[int, Section]] = []
        current: _Body | None = None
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
                current, skipping = _Body(DIRECTION, number, []), False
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

    def _order(self, order: list[tuple[int, Section]], bodies: dict[Section, _Body], lines: list[Line]) -> None:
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

    def _resolve(self, section: Section, body: _Body) -> _Body | None:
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
        if not self.tree.is_file(relative):
            at = "" if self.tree.ref is None else f" at {self.tree.ref}"
            self.fail(body.path, number, f"`## {section.value}` moved to {relative}, which doesn't exist{at}")
            return None
        if not self.tree.contained(relative, relative.parent):
            self.fail(
                body.path, number, f"{relative} is a symlink out of {relative.parent}/; a moved section is a file there"
            )
            return None
        return self._moved(section, relative, self.tree.lines(relative))

    def _moved(self, section: Section, path: Path, lines: list[Line]) -> _Body | None:
        body: _Body | None = None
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
                body = _Body(path, number, [])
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

    def _section(self, section: Section, body: _Body) -> str | tuple[Item, ...]:
        prefix = section.prefix
        if prefix is None:
            if not body.filled():
                self.fail(
                    body.path, body.heading, f"`## {section.value}` holds no text; it says what the product is for"
                )
            return "\n".join(line for _, line in body.lines).strip("\n")
        items: list[Item] = []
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
            item = Item(ItemId(prefix, int(m["number"])), m["text"])
            first = self.seen.get(item.id)
            if first is not None:
                self.fail(body.path, number, f"{item.id} again; it is already on {first}")
                continue
            self.seen[item.id] = f"{body.path}:{number}"
            try:
                if prefix is Prefix.GOAL:  # S-105-2: a goal's text read for its kind, refused when malformed
                    read_goal(item.text)
            except ReleaseError as exc:
                self.fail(body.path, number, f"{item.id}: {exc}")
                broken = True
                continue
            items.append(item)
            previous = _Previous.ITEM
        if section.required and not items and not broken:
            self.fail(body.path, body.heading, f"`## {section.value}` holds no item; it needs at least one")
        return tuple(items)

    def _measure(
        self, section: Section, body: _Body, number: int, line: str, previous: _Previous, items: list[Item]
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
        except ReleaseError as exc:
            self.fail(body.path, number, str(exc))
            return _Previous.MEASURED
        items[-1] = replace(items[-1], measure=measure)
        return _Previous.MEASURED

    def _serves(
        self, section: Section, body: _Body, number: int, line: str, previous: _Previous, items: list[Item]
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
        except ReleaseError as exc:
            self.fail(body.path, number, str(exc))
            return _Previous.SERVED
        items[-1] = replace(items[-1], serves=serves)
        self.served.append((body.path, number, serves))
        return _Previous.SERVED


class _Previous(StrEnum):
    """What the line before a list section's line was, for where a measure or serves line may sit"""

    START = "start"
    BLANK = "blank"
    ITEM = "item"
    MEASURED = "measured"  # a measure line, well formed or not
    SERVED = "served"  # a serves line, well formed or not (spec 071)
    BROKEN = "broken"  # a line already reported, or one no measure or serves line may follow


def _parse(root: Path, tree: _Tree) -> tuple[Direction | None, tuple[Problem, ...]]:
    parser = _Parser(tree)
    direction = parser.direction()
    parser.place(root)
    return (None if parser.problems else direction), tuple(parser.problems)


def _unserved(root: Path) -> str | None:
    """Why this repo's goals can't carry a serves line, from its .github/shipmill.toml; None
    in a component, which names its product's home (spec 038). Read only when one does"""
    config = ProductConfig.load(root)
    if config is not None and config.component:
        return None
    if config is not None:  # [product] repos: the home itself
        return (
            "a serves line names the product goals a component's goal serves; this repo is the product's home "
            f"([product] repos in {CONFIG_PATH}), which serves no product above it"
        )
    return (
        f"a serves line names the product goals a component's goal serves; {CONFIG_PATH} sets no "
        "[product] home, so this repo is in no product"
    )


def _split(text: str) -> list[Line]:
    return [(n, line.rstrip()) for n, line in enumerate(text.splitlines(), start=1)]


def _section_named(title: str | None) -> Section | None:
    for section in Section:
        if section.value == title:
            return section
    return None


def _quote(line: str) -> str:
    return f"`{line}`" if "`" not in line else repr(line)


# The edit commands (spec 024): an agent changes an item only through them, so an id is never
# reused and a line never breaks the grammar. Each refuses a direction `check` refuses, writes
# only the item's line, in the file a moved section moved to, and leaves every other line as it was


@dataclass(frozen=True, slots=True)
class Edited:
    """The line an edit wrote, or removed, and where: the file relative to the repo, and its line"""

    path: Path
    line: int
    text: str


_SECTION_OF = {prefix: section for section, prefix in _PREFIXES.items()}


def add(root: Path, section: Section, text: LineText) -> Edited:
    """Append `- <id>: <text>` to the section with the next id"""
    prefix = section.prefix
    if prefix is None:
        raise ReleaseError(f"`## {section.value}` is prose, not items; edit it in {DIRECTION} by hand")
    direction, bodies = _editable(root)
    body = bodies[section]
    line = f"- {Item(_next(root, prefix, direction), str(text))}"
    document = Document.read(root / body.path)
    filled = body.filled()
    if filled:
        index = document.insert(filled[-1][0], [line])  # right after the last item
    else:
        index = document.insert(document.section_start(body.heading - 1), [line], pad=True)
    _write_checked(root, body.path, document)  # S-105-8: a malformed goal's text is refused
    return Edited(body.path, index + 1, line)


def edit(root: Path, id: ItemId, text: LineText) -> Edited:
    """Rewrite one item's text; its id stays"""
    _, bodies = _editable(root)
    return _rewrite(root, bodies, id, str(text))


def goal(root: Path, id: ItemId, checked: LineText, by: Horizon) -> Edited:
    """Rewrite a goal into the goal form, `<outcome>. Check: <check>. By: <horizon>` (S-105-6),
    keeping its outcome: the text before its `. Check: `, or the whole text of a goal of no kind.
    Refused for a measure, rewritten only with `product edit`, and for a goal with a measure
    line, which a goal of kind goal never carries"""
    item, bodies = _goal_item(root, id)
    match item.form:
        case MeasureForm():
            raise ReleaseError(
                f"{id} is a measure, {GoalKind.MEASURE.form}; turn it into a goal by rewriting its whole text with "
                f'`{cli_command()} product edit {id} "<outcome>. Check: <check>. By: <horizon>"`; nothing was written'
            )
        case GoalForm(end=GoalEnd() as ended):
            raise ReleaseError(
                f"{id} is {ended.state} on {ended.on.isoformat()}, the maintainer's record (spec 106); an ended goal "
                f"is rewritten only with `{cli_command()} product edit`; nothing was written"
            )
        case GoalForm(outcome=outcome):
            pass
        case None:
            outcome = item.text
    if item.measure is not None:
        raise ReleaseError(
            f"{id} carries a measure line, `{item.measure.text}`, and a goal ends on its check, so it carries none; "
            f"remove the line with `{cli_command()} product measure {id} --clear`, or keep it and write {id} as a "
            f"measure with `{cli_command()} product held {id} --threshold <threshold> --source <source>`; "
            "nothing was written"
        )
    return _rewrite(root, bodies, id, str(GoalForm(outcome, str(checked), by)))


def held(root: Path, id: ItemId, threshold: LineText, source: LineText) -> Edited:
    """Rewrite a goal into the measure form, `Held: <statement>. Threshold: <threshold>. Source:
    <source>` (S-105-7), keeping its statement: the text between `Held: ` and its `. Threshold: `,
    or the whole text of a goal of no kind, and its measure line. Refused for a goal of kind
    goal, rewritten only with `product edit`"""
    item, bodies = _goal_item(root, id)
    match item.form:
        case GoalForm():
            raise ReleaseError(
                f"{id} is a goal, {GoalKind.GOAL.form}; turn it into a measure by rewriting its whole text with "
                f'`{cli_command()} product edit {id} "Held: <statement>. Threshold: <threshold>. Source: <source>"`; '
                "nothing was written"
            )
        case MeasureForm(held=statement):
            pass
        case None:
            statement = item.text
    return _rewrite(root, bodies, id, str(MeasureForm(statement, str(threshold), str(source))))


def _goal_item(root: Path, id: ItemId) -> tuple[Item, dict[Section, _Body]]:
    """The goal `id` of a direction `check` passes, and each section's lines; refused for an id
    that is not a goal's or that the direction doesn't hold"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal is written in a goal's or a measure's form; {id} is not a G-n id")
    direction, bodies = _editable(root)
    _located(bodies, id)  # an unknown id is refused naming `product ids`
    return next(item for item in direction.goals if item.id == id), bodies


def _rewrite(root: Path, bodies: dict[Section, _Body], id: ItemId, text: str) -> Edited:
    """Rewrite one item's line, in the file its section lives in; the lines under it stay"""
    body, number = _located(bodies, id)
    line = f"- {Item(id, text)}"
    document = Document.read(root / body.path)
    document.replace(number - 1, line)
    _write_checked(root, body.path, document)
    return Edited(body.path, number, line)


def _write_checked(root: Path, path: Path, document: Document) -> None:
    """Write the edited file only when the direction it leaves passes `check`; else refuse
    (exit 2) with the lines `check` would give, writing nothing (S-105-8)"""
    parser = _Parser(_Pending(root, path, document.text()))
    parser.direction()
    parser.place(root)
    if parser.problems:
        listed = "\n".join(f"  {p}" for p in parser.problems)
        raise ReleaseError(
            f"the edit would leave {DIRECTION} failing `{cli_command()} product check`, so nothing was written:\n"
            f"{listed}"
        )
    document.write()


def retire(root: Path, id: ItemId) -> Edited:
    """Remove one item; its id is never handed out again. The last item of a section that needs
    one is refused"""
    direction, bodies = _editable(root)
    section = _SECTION_OF[id.prefix]
    body, number = _located(bodies, id)
    if section.required and len(direction.items(section)) == 1:
        raise ReleaseError(
            f"{id} is the only item of `## {section.value}`, which needs at least one; add the item that"
            f" replaces it with `{cli_command()} product add {section.option}`, then retire {id}"
        )
    document = Document.read(root / body.path)
    removed = document.content(number - 1)
    item = next(item for item in direction.items(section) if item.id == id)
    # its measure line (spec 027) and its serves line (spec 071), right under its item line
    for _ in range((item.measure is not None) + (item.serves is not None)):
        document.delete(number)
    document.delete(number - 1)
    document.write()
    return Edited(body.path, number, removed)


def measure(root: Path, id: ItemId, written: Measure | None) -> Edited | None:
    """Write a goal's measure line right under its item line, replacing the one it has, or
    remove it when `written` is None (spec 027). None when there was nothing to remove. Refused,
    writing nothing, when the direction it would leave fails `check`, as a measure line under a
    goal of kind goal does (S-105-8)"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal carries a measure; {id} is not a G-n id")
    direction, bodies = _editable(root)
    body, number = _located(bodies, id)
    had = next(item.measure for item in direction.goals if item.id == id) is not None
    document = Document.read(root / body.path)
    if written is None:
        if not had:
            return None
        removed = document.content(number)
        document.delete(number)
        _write_checked(root, body.path, document)
        return Edited(body.path, number + 1, removed)
    line = str(written)
    if had:
        document.replace(number, line)  # the measure line, right under the item line
    else:
        document.insert(number, [line])
    _write_checked(root, body.path, document)
    return Edited(body.path, number + 1, line)


def serves(root: Path, id: ItemId, written: Serves | None) -> Edited | None:
    """Write a goal's serves line right under its measure line, or its item line without one,
    replacing the one it has, or remove it when `written` is None (spec 071). Only a component
    writes one. None when there was nothing to remove"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal serves a product goal; {id} is not a G-n id")
    direction, bodies = _editable(root)
    body, number = _located(bodies, id)
    goal = next(item for item in direction.goals if item.id == id)
    index = number + (goal.measure is not None)  # from 0: the line right under the measure or item line
    document = Document.read(root / body.path)
    if written is None:
        if goal.serves is None:
            return None
        removed = document.content(index)
        document.delete(index)
        document.write()
        return Edited(body.path, index + 1, removed)
    reason = _unserved(root)
    if reason is not None:
        raise ReleaseError(f"{reason}; nothing was written")
    line = str(written)
    if goal.serves is not None:
        document.replace(index, line)
    else:
        document.insert(index, [line])
    document.write()
    return Edited(body.path, index + 1, line)


def end(root: Path, id: ItemId, ended: GoalEnd) -> Edited:
    """S-106-2: end a goal of kind goal, met or dropped, by appending its sentence to its text;
    refused for a measure, a goal of kind none, and a goal that already ended. The id stays"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal ends met or dropped; {id} is not a G-n id")
    direction, bodies = _editable(root)
    goal = next((item for item in direction.goals if item.id == id), None)
    if goal is None:
        raise ReleaseError(f"no {id} in {DIRECTION}; `{cli_command()} product ids` lists its ids")
    form = goal.form
    if not isinstance(form, GoalForm):
        kind = "a standing measure" if isinstance(form, MeasureForm) else "a goal of kind none"
        raise ReleaseError(f"{id} is {kind}; only a goal of kind goal, {GoalKind.GOAL.form}, ends met or dropped")
    if form.end is not None:
        raise ReleaseError(f"{id} is already {form.end.state} on {form.end.on.isoformat()}; nothing was written")
    return _rewrite(root, bodies, id, str(replace(form, end=ended)))


def _editable(root: Path) -> tuple[Direction, dict[Section, _Body]]:
    """The direction and each section's lines; refused (exit 2) when `check` refuses it, so
    nothing is written over a broken file"""
    parser = _Parser(_WorkTree(root))
    direction = parser.direction()
    parser.place(root)
    if parser.problems:
        listed = "\n".join(f"  {p}" for p in parser.problems)
        raise ReleaseError(
            f"{DIRECTION} doesn't pass `{cli_command()} product check`, so nothing was written; fix it first:\n{listed}"
        )
    assert direction is not None  # no problems means every part parsed
    return direction, parser.bodies


def _next(root: Path, prefix: Prefix, direction: Direction) -> ItemId:
    """One above the highest id of the prefix that docs/product.md, or a file under
    docs/product/, ever held on the current branch or holds now"""
    paths = (PurePosixPath(DIRECTION.as_posix()), PurePosixPath((DIRECTION.parent / _MOVED_DIR).as_posix()))
    held = history_numbers(root, paths, prefix.value)
    held |= {item.id.number for item in direction.all_items() if item.id.prefix is prefix}
    return ItemId(prefix, max(held, default=0) + 1)


def _located(bodies: dict[Section, _Body], id: ItemId) -> tuple[_Body, int]:
    """The body holding the item and the item's line number in its file"""
    body = bodies[_SECTION_OF[id.prefix]]
    for number, line in body.filled():
        m = _ITEM.match(line)
        if m is not None and int(m["number"]) == id.number:
            return body, number
    raise ReleaseError(f"no {id} in {DIRECTION}; `{cli_command()} product ids` lists its ids")
