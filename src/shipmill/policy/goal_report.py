"""The report per goal of the direction (spec 027): the work that served each goal this week and the
week before, its measure's status and weeks met in a row, whether it is stalled, and the week's work
the direction doesn't name. It reads nothing: the caller gives what GitHub and git said"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.measures.goal_rows import (
    GoalRow,
    GoalsReport,
    OffDirection,
    QualityBar,
    Status,
    Target,
    TurnedBefore,
    Unlinked,
)
from shipmill.domain.measures.goal_work import QUALITY_BAR, Served, Turned, off_direction, plan_serves
from shipmill.domain.measures.measured import Node, timestamp
from shipmill.domain.measures.retro_weeks import Week, WeekReport
from shipmill.policy.direction import DirectionItem, Measure
from shipmill.policy.goal_status import LEAD_TIME_STAGES, grew_most, met_streaks, reading


@dataclass(frozen=True, slots=True)
class Bounds:
    """The weeks unserved that make a goal stalled, and the weeks met in a row counted up to"""

    stalled_weeks: int = 3
    met_weeks: int = 4


@dataclass(frozen=True, slots=True)
class Reads:
    """What a goal's row asks for only when it needs it: the week k back, k from 0; when a goal's
    line first entered the direction; and whether an agent made a pull request"""

    week: Callable[[int], WeekReport]
    entered: Callable[[str], dt.datetime | None]
    agent_made: Callable[[Node], bool]


def _target(measure: Measure) -> Target:
    return Target(measure.metric, measure.comparison, measure.target, measure.unit, measure.text)


def _unserved(work: Sequence[Served], goal: str) -> int:
    """The weeks in a row, back from this one, nothing served the goal"""
    return next((k for k, week in enumerate(work) if week.any(goal)), len(work))


def _numbers(held: Mapping[str, list[int]], name: str) -> tuple[int, ...]:
    return tuple(held.get(name, ()))


def _row(
    goal: DirectionItem, work: Sequence[Served], met: int, young: dt.datetime, bounds: Bounds, reads: Reads
) -> GoalRow:
    name = str(goal.id)
    read = reading(goal.measure, reads.week(0))
    unserved = _unserved(work, name)
    entered = reads.entered(name) if unserved >= bounds.stalled_weeks else None
    grew = None
    if goal.measure is not None and read.status is Status.NOT_MET and goal.measure.metric in LEAD_TIME_STAGES:
        grew = grew_most(goal.measure.metric, reads.week(0), reads.week(1))
    return GoalRow(
        name,
        goal.text,
        None if goal.measure is None else _target(goal.measure),
        read.status,
        read.value,
        read.text,
        met,
        _numbers(work[0].issues, name),
        _numbers(work[0].pulls, name),
        work[1].counts(name),
        entered is not None and entered <= young,
        unserved,
        grew,
    )


def _turned(now: Turned, before: Turned) -> OffDirection:
    counted = TurnedBefore(len(before.postponed), len(before.wont_fix), before.top_non_goal)
    return OffDirection(now.postponed, now.wont_fix, now.top_non_goal, counted)


def report(
    goals: Sequence[DirectionItem],
    issues: Sequence[Node],
    pulls: Sequence[Node],
    windows: Sequence[Week],
    work: Sequence[Served],
    days: int,
    bounds: Bounds,
    reads: Reads,
    bots: frozenset[str],
) -> GoalsReport:
    """The report over windows, this week first and at least the week before, work holding what
    served each goal in each"""
    streaks = met_streaks(goals, reads.week, max(2, bounds.met_weeks))
    young = windows[0].end - dt.timedelta(days=days * bounds.stalled_weeks)
    rows = tuple(_row(goal, work, streaks.get(str(goal.id), 0), young, bounds, reads) for goal in goals)
    named = {row.id for row in rows} | {QUALITY_BAR}
    unlinked = tuple(
        Unlinked(pull["number"], pull["title"], pull["url"])
        for pull in sorted(pulls, key=lambda p: int(p["number"]))
        if timestamp(pull["mergedAt"]) in windows[0]
        and not plan_serves(pull["body"]) & named
        and reads.agent_made(pull)
    )
    bar = QualityBar(
        _numbers(work[0].issues, QUALITY_BAR), _numbers(work[0].pulls, QUALITY_BAR), work[1].counts(QUALITY_BAR)
    )
    turned = _turned(off_direction(issues, windows[0], bots), off_direction(issues, windows[1], bots))
    return GoalsReport(True, rows, bar, turned, unlinked)
