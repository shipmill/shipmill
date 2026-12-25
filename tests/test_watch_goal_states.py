"""The watch reads spec 106's goal, project, and opportunity rows that intake_state.py
--plans --goals --projects prints and lists their actions on the PLANS row (S-106-26); the
item read that gave `shipmill status --item` their states (S-106-25) is dropped in #3048, see
D-205; without gh or the network"""

import json
from types import ModuleType

import pytest

from shipmill.domain.items import goal_state_rows, intake_rows, plan_rows, project_rows
from shipmill.state import intake as intake_module

from . import intake_out, watch_out
from .test_status_plan_waits import BOT, intake_lines

REPO = "o/r"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


def goal(ident: str | None, state: str, note: str, holder: str | None, by: str | None = None) -> str:
    """intake_state.py's own --json line for a goal's state (or a proposal's, with no id)"""
    number = 45 if ident is None else None
    return json.dumps(
        goal_state_rows.goal_json(goal_state_rows.GoalRow(ident, state, "SECRET text", note, holder, by, number))
    )


def head(number: int, state: str, note: str, check: int | None = None) -> str:
    """intake_state.py's own --json line for a project head"""
    return json.dumps(
        project_rows.project_json(project_rows.ProjectRow(number, state, "SECRET title", note, check, 1, 2))
    )


def opportunity(number: int, state: str, note: str = "", author: str = BOT, association: str = "NONE") -> str:
    """intake_state.py's own --json line for an accepted opportunity that names its goal"""
    item = intake_rows.Item(
        number, "opportunity", "SECRET", 0, state=state, note=note, author=author, association=association
    )
    return json.dumps(intake_rows.json_row(item))


def plan(number: int, state: str, note: str, answer_by: str | None = None) -> str:
    row = plan_rows.PlanRow("G-1", state, "SECRET plan", note, number, "plan", BOT, "NONE", answer_by=answer_by)
    return json.dumps(plan_rows.plan_json(row), sort_keys=True)


def first(active: int = 2, limit: int = 2) -> str:
    projects = project_rows.Projects("o/home", limit, active)
    return json.dumps(intake_out.lines(intake_out.answer(projects=projects))[0])


def spec106_lines() -> str:
    """One row of every spec 106 kind intake_state.py prints, with each of its actions"""
    rows = [
        first(),
        goal("G-1", "GOAL_WRITTEN", "plan #60 waits on your answer", "maintainer", "2027-01-01"),
        goal("G-2", "GOAL_OVERDUE", "2026-11-01 passed; a plan is due", "agent", "2026-11-01"),
        goal("G-3", "GOAL_PLANNED", "project #51 open", "projects", "v2.0.0"),
        goal("G-4", "GOAL_MET", "met", None, None),
        goal(None, "GOAL_PROPOSED", "waits on your answer", "maintainer"),
        opportunity(40, "NEEDS_GOAL", "names no goal: answer `accept G-<n>` or `accept new goal`"),
        opportunity(41, "GOAL_PROPOSAL_DUE", "open its goal proposal"),
        opportunity(42, "ACCEPTED_INTO", "G-1"),
        head(50, "PROJECT_START_DUE", "its turn to start"),
        head(51, "PROJECT_IDLE", "no update since 2026-11-01", check=70),
        head(52, "PROJECT_STOP_DUE", "stop: out of scope", check=71),
        head(53, "PROJECT_HELD", "labelled held"),
        head(54, "PROJECT_HELD", "no check issue"),
        head(55, "PROJECT_CLOSING", "no cleanup listed", check=72),
        plan(60, "PLAN_OPEN", "waits on your answer; answer by 2026-12-01", "2026-12-01"),
        plan(61, "PLAN_OVERDUE", "answer by 2026-11-20", "2026-11-20"),
        plan(62, "PLAN_REPLACED", "by #63"),
        plan(63, "PLAN_OPEN", "waits on your answer; answer by 2026-12-03", "2026-12-03"),
    ]
    return "\n".join(rows) + "\n"


def test_s106_26_the_plans_row_lists_every_spec_106_action(ws: ModuleType) -> None:
    (row,) = ws.plans_rows(spec106_lines(), REPO, BOT).rows
    assert row.state == "PLANS" and row.action and row.json()["agent"] is True
    assert row.detail == (
        "PLAN_REPLACED #62; GOAL_OVERDUE G-2; GOAL_PROPOSAL_DUE #41; NEEDS_GOAL #40;"
        " PROJECT_START_DUE #50; PROJECT_IDLE #51; PROJECT_STOP_DUE #52"
    )
    assert "SECRET" not in row.detail and "SECRET" not in (row.fix or "")  # ids and numbers only (D-16)
    # the same lines leave the feedback rows as they were, and the first line's projects reads
    assert ws.feedback_rows(spec106_lines(), REPO, ws.parse_time("2026-11-26T00:00:00Z"), BOT).rows == []


def test_s106_26_the_watch_knows_every_state_intake_prints(ws: ModuleType) -> None:
    assert set(ws.PROJECT_ACTION) == project_rows.PROJECT_ACTION and set(ws.GOAL_ACTION) == goal_state_rows.GOAL_ACTION
    assert intake_rows.ACTION - {"NEW_FEEDBACK", "ACCEPTED", "NO_REASON", "OVERLAP"} <= set(ws.OPPORTUNITY_ACTION)


def test_s106_26_an_outsiders_opportunity_or_plan_starts_no_session(ws: ModuleType) -> None:
    """D-16: under --trusted-only an accepted opportunity an outsider opened is UNTRUSTED, and a
    plan replaced by an untrusted plan is in no row, so the App's plan is never closed for it"""
    text = intake_lines(
        opportunity(40, "NEEDS_GOAL", author="drive-by"),
        opportunity(41, "GOAL_PROPOSAL_DUE", author="amy", association="OWNER"),
        plan(62, "PLAN_REPLACED", "by #64"),
        json.dumps(
            plan_rows.plan_json(plan_rows.PlanRow("G-1", "PLAN_OPEN", "t", "n", 64, "plan", "drive-by", "NONE"))
        ),
    )
    headless = ws.plans_rows(text, REPO, BOT, trusted_only=True)
    # the OWNER's opportunity is trusted, as feedback_rows trusts an ACCEPTED one (opener_trusted)
    assert [r.detail for r in headless.rows] == ["GOAL_PROPOSAL_DUE #41"] and headless.untrusted == {40, 64}
    # a person's pass lists the outsider's opportunity too, and still never the outsider's replacing plan
    (row,) = ws.plans_rows(text, REPO, BOT).rows
    assert row.detail == "GOAL_PROPOSAL_DUE #41; NEEDS_GOAL #40"
    trusted = intake_lines(plan(62, "PLAN_REPLACED", "by #63"), plan(63, "PLAN_OPEN", "n", "2026-12-03"))
    assert [r.detail for r in ws.plans_rows(trusted, REPO, BOT, trusted_only=True).rows] == ["PLAN_REPLACED #62"]
