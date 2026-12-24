"""`shipmill status` follows a held goal plan (spec 098, #1734): no WAITS ON YOU reason while it
is held or its re-check is due. The PLAN_HELD row, which only `status --item`'s read built, went
with the command (#3048, #3086, D-205); without gh or the network"""

import json
from types import ModuleType

import pytest

from shipmill.domain.items import plan_rows
from shipmill.state import intake as intake_module
from shipmill.status import Row, Verdict, report

from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, intake_lines, load
from .test_watch_plans import WATCH_STATE

URL = f"https://github.com/{REPO}"
HELD = "held until release"
MET = "triaged as plan and held, and its hold was met: waits on product intake to re-check it"
UNANSWERED = "triaged as plan: waits on the maintainer's answer to the plan"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_status_plan_hold")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


def held_line(ist: ModuleType, number: int, state: str, note: str, until: str, met_at: str | None) -> str:
    """intake_state.py's own --json line for a held plan, as the watch reads it"""
    row = ist.PlanRow("G-1", state, "Plan for G-1", note, number, "plan", BOT, "NONE", hold=(until, met_at))
    return json.dumps(plan_rows.plan_json(row), sort_keys=True)


def lines_for(ist: ModuleType) -> str:
    """One plan in each of the three states a hold gives it"""
    return intake_lines(
        held_line(ist, 27, "PLAN_HELD", "until release", "release", None),
        held_line(ist, 28, "PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", "release", "2026-10-02T00:00:00Z"),
        held_line(ist, 29, "PLAN_OPEN", "hold met: 2026-10-01", "2026-10-01", "2026-10-01T00:00:00Z"),
    )


def rows_for(ws: ModuleType, ist: ModuleType) -> list[Row]:
    """The watch's rows for these plans, as `shipmill status` parses its --json lines"""
    text = lines_for(ist)
    found = [*ws.plans_rows(text, REPO, BOT).rows, *ws.plans_waiting(text, REPO, BOT)]
    return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in found]


def test_s098_12_status_waits_on_you_only_for_the_rechecked_plan(ws: ModuleType, ist: ModuleType) -> None:
    rows = rows_for(ws, ist)
    assert [(r.state, r.detail) for r in rows] == [("PLANS", "PLAN_HOLD_MET #28"), ("PLAN_OPEN", "#29")]
    found = report(facts(*(r for r in rows if r.state == "PLAN_OPEN")))
    assert found.verdict is Verdict.WAITS
    assert [r.text for r in found.reasons] == [f"goal plan #29 {URL}/issues/29 waits on your answer"]
    held_only = intake_lines(held_line(ist, 27, "PLAN_HELD", "until release", "release", None))
    met_only = intake_lines(held_line(ist, 28, "PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", "release", "x"))
    assert ws.plans_waiting(held_only, REPO, BOT) == ws.plans_waiting(met_only, REPO, BOT) == []
