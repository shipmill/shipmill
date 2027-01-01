"""`shipmill status` follows a held goal plan (spec 098, #1734): nothing WAITS ON YOU while it
is held or its re-check is due. The PLAN_HELD row, which only `status --item`'s read built, went
with the command (#3048, #3086, D-205); without gh or the network"""

import json
from types import ModuleType

import pytest

from shipmill.domain.gate.status_report import StatusVerdict
from shipmill.domain.items import plan_rows
from shipmill.ops.status_report import Row, report

from . import watch_out
from .status_said import steps
from .test_status_picture import REPO, facts
from .test_status_plan_waits import BOT, intake_lines

HELD = "held until release"
MET = "triaged as plan and held, and its hold was met: waits on product intake to re-check it"
UNANSWERED = "triaged as plan: waits on the maintainer's answer to the plan"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def held_line(number: int, state: str, note: str, until: str, met_at: str | None) -> str:
    """intake_state.py's own --json line for a held plan, as the watch reads it"""
    row = plan_rows.PlanRow("G-1", state, "Plan for G-1", note, number, "plan", BOT, "NONE", hold=(until, met_at))
    return json.dumps(plan_rows.plan_json(row), sort_keys=True)


def lines_for() -> str:
    """One plan in each of the three states a hold gives it"""
    return intake_lines(
        held_line(27, "PLAN_HELD", "until release", "release", None),
        held_line(28, "PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", "release", "2026-10-02T00:00:00Z"),
        held_line(29, "PLAN_OPEN", "hold met: 2026-10-01", "2026-10-01", "2026-10-01T00:00:00Z"),
    )


def rows_for(ws: ModuleType) -> list[Row]:
    """The watch's rows for these plans, as `shipmill status` takes them (#3818: the rows themselves)"""
    text = lines_for()
    return [*ws.plans_rows(text, REPO, BOT).rows, *ws.plans_waiting(text, REPO, BOT)]


def test_s098_12_status_waits_on_you_only_for_the_rechecked_plan(ws: ModuleType) -> None:
    rows = rows_for(ws)
    assert [(r.state, r.detail) for r in rows] == [("PLANS", "PLAN_HOLD_MET #28"), ("PLAN_OPEN", "#29")]
    found = report(facts(*(r for r in rows if r.state == "PLAN_OPEN")))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU
    assert steps(found) == [("accept", f"{REPO}#29", "shipmill goal-plan answer 29 accept --by <login>")]
    held_only = intake_lines(held_line(27, "PLAN_HELD", "until release", "release", None))
    met_only = intake_lines(held_line(28, "PLAN_HOLD_MET", "hold met: v1.2.0; re-check due", "release", "x"))
    assert ws.plans_waiting(held_only, REPO, BOT) == ws.plans_waiting(met_only, REPO, BOT) == []
