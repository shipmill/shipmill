"""A goal's measure read against the week's numbers (spec 027): the measure of `script metrics` each
metric of the direction's registry names, whether its target holds, how many weeks in a row it did,
and, for a lead time that missed its target, the stage that grew most (spec 066)"""

import operator
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.goal_rows import GrewMost, Statistic, Status
from shipmill.domain.measures.retro_weeks import WeekReport
from shipmill.domain.measures.weekly import Durations
from shipmill.domain.measures.weekly import Measure as Measured
from shipmill.policy.direction import Comparison, DirectionItem, Measure, Metric, Unit


@dataclass(frozen=True, slots=True)
class Source:
    """The measure of `script metrics` a metric names, and the number of it"""

    measure: str
    statistic: Statistic


def _median(measure: str) -> Source:
    return Source(measure, Statistic.MEDIAN)


def _p90(measure: str) -> Source:
    return Source(measure, Statistic.P90)


def _value(measure: str) -> Source:
    return Source(measure, Statistic.VALUE)


SOURCES: Mapping[Metric, Source] = MappingProxyType(
    {
        Metric.DEPLOY_FREQUENCY: _value("Deploy frequency"),
        Metric.LEAD_TIME_MEDIAN: _median("Lead time for changes"),
        Metric.LEAD_TIME_P90: _p90("Lead time for changes"),
        Metric.CHANGE_FAILURE_RATE: _value("Change failure rate"),
        Metric.TIME_TO_RESTORE_MEDIAN: _median("Time to restore"),
        Metric.ISSUE_TO_RELEASE_MEDIAN: _median("Issue to release"),
        Metric.ISSUE_TO_RELEASE_P90: _p90("Issue to release"),
        Metric.HUMAN_TOUCH: _value("Human touch"),
        Metric.AGENT_SHARE: _value("Agent share"),
        # Decided work GitHub credits to its deciders (spec 109)
        Metric.DECIDED_CREDITED: _value("Decided work credited"),
        Metric.DECIDED_WRITTEN_AS_DECIDER: _value("Decided work written as the decider"),
        # Issue to release by stage (spec 066)
        Metric.ISSUE_TO_AGENT_COMMENT_MEDIAN: _median("Issue to first agent comment"),
        Metric.ISSUE_TO_AGENT_COMMENT_P90: _p90("Issue to first agent comment"),
        Metric.ISSUE_TO_PR_MEDIAN: _median("Issue to PR opened"),
        Metric.ISSUE_TO_PR_P90: _p90("Issue to PR opened"),
        Metric.ISSUE_TO_PR_PERSON_MEDIAN: _median("Issue to PR opened, person-filed"),
        Metric.ISSUE_TO_PR_PERSON_P90: _p90("Issue to PR opened, person-filed"),
        Metric.ISSUE_TO_PR_AGENT_MEDIAN: _median("Issue to PR opened, agent-filed"),
        Metric.ISSUE_TO_PR_AGENT_P90: _p90("Issue to PR opened, agent-filed"),
        Metric.PR_TO_MERGE_MEDIAN: _median("PR opened to merged"),
        Metric.PR_TO_MERGE_P90: _p90("PR opened to merged"),
        Metric.MERGE_TO_RELEASE_MEDIAN: _median("Merged to release"),
        Metric.MERGE_TO_RELEASE_P90: _p90("Merged to release"),
        # Agent quality (spec 078)
        Metric.FIRST_PASS_MERGE_RATE: _value("First-pass merge rate"),
        Metric.PLAN_MATCH: _value("Plan match"),
        Metric.REVIEW_TIME_MEDIAN: _median("Review time"),
        Metric.REVIEW_TIME_P90: _p90("Review time"),
    }
)
"""Every metric of the registry"""

