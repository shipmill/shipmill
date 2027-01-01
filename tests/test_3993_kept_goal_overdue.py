"""#3993: a kept answer works out a date goal's overdue on every read. A goal the kept read called written or
planned reads overdue once its date passes after that read, by the fresh path's rule (the date is a UTC date, and a
`by` of today is not yet past); its `next` asks for the review, and no plan entry for it appears beside that"""

import datetime as dt

import pytest

from shipmill.commands import status
from shipmill.domain.gate.kept_report import Kept, KeptGoals, KeptReport
from shipmill.domain.gate.status_report import GoalState, Report
from shipmill.domain.gate.watch_row import made
from shipmill.ops.status_facts import together
from shipmill.ops.status_report import GoalSeen, Row, report
from tests.test_status_picture import NOW, REPO, facts

DAY = dt.timedelta(days=1)
REVIEW = "G-1 is past its date: review it"
NO_PLAN = "G-1 has no plan of work"


def goal_rows(state: str, plans: str = "PLAN_DUE G-1") -> tuple[Row, ...]:
    return (Row("GOALS", REPO, f"G-1 no measure, {state}", False), Row("PLANS", REPO, plans, True))


def answered(by: str, state: str = "written", read: dt.datetime | None = NOW - 2 * DAY, **changes: object) -> Report:
    seen = (GoalSeen("G-1", "a repository runs the loop", by),)
    return report(facts(*goal_rows(state), goals=seen, goals_read=read, **changes))


def said(found: Report) -> tuple[GoalState, list[str | None]]:
    return found.goals[0].state, [work.title for work in found.next.items]


@pytest.mark.parametrize("state", ["written", "planned"])
def test_3993_a_date_that_passed_after_the_kept_read_reads_overdue_and_asks_for_the_review(state: str) -> None:
    # read 2026-10-05, the date 2026-10-06, the answer 2026-10-07
    assert said(answered("2026-10-06", state)) == (GoalState.OVERDUE, [REVIEW])


def test_3993_a_goal_past_its_date_at_the_kept_read_that_it_found_reviewed_stays_as_kept() -> None:
    assert said(answered("2026-10-01")) == (GoalState.WRITTEN, [NO_PLAN])


@pytest.mark.parametrize("by", ["2026-10-07", "2026-10-08"])  # a `by` of today is not yet past
def test_3993_a_goal_whose_date_hasnt_passed_stays_as_kept(by: str) -> None:
    assert said(answered(by)) == (GoalState.WRITTEN, [NO_PLAN])


def test_3993_the_date_is_a_utc_date() -> None:
    # 00:30 on 2026-10-07 at +02:00 is 2026-10-06 in UTC, the goal's own date, so not yet past
    local = dt.datetime(2026, 10, 7, 0, 30, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    assert said(answered("2026-10-06", now=local)) == (GoalState.WRITTEN, [NO_PLAN])


def test_3993_a_release_horizon_stays_as_the_kept_read_says() -> None:
    assert said(answered("v2.0.0")) == (GoalState.WRITTEN, [NO_PLAN])


def test_3993_a_fresh_read_is_taken_as_it_says() -> None:
    assert said(answered("2026-10-06", read=None)) == (GoalState.WRITTEN, [NO_PLAN])


def test_3993_a_measure_met_or_dropped_goal_is_unchanged() -> None:
    measure = (GoalSeen("G-1", "held", "2026-10-06", measure=True),)
    found = report(facts(Row("GOALS", REPO, "G-1 met (1%)", False), goals=measure, goals_read=NOW - 2 * DAY))
    assert found.goals[0].state is GoalState.MET
    assert said(answered("2026-10-06", "dropped"))[0] is GoalState.UNREAD


def test_3993_an_overdue_goal_has_the_review_alone_in_next() -> None:
    seen = (GoalSeen("G-1", "a repository runs the loop", "2026-10-01"),)
    rows = goal_rows("overdue", "PLAN_DUE G-1; GOAL_OVERDUE G-1")
    assert said(report(facts(*rows, goals=seen, goals_read=NOW - 2 * DAY))) == (GoalState.OVERDUE, [REVIEW])
    assert said(report(facts(*rows, goals=seen))) == (GoalState.OVERDUE, [REVIEW])


GOALS = made("GOALS", REPO, "G-1 no measure, written")
FULL = KeptReport(NOW - 3 * DAY, (GOALS,), (), (), None)


def test_3993_the_kept_answer_carries_when_its_goals_were_read() -> None:
    assert together(REPO, Kept(FULL)).goals_at == FULL.at
    newer = KeptGoals(NOW - DAY, (GOALS,))
    assert together(REPO, Kept(FULL, goals=newer)).goals_at == newer.at
    older = KeptGoals(NOW - 4 * DAY, (GOALS,))
    assert together(REPO, Kept(FULL, goals=older)).goals_at == FULL.at
    assert status.from_kept(REPO, Kept(FULL, goals=newer), (), None).goals_read == newer.at
