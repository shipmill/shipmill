"""What the report per goal of the direction says (spec 027), as values: each goal's row, the quality
bar's work, the issues turned away, and the agent pull requests that name no goal. `policy.goal_report`
works them out"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.measures.goal_work import Counts, WontFix


class Statistic(StrEnum):
    """Which of a measure's numbers a metric reads"""

    VALUE = "value"
    MEDIAN = "median"
    P90 = "p90"


class Status(StrEnum):
    """What a goal's measure reads this week"""

    MET = "met"
    NOT_MET = "not met"
    NO_DATA = "no data"
    NO_MEASURE = "no measure"


@dataclass(frozen=True, slots=True)
class GrewMost:
    """The stage of a missed lead time whose same statistic grew most in hours from the week
    before; `measure` and the numbers are null when no stage had data in both weeks"""

    measure: str | None
    statistic: Statistic
    value: float | None
    previous: float | None
    change: float | None


@dataclass(frozen=True, slots=True)
class Target:
    """A goal's measure line: its parts as the direction names them, the target in the metric's unit,
    and the line as written"""

    metric: str
    comparison: str
    target: float
    unit: str
    text: str


@dataclass(frozen=True, slots=True)
class GoalRow:
    """One goal: its measure's reading, the issues and pull requests that served it this week, how
    many did the week before, and whether it is stalled. `grew_most` is null unless the goal is a
    lead time that missed its target"""

    id: str
    text: str
    measure: Target | None
    status: Status
    value: float | None
    value_text: str | None
    met_weeks: int
    issues: tuple[int, ...]
    pulls: tuple[int, ...]
    previous: Counts
    stalled: bool
    weeks_unserved: int
    grew_most: GrewMost | None


@dataclass(frozen=True, slots=True)
class QualityBar:
    """The work that served the quality bar"""

    issues: tuple[int, ...]
    pulls: tuple[int, ...]
    previous: Counts


@dataclass(frozen=True, slots=True)
class TurnedBefore:
    """The week before's issues turned away, counted"""

    postponed: int
    wont_fix: int
    top_non_goal: str | None


@dataclass(frozen=True, slots=True)
class OffDirection:
    """The week's issues postponed for no goal or declined for a non-goal"""

    postponed: tuple[int, ...]
    wont_fix: tuple[WontFix, ...]
    top_non_goal: str | None
    previous: TurnedBefore


@dataclass(frozen=True, slots=True)
class Unlinked:
    """An agent's pull request merged this week whose plan names no goal and no quality bar"""

    number: int
    title: str
    url: str


@dataclass(frozen=True, slots=True)
class GoalsReport:
    """The retro's `goals`; `direction` is false, and the rest empty, for a repo without
    docs/product.md"""

    direction: bool
    goals: tuple[GoalRow, ...] = ()
    quality_bar: QualityBar | None = None
    off_direction: OffDirection | None = None
    unlinked: tuple[Unlinked, ...] = ()


NO_DIRECTION = GoalsReport(False)