ISSUE_STAGES = ("Issue to PR opened", "PR opened to merged", "Merged to release")
LEAD_TIME_STAGES: Mapping[Metric, tuple[str, ...]] = MappingProxyType(
    {
        Metric.ISSUE_TO_RELEASE_MEDIAN: ISSUE_STAGES,
        Metric.ISSUE_TO_RELEASE_P90: ISSUE_STAGES,
        Metric.LEAD_TIME_MEDIAN: ISSUE_STAGES[1:],
        Metric.LEAD_TIME_P90: ISSUE_STAGES[1:],
    }
)
"""A lead-time metric's stages (spec 066), in order: a not-met goal names the one that grew most"""

HOLDS: Mapping[Comparison, Callable[[float, float], bool]] = MappingProxyType(
    {
        Comparison.LESS: operator.lt,
        Comparison.AT_MOST: operator.le,
        Comparison.MORE: operator.gt,
        Comparison.AT_LEAST: operator.ge,
    }
)


@dataclass(frozen=True, slots=True)
class MeasureReading:
    """A goal's status, its value in its metric's unit, and the value as `script metrics` words it"""

    status: Status
    value: float | None
    text: str | None


def _number(found: Measured, statistic: Statistic) -> float | None:
    if statistic is not Statistic.P90:
        return found.value
    if not isinstance(found, Durations):
        raise ShipmillError(f"script metrics gives {found.measure} no p90")
    return found.p90


def reading(measure: Measure | None, report: WeekReport) -> MeasureReading:
    """The measure's status in the report's window; a median's or a p90's text is its own part of
    `median 2.4 d, p90 3.0 d`"""
    if measure is None:
        return MeasureReading(Status.NO_MEASURE, None, None)
    source = SOURCES[measure.metric]
    found = report.measure(source.measure)
    if found.unit.value != measure.unit.value:
        raise ShipmillError(
            f"script metrics gives {found.measure} in {found.unit}, the measure {measure.text!r} in {measure.unit}"
        )
    value = _number(found, source.statistic)
    if value is None:
        return MeasureReading(Status.NO_DATA, None, found.text)
    text = found.text
    if measure.unit is Unit.HOURS:
        prefix = "p90 " if source.statistic is Statistic.P90 else "median "
        text = next((part for part in text.split(", ") if part.startswith(prefix)), text)
    met = HOLDS[measure.comparison](value, measure.target)
    return MeasureReading(Status.MET if met else Status.NOT_MET, value, text)


def stage_value(name: str, statistic: Statistic, report: WeekReport) -> float | None:
    """A stage's median or p90 in hours; None for no data"""
    found = report.measure(name)
    if found.unit.value != Unit.HOURS.value:
        raise ShipmillError(f"script metrics gives {name} in {found.unit}, not hours")
    return _number(found, statistic)


def grew_most(metric: Metric, current: WeekReport, previous: WeekReport) -> GrewMost:
    """Spec 066: among the lead-time metric's stages, the one whose same statistic grew most from
    the week before; a stage with no data in either week is skipped, and a tie goes to the earlier"""
    statistic = SOURCES[metric].statistic
    best: tuple[float, GrewMost] | None = None
    for name in LEAD_TIME_STAGES[metric]:
        value, before = stage_value(name, statistic, current), stage_value(name, statistic, previous)
        if value is None or before is None:
            continue
        change = value - before
        if best is None or change > best[0]:
            best = change, GrewMost(name, statistic, value, before, change)
    return GrewMost(None, statistic, None, None, None) if best is None else best[1]


def met_streaks(goals: Sequence[DirectionItem], report: Callable[[int], WeekReport], limit: int) -> dict[str, int]:
    """Per measured goal, the weeks in a row back from this one it was met, up to limit;
    report(k) is the week k back, asked only while a goal is still met"""
    going = {str(g.id): g.measure for g in goals if g.measure is not None}
    streaks = dict.fromkeys(going, 0)
    for k in range(limit):
        if not going:
            break
        week = report(k)
        going = {name: m for name, m in going.items() if reading(m, week).status is Status.MET}
        for name in going:
            streaks[name] += 1
    return streaks
